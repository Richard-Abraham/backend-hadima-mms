from typing import Optional, Any
from pydantic import BaseModel


class SettingResponse(BaseModel):
    id: int
    key: str
    value: Optional[str] = None

    model_config = {"from_attributes": True}


class SettingUpdateRequest(BaseModel):
    key: str
    value: str


class DashboardStats(BaseModel):
    total_members: int = 0
    active_members: int = 0
    pending_invoices: int = 0
    overdue_invoices: int = 0
    monthly_collection: float = 0.0
    total_collections: float = 0.0


class ReportRow(BaseModel):
    model_config = {"extra": "allow"}
