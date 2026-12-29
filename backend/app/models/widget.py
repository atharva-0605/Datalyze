import uuid
from datetime import datetime, timezone
from sqlalchemy import String, ForeignKey, Integer, Boolean, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base

class Widget(Base):
    __tablename__ = "widgets"
    
    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    uuid: Mapped[str] = mapped_column(
        String(36), 
        default=lambda: str(uuid.uuid4()), 
        unique=True, 
        index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    
    xAxisColumn: Mapped[str] = mapped_column(String(255), nullable=True)
    yAxisColumn: Mapped[str] = mapped_column(String(255), nullable=True)
    xAxisKey: Mapped[str] = mapped_column(String(255), nullable=True)
    yAxisKey: Mapped[str] = mapped_column(String(255), nullable=True)
    
    showLabels: Mapped[bool] = mapped_column(Boolean, default=True)
    showGrid: Mapped[bool] = mapped_column(Boolean, default=True)
    smooth: Mapped[bool] = mapped_column(Boolean, default=False)
    colorPalette: Mapped[str] = mapped_column(String(50), default="blue")
    dataset_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    filters_json: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    position_x: Mapped[int | None] = mapped_column(Integer, nullable=True)
    position_y: Mapped[int | None] = mapped_column(Integer, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    layout_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    workspace_id: Mapped[int] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), 
        nullable=False,
        index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    
    # Relationships
    workspace: Mapped["Workspace"] = relationship("Workspace", back_populates="widgets")
