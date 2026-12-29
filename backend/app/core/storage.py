"""Centralized, CWD-independent, traversal-safe storage path helpers."""
import os
import re
from pathlib import Path
from app.core.config import settings

BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent
VALID_CATEGORIES = {"datasets", "healed", "reports", "exports", "templates", "uploads", "emails", "logs"}


def get_storage_root() -> Path:
    """Resolves STORAGE_DIR independently of the process working directory."""
    raw = Path(settings.STORAGE_DIR)
    root = raw if raw.is_absolute() else (BACKEND_ROOT / raw)
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def sanitize_filename(filename: str) -> str:
    """Removes path components and unsafe characters, preventing path traversal."""
    if not filename or "\x00" in filename:
        raise ValueError("Invalid filename.")
    # Handle both POSIX and Windows separators regardless of host OS
    base = filename.replace("\\", "/").split("/")[-1].strip()
    if not base or base in (".", ".."):
        raise ValueError("Invalid filename.")
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    cleaned = cleaned.lstrip(".") or "file"
    return cleaned[:180]


def ensure_within_dir(base: Path, target: Path) -> Path:
    """Ensures resolved target path stays strictly inside resolved base directory."""
    resolved_base = base.resolve()
    resolved_target = target.resolve()
    try:
        resolved_target.relative_to(resolved_base)
    except ValueError as exc:
        raise ValueError("Path escapes authorized storage boundary.") from exc
    return resolved_target


def get_workspace_dir(workspace_id: int, category: str) -> Path:
    """Returns a workspace-isolated directory inside STORAGE_DIR."""
    if not isinstance(workspace_id, int) or workspace_id <= 0:
        raise ValueError("workspace_id must be a positive integer.")
    if category not in VALID_CATEGORIES:
        raise ValueError(f"Unsupported storage category: {category}")
    root = get_storage_root()
    target = ensure_within_dir(root, root / "workspaces" / str(workspace_id) / category)
    target.mkdir(parents=True, exist_ok=True)
    return target


def to_portable_path(path: Path | str) -> str:
    """Converts a path inside STORAGE_DIR to a POSIX-normalized relative path when possible."""
    root = get_storage_root()
    p = Path(path).resolve()
    try:
        rel = p.relative_to(root)
        return f"storage/{rel.as_posix()}"
    except ValueError:
        return str(p).replace("\\", "/")


def resolve_stored_path(stored_path: str) -> Path:
    """
    Resolves a DB-stored path (relative POSIX, legacy backslash, or absolute) safely.
    Rejects traversal escaping STORAGE_DIR.
    """
    if not stored_path or "\x00" in stored_path:
        raise ValueError("Invalid stored file path.")

    normalized = stored_path.replace("\\", "/").strip()
    root = get_storage_root()

    candidate = Path(normalized)
    if candidate.is_absolute():
        resolved = candidate.resolve()
        # Allow existing absolute paths inside storage root or backend root (legacy uploads)
        try:
            return ensure_within_dir(root, resolved)
        except ValueError:
            return ensure_within_dir(BACKEND_ROOT, resolved)

    # Strip leading "storage/" prefix when relative to backend root
    if normalized.startswith("storage/"):
        rel_sub = normalized[len("storage/"):]
        return ensure_within_dir(root, root / rel_sub)
    if normalized.startswith("./storage/"):
        rel_sub = normalized[len("./storage/"):]
        return ensure_within_dir(root, root / rel_sub)
    return ensure_within_dir(root, root / normalized)
