from datetime import datetime, timezone
from typing import Any

from jinja2 import Template
from sqlalchemy.orm import Session
from sqlalchemy import func
from weasyprint import HTML

from modules.identity.models import User, UserStatus
from modules.billing.models import Invoice


def get_dashboard_stats(db: Session) -> dict:
    total_members = db.query(User).filter(User.deleted_at.is_(None)).count()
    active_members = db.query(User).filter(
        User.status == UserStatus.ACTIVE.value,
        User.deleted_at.is_(None),
    ).count()
    pending_invoices = db.query(Invoice).filter(
        Invoice.status == "pending",
        Invoice.deleted_at.is_(None),
    ).count()
    overdue_invoices = db.query(Invoice).filter(
        Invoice.status == "overdue",
        Invoice.deleted_at.is_(None),
    ).count()

    now = datetime.now()
    start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    monthly_collection = db.query(func.sum(Invoice.amount)).filter(
        Invoice.status == "paid",
        Invoice.paid_at >= start_of_month,
        Invoice.deleted_at.is_(None),
    ).scalar() or 0.0

    total_collections = db.query(func.sum(Invoice.amount)).filter(
        Invoice.status == "paid",
        Invoice.deleted_at.is_(None),
    ).scalar() or 0.0

    return {
        "total_members": total_members,
        "active_members": active_members,
        "pending_invoices": pending_invoices,
        "overdue_invoices": overdue_invoices,
        "monthly_collection": float(monthly_collection),
        "total_collections": float(total_collections),
    }


def get_member_dashboard_stats(db: Session, user_id: int) -> dict:
    my_pending = db.query(Invoice).filter(
        Invoice.user_id == user_id,
        Invoice.status.in_(["pending", "overdue"]),
        Invoice.deleted_at.is_(None),
    ).count()

    now = datetime.now()
    start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    monthly_collection = db.query(func.sum(Invoice.amount)).filter(
        Invoice.status == "paid",
        Invoice.paid_at >= start_of_month,
        Invoice.deleted_at.is_(None),
    ).scalar() or 0.0

    from modules.finance.models import ReconciliationMatch
    from datetime import timedelta
    thirty_days_ago = now - timedelta(days=30)
    my_recon_total = db.query(func.sum(ReconciliationMatch.matched_amount)).join(
        Invoice, ReconciliationMatch.invoice_id == Invoice.id
    ).filter(
        Invoice.user_id == user_id,
        ReconciliationMatch.match_status.in_(["auto", "manual", "confirmed"]),
        ReconciliationMatch.created_at >= thirty_days_ago,
    ).scalar() or 0.0

    my_recon_count = db.query(func.count(ReconciliationMatch.id)).join(
        Invoice, ReconciliationMatch.invoice_id == Invoice.id
    ).filter(
        Invoice.user_id == user_id,
        ReconciliationMatch.match_status.in_(["auto", "manual", "confirmed"]),
        ReconciliationMatch.created_at >= thirty_days_ago,
    ).scalar() or 0

    from modules.communication.models import Announcement, Event

    pinned_announcements = db.query(Announcement).filter(
        Announcement.is_pinned == True,
        Announcement.published_at.isnot(None),
        Announcement.deleted_at.is_(None),
    ).order_by(Announcement.published_at.desc()).limit(3).all()

    upcoming_events = db.query(Event).filter(
        Event.event_date >= now,
        Event.deleted_at.is_(None),
    ).order_by(Event.event_date.asc()).limit(5).all()

    return {
        "my_pending_invoices": my_pending,
        "monthly_collection": float(monthly_collection),
        "my_reconciled_amount": float(my_recon_total),
        "my_reconciled_count": my_recon_count,
        "pinned_announcements": [
            {"id": a.id, "title": a.title, "body": a.body[:200] if a.body else "", "is_urgent": a.is_urgent}
            for a in pinned_announcements
        ],
        "upcoming_events": [
            {"id": e.id, "title": e.title, "event_date": e.event_date.isoformat() if e.event_date else None, "location": e.location}
            for e in upcoming_events
        ],
    }


def generate_report(db: Session, report_type: str) -> list[dict]:
    from modules.communication.models import SmsLog
    from modules.core.models import ActivityLog
    from modules.billing.models import PaymentVerification
    from modules.finance.models import ReconciliationMatch

    if report_type == "members":
        users = db.query(User).filter(User.deleted_at.is_(None)).order_by(User.created_at.desc()).all()
        return [
            {
                "id": u.id,
                "name": u.name,
                "email": u.email,
                "phone": u.phone,
                "role": u.role,
                "status": u.status,
                "member_number": u.member_number,
                "created_at": u.created_at.isoformat() if u.created_at else None,
            }
            for u in users
        ]
    elif report_type == "invoices":
        invoices = db.query(Invoice).filter(Invoice.deleted_at.is_(None)).order_by(Invoice.created_at.desc()).all()
        totals = {
            "total_amount": sum(i.amount for i in invoices),
            "paid_amount": sum(i.amount for i in invoices if i.status == "paid"),
            "pending_amount": sum(i.amount for i in invoices if i.status == "pending"),
            "overdue_amount": sum(i.amount for i in invoices if i.status == "overdue"),
        }
        return [
            {
                "id": i.id,
                "user_id": i.user_id,
                "type": i.type,
                "reference": i.reference,
                "amount": i.amount,
                "status": i.status,
                "due_date": i.due_date.isoformat() if i.due_date else None,
                "paid_at": i.paid_at.isoformat() if i.paid_at else None,
                "created_at": i.created_at.isoformat() if i.created_at else None,
            }
            for i in invoices
        ] + [{"_totals": totals}]
    elif report_type == "payments":
        payments = db.query(PaymentVerification).order_by(PaymentVerification.submitted_at.desc()).all()
        return [
            {
                "id": p.id,
                "invoice_id": p.invoice_id,
                "user_id": p.user_id,
                "channel": p.channel,
                "transaction_code": p.transaction_code,
                "status": p.status,
                "submitted_at": p.submitted_at.isoformat() if p.submitted_at else None,
                "verified_by": p.verified_by,
                "verified_at": p.verified_at.isoformat() if p.verified_at else None,
            }
            for p in payments
        ]
    elif report_type == "sms":
        logs = db.query(SmsLog).order_by(SmsLog.created_at.desc()).limit(500).all()
        return [
            {
                "id": l.id,
                "user_id": l.user_id,
                "phone": l.phone,
                "message": l.message,
                "trigger_event": l.trigger_event,
                "status": l.status,
                "sent_at": l.sent_at.isoformat() if l.sent_at else None,
                "created_at": l.created_at.isoformat() if l.created_at else None,
            }
            for l in logs
        ]
    elif report_type == "audit":
        logs = db.query(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(500).all()
        return [
            {
                "id": l.id,
                "log_name": l.log_name,
                "description": l.description,
                "subject_type": l.subject_type,
                "subject_id": l.subject_id,
                "causer_id": l.causer_id,
                "causer_type": l.causer_type,
                "event": l.event,
                "attribute_changes": l.attribute_changes,
                "created_at": l.created_at.isoformat() if l.created_at else None,
            }
            for l in logs
        ]
    elif report_type == "reconciliation":
        from modules.finance.models import ReconciliationMatch as ReconMatch
        from modules.finance.models import ReconciliationUpload
        matches = db.query(ReconMatch).options(
            joinedload(ReconMatch.upload),
        ).order_by(ReconMatch.confirmed_at.desc()).limit(500).all()
        return [
            {
                "id": m.id,
                "transaction_reference": m.transaction_reference,
                "matched_amount": m.matched_amount,
                "match_status": m.match_status,
                "category": m.category,
                "description": m.description,
                "sender_phone": m.sender_phone,
                "sender_name": m.sender_name,
                "confirmed_at": m.confirmed_at.isoformat() if m.confirmed_at else None,
                "upload_file": m.upload.file_path if m.upload else None,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in matches
        ]

    return []


REPORT_PDF_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  body { font-family: Helvetica, Arial, sans-serif; font-size: 11px; }
  h1 { color: #1a365d; font-size: 18px; margin-bottom: 5px; }
  .header { text-align: center; margin-bottom: 20px; border-bottom: 2px solid #1a365d; padding-bottom: 10px; }
  .header h2 { color: #2d3748; font-size: 14px; margin: 0; }
  table { width: 100%; border-collapse: collapse; margin-top: 10px; }
  th { background: #1a365d; color: white; padding: 6px 8px; text-align: left; font-size: 10px; }
  td { padding: 5px 8px; border-bottom: 1px solid #e2e8f0; }
  tr:nth-child(even) { background: #f7fafc; }
  .footer { text-align: center; margin-top: 20px; font-size: 9px; color: #718096; }
</style>
</head>
<body>
<div class="header">
  <h1>HADIMA Africa</h1>
  <h2>{{ title }} Report</h2>
  <p>Generated: {{ generated_at }}</p>
</div>
<table>
<thead>
<tr>
{% for col in columns %}
  <th>{{ col }}</th>
{% endfor %}
</tr>
</thead>
<tbody>
{% for row in rows %}
<tr>
  {% for col in columns %}
  <td>{{ row.get(col, '') }}</td>
  {% endfor %}
</tr>
{% endfor %}
</tbody>
</table>
{% if totals %}
<p><strong>Totals:</strong> {{ totals }}</p>
{% endif %}
<div class="footer">HADIMA Africa Members Management System &mdash; Confidential</div>
</body>
</html>
"""


def generate_report_pdf(report_type: str, data: list[dict]) -> str:
    column_map = {
        "members": ["id", "name", "email", "phone", "role", "status", "member_number", "created_at"],
        "invoices": ["id", "user_id", "type", "reference", "amount", "status", "due_date", "paid_at", "created_at"],
        "payments": ["id", "invoice_id", "user_id", "channel", "transaction_code", "status", "submitted_at", "verified_by", "verified_at"],
        "sms": ["id", "user_id", "phone", "message", "trigger_event", "status", "sent_at", "created_at"],
        "audit": ["id", "log_name", "description", "subject_type", "subject_id", "causer_id", "causer_type", "event", "created_at"],
        "reconciliation": ["id", "transaction_reference", "matched_amount", "match_status", "category", "description", "sender_phone", "sender_name", "confirmed_at", "upload_file", "created_at"],
    }

    columns = column_map.get(report_type, [])
    totals_row = None
    rows = []
    for entry in data:
        if "_totals" in entry:
            totals_row = entry["_totals"]
        else:
            rows.append({k: str(entry.get(k, "")) for k in columns})

    title = report_type.capitalize()
    totals_str = ""
    if totals_row:
        totals_str = ", ".join(f"{k}: {v}" for k, v in totals_row.items())

    template = Template(REPORT_PDF_TEMPLATE)
    html = template.render(
        title=title,
        generated_at=datetime.now().strftime("%d/%m/%Y %H:%M"),
        columns=[c.replace("_", " ").title() for c in columns],
        rows=rows,
        totals=totals_str,
    )

    return html
