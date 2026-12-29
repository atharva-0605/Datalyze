"""Persistent object storage abstraction supporting local filesystem and private Supabase Storage.

Design principles:
- Local development uses `STORAGE_BACKEND=local` (existing filesystem behavior preserved).
- Production (`ENV=production`) MUST use `STORAGE_BACKEND=supabase` with valid credentials;
  it fails explicitly and never silently falls back to local disk.
- Modern Supabase secret keys (`sb_secret_...`) are sent ONLY in the `apikey` header
  (never as `Authorization: Bearer` JWTs) and are never logged or returned to clients.
- All workspace objects live under strictly isolated keys: `workspaces/{workspace_id}/{category}/{filename}`.
- Bundled sample templates under `storage/templates/` remain local and read-only until cloned.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import AsyncIterator, Iterator, List, Optional
from urllib.parse import quote, urlparse

import httpx
from fastapi import HTTPException, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.storage import (
    VALID_CATEGORIES,
    ensure_within_dir,
    get_storage_root,
    resolve_stored_path,
)

logger = logging.getLogger("app.core.object_storage")

_CHUNK_SIZE = 1024 * 1024  # 1 MiB bounded transfer chunks
_BUCKET_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,62}$")
_HTTP_TIMEOUT = httpx.Timeout(connect=10.0, read=60.0, write=60.0, pool=10.0)


class StorageError(RuntimeError):
    """Base exception for storage failures (sanitized, safe to log)."""


class StorageConfigurationError(StorageError):
    """Raised when storage backend configuration is missing or invalid."""


class StorageNotFoundError(StorageError):
    """Raised when an object does not exist in storage."""


class StorageUnavailableError(StorageError):
    """Raised when the remote storage service cannot be reached or fails."""


def is_bundled_template_path(stored_path: str) -> bool:
    """Returns True when stored_path refers to a read-only bundled template under storage/templates/."""
    if not stored_path or "\x00" in stored_path:
        return False
    norm = stored_path.replace("\\", "/").strip()
    if norm.startswith("./"):
        norm = norm[2:]
    if norm.startswith("storage/templates/"):
        rel = norm[len("storage/templates/"):]
        return bool(rel) and ".." not in rel.split("/") and not rel.startswith("/")
    if norm.startswith("templates/"):
        rel = norm[len("templates/"):]
        return bool(rel) and ".." not in rel.split("/") and not rel.startswith("/")
    # Also accept absolute path strictly inside local STORAGE_DIR/templates
    if Path(norm).is_absolute():
        try:
            tpl_root = (get_storage_root() / "templates").resolve()
            Path(norm).resolve().relative_to(tpl_root)
            return True
        except ValueError:
            return False
    return False


def to_object_key(stored_path_or_key: str, workspace_id: Optional[int] = None) -> str:
    """
    Normalizes a DB-stored path or raw object key into a safe POSIX key without leading `storage/`.
    Rejects path traversal, null bytes, Windows drive prefixes, invalid categories,
    and cross-workspace references when `workspace_id` is supplied.
    """
    if not stored_path_or_key or "\x00" in stored_path_or_key:
        raise StorageError("Invalid storage object path.")

    norm = stored_path_or_key.replace("\\", "/").strip()
    # Reject absolute POSIX paths or Windows drive paths unless strictly inside local STORAGE_DIR
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
        try:
            rel = Path(norm).resolve().relative_to(get_storage_root())
            norm = rel.as_posix()
        except ValueError as exc:
            raise StorageError("Storage path escapes authorized boundary.") from exc
    else:
        if norm.startswith("./"):
            norm = norm[2:]
        if norm.startswith("storage/"):
            norm = norm[len("storage/"):]

    parts = [p for p in norm.split("/") if p != ""]
    if not parts or any(p in (".", "..") for p in parts):
        raise StorageError("Storage path contains invalid traversal segments.")

    key = "/".join(parts)

    # Enforce workspace isolation for workspace objects
    if parts[0] == "workspaces":
        if len(parts) < 4:
            raise StorageError("Workspace object key must follow workspaces/{id}/{category}/{file}.")
        try:
            key_ws_id = int(parts[1])
        except ValueError as exc:
            raise StorageError("Invalid workspace identifier in storage key.") from exc
        if key_ws_id <= 0:
            raise StorageError("Workspace identifier must be positive.")
        if parts[2] not in VALID_CATEGORIES:
            raise StorageError(f"Unsupported storage category: {parts[2]}")
        if workspace_id is not None and key_ws_id != int(workspace_id):
            raise StorageError("Cross-workspace storage access denied.")
    elif workspace_id is not None:
        raise StorageError("Storage key does not belong to the authorized workspace.")

    return key


def to_portable_ref(key_or_path: str) -> str:
    """Returns canonical DB-stored POSIX reference (`storage/workspaces/...`)."""
    key = to_object_key(key_or_path)
    return f"storage/{key}"


def make_workspace_object_key(workspace_id: int, category: str, filename: str) -> str:
    """Constructs a validated workspace-isolated object key."""
    if not isinstance(workspace_id, int) or workspace_id <= 0:
        raise StorageError("workspace_id must be a positive integer.")
    if category not in VALID_CATEGORIES:
        raise StorageError(f"Unsupported storage category: {category}")
    if not filename or "/" in filename or "\\" in filename or "\x00" in filename or filename in (".", ".."):
        raise StorageError("Invalid object filename.")
    return f"workspaces/{workspace_id}/{category}/{filename}"


def _encode_key_for_url(key: str) -> str:
    return quote(key, safe="/")


def _iter_file_chunks(file_path: Path, chunk_size: int = _CHUNK_SIZE) -> Iterator[bytes]:
    with open(file_path, "rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            yield chunk


async def _aiter_file_chunks(file_path: Path, chunk_size: int = _CHUNK_SIZE) -> AsyncIterator[bytes]:
    with open(file_path, "rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            yield chunk


def _is_supabase_not_found(resp: httpx.Response) -> bool:
    """Supabase Storage returns 404 or HTTP 400 with statusCode='404' / error='not_found'."""
    if resp.status_code == 404:
        return True
    if resp.status_code == 400:
        try:
            body = resp.json()
            sc = str(body.get("statusCode", ""))
            err = str(body.get("error", "")).lower()
            msg = str(body.get("message", "")).lower()
            return sc == "404" or "not_found" in err or "not found" in msg
        except Exception:
            return False
    return False


def _sanitize_error_detail(text: str, secret: str = "") -> str:
    out = (text or "").strip()[:240]
    if secret:
        out = out.replace(secret, "[REDACTED]")
    out = re.sub(r"\bsb_secret_[A-Za-z0-9_\-]{6,}\b", "[REDACTED]", out)
    return out


class LocalObjectStorage:
    """Local filesystem storage backend preserving existing development behavior."""

    backend_name = "local"
    is_cloud = False

    def _resolve_key(self, key_or_path: str, workspace_id: Optional[int] = None) -> Path:
        if is_bundled_template_path(key_or_path):
            return resolve_stored_path(key_or_path)
        key = to_object_key(key_or_path, workspace_id=workspace_id)
        root = get_storage_root()
        return ensure_within_dir(root, root / key)

    def upload_file(
        self,
        local_path: str | Path,
        key_or_path: str,
        content_type: str = "application/octet-stream",
        workspace_id: Optional[int] = None,
    ) -> str:
        src = Path(local_path).resolve()
        dest = self._resolve_key(key_or_path, workspace_id=workspace_id)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src != dest:
            shutil.copy2(str(src), str(dest))
        return to_portable_ref(key_or_path)

    async def aupload_file(
        self,
        local_path: str | Path,
        key_or_path: str,
        content_type: str = "application/octet-stream",
        workspace_id: Optional[int] = None,
    ) -> str:
        return self.upload_file(local_path, key_or_path, content_type=content_type, workspace_id=workspace_id)

    def upload_bytes(
        self,
        data: bytes,
        key_or_path: str,
        content_type: str = "application/octet-stream",
        workspace_id: Optional[int] = None,
    ) -> str:
        dest = self._resolve_key(key_or_path, workspace_id=workspace_id)
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(dest.parent), prefix=".tmp_")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            os.replace(tmp_name, str(dest))
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
        return to_portable_ref(key_or_path)

    async def aupload_bytes(
        self,
        data: bytes,
        key_or_path: str,
        content_type: str = "application/octet-stream",
        workspace_id: Optional[int] = None,
    ) -> str:
        return self.upload_bytes(data, key_or_path, content_type=content_type, workspace_id=workspace_id)

    def download_to_path(
        self,
        key_or_path: str,
        dest_path: str | Path,
        workspace_id: Optional[int] = None,
    ) -> Path:
        src = self._resolve_key(key_or_path, workspace_id=workspace_id)
        if not src.exists():
            raise StorageNotFoundError("Stored file not found.")
        dest = Path(dest_path).resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src != dest:
            shutil.copy2(str(src), str(dest))
        return dest

    async def adownload_to_path(
        self,
        key_or_path: str,
        dest_path: str | Path,
        workspace_id: Optional[int] = None,
    ) -> Path:
        return self.download_to_path(key_or_path, dest_path, workspace_id=workspace_id)

    def exists(self, key_or_path: str, workspace_id: Optional[int] = None) -> bool:
        try:
            return self._resolve_key(key_or_path, workspace_id=workspace_id).exists()
        except (StorageError, ValueError):
            return False

    async def aexists(self, key_or_path: str, workspace_id: Optional[int] = None) -> bool:
        return self.exists(key_or_path, workspace_id=workspace_id)

    def head_size(self, key_or_path: str, workspace_id: Optional[int] = None) -> Optional[int]:
        path = self._resolve_key(key_or_path, workspace_id=workspace_id)
        return path.stat().st_size if path.exists() else None

    async def ahead_size(self, key_or_path: str, workspace_id: Optional[int] = None) -> Optional[int]:
        return self.head_size(key_or_path, workspace_id=workspace_id)

    def delete(self, key_or_path: str, workspace_id: Optional[int] = None) -> bool:
        target = self._resolve_key(key_or_path, workspace_id=workspace_id)
        if target.exists():
            target.unlink(missing_ok=True)
            return True
        return False

    async def adelete(self, key_or_path: str, workspace_id: Optional[int] = None) -> bool:
        return self.delete(key_or_path, workspace_id=workspace_id)

    def list_workspace_keys(self, workspace_id: int) -> List[str]:
        if not isinstance(workspace_id, int) or workspace_id <= 0:
            raise StorageError("workspace_id must be a positive integer.")
        root = get_storage_root()
        ws_dir = ensure_within_dir(root, root / "workspaces" / str(workspace_id))
        if not ws_dir.exists():
            return []
        keys: List[str] = []
        for p in ws_dir.rglob("*"):
            if p.is_file():
                keys.append(p.relative_to(root).as_posix())
        return sorted(keys)

    async def adelete_workspace_prefix(self, workspace_id: int) -> int:
        keys = self.list_workspace_keys(workspace_id)
        root = get_storage_root()
        ws_dir = ensure_within_dir(root, root / "workspaces" / str(workspace_id))
        if ws_dir.exists():
            shutil.rmtree(ws_dir, ignore_errors=False)
        return len(keys)

    @contextmanager
    def local_file_context(
        self,
        key_or_path: str,
        workspace_id: Optional[int] = None,
    ) -> Iterator[Path]:
        path = self._resolve_key(key_or_path, workspace_id=workspace_id)
        if not path.exists():
            raise StorageNotFoundError("Stored file not found.")
        yield path

    async def ahealth_check(self) -> dict:
        try:
            root = get_storage_root()
            test_file = root / ".health_test"
            test_file.write_text("healthcheck", encoding="utf-8")
            test_file.unlink(missing_ok=True)
            return {"status": "healthy", "detail": "Local storage writable.", "backend": "local"}
        except Exception as exc:
            return {"status": "unhealthy", "detail": f"Storage error ({type(exc).__name__}).", "backend": "local"}

    async def abuild_download_response(
        self,
        key_or_path: str,
        filename: str,
        media_type: str,
        workspace_id: Optional[int] = None,
        extra_headers: Optional[dict] = None,
    ):
        path = self._resolve_key(key_or_path, workspace_id=workspace_id)
        if not path.exists():
            raise StorageNotFoundError("Stored file not found.")
        headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
        if extra_headers:
            headers.update(extra_headers)
        return FileResponse(path=str(path), media_type=media_type, filename=filename, headers=headers)


class SupabaseObjectStorage:
    """Private Supabase Storage adapter using httpx and modern `sb_secret_` API key (`apikey` header)."""

    backend_name = "supabase"
    is_cloud = True

    def __init__(self, supabase_url: str, secret_key: str, bucket: str, is_production: bool = False):
        url = (supabase_url or "").strip().rstrip("/")
        key = (secret_key or "").strip()
        bkt = (bucket or "").strip()

        if not url:
            raise StorageConfigurationError("SUPABASE_URL is required when STORAGE_BACKEND=supabase.")
        parsed = urlparse(url)
        if not parsed.hostname or parsed.scheme not in ("https", "http"):
            raise StorageConfigurationError("SUPABASE_URL must be a valid HTTP(S) URL.")
        if is_production and parsed.scheme != "https":
            raise StorageConfigurationError("SUPABASE_URL must use HTTPS in production.")
        if not key:
            raise StorageConfigurationError("SUPABASE_SECRET_KEY is required when STORAGE_BACKEND=supabase.")
        if not bkt or not _BUCKET_NAME_RE.match(bkt):
            raise StorageConfigurationError("SUPABASE_STORAGE_BUCKET is missing or invalid.")

        self._base_url = url
        self._secret_key = key
        self._bucket = bkt

    def _auth_headers(self, extra: Optional[dict] = None) -> dict:
        # Modern Supabase sb_secret_ keys are NOT JWTs: send exclusively via `apikey` header.
        headers = {"apikey": self._secret_key}
        if extra:
            headers.update(extra)
        return headers

    def _bucket_url(self) -> str:
        return f"{self._base_url}/storage/v1/bucket/{quote(self._bucket, safe='')}"

    def _object_url(self, key: str, *, authenticated: bool = False) -> str:
        enc_bucket = quote(self._bucket, safe="")
        enc_key = _encode_key_for_url(key)
        if authenticated:
            return f"{self._base_url}/storage/v1/object/authenticated/{enc_bucket}/{enc_key}"
        return f"{self._base_url}/storage/v1/object/{enc_bucket}/{enc_key}"

    def _list_url(self) -> str:
        return f"{self._base_url}/storage/v1/object/list/{quote(self._bucket, safe='')}"

    def _remove_url(self) -> str:
        return f"{self._base_url}/storage/v1/object/{quote(self._bucket, safe='')}"

    def _normalize_key(self, key_or_path: str, workspace_id: Optional[int] = None) -> str:
        if is_bundled_template_path(key_or_path):
            raise StorageError("Bundled sample templates are read-only local assets and cannot be accessed in cloud storage.")
        return to_object_key(key_or_path, workspace_id=workspace_id)

    def _raise_for_storage_status(self, resp: httpx.Response, action: str) -> None:
        if resp.status_code in (200, 201, 204):
            return
        if _is_supabase_not_found(resp):
            raise StorageNotFoundError(f"Stored object not found during {action}.")
        if resp.status_code in (401, 403):
            raise StorageUnavailableError(f"Cloud storage authentication failed during {action} (HTTP {resp.status_code}).")
        if resp.status_code == 413:
            raise StorageError("File exceeds cloud storage size limit.")
        detail = _sanitize_error_detail(resp.text, self._secret_key)
        raise StorageUnavailableError(
            f"Cloud storage {action} failed (HTTP {resp.status_code}): {detail or 'unexpected error'}."
        )

    def upload_file(
        self,
        local_path: str | Path,
        key_or_path: str,
        content_type: str = "application/octet-stream",
        workspace_id: Optional[int] = None,
    ) -> str:
        key = self._normalize_key(key_or_path, workspace_id=workspace_id)
        src = Path(local_path).resolve()
        if not src.exists():
            raise StorageNotFoundError("Local source file does not exist for upload.")
        file_size = src.stat().st_size
        headers = self._auth_headers({
            "Content-Type": content_type or "application/octet-stream",
            "Content-Length": str(file_size),
            "x-upsert": "false",
        })
        try:
            with httpx.Client(timeout=_HTTP_TIMEOUT) as client:
                resp = client.post(
                    self._object_url(key),
                    headers=headers,
                    content=_iter_file_chunks(src),
                )
        except httpx.HTTPError as exc:
            raise StorageUnavailableError(f"Cloud storage unreachable during upload ({type(exc).__name__}).") from exc
        self._raise_for_storage_status(resp, "upload")
        return to_portable_ref(key)

    async def aupload_file(
        self,
        local_path: str | Path,
        key_or_path: str,
        content_type: str = "application/octet-stream",
        workspace_id: Optional[int] = None,
    ) -> str:
        key = self._normalize_key(key_or_path, workspace_id=workspace_id)
        src = Path(local_path).resolve()
        if not src.exists():
            raise StorageNotFoundError("Local source file does not exist for upload.")
        file_size = src.stat().st_size
        headers = self._auth_headers({
            "Content-Type": content_type or "application/octet-stream",
            "Content-Length": str(file_size),
            "x-upsert": "false",
        })
        try:
            async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
                resp = await client.post(
                    self._object_url(key),
                    headers=headers,
                    content=_aiter_file_chunks(src),
                )
        except httpx.HTTPError as exc:
            raise StorageUnavailableError(f"Cloud storage unreachable during upload ({type(exc).__name__}).") from exc
        self._raise_for_storage_status(resp, "upload")
        return to_portable_ref(key)

    def upload_bytes(
        self,
        data: bytes,
        key_or_path: str,
        content_type: str = "application/octet-stream",
        workspace_id: Optional[int] = None,
    ) -> str:
        key = self._normalize_key(key_or_path, workspace_id=workspace_id)
        headers = self._auth_headers({
            "Content-Type": content_type or "application/octet-stream",
            "x-upsert": "false",
        })
        try:
            with httpx.Client(timeout=_HTTP_TIMEOUT) as client:
                resp = client.post(self._object_url(key), headers=headers, content=data)
        except httpx.HTTPError as exc:
            raise StorageUnavailableError(f"Cloud storage unreachable during upload ({type(exc).__name__}).") from exc
        self._raise_for_storage_status(resp, "upload")
        return to_portable_ref(key)

    async def aupload_bytes(
        self,
        data: bytes,
        key_or_path: str,
        content_type: str = "application/octet-stream",
        workspace_id: Optional[int] = None,
    ) -> str:
        key = self._normalize_key(key_or_path, workspace_id=workspace_id)
        headers = self._auth_headers({
            "Content-Type": content_type or "application/octet-stream",
            "x-upsert": "false",
        })
        try:
            async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
                resp = await client.post(self._object_url(key), headers=headers, content=data)
        except httpx.HTTPError as exc:
            raise StorageUnavailableError(f"Cloud storage unreachable during upload ({type(exc).__name__}).") from exc
        self._raise_for_storage_status(resp, "upload")
        return to_portable_ref(key)

    def download_to_path(
        self,
        key_or_path: str,
        dest_path: str | Path,
        workspace_id: Optional[int] = None,
    ) -> Path:
        if is_bundled_template_path(key_or_path):
            src = resolve_stored_path(key_or_path)
            if not src.exists():
                raise StorageNotFoundError("Bundled template file not found.")
            dest = Path(dest_path).resolve()
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(src), str(dest))
            return dest

        key = self._normalize_key(key_or_path, workspace_id=workspace_id)
        dest = Path(dest_path).resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            with httpx.Client(timeout=_HTTP_TIMEOUT) as client:
                with client.stream("GET", self._object_url(key, authenticated=True), headers=self._auth_headers()) as resp:
                    if resp.status_code != 200:
                        resp.read()
                        self._raise_for_storage_status(resp, "download")
                    with open(dest, "wb") as fh:
                        for chunk in resp.iter_bytes(chunk_size=_CHUNK_SIZE):
                            fh.write(chunk)
        except StorageError:
            dest.unlink(missing_ok=True)
            raise
        except httpx.HTTPError as exc:
            dest.unlink(missing_ok=True)
            raise StorageUnavailableError(f"Cloud storage unreachable during download ({type(exc).__name__}).") from exc
        return dest

    async def adownload_to_path(
        self,
        key_or_path: str,
        dest_path: str | Path,
        workspace_id: Optional[int] = None,
    ) -> Path:
        if is_bundled_template_path(key_or_path):
            src = resolve_stored_path(key_or_path)
            if not src.exists():
                raise StorageNotFoundError("Bundled template file not found.")
            dest = Path(dest_path).resolve()
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(src), str(dest))
            return dest

        key = self._normalize_key(key_or_path, workspace_id=workspace_id)
        dest = Path(dest_path).resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
                async with client.stream("GET", self._object_url(key, authenticated=True), headers=self._auth_headers()) as resp:
                    if resp.status_code != 200:
                        await resp.aread()
                        self._raise_for_storage_status(resp, "download")
                    with open(dest, "wb") as fh:
                        async for chunk in resp.aiter_bytes(chunk_size=_CHUNK_SIZE):
                            fh.write(chunk)
        except StorageError:
            dest.unlink(missing_ok=True)
            raise
        except httpx.HTTPError as exc:
            dest.unlink(missing_ok=True)
            raise StorageUnavailableError(f"Cloud storage unreachable during download ({type(exc).__name__}).") from exc
        return dest

    def exists(self, key_or_path: str, workspace_id: Optional[int] = None) -> bool:
        if is_bundled_template_path(key_or_path):
            try:
                return resolve_stored_path(key_or_path).exists()
            except ValueError:
                return False
        key = self._normalize_key(key_or_path, workspace_id=workspace_id)
        try:
            with httpx.Client(timeout=_HTTP_TIMEOUT) as client:
                resp = client.head(self._object_url(key, authenticated=True), headers=self._auth_headers())
        except httpx.HTTPError as exc:
            raise StorageUnavailableError(f"Cloud storage unreachable during existence check ({type(exc).__name__}).") from exc
        if resp.status_code == 200:
            return True
        if resp.status_code in (400, 404):
            return False
        self._raise_for_storage_status(resp, "existence check")
        return False

    async def aexists(self, key_or_path: str, workspace_id: Optional[int] = None) -> bool:
        if is_bundled_template_path(key_or_path):
            try:
                return resolve_stored_path(key_or_path).exists()
            except ValueError:
                return False
        key = self._normalize_key(key_or_path, workspace_id=workspace_id)
        try:
            async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
                resp = await client.head(self._object_url(key, authenticated=True), headers=self._auth_headers())
        except httpx.HTTPError as exc:
            raise StorageUnavailableError(f"Cloud storage unreachable during existence check ({type(exc).__name__}).") from exc
        if resp.status_code == 200:
            return True
        if resp.status_code in (400, 404):
            return False
        self._raise_for_storage_status(resp, "existence check")
        return False

    def head_size(self, key_or_path: str, workspace_id: Optional[int] = None) -> Optional[int]:
        if is_bundled_template_path(key_or_path):
            try:
                p = resolve_stored_path(key_or_path)
                return p.stat().st_size if p.exists() else None
            except ValueError:
                return None
        key = self._normalize_key(key_or_path, workspace_id=workspace_id)
        try:
            with httpx.Client(timeout=_HTTP_TIMEOUT) as client:
                resp = client.head(self._object_url(key, authenticated=True), headers=self._auth_headers())
        except httpx.HTTPError as exc:
            raise StorageUnavailableError(f"Cloud storage unreachable during metadata check ({type(exc).__name__}).") from exc
        if resp.status_code in (400, 404):
            return None
        self._raise_for_storage_status(resp, "metadata check")
        cl = resp.headers.get("content-length")
        return int(cl) if cl and cl.isdigit() else None

    async def ahead_size(self, key_or_path: str, workspace_id: Optional[int] = None) -> Optional[int]:
        if is_bundled_template_path(key_or_path):
            try:
                p = resolve_stored_path(key_or_path)
                return p.stat().st_size if p.exists() else None
            except ValueError:
                return None
        key = self._normalize_key(key_or_path, workspace_id=workspace_id)
        try:
            async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
                resp = await client.head(self._object_url(key, authenticated=True), headers=self._auth_headers())
        except httpx.HTTPError as exc:
            raise StorageUnavailableError(f"Cloud storage unreachable during metadata check ({type(exc).__name__}).") from exc
        if resp.status_code in (400, 404):
            return None
        self._raise_for_storage_status(resp, "metadata check")
        cl = resp.headers.get("content-length")
        return int(cl) if cl and cl.isdigit() else None

    def delete(self, key_or_path: str, workspace_id: Optional[int] = None) -> bool:
        key = self._normalize_key(key_or_path, workspace_id=workspace_id)
        return self.delete_many([key]) > 0

    async def adelete(self, key_or_path: str, workspace_id: Optional[int] = None) -> bool:
        key = self._normalize_key(key_or_path, workspace_id=workspace_id)
        return (await self.adelete_many([key])) > 0

    def delete_many(self, keys: List[str]) -> int:
        if not keys:
            return 0
        deleted = 0
        headers = self._auth_headers({"Content-Type": "application/json"})
        with httpx.Client(timeout=_HTTP_TIMEOUT) as client:
            for i in range(0, len(keys), 100):
                batch = keys[i:i + 100]
                try:
                    resp = client.request("DELETE", self._remove_url(), headers=headers, json={"prefixes": batch})
                except httpx.HTTPError as exc:
                    raise StorageUnavailableError(f"Cloud storage unreachable during delete ({type(exc).__name__}).") from exc
                self._raise_for_storage_status(resp, "delete")
                try:
                    body = resp.json()
                    deleted += len(body) if isinstance(body, list) else len(batch)
                except Exception:
                    deleted += len(batch)
        return deleted

    async def adelete_many(self, keys: List[str]) -> int:
        if not keys:
            return 0
        deleted = 0
        headers = self._auth_headers({"Content-Type": "application/json"})
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            for i in range(0, len(keys), 100):
                batch = keys[i:i + 100]
                try:
                    resp = await client.request("DELETE", self._remove_url(), headers=headers, json={"prefixes": batch})
                except httpx.HTTPError as exc:
                    raise StorageUnavailableError(f"Cloud storage unreachable during delete ({type(exc).__name__}).") from exc
                self._raise_for_storage_status(resp, "delete")
                try:
                    body = resp.json()
                    deleted += len(body) if isinstance(body, list) else len(batch)
                except Exception:
                    deleted += len(batch)
        return deleted

    def list_prefix_recursive(self, prefix: str) -> List[str]:
        clean_prefix = prefix.strip("/")
        headers = self._auth_headers({"Content-Type": "application/json"})
        found: List[str] = []
        queue: List[str] = [clean_prefix]

        with httpx.Client(timeout=_HTTP_TIMEOUT) as client:
            while queue:
                current = queue.pop(0)
                offset = 0
                while True:
                    payload = {
                        "prefix": current,
                        "limit": 100,
                        "offset": offset,
                        "sortBy": {"column": "name", "order": "asc"},
                    }
                    try:
                        resp = client.post(self._list_url(), headers=headers, json=payload)
                    except httpx.HTTPError as exc:
                        raise StorageUnavailableError(f"Cloud storage unreachable during list ({type(exc).__name__}).") from exc
                    self._raise_for_storage_status(resp, "list")
                    items = resp.json() or []
                    if not items:
                        break
                    for item in items:
                        name = item.get("name")
                        if not name or name == ".emptyFolderPlaceholder":
                            continue
                        full = f"{current}/{name}" if current else name
                        if item.get("id") is None:
                            queue.append(full)
                        else:
                            found.append(full)
                    if len(items) < 100:
                        break
                    offset += 100
        return sorted(found)

    async def alist_prefix_recursive(self, prefix: str) -> List[str]:
        clean_prefix = prefix.strip("/")
        headers = self._auth_headers({"Content-Type": "application/json"})
        found: List[str] = []
        queue: List[str] = [clean_prefix]

        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            while queue:
                current = queue.pop(0)
                offset = 0
                while True:
                    payload = {
                        "prefix": current,
                        "limit": 100,
                        "offset": offset,
                        "sortBy": {"column": "name", "order": "asc"},
                    }
                    try:
                        resp = await client.post(self._list_url(), headers=headers, json=payload)
                    except httpx.HTTPError as exc:
                        raise StorageUnavailableError(f"Cloud storage unreachable during list ({type(exc).__name__}).") from exc
                    self._raise_for_storage_status(resp, "list")
                    items = resp.json() or []
                    if not items:
                        break
                    for item in items:
                        name = item.get("name")
                        if not name or name == ".emptyFolderPlaceholder":
                            continue
                        full = f"{current}/{name}" if current else name
                        if item.get("id") is None:
                            queue.append(full)
                        else:
                            found.append(full)
                    if len(items) < 100:
                        break
                    offset += 100
        return sorted(found)

    def list_workspace_keys(self, workspace_id: int) -> List[str]:
        if not isinstance(workspace_id, int) or workspace_id <= 0:
            raise StorageError("workspace_id must be a positive integer.")
        return self.list_prefix_recursive(f"workspaces/{workspace_id}")

    async def adelete_workspace_prefix(self, workspace_id: int, extra_keys: Optional[List[str]] = None) -> int:
        if not isinstance(workspace_id, int) or workspace_id <= 0:
            raise StorageError("workspace_id must be a positive integer.")
        keys = set(await self.alist_prefix_recursive(f"workspaces/{workspace_id}"))
        for raw in extra_keys or []:
            try:
                keys.add(self._normalize_key(raw, workspace_id=workspace_id))
            except StorageError:
                continue
        if not keys:
            return 0
        return await self.adelete_many(sorted(keys))

    @contextmanager
    def local_file_context(
        self,
        key_or_path: str,
        workspace_id: Optional[int] = None,
    ) -> Iterator[Path]:
        if is_bundled_template_path(key_or_path):
            src = resolve_stored_path(key_or_path)
            if not src.exists():
                raise StorageNotFoundError("Bundled template file not found.")
            yield src
            return

        key = self._normalize_key(key_or_path, workspace_id=workspace_id)
        suffix = Path(key).suffix.lower() or ""
        fd, tmp_name = tempfile.mkstemp(prefix="dlz_obj_", suffix=suffix)
        os.close(fd)
        tmp_path = Path(tmp_name)
        try:
            self.download_to_path(key, tmp_path, workspace_id=workspace_id)
            yield tmp_path
        finally:
            tmp_path.unlink(missing_ok=True)

    async def ahealth_check(self) -> dict:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0)) as client:
                resp = await client.get(self._bucket_url(), headers=self._auth_headers())
        except httpx.HTTPError as exc:
            return {
                "status": "unhealthy",
                "detail": f"Supabase Storage unreachable ({type(exc).__name__}).",
                "backend": "supabase",
            }
        if resp.status_code != 200:
            return {
                "status": "unhealthy",
                "detail": f"Supabase Storage check failed (HTTP {resp.status_code}).",
                "backend": "supabase",
            }
        try:
            info = resp.json()
        except Exception:
            return {
                "status": "unhealthy",
                "detail": "Supabase Storage returned invalid bucket metadata.",
                "backend": "supabase",
            }
        if info.get("public") is True:
            return {
                "status": "unhealthy",
                "detail": "Supabase bucket must be private (public access detected).",
                "backend": "supabase",
            }
        return {
            "status": "healthy",
            "detail": f"Private Supabase bucket '{self._bucket}' reachable.",
            "backend": "supabase",
        }

    async def abuild_download_response(
        self,
        key_or_path: str,
        filename: str,
        media_type: str,
        workspace_id: Optional[int] = None,
        extra_headers: Optional[dict] = None,
    ):
        key = self._normalize_key(key_or_path, workspace_id=workspace_id)
        url = self._object_url(key, authenticated=True)
        headers_req = self._auth_headers()

        client = httpx.AsyncClient(timeout=_HTTP_TIMEOUT)
        try:
            req = client.build_request("GET", url, headers=headers_req)
            resp = await client.send(req, stream=True)
        except httpx.HTTPError as exc:
            await client.aclose()
            raise StorageUnavailableError(f"Cloud storage unreachable during download ({type(exc).__name__}).") from exc

        if resp.status_code != 200:
            await resp.aread()
            await resp.aclose()
            await client.aclose()
            self._raise_for_storage_status(resp, "download")

        async def _stream() -> AsyncIterator[bytes]:
            try:
                async for chunk in resp.aiter_bytes(chunk_size=_CHUNK_SIZE):
                    yield chunk
            finally:
                await resp.aclose()
                await client.aclose()

        out_headers = {
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        }
        cl = resp.headers.get("content-length")
        if cl and cl.isdigit():
            out_headers["Content-Length"] = cl
        if extra_headers:
            out_headers.update(extra_headers)
        return StreamingResponse(_stream(), media_type=media_type, headers=out_headers)


def get_object_storage() -> LocalObjectStorage | SupabaseObjectStorage:
    """
    Returns the configured object storage backend based on runtime settings.
    Production strictly forbids `local` storage and raises explicitly on misconfiguration.
    """
    backend = (settings.STORAGE_BACKEND or "local").strip().lower()
    if settings.is_production and backend != "supabase":
        raise StorageConfigurationError(
            "ENV=production requires STORAGE_BACKEND=supabase; silent fallback to local storage is disabled."
        )
    if backend == "supabase":
        return SupabaseObjectStorage(
            supabase_url=settings.SUPABASE_URL,
            secret_key=settings.SUPABASE_SECRET_KEY,
            bucket=settings.SUPABASE_STORAGE_BUCKET,
            is_production=settings.is_production,
        )
    if backend == "local":
        return LocalObjectStorage()
    raise StorageConfigurationError(
        f"Unsupported STORAGE_BACKEND '{backend}'. Expected 'local' or 'supabase'."
    )


import asyncio
import json
from datetime import datetime, timezone

_quota_lock = asyncio.Lock()


def record_pending_cleanup(key_or_path: str, workspace_id: Optional[int], reason: str) -> None:
    """Emits a sanitized structured warning when a remote storage deletion fails."""
    safe_reason = _sanitize_error_detail(reason, settings.SUPABASE_SECRET_KEY)
    safe_key = _sanitize_error_detail(str(key_or_path), settings.SUPABASE_SECRET_KEY)
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "workspace_id": workspace_id,
        "object_key": safe_key,
        "reason": safe_reason,
    }
    logger.warning("PENDING_STORAGE_CLEANUP %s", json.dumps(entry))


async def record_pending_cleanup_db(
    db: AsyncSession,
    key_or_path: str,
    workspace_id: Optional[int],
    reason: str,
    *,
    is_prefix: bool = False,
) -> None:
    """
    Durably records (or idempotently updates) a failed remote object deletion in
    `pending_storage_cleanups` without ever persisting credentials.
    Also emits a sanitized structured warning.
    """
    from app.models.storage_cleanup import PendingStorageCleanup

    safe_key = _sanitize_error_detail(str(key_or_path), settings.SUPABASE_SECRET_KEY)[:512]
    safe_reason = _sanitize_error_detail(reason, settings.SUPABASE_SECRET_KEY)
    record_pending_cleanup(safe_key, workspace_id, safe_reason)

    now = datetime.now(timezone.utc)
    existing = (
        await db.execute(
            select(PendingStorageCleanup).where(PendingStorageCleanup.object_key == safe_key)
        )
    ).scalars().first()
    if existing is not None:
        existing.workspace_id = workspace_id
        existing.is_prefix = bool(is_prefix)
        existing.reason = safe_reason
        existing.last_error = safe_reason
        existing.status = "pending"
        existing.completed_at = None
        existing.updated_at = now
    else:
        db.add(
            PendingStorageCleanup(
                workspace_id=workspace_id,
                object_key=safe_key,
                is_prefix=bool(is_prefix),
                reason=safe_reason,
                last_error=safe_reason,
                attempts=0,
                status="pending",
                created_at=now,
                updated_at=now,
            )
        )
    await db.commit()


async def list_pending_cleanups_db(db: AsyncSession, *, include_completed: bool = False) -> List[dict]:
    """Lists durable pending (or all) storage cleanup records."""
    from app.models.storage_cleanup import PendingStorageCleanup

    stmt = select(PendingStorageCleanup).order_by(PendingStorageCleanup.created_at.asc())
    if not include_completed:
        stmt = stmt.where(PendingStorageCleanup.status == "pending")
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": r.id,
            "workspace_id": r.workspace_id,
            "object_key": r.object_key,
            "is_prefix": r.is_prefix,
            "reason": r.reason,
            "attempts": r.attempts,
            "status": r.status,
            "last_error": r.last_error,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            "completed_at": r.completed_at.isoformat() if r.completed_at else None,
        }
        for r in rows
    ]


async def retry_pending_cleanups_db(db: AsyncSession, limit: int = 100) -> dict:
    """
    Safely and idempotently retries pending remote storage deletions stored in the database.
    Already-deleted / missing remote objects are treated as completed.
    """
    from app.models.storage_cleanup import PendingStorageCleanup

    rows = (
        await db.execute(
            select(PendingStorageCleanup)
            .where(PendingStorageCleanup.status == "pending")
            .order_by(PendingStorageCleanup.created_at.asc())
            .limit(max(1, int(limit)))
        )
    ).scalars().all()
    if not rows:
        return {"attempted": 0, "completed": 0, "remaining": 0}

    storage = get_object_storage()
    completed = 0
    remaining = 0
    now = datetime.now(timezone.utc)

    for row in rows:
        row.attempts = int(row.attempts or 0) + 1
        row.updated_at = now
        try:
            if row.is_prefix and isinstance(row.workspace_id, int) and row.workspace_id > 0:
                await storage.adelete_workspace_prefix(row.workspace_id)
            else:
                await storage.adelete(row.object_key, workspace_id=row.workspace_id)
            row.status = "completed"
            row.last_error = None
            row.completed_at = now
            completed += 1
        except StorageNotFoundError:
            # Idempotent: object is already gone
            row.status = "completed"
            row.last_error = None
            row.completed_at = now
            completed += 1
        except StorageError as exc:
            row.last_error = _sanitize_error_detail(str(exc), settings.SUPABASE_SECRET_KEY)
            remaining += 1

    await db.commit()
    return {"attempted": len(rows), "completed": completed, "remaining": remaining}


async def _measure_usage_bytes(db: AsyncSession, workspace_id: Optional[int] = None) -> int:
    """Sums actual recorded byte sizes for all persistent datasets, cleaned copies, template clones, and reports/exports."""
    from app.models.dataset import Dataset
    from app.models.insight import Report

    ds_stmt = select(func.coalesce(func.sum(Dataset.file_size), 0))
    rp_stmt = select(func.coalesce(func.sum(Report.file_size), 0))
    if workspace_id is not None:
        ds_stmt = ds_stmt.where(Dataset.workspace_id == workspace_id)
        rp_stmt = rp_stmt.where(Report.workspace_id == workspace_id)
    ds_bytes = int((await db.execute(ds_stmt)).scalar() or 0)
    rp_bytes = int((await db.execute(rp_stmt)).scalar() or 0)
    return ds_bytes + rp_bytes


async def check_workspace_storage_quota(
    db: AsyncSession,
    workspace_id: int,
    additional_bytes: int,
) -> None:
    """
    Concurrently safe enforcement of per-workspace and global storage quotas.
    Uses exact recorded byte sizes for original datasets, cleaned datasets,
    template clones, and generated reports/exports.
    """
    from sqlalchemy import text

    if additional_bytes < 0:
        return

    max_ws_mb = max(1, int(settings.MAX_WORKSPACE_STORAGE_MB))
    max_ws_bytes = max_ws_mb * 1024 * 1024
    max_global_mb = max(max_ws_mb, int(getattr(settings, "MAX_GLOBAL_STORAGE_MB", 800)))
    max_global_bytes = max_global_mb * 1024 * 1024

    async with _quota_lock:
        # Serialize across processes when connected to PostgreSQL
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            await db.execute(text("SELECT pg_advisory_xact_lock(6160001)"))

        ws_bytes = await _measure_usage_bytes(db, workspace_id=workspace_id)
        if ws_bytes + additional_bytes > max_ws_bytes:
            used_mb = round(ws_bytes / (1024 * 1024), 2)
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=(
                    f"Workspace storage quota exceeded ({used_mb} MB used of {max_ws_mb} MB limit). "
                    "Remove unused reports or datasets before uploading more files."
                ),
            )

        global_bytes = await _measure_usage_bytes(db, workspace_id=None)
        if global_bytes + additional_bytes > max_global_bytes:
            used_global_mb = round(global_bytes / (1024 * 1024), 2)
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=(
                    f"Service storage capacity limit reached ({used_global_mb} MB used of {max_global_mb} MB cap). "
                    "Please delete unused files or contact the administrator."
                ),
            )


def map_storage_error_to_http(exc: StorageError) -> HTTPException:
    """Translates StorageError subclasses to truthful HTTP errors without leaking credentials."""
    if isinstance(exc, StorageNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Requested file was not found in storage.")
    if isinstance(exc, StorageConfigurationError):
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    if isinstance(exc, StorageUnavailableError):
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Cloud file storage is temporarily unavailable. Please try again shortly.",
        )
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
