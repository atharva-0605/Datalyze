import os
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Optional

import anyio
from fastapi import HTTPException, UploadFile, status

from app.core.config import settings
from app.core.object_storage import (
    StorageError,
    get_object_storage,
    make_workspace_object_key,
    map_storage_error_to_http,
    to_portable_ref,
)
from app.core.storage import ensure_within_dir, get_workspace_dir, sanitize_filename, to_portable_path


def _validate_file_content(file_path: str, ext: str) -> None:
    """Validates actual file contents match the claimed extension."""
    size = os.path.getsize(file_path)
    if size == 0:
        raise ValueError("Uploaded file is empty (0 bytes).")

    if ext == ".xlsx":
        if not zipfile.is_zipfile(file_path):
            raise ValueError("File claims to be .xlsx but is not a valid Excel OpenXML archive.")
        with zipfile.ZipFile(file_path, "r") as zf:
            names = set(zf.namelist())
            if "[Content_Types].xml" not in names and not any(n.startswith("xl/") for n in names):
                raise ValueError("Excel archive is missing required workbook metadata.")
    elif ext == ".xls":
        with open(file_path, "rb") as f:
            sig = f.read(8)
        if sig[:4] != b"\xd0\xcf\x11\xe0":
            raise ValueError("File claims to be .xls but does not have a valid OLE2 header.")
    elif ext in (".csv", ".json"):
        with open(file_path, "rb") as f:
            sample = f.read(4096)
        if b"\x00" in sample:
            raise ValueError(f"Binary content detected in {ext} file.")
        decoded = None
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                decoded = sample.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if decoded is None or not decoded.strip():
            raise ValueError(f"Uploaded {ext} file contains no readable text content.")


class IngestionService:
    ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls", ".json"}

    async def stage_uploaded_file(self, file: UploadFile, workspace_id: int) -> dict:
        """
        Streams and validates an uploaded file without yet committing to remote object storage.
        - Local backend: stages directly into workspace-isolated directory (`is_temp=False`).
        - Cloud backend: stages into a temporary file (`is_temp=True`) that the caller MUST unlink.
        """
        try:
            clean_name = sanitize_filename(file.filename or "")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid upload filename.")

        _, ext = os.path.splitext(clean_name.lower())
        if ext not in self.ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"File extension '{ext}' is not supported. Supported formats: CSV, XLSX, XLS, JSON.",
            )

        storage = get_object_storage()
        max_bytes = max(1, int(settings.MAX_UPLOAD_SIZE_MB)) * 1024 * 1024
        file_uuid = str(uuid.uuid4())
        safe_filename = f"{file_uuid}_{clean_name}"
        object_key = make_workspace_object_key(workspace_id, "datasets", safe_filename)

        is_temp = storage.is_cloud
        if is_temp:
            fd, tmp_name = tempfile.mkstemp(prefix="dlz_up_", suffix=ext)
            os.close(fd)
            stage_path = Path(tmp_name)
        else:
            workspace_dir = get_workspace_dir(workspace_id, "datasets")
            stage_path = ensure_within_dir(workspace_dir, workspace_dir / safe_filename)

        file_size = 0
        try:
            async with await anyio.open_file(str(stage_path), "wb") as out_file:
                while chunk := await file.read(1024 * 1024):
                    file_size += len(chunk)
                    if file_size > max_bytes:
                        raise HTTPException(
                            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                            detail=f"File exceeds the maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
                        )
                    await out_file.write(chunk)

            _validate_file_content(str(stage_path), ext)
        except HTTPException:
            stage_path.unlink(missing_ok=True)
            raise
        except ValueError as val_err:
            stage_path.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail=str(val_err))
        except Exception:
            stage_path.unlink(missing_ok=True)
            raise HTTPException(
                status_code=500,
                detail="Disk I/O error occurred during file ingestion.",
            )

        await file.seek(0)
        return {
            "uuid": file_uuid,
            "filename": clean_name,
            "object_key": object_key,
            "storage_path": to_portable_ref(object_key) if is_temp else to_portable_path(stage_path),
            "abs_path": str(stage_path),
            "is_temp": is_temp,
            "file_size": file_size,
            "content_type": file.content_type or "application/octet-stream",
        }

    async def commit_staged_file(self, staged: dict, workspace_id: int) -> str:
        """Persists a staged file to the active storage backend (no-op copy for local)."""
        storage = get_object_storage()
        if not storage.is_cloud:
            return staged["storage_path"]
        try:
            return await storage.aupload_file(
                staged["abs_path"],
                staged["object_key"],
                content_type=staged["content_type"],
                workspace_id=workspace_id,
            )
        except StorageError as exc:
            raise map_storage_error_to_http(exc)

    def cleanup_staged_file(self, staged: Optional[dict]) -> None:
        if not staged:
            return
        abs_path = staged.get("abs_path")
        if abs_path and os.path.exists(abs_path):
            try:
                os.remove(abs_path)
            except OSError:
                pass

    async def save_uploaded_file(self, file: UploadFile, workspace_id: int) -> dict:
        """Streams, validates, and persists an uploaded file into workspace-isolated storage."""
        staged = await self.stage_uploaded_file(file, workspace_id)
        if staged["is_temp"]:
            try:
                staged["storage_path"] = await self.commit_staged_file(staged, workspace_id)
            except Exception:
                self.cleanup_staged_file(staged)
                raise
        return staged


ingestion_service = IngestionService()
