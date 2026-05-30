from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload
from typing import Optional
from datetime import datetime
from modules.identity.models import User

from core.database import get_db
from core.security import require_auth, require_role
from modules.communication.models import (
    Announcement, Event, EventRsvp, Suggestion, SuggestionTopic, SmsLog,
)
from modules.communication.schemas import (
    AnnouncementResponse, AnnouncementCreateRequest,
    EventResponse, EventCreateRequest, EventRsvpRequest,
    CalendarEvent,
    SuggestionResponse, SuggestionCreateRequest, SuggestionReplyRequest,
    BulkSmsRequest, SmsLogResponse,
)

router = APIRouter(tags=["communication"])


@router.get("/announcements")
def list_announcements(auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    announcements = db.query(Announcement).filter(
        Announcement.deleted_at.is_(None),
        Announcement.published_at.isnot(None),
    ).order_by(
        Announcement.is_pinned.desc(),
        Announcement.published_at.desc(),
    ).all()
    return announcements


@router.post("/admin/announcements")
def admin_create_announcement(
    req: AnnouncementCreateRequest,
    auth: dict = Depends(require_role("super_admin", "secretary")),
    db: Session = Depends(get_db)
):
    announcement = Announcement(
        title=req.title,
        body=req.body,
        attachment_path=req.attachment_path,
        is_urgent=req.is_urgent,
        is_pinned=req.is_pinned,
        published_at=datetime.now() if req.publish_now else None,
        created_by=int(auth["sub"]),
    )
    db.add(announcement)
    db.commit()
    db.refresh(announcement)
    return announcement


@router.put("/admin/announcements/{id}")
def admin_update_announcement(
    id: int,
    req: AnnouncementCreateRequest,
    auth: dict = Depends(require_role("super_admin", "secretary")),
    db: Session = Depends(get_db)
):
    announcement = db.query(Announcement).filter(Announcement.id == id, Announcement.deleted_at.is_(None)).first()
    if not announcement:
        raise HTTPException(status_code=404, detail="Announcement not found")

    announcement.title = req.title
    announcement.body = req.body
    announcement.attachment_path = req.attachment_path
    announcement.is_urgent = req.is_urgent
    announcement.is_pinned = req.is_pinned
    if req.publish_now and not announcement.published_at:
        announcement.published_at = datetime.now()
    db.commit()
    db.refresh(announcement)
    return announcement


@router.delete("/admin/announcements/{id}")
def admin_delete_announcement(
    id: int,
    auth: dict = Depends(require_role("super_admin", "secretary")),
    db: Session = Depends(get_db)
):
    announcement = db.query(Announcement).filter(Announcement.id == id, Announcement.deleted_at.is_(None)).first()
    if not announcement:
        raise HTTPException(status_code=404, detail="Announcement not found")
    announcement.deleted_at = datetime.now()
    db.commit()
    return {"message": "Announcement deleted"}


@router.get("/events")
def list_events(auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    events = db.query(Event).filter(
        Event.deleted_at.is_(None),
        Event.event_date >= datetime.now(),
    ).order_by(Event.event_date.asc()).all()
    return events


@router.get("/events/calendar")
def calendar_events(auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    events = db.query(Event).filter(
        Event.deleted_at.is_(None),
    ).order_by(Event.event_date.asc()).all()

    return [
        CalendarEvent(
            id=str(e.id),
            title=e.title,
            start=e.event_date.isoformat(),
            end=e.event_date.isoformat(),
            color="#3788d8" if e.is_pinned else None,
            description=e.description,
            extendedProps={
                "location": e.location or "",
                "description": e.description or "",
                "is_pinned": e.is_pinned or False,
                "rsvp_enabled": e.rsvp_enabled if e.rsvp_enabled is not None else True,
                "rsvp_count": len(e.rsvps) if hasattr(e, 'rsvps') else 0,
            },
        )
        for e in events
    ]


@router.post("/events/{id}/rsvp")
def rsvp_event(
    id: int,
    req: EventRsvpRequest,
    auth: dict = Depends(require_auth),
    db: Session = Depends(get_db)
):
    event = db.query(Event).filter(Event.id == id, Event.deleted_at.is_(None)).first()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    if not event.rsvp_enabled:
        raise HTTPException(status_code=400, detail="RSVP not enabled for this event")

    existing = db.query(EventRsvp).filter(
        EventRsvp.event_id == id,
        EventRsvp.user_id == int(auth["sub"]),
    ).first()

    if existing:
        existing.attending = req.attending
        existing.responded_at = datetime.now()
    else:
        rsvp = EventRsvp(
            event_id=id,
            user_id=int(auth["sub"]),
            attending=req.attending,
            responded_at=datetime.now(),
        )
        db.add(rsvp)

    db.commit()
    return {"message": "RSVP recorded"}


@router.get("/admin/events")
def admin_list_events(
    auth: dict = Depends(require_role("super_admin", "secretary")),
    db: Session = Depends(get_db)
):
    events = db.query(Event).filter(Event.deleted_at.is_(None)).order_by(Event.event_date.desc()).all()
    return events


@router.get("/admin/events/{event_id}/attendees")
def list_event_attendees(
    event_id: int,
    auth: dict = Depends(require_role("super_admin", "secretary")),
    db: Session = Depends(get_db)
):
    rsvps = db.query(EventRsvp).options(
        joinedload(EventRsvp.user),
    ).filter(
        EventRsvp.event_id == event_id,
        EventRsvp.attending == True,
    ).all()
    return [
        {"id": r.id, "user_id": r.user_id, "name": r.user.name if r.user else "Unknown", "responded_at": r.responded_at.isoformat() if r.responded_at else None}
        for r in rsvps
    ]


@router.post("/admin/events")
def admin_create_event(
    req: EventCreateRequest,
    auth: dict = Depends(require_role("super_admin", "secretary")),
    db: Session = Depends(get_db)
):
    event = Event(
        title=req.title,
        description=req.description,
        location=req.location,
        event_date=req.event_date,
        rsvp_enabled=req.rsvp_enabled,
        is_pinned=req.is_pinned,
        created_by=int(auth["sub"]),
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


@router.put("/admin/events/{id}")
def admin_update_event(
    id: int,
    req: EventCreateRequest,
    auth: dict = Depends(require_role("super_admin", "secretary")),
    db: Session = Depends(get_db)
):
    event = db.query(Event).filter(Event.id == id, Event.deleted_at.is_(None)).first()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    event.title = req.title
    event.description = req.description
    event.location = req.location
    event.event_date = req.event_date
    event.rsvp_enabled = req.rsvp_enabled
    event.is_pinned = req.is_pinned
    db.commit()
    db.refresh(event)
    return event


@router.delete("/admin/events/{id}")
def admin_delete_event(
    id: int,
    auth: dict = Depends(require_role("super_admin", "secretary")),
    db: Session = Depends(get_db)
):
    event = db.query(Event).filter(Event.id == id, Event.deleted_at.is_(None)).first()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    event.deleted_at = datetime.now()
    db.commit()
    return {"message": "Event deleted"}


@router.get("/suggestion-topics")
def list_active_topics(auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    topics = db.query(SuggestionTopic).filter(
        SuggestionTopic.status == "active",
    ).order_by(SuggestionTopic.title).all()
    return topics


@router.get("/suggestions")
def list_my_suggestions(auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    suggestions = db.query(Suggestion).options(
        joinedload(Suggestion.topic),
    ).filter(
        Suggestion.user_id == int(auth["sub"]),
    ).order_by(Suggestion.created_at.desc()).all()
    return [{
        "id": s.id,
        "topic_id": s.topic_id,
        "topic_name": s.topic.title if s.topic else None,
        "body": s.body,
        "status": "replied" if s.admin_reply else "pending",
        "admin_reply": {
            "id": s.id,
            "body": s.admin_reply,
            "is_public_reply": s.is_public_reply,
            "created_at": s.replied_at.isoformat() if s.replied_at else None,
        } if s.admin_reply else None,
        "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    } for s in suggestions]


@router.post("/suggestions")
def submit_suggestion(
    req: SuggestionCreateRequest,
    auth: dict = Depends(require_auth),
    db: Session = Depends(get_db)
):
    topic = db.query(SuggestionTopic).filter(SuggestionTopic.id == req.topic_id).first()
    if not topic or topic.status != "active":
        raise HTTPException(status_code=404, detail="Topic not found or not active")

    suggestion = Suggestion(
        topic_id=req.topic_id,
        user_id=int(auth["sub"]),
        body=req.body,
        submitted_at=datetime.now(),
    )
    db.add(suggestion)
    db.commit()
    db.refresh(suggestion)
    return suggestion


@router.get("/admin/suggestions")
def admin_list_suggestions(
    topic_id: Optional[int] = None,
    auth: dict = Depends(require_role("super_admin", "secretary")),
    db: Session = Depends(get_db)
):
    q = db.query(Suggestion).options(
        joinedload(Suggestion.user),
        joinedload(Suggestion.topic),
    )
    if topic_id:
        q = q.filter(Suggestion.topic_id == topic_id)
    results = q.order_by(Suggestion.created_at.desc()).all()
    return [{
        "id": s.id,
        "topic_id": s.topic_id,
        "topic_name": s.topic.title if s.topic else None,
        "user": {"id": s.user.id, "name": s.user.name} if s.user else None,
        "body": s.body,
        "status": "replied" if s.admin_reply else "pending",
        "admin_reply": {
            "id": s.id,
            "body": s.admin_reply,
            "is_public_reply": s.is_public_reply,
            "created_at": s.replied_at.isoformat() if s.replied_at else None,
        } if s.admin_reply else None,
        "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    } for s in results]


@router.put("/admin/suggestions/{id}/reply")
def admin_reply_suggestion(
    id: int,
    req: SuggestionReplyRequest,
    auth: dict = Depends(require_role("super_admin", "secretary")),
    db: Session = Depends(get_db)
):
    suggestion = db.query(Suggestion).filter(Suggestion.id == id).first()
    if not suggestion:
        raise HTTPException(status_code=404, detail="Suggestion not found")

    suggestion.admin_reply = req.body
    suggestion.replied_by = int(auth["sub"])
    suggestion.replied_at = datetime.now()
    suggestion.is_public_reply = req.is_public_reply
    db.commit()
    return {"message": "Reply submitted"}


@router.post("/admin/sms/broadcast")
def broadcast_sms(
    req: BulkSmsRequest,
    auth: dict = Depends(require_role("super_admin", "secretary")),
    db: Session = Depends(get_db)
):
    from modules.identity.models import User, UserStatus

    q = db.query(User).filter(User.deleted_at.is_(None))
    if req.audience == "active":
        q = q.filter(User.status == UserStatus.ACTIVE.value)
    elif req.audience == "inactive":
        q = q.filter(User.status != UserStatus.ACTIVE.value)
    elif req.audience == "pending_invoice":
        from modules.billing.models import Invoice
        q = q.join(Invoice).filter(
            Invoice.status.in_(["pending", "overdue"]),
            Invoice.deleted_at.is_(None),
        )

    from modules.communication.service import send_sms

    recipients = q.all()
    sent = 0
    failed = 0
    for user in recipients:
        if not user.phone:
            continue
        result = send_sms(user.phone, req.message)
        log = SmsLog(
            user_id=user.id,
            phone=user.phone,
            message=req.message,
            trigger_event="bulk_broadcast",
            status="sent" if result.get("success") else "failed",
            sent_at=datetime.now(),
        )
        db.add(log)
        if result.get("success"):
            sent += 1
        else:
            failed += 1

    db.commit()
    return {"message": f"Broadcast complete: {sent} sent, {failed} failed"}


@router.get("/admin/sms/logs")
def admin_sms_logs(
    auth: dict = Depends(require_role("super_admin", "secretary")),
    db: Session = Depends(get_db)
):
    return db.query(SmsLog).order_by(SmsLog.created_at.desc()).limit(100).all()
