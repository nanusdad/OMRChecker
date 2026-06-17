"""Celery task that runs OMRChecker on an uploaded batch.

The worker shells out to OMRChecker's `main.py` so it uses the exact same
processing pipeline as the CLI. The batch's input directory contains the
uploaded images plus `template.json` (and optional `config.json` /
`evaluation.json`); generated CSVs land in the batch's output directory.
"""
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from bson import ObjectId
from pymongo import MongoClient

from app.celery_app import celery_app
from app.config import settings

# Celery tasks are synchronous, so use the blocking pymongo driver here.
# connect=False defers connecting until first use, which avoids the
# "MongoClient opened before fork" warning/deadlock under Celery's prefork pool.
_mongo = MongoClient(settings.mongodb_uri, connect=False)
_batches = _mongo[settings.mongodb_db]["batches"]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _update(batch_id: str, **fields) -> None:
    fields["updated_at"] = _now()
    _batches.update_one({"_id": ObjectId(batch_id)}, {"$set": fields})


def _disable_interactive_display(input_dir: Path) -> None:
    """Force show_image_level=0 in the uploaded config.

    OMRChecker opens blocking cv2 windows (waitKey) when show_image_level > 0,
    which would hang the headless worker forever. Saving images is fine and is
    left untouched.
    """
    config_path = input_dir / "config.json"
    if not config_path.exists():
        return
    try:
        data = json.loads(config_path.read_text())
    except (ValueError, OSError):
        return  # Let OMRChecker surface the malformed-config error itself.
    outputs = data.get("outputs")
    if not isinstance(outputs, dict):
        outputs = {}
        data["outputs"] = outputs
    if outputs.get("show_image_level"):
        outputs["show_image_level"] = 0
        config_path.write_text(json.dumps(data, indent=2))


@celery_app.task(name="process_batch")
def process_batch(batch_id: str) -> None:
    batch = _batches.find_one({"_id": ObjectId(batch_id)})
    if not batch:
        return

    input_dir = Path(batch["input_dir"])
    output_dir = Path(batch["output_dir"])

    _update(batch_id, status="processing", error=None)

    # The worker has no display; never let OMRChecker open interactive windows.
    _disable_interactive_display(input_dir)

    # Start from a clean output directory.
    if output_dir.exists():
        shutil.rmtree(output_dir, ignore_errors=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    # `-d` disables OMRChecker's debug mode so full tracebacks are emitted on error.
    cmd = [
        sys.executable,
        "main.py",
        "-d",
        "-i",
        str(input_dir),
        "-o",
        str(output_dir),
    ]

    # Force a non-interactive matplotlib backend: OMRChecker imports pyplot, and
    # a GUI backend (e.g. macosx) hangs when launched from a worker subprocess.
    env = {**os.environ, "MPLBACKEND": "Agg"}

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(settings.omrchecker_root),
            capture_output=True,
            text=True,
            timeout=settings.process_timeout_seconds,
            env=env,
        )
    except subprocess.TimeoutExpired:
        _update(batch_id, status="failed", error="Processing timed out.")
        return
    except Exception as exc:  # pragma: no cover - defensive
        _update(batch_id, status="failed", error=f"Failed to start processing: {exc}")
        return

    if proc.returncode != 0:
        message = (proc.stderr or proc.stdout or "Unknown error").strip()
        _update(batch_id, status="failed", error=message[-4000:])
        return

    result_files = [
        {
            "name": str(csv_path.relative_to(output_dir)),
            "size": csv_path.stat().st_size,
        }
        for csv_path in sorted(output_dir.rglob("*.csv"))
    ]

    _update(
        batch_id,
        status="completed",
        result_files=result_files,
        log=(proc.stdout or "")[-4000:],
        error=None,
    )
