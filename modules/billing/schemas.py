from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class InvoiceResponse(BaseModel):
    id: int
    user_id: int
    type: str
    reference: str
    amount: float
    status: str
    due_date: datetime
    paid_at: Optional[datetime] = None
    notes: Optional[str] = None
    meta_data: Optional[dict] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class InvoiceDetailResponse(InvoiceResponse):
    user_name: str = ""
    user_phone: str = ""
    user_email: str = ""
    pdf_path: Optional[str] = None


class InvoiceCreateRequest(BaseModel):
    user_id: int
    type: str = Field(..., pattern="^(joining|monthly|contribution|levy|fine)$")
    amount: float = Field(..., gt=0)
    due_date: datetime
    notes: Optional[str] = None


class PayInvoiceRequest(BaseModel):
    channel: str = Field(..., pattern="^(mpesa|kcb|bank|cash)$")
    transaction_code: str = Field(..., min_length=1)


class PaymentVerificationResponse(BaseModel):
    id: int
    invoice_id: Optional[int] = None
    user_id: int
    channel: str
    transaction_code: str
    screenshot_path: Optional[str] = None
    submitted_at: datetime
    verified_by: Optional[int] = None
    verified_at: Optional[datetime] = None
    status: str
    notes: Optional[str] = None

    model_config = {"from_attributes": True}


class PaymentReviewRequest(BaseModel):
    action: str = Field(..., pattern="^(approve|reject)$")
    notes: Optional[str] = None


class StatementEntry(BaseModel):
    date: datetime
    description: str
    reference: str
    debit: float = 0
    credit: float = 0
    balance: float = 0


class ReconcileRequest(BaseModel):
    invoice_ids: list[int]


class BulkReconcileRequest(BaseModel):
    from_date: Optional[str] = None
    to_date: Optional[str] = None
