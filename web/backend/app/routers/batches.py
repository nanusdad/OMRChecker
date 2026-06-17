import io
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, StreamingResponse

from ..config import settings
from ..database import batches_collection
from ..deps import get_current_user
from ..schemas import BatchOut

router = APIRouter(prefix="/batches", tags=["batches"])

ACTIVE_STATUSES = {"pending", "queued", "processing"}


def _batch_out(b: dict) -> BatchOut:
    return BatchOut(
        id=str(b["_id"]),
        name=b["name"],
        status=b["status"],
        image_count=b.get("image_count", 0),
        result_files=b.get("result_files", []),
        error=b.get("error"),
        created_at=b["created_at"],
        updated_at=b["updated_at"],
    )


async def _get_owned_batch(batch_id: str, user: dict) -> dict:
    try:
        oid = ObjectId(batch_id)
    except InvalidId:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Batch not found")
    b = await batches_collection.find_one({"_id": oid, "user_id": str(user["_id"])})
    if not b:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Batch not found")
    return b


async def _save_upload(upload: UploadFile, dest: Path, max_bytes: int) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    with dest.open("wb") as f:
        while chunk := await upload.read(1024 * 1024):
            size += len(chunk)
            if size > max_bytes:
                f.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(
                    status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    f"File too large: {upload.filename}",
                )
            f.write(chunk)
    await upload.close()


@router.post("", response_model=BatchOut, status_code=status.HTTP_201_CREATED)
async def create_batch(
    name: str = Form(...),
    images: list[UploadFile] = File(...),
    template: UploadFile = File(...),
    config: UploadFile | None = File(None),
    evaluation: UploadFile | None = File(None),
    assets: list[UploadFile] = File(default=[]),
    user: dict = Depends(get_current_user),
):
    if not images:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "At least one image is required")

    now = datetime.now(timezone.utc)
    doc = {
        "user_id": str(user["_id"]),
        "name": name.strip() or "Untitled batch",
        "status": "pending",
        "image_count": 0,
        "result_files": [],
        "error": None,
        "created_at": now,
        "updated_at": now,
    }
    result = await batches_collection.insert_one(doc)
    batch_id = str(result.inserted_id)

    base = settings.storage_dir / str(user["_id"]) / batch_id
    input_dir = base / "input"
    output_dir = base / "output"
    input_dir.mkdir(parents=True, exist_ok=True)

    allowed = settings.allowed_extensions_set
    max_bytes = settings.max_upload_size_mb * 1024 * 1024

    saved = 0
    for img in images:
        ext = Path(img.filename or "").suffix.lower().lstrip(".")
        if ext not in allowed:
            continue
        # Path(...).name strips any directory components from the client filename.
        await _save_upload(img, input_dir / Path(img.filename).name, max_bytes)
        saved += 1

    if saved == 0:
        await batches_collection.delete_one({"_id": result.inserted_id})
        shutil.rmtree(base, ignore_errors=True)
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"No valid images uploaded. Allowed extensions: {', '.join(sorted(allowed))}",
        )

    await _save_upload(template, input_dir / "template.json", max_bytes)
    if config is not None:
        await _save_upload(config, input_dir / "config.json", max_bytes)
    if evaluation is not None:
        await _save_upload(evaluation, input_dir / "evaluation.json", max_bytes)

    # Asset files (e.g. a CropOnMarkers marker image or a FeatureBasedAlignment
    # reference image). Saved under their original names so the template can
    # reference them; OMRChecker excludes preprocessor asset files from the OMR
    # image set automatically, so they are not processed as answer sheets.
    for asset in assets:
        if not asset.filename:
            continue
        await _save_upload(asset, input_dir / Path(asset.filename).name, max_bytes)

    await batches_collection.update_one(
        {"_id": result.inserted_id},
        {
            "$set": {
                "image_count": saved,
                "input_dir": str(input_dir),
                "output_dir": str(output_dir),
                "status": "queued",
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )

    # Enqueue processing on the Celery worker.
    from ..celery_app import celery_app

    celery_app.send_task("process_batch", args=[batch_id])

    b = await batches_collection.find_one({"_id": result.inserted_id})
    return _batch_out(b)


@router.get("", response_model=list[BatchOut])
async def list_batches(user: dict = Depends(get_current_user)):
    cursor = batches_collection.find({"user_id": str(user["_id"])}).sort(
        "created_at", -1
    )
    return [_batch_out(b) async for b in cursor]


@router.get("/{batch_id}", response_model=BatchOut)
async def get_batch(batch_id: str, user: dict = Depends(get_current_user)):
    return _batch_out(await _get_owned_batch(batch_id, user))


@router.get("/{batch_id}/download")
async def download_all(batch_id: str, user: dict = Depends(get_current_user)):
    b = await _get_owned_batch(batch_id, user)
    output_dir = Path(b["output_dir"]) if b.get("output_dir") else None
    files = sorted(output_dir.rglob("*.csv")) if output_dir else []
    if not files:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No result files available")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for fp in files:
            zf.write(fp, fp.relative_to(output_dir))
    buf.seek(0)

    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in b["name"])
    headers = {
        "Content-Disposition": f'attachment; filename="{safe_name or "batch"}_results.zip"'
    }
    return StreamingResponse(buf, media_type="application/zip", headers=headers)


@router.get("/{batch_id}/files/{file_path:path}")
async def download_file(
    batch_id: str, file_path: str, user: dict = Depends(get_current_user)
):
    b = await _get_owned_batch(batch_id, user)
    if not b.get("output_dir"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    output_dir = Path(b["output_dir"]).resolve()
    target = (output_dir / file_path).resolve()
    # Guard against path traversal outside the batch's output directory.
    if output_dir not in target.parents or not target.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    return FileResponse(target, filename=target.name, media_type="text/csv")


@router.delete("/{batch_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_batch(batch_id: str, user: dict = Depends(get_current_user)):
    b = await _get_owned_batch(batch_id, user)
    base = settings.storage_dir / str(user["_id"]) / str(b["_id"])
    shutil.rmtree(base, ignore_errors=True)
    await batches_collection.delete_one({"_id": b["_id"]})
