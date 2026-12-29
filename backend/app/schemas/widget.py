from typing import Optional
from pydantic import BaseModel, ConfigDict

class WidgetBase(BaseModel):
    title: str
    type: str
    xAxisColumn: Optional[str] = None
    yAxisColumn: Optional[str] = None
    xAxisKey: Optional[str] = None
    yAxisKey: Optional[str] = None
    showLabels: Optional[bool] = True
    showGrid: Optional[bool] = True
    smooth: Optional[bool] = False
    colorPalette: Optional[str] = "blue"
    dataset_uuid: Optional[str] = None
    filters_json: Optional[str] = None
    position_x: Optional[int] = None
    position_y: Optional[int] = None
    width: Optional[int] = None
    height: Optional[int] = None
    layout_order: Optional[int] = 0

class WidgetCreate(WidgetBase):
    pass

class WidgetUpdate(BaseModel):
    title: Optional[str] = None
    type: Optional[str] = None
    xAxisColumn: Optional[str] = None
    yAxisColumn: Optional[str] = None
    xAxisKey: Optional[str] = None
    yAxisKey: Optional[str] = None
    showLabels: Optional[bool] = None
    showGrid: Optional[bool] = None
    smooth: Optional[bool] = None
    colorPalette: Optional[str] = None
    dataset_uuid: Optional[str] = None
    filters_json: Optional[str] = None
    position_x: Optional[int] = None
    position_y: Optional[int] = None
    width: Optional[int] = None
    height: Optional[int] = None
    layout_order: Optional[int] = None

class WidgetRead(WidgetBase):
    id: int
    uuid: str
    workspace_id: int

    model_config = ConfigDict(from_attributes=True)
