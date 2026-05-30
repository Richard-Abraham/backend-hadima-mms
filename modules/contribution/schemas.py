from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class ContributionResponse(BaseModel):
    id: int
    title: str
    description: Optional[str] = None
    type: str
    target_amount: float
    member_amount: float
    deadline: datetime
    status: str
    visibility: str
    created_by: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ContributionDetailResponse(ContributionResponse):
    collected_amount: float = 0.0
    percentage: float = 0.0
    payers: list[dict] = []


class ContributionCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    type: str = Field(..., min_length=1)
    target_amount: float = Field(..., gt=0)
    member_amount: float = Field(..., gt=0)
    deadline: datetime
    visibility: str = "all"


class ContributionPayRequest(BaseModel):
    amount: float = Field(..., gt=0)
    channel: Optional[str] = None
    transaction_code: Optional[str] = None
