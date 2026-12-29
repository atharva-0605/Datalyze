from dataclasses import dataclass
from typing import List, Optional, Tuple
from fastapi import Depends, HTTPException, Header, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.config import settings
from app.core.database import get_db
from app.core.security import verify_token
from app.models.user import User
from app.models.workspace import Workspace, WorkspaceMembership, WorkspaceRole

# Defines the login endpoint token exchange URL
reusable_oauth2 = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_STR}/auth/login"
)

ALL_WORKSPACE_ROLES = (
    WorkspaceRole.OWNER.value,
    WorkspaceRole.ADMIN.value,
    WorkspaceRole.ANALYST.value,
    WorkspaceRole.VIEWER.value,
)
ANALYST_AND_ABOVE = (
    WorkspaceRole.OWNER.value,
    WorkspaceRole.ADMIN.value,
    WorkspaceRole.ANALYST.value,
)
ADMIN_AND_ABOVE = (
    WorkspaceRole.OWNER.value,
    WorkspaceRole.ADMIN.value,
)
OWNER_ONLY = (WorkspaceRole.OWNER.value,)


@dataclass(frozen=True)
class WorkspaceAccess:
    workspace_id: int
    role: str
    user: User
    workspace: Workspace


async def get_current_user(
    db: AsyncSession = Depends(get_db),
    token: str = Depends(reusable_oauth2)
) -> User:
    """Strictly validates JWT signature, expiration, subject, and active user status."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    payload = verify_token(token)
    if not payload:
        raise credentials_exception

    email = str(payload.get("sub", "")).strip().lower()
    if not email:
        raise credentials_exception

    result = await db.execute(select(User).where(User.email == email))
    user = result.scalars().first()
    if user is None:
        raise credentials_exception
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user account",
        )
    return user


class RoleChecker:
    """Legacy global RBAC checker (prefer workspace-scoped require_workspace_roles)."""
    def __init__(self, allowed_roles: List[str]):
        self.allowed_roles = allowed_roles

    def __call__(self, current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in self.allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Operation not permitted. Insufficient permissions.",
            )
        return current_user


async def assert_workspace_access(
    db: AsyncSession,
    current_user: User,
    workspace_id: int,
    allowed_roles: Optional[Tuple[str, ...]] = None,
) -> WorkspaceAccess:
    """
    Deny-by-default workspace authorization check backed strictly by workspace_memberships.
    Never grants access to ownerless workspaces or implicit default workspace IDs.
    """
    ws_res = await db.execute(select(Workspace).where(Workspace.id == workspace_id))
    workspace = ws_res.scalars().first()
    if not workspace:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace not found.",
        )

    mem_res = await db.execute(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.user_id == current_user.id,
        )
    )
    membership = mem_res.scalars().first()
    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. You are not a member of this workspace.",
        )

    if allowed_roles is not None and membership.role not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operation not permitted for your workspace role.",
        )

    return WorkspaceAccess(
        workspace_id=workspace.id,
        role=membership.role,
        user=current_user,
        workspace=workspace,
    )


async def get_workspace_access(
    x_workspace_id: Optional[str] = Header(default=None, alias="X-Workspace-ID"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceAccess:
    """Requires an explicit integer X-Workspace-ID header and verified workspace membership."""
    if x_workspace_id is None or not str(x_workspace_id).strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing required X-Workspace-ID header.",
        )
    try:
        w_id = int(str(x_workspace_id).strip())
        if w_id <= 0:
            raise ValueError("must be positive")
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid X-Workspace-ID header format. Must be a positive integer.",
        )
    return await assert_workspace_access(db, current_user, w_id, allowed_roles=ALL_WORKSPACE_ROLES)


async def get_current_workspace_id(
    access: WorkspaceAccess = Depends(get_workspace_access),
) -> int:
    """Returns the verified workspace ID for read-capable members (viewer+)."""
    return access.workspace_id


def require_workspace_roles(*allowed_roles: str):
    """Dependency enforcing that the caller holds one of allowed_roles in X-Workspace-ID."""
    allowed = tuple(allowed_roles)

    async def _checker(
        access: WorkspaceAccess = Depends(get_workspace_access),
    ) -> WorkspaceAccess:
        if access.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Operation not permitted for your workspace role.",
            )
        return access

    return _checker
