from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class AnnouncementResponse(BaseModel):
    id: int
    title: str
    body: str
    attachment_path: Optional[str] = None
    is_urgent: bool = False
    is_pinned: bool = False
    published_at: Optional[datetime] = None
    created_by: int
    created_at: datetime

    model_config = {"from_attributes": True}


class AnnouncementCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    body: str = Field(..., min_length=1)
    attachment_path: Optional[str] = None
    is_urgent: bool = False
    is_pinned: bool = False
    publish_now: bool = True


class EventResponse(BaseModel):
    id: int
    title: str
    description: Optional[str] = None
    location: Optional[str] = None
    event_date: datetime
    rsvp_enabled: bool = True
    is_pinned: bool = False
    created_by: int
    created_at: datetime

    model_config = {"from_attributes": True}


class EventCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    location: Optional[str] = None
    event_date: datetime
    rsvp_enabled: bool = True
    is_pinned: bool = False


class EventRsvpRequest(BaseModel):
    attending: bool


class CalendarEvent(BaseModel):
    id: str
    title: str
    start: str
    end: Optional[str] = None
    color: Optional[str] = None
    description: Optional[str] = None
    extendedProps: Optional[dict] = None


class SuggestionResponse(BaseModel):
    id: int
    topic_id: int
    body: str
    submitted_at: datetime
    admin_reply: Optional[str] = None
    replied_by: Optional[int] = None
    replied_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class SuggestionCreateRequest(BaseModel):
    topic_id: int
    body: str = Field(..., min_length=1)


class SuggestionReplyRequest(BaseModel):
    body: str = Field(..., min_length=1)
    is_public_reply: bool = False


class BulkSmsRequest(BaseModel):
    audience: str = Field(..., pattern="^(all|active|inactive|pending_invoice)$")
    message: str = Field(..., max_length=480)


class SmsLogResponse(BaseModel):
    id: int
    user_id: Optional[int] = None
    phone: str
    message: str
    trigger_event: Optional[str] = None
    status: str
    sent_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}
