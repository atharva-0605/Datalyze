import logging
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.database import get_db
from app.core.rate_limit import rate_limiter, client_ip_from_request
from app.core.security import verify_password, get_password_hash, create_access_token
from app.api.deps import get_current_user, RoleChecker
from app.models.user import User, UserRole
from app.models.workspace import Workspace, WorkspaceMembership, WorkspaceRole
from app.schemas.user import UserCreate, UserRead
from app.schemas.auth import Token

logger = logging.getLogger("app.api.v1.auth")
router = APIRouter()


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def register(
    request: Request,
    user_in: UserCreate,
    db: AsyncSession = Depends(get_db),
):
    """
    Atomically registers a new user, provisions their private workspace, and assigns
    workspace ownership server-side. Rejects client-supplied roles or workspace IDs.
    """
    rate_limiter.check(f"register:{client_ip_from_request(request)}", max_requests=10, window_seconds=300)

    normalized_email = user_in.email.strip().lower()
    result = await db.execute(select(User).where(User.email == normalized_email))
    if result.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email already exists.",
        )

    ws_name = user_in.workspace_name or "My First Workspace"
    hashed_pw = get_password_hash(user_in.password)

    try:
        # Single atomic transaction: user + owned workspace + owner membership
        new_user = User(
            email=normalized_email,
            hashed_password=hashed_pw,
            role=UserRole.ANALYST.value,  # server-assigned baseline global role
            workspace_id=None,
        )
        db.add(new_user)
        await db.flush()

        db_workspace = Workspace(name=ws_name, owner_id=new_user.id)
        db.add(db_workspace)
        await db.flush()

        membership = WorkspaceMembership(
            workspace_id=db_workspace.id,
            user_id=new_user.id,
            role=WorkspaceRole.OWNER.value,
        )
        db.add(membership)
        new_user.workspace_id = db_workspace.id

        await db.commit()
        await db.refresh(new_user)
        return new_user
    except Exception as exc:
        await db.rollback()
        logger.error("Atomic registration failed (%s): %s", type(exc).__name__, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Registration failed. No account was created.",
        )


@router.post("/login", response_model=Token)
async def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
):
    """OAuth2 password login returning a signed JWT access token."""
    rate_limiter.check(f"login:{client_ip_from_request(request)}", max_requests=15, window_seconds=300)

    normalized_email = (form_data.username or "").strip().lower()
    result = await db.execute(select(User).where(User.email == normalized_email))
    user = result.scalars().first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user account.",
        )

    # Record login timestamp during authentication (never inside read-only GET /digest/)
    user.last_login_at = datetime.now(timezone.utc)
    await db.commit()

    access_token = create_access_token(subject=user.email)
    return Token(access_token=access_token, token_type="bearer")


@router.get("/me", response_model=UserRead)
async def read_current_user(current_user: User = Depends(get_current_user)):
    """Returns profile of currently authenticated user."""
    return current_user


@router.get("/admin-only", response_model=UserRead)
async def test_admin(
    current_user: User = Depends(RoleChecker([UserRole.ADMIN.value]))
):
    """Utility endpoint to verify Admin global role."""
    return current_user


@router.get("/manager-only", response_model=UserRead)
async def test_manager(
    current_user: User = Depends(
        RoleChecker([UserRole.ADMIN.value, UserRole.MANAGER.value])
    )
):
    """Utility endpoint to verify Admin/Manager global role."""
    return current_user
