#!/usr/bin/env python3
"""End-to-end smoke test for the OMRChecker Web stack.

Seeds its configuration from `backend/.env` (same file the backend uses) and
drives a real batch through the running API:

    register -> login -> upload sample images + template -> poll until done
    -> download the generated CSV(s) -> clean up

Requires the full stack to be running (backend + Celery worker + MongoDB +
Redis), e.g. `docker compose up` or the local-dev processes from the README.

Usage:
    python smoke_test.py

Environment overrides (otherwise read from .env / defaults):
    SMOKE_API_URL    Full API base incl. prefix (e.g. http://localhost:8000/api)
    SMOKE_HOST       Host if SMOKE_API_URL unset (default: localhost)
    SMOKE_PORT       Port if SMOKE_API_URL unset (default: 8000)
    SMOKE_SAMPLE_DIR Sample folder to upload (default: <repo>/samples/sample2)
    SMOKE_TIMEOUT    Seconds to wait for processing (default: 180)
    SMOKE_KEEP       If set, do not delete the batch on success

Exits 0 on success, 1 on failure.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
REPO_ROOT = BACKEND_DIR.parents[1]

IMAGE_EXTS = {".png", ".jpg", ".jpeg"}


# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #
def load_env(path: Path) -> dict:
    env = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
    return env


ENV = load_env(BACKEND_DIR / ".env")


def cfg(name: str, default: str) -> str:
    return os.environ.get(name) or ENV.get(name) or default


def api_base() -> str:
    if os.environ.get("SMOKE_API_URL"):
        return os.environ["SMOKE_API_URL"].rstrip("/")
    host = os.environ.get("SMOKE_HOST", "localhost")
    port = os.environ.get("SMOKE_PORT", "8000")
    prefix = cfg("API_PREFIX", "/api")
    return f"http://{host}:{port}{prefix}".rstrip("/")


# --------------------------------------------------------------------------- #
# HTTP helpers (stdlib only — no extra dependencies)
# --------------------------------------------------------------------------- #
def _send(method, url, headers, data):
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()
    except urllib.error.URLError as exc:
        fail(f"Cannot reach {url}: {exc.reason}. Is the stack running?")


def call(method, url, token=None, json_body=None, form_body=None):
    headers = {}
    data = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if json_body is not None:
        data = json.dumps(json_body).encode()
        headers["Content-Type"] = "application/json"
    elif form_body is not None:
        data = urllib.parse.urlencode(form_body).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    status, resp_headers, body = _send(method, url, headers, data)
    parsed = None
    if body:
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError:
            parsed = body
    return status, resp_headers, parsed


def upload(url, token, text_fields, file_fields):
    boundary = "----omrsmoke" + uuid.uuid4().hex
    crlf = b"\r\n"
    bnd = boundary.encode()
    parts = []
    for name, value in text_fields:
        parts += [
            b"--" + bnd + crlf,
            f'Content-Disposition: form-data; name="{name}"'.encode() + crlf + crlf,
            str(value).encode() + crlf,
        ]
    for name, filepath in file_fields:
        fname = Path(filepath).name
        ctype = "application/json" if fname.endswith(".json") else "application/octet-stream"
        parts += [
            b"--" + bnd + crlf,
            f'Content-Disposition: form-data; name="{name}"; filename="{fname}"'.encode()
            + crlf,
            f"Content-Type: {ctype}".encode() + crlf + crlf,
            Path(filepath).read_bytes() + crlf,
        ]
    parts.append(b"--" + bnd + b"--" + crlf)
    body = b"".join(parts)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
    }
    status, resp_headers, raw = _send("POST", url, headers, body)
    parsed = None
    if raw:
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = raw
    return status, parsed


# --------------------------------------------------------------------------- #
# Output helpers
# --------------------------------------------------------------------------- #
def step(msg):
    print(f"\033[36m▸\033[0m {msg}")


def ok(msg):
    print(f"  \033[32m✓\033[0m {msg}")


def fail(msg):
    print(f"\n\033[31m✗ SMOKE TEST FAILED:\033[0m {msg}")
    sys.exit(1)


# --------------------------------------------------------------------------- #
# Test
# --------------------------------------------------------------------------- #
def collect_sample(sample_dir: Path):
    if not sample_dir.exists():
        fail(f"Sample directory not found: {sample_dir}")
    template = sample_dir / "template.json"
    if not template.exists():
        fail(f"No template.json in sample dir: {sample_dir}")
    config = sample_dir / "config.json"
    evaluation = sample_dir / "evaluation.json"
    images = sorted(
        p for p in sample_dir.rglob("*") if p.suffix.lower() in IMAGE_EXTS
    )
    if not images:
        fail(f"No images found under {sample_dir}")
    return images, template, config if config.exists() else None, (
        evaluation if evaluation.exists() else None
    )


def main():
    base = api_base()
    sample_dir = Path(
        os.environ.get("SMOKE_SAMPLE_DIR", REPO_ROOT / "samples" / "sample2")
    )
    timeout = int(os.environ.get("SMOKE_TIMEOUT", "180"))

    print(f"API base : {base}")
    print(f"Sample   : {sample_dir}\n")

    # 0. Health check
    step("Checking API health")
    status, _, body = call("GET", f"{base}/health")
    if status != 200:
        fail(f"Health check returned {status}: {body}")
    ok("API is up")

    # 1. Register a fresh user
    email = f"smoke+{int(time.time())}.{os.getpid()}@example.com"
    password = "smoketest123"
    step(f"Registering user {email}")
    status, _, body = call(
        "POST", f"{base}/auth/register", json_body={"email": email, "password": password}
    )
    if status != 201:
        fail(f"Register failed ({status}): {body}")
    token = body.get("access_token")
    if not token:
        fail(f"No access_token in register response: {body}")
    ok("Registered and received token")

    # 2. Verify login + /me
    step("Logging in")
    status, _, body = call(
        "POST",
        f"{base}/auth/login",
        form_body={"username": email, "password": password},
    )
    if status != 200 or not body.get("access_token"):
        fail(f"Login failed ({status}): {body}")
    token = body["access_token"]
    status, _, me = call("GET", f"{base}/auth/me", token=token)
    if status != 200 or me.get("email") != email:
        fail(f"/auth/me failed ({status}): {me}")
    ok(f"Authenticated as {me['email']}")

    # 3. Upload a batch
    images, template, config, evaluation = collect_sample(sample_dir)
    step(f"Uploading batch ({len(images)} image(s))")
    file_fields = [("images", str(p)) for p in images]
    file_fields.append(("template", str(template)))
    if config:
        file_fields.append(("config", str(config)))
    if evaluation:
        file_fields.append(("evaluation", str(evaluation)))
    status, body = upload(
        f"{base}/batches", token, [("name", "smoke-test")], file_fields
    )
    if status != 201:
        fail(f"Batch upload failed ({status}): {body}")
    batch_id = body["id"]
    ok(f"Batch created: {batch_id} (status={body['status']})")

    # 4. Poll until terminal state
    step(f"Waiting for processing (timeout {timeout}s)")
    deadline = time.time() + timeout
    batch = body
    while time.time() < deadline:
        status, _, batch = call("GET", f"{base}/batches/{batch_id}", token=token)
        if status != 200:
            fail(f"Polling failed ({status}): {batch}")
        if batch["status"] in ("completed", "failed"):
            break
        time.sleep(3)
    else:
        fail(f"Batch did not finish within {timeout}s (last status={batch['status']})")

    if batch["status"] != "completed":
        fail(f"Batch ended as '{batch['status']}': {batch.get('error')}")
    files = batch.get("result_files", [])
    if not files:
        fail("Batch completed but produced no result files")
    ok(f"Completed with {len(files)} result file(s): {[f['name'] for f in files]}")

    # 5. Download a single CSV and verify it has content
    first = files[0]["name"]
    step(f"Downloading result file: {first}")
    status, _, raw = _send(
        "GET",
        f"{base}/batches/{batch_id}/files/{urllib.parse.quote(first)}",
        {"Authorization": f"Bearer {token}"},
        None,
    )
    if status != 200 or not raw:
        fail(f"File download failed ({status})")
    line_count = raw.decode(errors="replace").strip().count("\n") + 1
    ok(f"Downloaded {len(raw)} bytes ({line_count} CSV line(s))")

    # 6. Download the zip bundle
    step("Downloading zip bundle")
    status, _, raw = _send(
        "GET",
        f"{base}/batches/{batch_id}/download",
        {"Authorization": f"Bearer {token}"},
        None,
    )
    if status != 200 or raw[:2] != b"PK":
        fail(f"Zip download failed ({status}) or not a zip")
    ok(f"Downloaded zip bundle ({len(raw)} bytes)")

    # 7. Clean up
    if os.environ.get("SMOKE_KEEP"):
        ok(f"Keeping batch {batch_id} (SMOKE_KEEP set)")
    else:
        step("Deleting batch")
        status, _, _ = call("DELETE", f"{base}/batches/{batch_id}", token=token)
        if status != 204:
            fail(f"Delete failed ({status})")
        ok("Batch deleted")

    print("\n\033[32m✓ SMOKE TEST PASSED\033[0m")


if __name__ == "__main__":
    main()
