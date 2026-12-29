import logging
import secrets
import time
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import ALL_WORKSPACE_ROLES, ANALYST_AND_ABOVE, WorkspaceAccess, assert_workspace_access, require_workspace_roles
from app.core.config import settings
from app.core.database import AsyncSessionLocal, get_db
from app.core.security import verify_token
from app.models.canvas import CanvasComment
from app.models.user import User

logger = logging.getLogger("app.api.v1.websocket")
router = APIRouter()

ALLOWED_WS_EVENTS = {"CURSOR_MOVE", "SLIDER_TICK", "PIN_COMMENT"}
WRITE_WS_EVENTS = {"SLIDER_TICK", "PIN_COMMENT"}
MAX_COMMENT_LENGTH = 500
WS_TICKET_TTL_SECONDS = 30.0


class _TicketStore:
    """Short-lived, single-use opaque WebSocket ticket store (prevents JWTs in WS URLs/logs)."""

    def __init__(self):
        self._tickets: Dict[str, dict] = {}

    def issue(self, user_id: int, user_email: str, workspace_id: int, role: str) -> str:
        self._prune()
        ticket = secrets.token_urlsafe(24)
        self._tickets[ticket] = {
            "user_id": user_id,
            "user_email": user_email,
            "workspace_id": workspace_id,
            "role": role,
            "expires_at": time.monotonic() + WS_TICKET_TTL_SECONDS,
        }
        return ticket

    def consume(self, ticket: str, workspace_id: int) -> Optional[dict]:
        self._prune()
        entry = self._tickets.pop(ticket, None)
        if not entry:
            return None
        if entry["expires_at"] < time.monotonic():
            return None
        if entry["workspace_id"] != workspace_id:
            return None
        return entry

    def _prune(self) -> None:
        now = time.monotonic()
        expired = [k for k, v in self._tickets.items() if v["expires_at"] < now]
        for k in expired:
            self._tickets.pop(k, None)


ws_ticket_store = _TicketStore()


@router.post("/ws/ticket")
async def create_ws_ticket(
    access: WorkspaceAccess = Depends(require_workspace_roles(*ALL_WORKSPACE_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Issues a short-lived (30s), single-use opaque ticket scoped to the caller's workspace."""
    ticket = ws_ticket_store.issue(
        user_id=access.user.id,
        user_email=access.user.email,
        workspace_id=access.workspace_id,
        role=access.role,
    )
    return {"ticket": ticket, "expires_in": int(WS_TICKET_TTL_SECONDS)}


def _allowed_origins() -> set[str]:
    return {o.strip().rstrip("/") for o in settings.ALLOWED_ORIGINS.split(",") if o.strip()}


def _extract_ws_credentials(websocket: WebSocket) -> tuple[Optional[str], Optional[str]]:
    ticket = websocket.query_params.get("ticket")
    if ticket:
        return ticket.strip(), None
    auth_header = websocket.headers.get("authorization") or websocket.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        return None, auth_header.split(" ", 1)[1].strip()
    token = websocket.query_params.get("token")
    if token:
        return None, token.strip()
    return None, None


class CanvasConnectionManager:
    def __init__(self):
        self.active_connections: Dict[int, List[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, workspace_id: int):
        await websocket.accept()
        self.active_connections.setdefault(workspace_id, []).append(websocket)
        logger.info(
            f"Authenticated client joined workspace {workspace_id} room "
            f"(active={len(self.active_connections[workspace_id])})."
        )

    async def disconnect(self, websocket: WebSocket, workspace_id: int):
        conns = self.active_connections.get(workspace_id)
        if conns and websocket in conns:
            conns.remove(websocket)
            if not conns:
                self.active_connections.pop(workspace_id, None)

    async def broadcast(self, workspace_id: int, message: dict, exclude_websocket: WebSocket = None):
        for connection in list(self.active_connections.get(workspace_id, [])):
            if connection != exclude_websocket:
                try:
                    await connection.send_json(message)
                except Exception as e:
                    logger.error(f"WebSocket send failed: {type(e).__name__}")


manager = CanvasConnectionManager()


@router.websocket("/ws/canvas/{workspace_id}")
async def websocket_endpoint(websocket: WebSocket, workspace_id: int):
    """
    Authenticated, origin-checked, membership-enforced WebSocket room for canvas sync.
    Prefers single-use opaque tickets (?ticket=...) so JWTs never appear in WS URLs or logs.
    """
    origin = websocket.headers.get("origin") or websocket.headers.get("Origin")
    if origin:
        allowed = _allowed_origins()
        if allowed and origin.strip().rstrip("/") not in allowed:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Origin not allowed.")
            return

    ticket, raw_token = _extract_ws_credentials(websocket)
    user_email: Optional[str] = None
    user_role: Optional[str] = None

    if ticket:
        claimed = ws_ticket_store.consume(ticket, workspace_id)
        if not claimed:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid or expired ticket.")
            return
        user_email = claimed["user_email"]
        user_role = claimed["role"]
    elif raw_token:
        token_payload = verify_token(raw_token)
        if not token_payload:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Authentication required.")
            return
        email = str(token_payload.get("sub", "")).strip().lower()
        if not email:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid token subject.")
            return
        try:
            async with AsyncSessionLocal() as db:
                user_res = await db.execute(select(User).where(User.email == email))
                user = user_res.scalars().first()
                if not user or not user.is_active:
                    await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Inactive or unknown user.")
                    return
                access = await assert_workspace_access(db, user, workspace_id, allowed_roles=ALL_WORKSPACE_ROLES)
                user_email = user.email
                user_role = access.role
        except Exception:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Workspace access denied.")
            return
    else:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Authentication required.")
        return

    await manager.connect(websocket, workspace_id)
    try:
        while True:
            data = await websocket.receive_json()
            if not isinstance(data, dict):
                continue

            msg_type = str(data.get("type") or "").strip().upper()
            payload = data.get("payload") if isinstance(data.get("payload"), dict) else {}

            if msg_type not in ALLOWED_WS_EVENTS:
                await websocket.send_json({"type": "ERROR", "payload": {"detail": "Unsupported event type."}})
                continue

            if msg_type in WRITE_WS_EVENTS and user_role not in ANALYST_AND_ABOVE:
                await websocket.send_json({
                    "type": "ERROR",
                    "payload": {"detail": "Viewer role has read-only canvas permissions."},
                })
                continue

            if msg_type == "CURSOR_MOVE":
                try:
                    x_pos = float(payload.get("x_pos", 0.0))
                    y_pos = float(payload.get("y_pos", 0.0))
                except (TypeError, ValueError):
                    continue
                broadcast_payload = {
                    "type": "CURSOR_MOVE",
                    "payload": {"user_email": user_email, "x_pos": x_pos, "y_pos": y_pos},
                }
            elif msg_type == "SLIDER_TICK":
                try:
                    growth = float(payload.get("growthRate", 0.0))
                    attrition = float(payload.get("attritionRate", 0.0))
                except (TypeError, ValueError):
                    continue
                broadcast_payload = {
                    "type": "SLIDER_TICK",
                    "payload": {
                        "user_email": user_email,
                        "growthRate": growth,
                        "attritionRate": attrition,
                    },
                }
            else:  # PIN_COMMENT
                comment_text = str(payload.get("comment_text") or "").strip()
                if not comment_text or len(comment_text) > MAX_COMMENT_LENGTH:
                    await websocket.send_json({
                        "type": "ERROR",
                        "payload": {"detail": "Comment text is required (max 500 characters)."},
                    })
                    continue
                chart_id = str(payload.get("chart_id") or "").strip()[:100] or None
                try:
                    x_pos = float(payload.get("x_pos", 0.0))
                    y_pos = float(payload.get("y_pos", 0.0))
                except (TypeError, ValueError):
                    continue

                async with AsyncSessionLocal() as db:
                    comment = CanvasComment(
                        workspace_id=workspace_id,
                        user_email=user_email,
                        chart_id=chart_id,
                        comment_text=comment_text,
                        x_pos=x_pos,
                        y_pos=y_pos,
                    )
                    db.add(comment)
                    await db.commit()
                    await db.refresh(comment)

                broadcast_payload = {
                    "type": "PIN_COMMENT",
                    "payload": {
                        "id": comment.id,
                        "user_email": user_email,
                        "chart_id": chart_id,
                        "comment_text": comment_text,
                        "x_pos": x_pos,
                        "y_pos": y_pos,
                    },
                }

            await manager.broadcast(workspace_id, broadcast_payload, exclude_websocket=websocket)
    except WebSocketDisconnect:
        await manager.disconnect(websocket, workspace_id)
    except Exception as e:
        logger.error(f"WebSocket error on workspace {workspace_id}: {type(e).__name__}")
        await manager.disconnect(websocket, workspace_id)
