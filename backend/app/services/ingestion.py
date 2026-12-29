import os
import uuid
import zipfile
import anyio
from fastapi import UploadFile, HTTPException, status
from app.core.config import settings
from app.core.storage import get_workspace_dir, sanitize_filename, to_portable_path, ensure_within_dir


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

    async def save_uploaded_file(self, file: UploadFile, workspace_id: int) -> dict:
        """Streams and validates an uploaded file into workspace-isolated storage."""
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

        max_bytes = max(1, int(settings.MAX_UPLOAD_SIZE_MB)) * 1024 * 1024
        workspace_dir = get_workspace_dir(workspace_id, "datasets")
        file_uuid = str(uuid.uuid4())
        safe_filename = f"{file_uuid}_{clean_name}"
        storage_path = ensure_within_dir(workspace_dir, workspace_dir / safe_filename)

        file_size = 0
        try:
            async with await anyio.open_file(str(storage_path), "wb") as out_file:
                while chunk := await file.read(1024 * 1024):
                    file_size += len(chunk)
                    if file_size > max_bytes:
                        raise HTTPException(
                            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                            detail=f"File exceeds the maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
                        )
                    await out_file.write(chunk)

            _validate_file_content(str(storage_path), ext)
        except HTTPException:
            storage_path.unlink(missing_ok=True)
            raise
        except ValueError as val_err:
            storage_path.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail=str(val_err))
        except Exception:
            storage_path.unlink(missing_ok=True)
            raise HTTPException(
                status_code=500,
                detail="Disk I/O error occurred during file ingestion.",
            )

        await file.seek(0)
        return {
            "uuid": file_uuid,
            "filename": clean_name,
            "storage_path": to_portable_path(storage_path),
            "abs_path": str(storage_path),
            "file_size": file_size,
            "content_type": file.content_type or "application/octet-stream",
        }


ingestion_service = IngestionService()
