from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, field_validator


class UserBase(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        cleaned = (v or "").strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("Please provide a valid email address.")
        return cleaned


class UserCreate(UserBase):
    """Public registration payload. Privileges and workspace IDs are strictly server-assigned."""
    password: str
    workspace_name: Optional[str] = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if not v or len(v) < 8:
            raise ValueError("Password must be at least 8 characters long.")
        return v

    @field_validator("workspace_name")
    @classmethod
    def validate_workspace_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if len(cleaned) > 120:
            raise ValueError("Workspace name must be 120 characters or fewer.")
        return cleaned or None


class UserRead(UserBase):
    id: int
    role: str
    is_active: bool
    workspace_id: Optional[int] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
