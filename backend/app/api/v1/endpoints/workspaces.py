import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, field_validator
from sqlalchemy import func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import (
    ADMIN_AND_ABOVE,
    ALL_WORKSPACE_ROLES,
    OWNER_ONLY,
    assert_workspace_access,
    get_current_user,
)
from app.core.database import get_db
from app.core.rate_limit import rate_limiter, client_ip_from_request
from app.models.user import User
from app.models.workspace import (
    Workspace,
    WorkspaceInvitation,
    WorkspaceMembership,
    WorkspaceRole,
)

router = APIRouter()

INVITABLE_ROLES = {
    WorkspaceRole.ADMIN.value,
    WorkspaceRole.ANALYST.value,
    WorkspaceRole.VIEWER.value,
}
INVITATION_TTL_HOURS = 72


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class WorkspaceCreate(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        cleaned = (v or "").strip()
        if not cleaned or len(cleaned) > 120:
            raise ValueError("Workspace name must be between 1 and 120 characters.")
        return cleaned


class WorkspaceUpdate(WorkspaceCreate):
    pass


class WorkspaceInviteRequest(BaseModel):
    email: str
    role: str = WorkspaceRole.ANALYST.value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        cleaned = (v or "").strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("Please provide a valid recipient email address.")
        return cleaned

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        cleaned = (v or "").strip().lower()
        if cleaned not in INVITABLE_ROLES:
            raise ValueError(f"Role must be one of: {', '.join(sorted(INVITABLE_ROLES))}.")
        return cleaned


class InvitationAcceptRequest(BaseModel):
    token: str

    @field_validator("token")
    @classmethod
    def validate_token(cls, v: str) -> str:
        cleaned = (v or "").strip()
        if len(cleaned) < 20:
            raise ValueError("Invalid invitation token.")
        return cleaned


class MemberRoleUpdateRequest(BaseModel):
    role: str

    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        cleaned = (v or "").strip().lower()
        if cleaned not in INVITABLE_ROLES:
            raise ValueError(f"Role must be one of: {', '.join(sorted(INVITABLE_ROLES))}.")
        return cleaned


class OwnershipTransferRequest(BaseModel):
    new_owner_user_id: int


@router.get("/", response_model=List[Dict[str, Any]])
async def list_workspaces(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Returns all workspaces where the current user holds an explicit membership, with their role."""
    stmt = (
        select(Workspace, WorkspaceMembership.role)
        .join(WorkspaceMembership, WorkspaceMembership.workspace_id == Workspace.id)
        .where(WorkspaceMembership.user_id == current_user.id)
        .order_by(Workspace.id.asc())
    )
    result = await db.execute(stmt)
    return [
        {"id": ws.id, "name": ws.name, "owner_id": ws.owner_id, "role": role}
        for ws, role in result.all()
    ]


@router.post("/", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
async def create_workspace(
    payload: WorkspaceCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Atomically creates a workspace and grants the creator owner membership."""
    try:
        db_workspace = Workspace(name=payload.name, owner_id=current_user.id)
        db.add(db_workspace)
        await db.flush()

        membership = WorkspaceMembership(
            workspace_id=db_workspace.id,
            user_id=current_user.id,
            role=WorkspaceRole.OWNER.value,
        )
        db.add(membership)
        if current_user.workspace_id is None:
            current_user.workspace_id = db_workspace.id
        await db.commit()
        await db.refresh(db_workspace)
        return {
            "id": db_workspace.id,
            "name": db_workspace.name,
            "owner_id": db_workspace.owner_id,
            "role": WorkspaceRole.OWNER.value,
        }
    except Exception:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create workspace.",
        )


@router.post("/invitations/accept", response_model=Dict[str, Any])
async def accept_workspace_invitation(
    request: Request,
    payload: InvitationAcceptRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Explicitly accepts a single-use invitation token bound to the authenticated user's email.
    """
    rate_limiter.check(f"invite_accept:{client_ip_from_request(request)}", max_requests=20, window_seconds=300)

    token_hash = _hash_token(payload.token)
    res = await db.execute(
        select(WorkspaceInvitation).where(WorkspaceInvitation.token_hash == token_hash)
    )
    invitation = res.scalars().first()
    if not invitation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation token is invalid.")
    if invitation.revoked_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invitation has been revoked.")
    if invitation.accepted_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invitation token has already been used.")
    if _as_utc(invitation.expires_at) <= datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invitation token has expired.")

    if current_user.email.strip().lower() != invitation.email.strip().lower():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This invitation is issued to a different email address.",
        )

    existing_mem = await db.execute(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == invitation.workspace_id,
            WorkspaceMembership.user_id == current_user.id,
        )
    )
    if existing_mem.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You are already a member of this workspace.",
        )

    membership = WorkspaceMembership(
        workspace_id=invitation.workspace_id,
        user_id=current_user.id,
        role=invitation.role,
    )
    db.add(membership)
    invitation.accepted_at = datetime.now(timezone.utc)
    invitation.accepted_by_id = current_user.id
    await db.commit()

    ws_res = await db.execute(select(Workspace).where(Workspace.id == invitation.workspace_id))
    workspace = ws_res.scalars().first()
    return {
        "message": "Invitation accepted.",
        "workspace_id": invitation.workspace_id,
        "workspace_name": workspace.name if workspace else None,
        "role": invitation.role,
    }


@router.put("/{workspace_id}", response_model=Dict[str, Any])
async def update_workspace(
    workspace_id: int,
    payload: WorkspaceUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Renames a workspace (Owner or Admin only)."""
    access = await assert_workspace_access(db, current_user, workspace_id, allowed_roles=ADMIN_AND_ABOVE)
    access.workspace.name = payload.name
    await db.commit()
    await db.refresh(access.workspace)
    return {
        "id": access.workspace.id,
        "name": access.workspace.name,
        "owner_id": access.workspace.owner_id,
        "role": access.role,
    }


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace(
    workspace_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Deletes a workspace (Owner only) and cleans up all associated storage objects."""
    import logging
    from app.core.object_storage import StorageError, get_object_storage
    from app.models.dataset import Dataset
    from app.models.insight import Report

    access = await assert_workspace_access(db, current_user, workspace_id, allowed_roles=OWNER_ONLY)

    # Collect known object references before DB cascade delete
    ds_keys = (
        await db.execute(select(Dataset.storage_path).where(Dataset.workspace_id == workspace_id))
    ).scalars().all()
    rp_keys = (
        await db.execute(select(Report.file_path).where(Report.workspace_id == workspace_id))
    ).scalars().all()
    extra_keys = [k for k in (*ds_keys, *rp_keys) if k]

    await db.delete(access.workspace)
    await db.commit()

    # Best-effort cleanup of workspace-isolated objects (logs sanitized warning if storage is transiently down)
    try:
        storage = get_object_storage()
        if storage.is_cloud:
            await storage.adelete_workspace_prefix(workspace_id, extra_keys=extra_keys)
        else:
            await storage.adelete_workspace_prefix(workspace_id)
    except StorageError as exc:
        from app.core.object_storage import record_pending_cleanup_db
        await record_pending_cleanup_db(db, f"workspaces/{workspace_id}/*", workspace_id, str(exc), is_prefix=True)
        logging.getLogger("app.api.v1.workspaces").warning(
            f"Workspace {workspace_id} deleted from DB; remote storage cleanup recorded durably for recovery."
        )
    return


@router.post("/{workspace_id}/transfer-ownership", response_model=Dict[str, Any])
async def transfer_workspace_ownership(
    workspace_id: int,
    payload: OwnershipTransferRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Transfers workspace ownership to an existing member (Owner only)."""
    access = await assert_workspace_access(db, current_user, workspace_id, allowed_roles=OWNER_ONLY)
    if payload.new_owner_user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You are already the owner of this workspace.",
        )

    target_res = await db.execute(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.user_id == payload.new_owner_user_id,
        )
    )
    target_membership = target_res.scalars().first()
    if not target_membership:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Target user must be an existing member of this workspace.",
        )

    current_res = await db.execute(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.user_id == current_user.id,
        )
    )
    current_membership = current_res.scalars().first()

    target_membership.role = WorkspaceRole.OWNER.value
    if current_membership:
        current_membership.role = WorkspaceRole.ADMIN.value
    access.workspace.owner_id = payload.new_owner_user_id
    await db.commit()

    return {
        "message": "Ownership transferred successfully.",
        "workspace_id": workspace_id,
        "new_owner_user_id": payload.new_owner_user_id,
    }


@router.get("/{workspace_id}/members", response_model=List[Dict[str, Any]])
async def list_workspace_members(
    workspace_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists members and their workspace-scoped roles (any member)."""
    await assert_workspace_access(db, current_user, workspace_id, allowed_roles=ALL_WORKSPACE_ROLES)
    stmt = (
        select(User.id, User.email, WorkspaceMembership.role, WorkspaceMembership.created_at)
        .join(WorkspaceMembership, WorkspaceMembership.user_id == User.id)
        .where(WorkspaceMembership.workspace_id == workspace_id)
        .order_by(WorkspaceMembership.created_at.asc())
    )
    rows = (await db.execute(stmt)).all()
    return [
        {"id": uid, "email": email, "role": role}
        for uid, email, role, _ in rows
    ]


@router.post("/{workspace_id}/invites", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
async def create_workspace_invitation(
    workspace_id: int,
    payload: WorkspaceInviteRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Creates a cryptographically secure, expiring, single-use invitation bound to
    (workspace_id, email, role). Does NOT reassign existing users directly.
    """
    access = await assert_workspace_access(db, current_user, workspace_id, allowed_roles=ADMIN_AND_ABOVE)

    # Admins cannot grant Admin role (prevents privilege escalation)
    if access.role == WorkspaceRole.ADMIN.value and payload.role == WorkspaceRole.ADMIN.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only workspace owners may invite Admins.",
        )

    # Reject if target email is already a member
    existing_member = await db.execute(
        select(WorkspaceMembership)
        .join(User, User.id == WorkspaceMembership.user_id)
        .where(
            WorkspaceMembership.workspace_id == workspace_id,
            User.email == payload.email,
        )
    )
    if existing_member.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email is already a member of this workspace.",
        )

    raw_token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=INVITATION_TTL_HOURS)
    invitation = WorkspaceInvitation(
        workspace_id=workspace_id,
        email=payload.email,
        role=payload.role,
        token_hash=_hash_token(raw_token),
        invited_by_id=current_user.id,
        expires_at=expires_at,
    )
    db.add(invitation)
    await db.commit()
    await db.refresh(invitation)

    return {
        "id": invitation.id,
        "workspace_id": workspace_id,
        "email": invitation.email,
        "role": invitation.role,
        "expires_at": invitation.expires_at.isoformat(),
        "invite_token": raw_token,
        "delivery": "manual_token_only",
        "message": (
            "Invitation created. Share this one-time token securely with the recipient "
            "(automated invitation emails are not enabled; share manually)."
        ),
    }


@router.get("/{workspace_id}/invites", response_model=List[Dict[str, Any]])
async def list_workspace_invitations(
    workspace_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists pending invitations for a workspace (Owner or Admin only). Never returns token hashes."""
    await assert_workspace_access(db, current_user, workspace_id, allowed_roles=ADMIN_AND_ABOVE)
    res = await db.execute(
        select(WorkspaceInvitation)
        .where(
            WorkspaceInvitation.workspace_id == workspace_id,
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.revoked_at.is_(None),
        )
        .order_by(WorkspaceInvitation.created_at.desc())
    )
    return [
        {
            "id": inv.id,
            "email": inv.email,
            "role": inv.role,
            "expires_at": _as_utc(inv.expires_at).isoformat(),
            "expired": _as_utc(inv.expires_at) <= datetime.now(timezone.utc),
        }
        for inv in res.scalars().all()
    ]


@router.delete("/{workspace_id}/invites/{invitation_id}", response_model=Dict[str, Any])
async def revoke_workspace_invitation(
    workspace_id: int,
    invitation_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Revokes a pending invitation (Owner or Admin only)."""
    await assert_workspace_access(db, current_user, workspace_id, allowed_roles=ADMIN_AND_ABOVE)
    res = await db.execute(
        select(WorkspaceInvitation).where(
            WorkspaceInvitation.id == invitation_id,
            WorkspaceInvitation.workspace_id == workspace_id,
        )
    )
    invitation = res.scalars().first()
    if not invitation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found.")
    if invitation.accepted_at is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invitation was already accepted.")
    invitation.revoked_at = datetime.now(timezone.utc)
    await db.commit()
    return {"message": "Invitation revoked."}


@router.patch("/{workspace_id}/members/{user_id}/role", response_model=Dict[str, Any])
async def update_member_role(
    workspace_id: int,
    user_id: int,
    payload: MemberRoleUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Updates a member's workspace role with anti-escalation and last-owner protection."""
    access = await assert_workspace_access(db, current_user, workspace_id, allowed_roles=ADMIN_AND_ABOVE)
    mem_res = await db.execute(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.user_id == user_id,
        )
    )
    target = mem_res.scalars().first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found in this workspace.")

    if target.role == WorkspaceRole.OWNER.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Workspace owner role can only be changed via ownership transfer.",
        )

    if access.role == WorkspaceRole.ADMIN.value:
        if target.role == WorkspaceRole.ADMIN.value or payload.role == WorkspaceRole.ADMIN.value:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only workspace owners may assign or modify Admin roles.",
            )

    target.role = payload.role
    await db.commit()
    return {"user_id": user_id, "workspace_id": workspace_id, "role": target.role}


@router.delete("/{workspace_id}/members/{user_id}", response_model=Dict[str, Any])
async def revoke_workspace_membership(
    workspace_id: int,
    user_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Removes a member from a workspace with hierarchy and last-owner protection."""
    access = await assert_workspace_access(db, current_user, workspace_id, allowed_roles=ADMIN_AND_ABOVE)
    mem_res = await db.execute(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.user_id == user_id,
        )
    )
    target = mem_res.scalars().first()
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User membership not found in this workspace.",
        )

    if access.role == WorkspaceRole.ADMIN.value and target.role in (
        WorkspaceRole.OWNER.value,
        WorkspaceRole.ADMIN.value,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admins cannot remove Owners or other Admins.",
        )

    if target.role == WorkspaceRole.OWNER.value:
        owner_count = (
            await db.execute(
                select(func.count(WorkspaceMembership.id)).where(
                    WorkspaceMembership.workspace_id == workspace_id,
                    WorkspaceMembership.role == WorkspaceRole.OWNER.value,
                )
            )
        ).scalar() or 0
        if owner_count <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot remove the last workspace owner. Transfer ownership first.",
            )

    await db.delete(target)
    await db.commit()
    return {"message": "Membership revoked successfully."}
