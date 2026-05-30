from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel


class ReconciliationUploadResponse(BaseModel):
    id: int
    uploaded_by: int
    file_path: str
    upload_date: date
    status: str
    matched_count: int = 0
    unmatched_count: int = 0
    created_at: datetime

    model_config = {"from_attributes": True}


class ReconciliationMatchResponse(BaseModel):
    id: int
    upload_id: Optional[int] = None
    invoice_id: Optional[int] = None
    transaction_reference: str
    matched_amount: float
    match_status: str
    confirmed_by: Optional[int] = None
    confirmed_at: Optional[datetime] = None
    sender_phone: Optional[str] = None
    sender_name: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}
