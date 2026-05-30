import csv
import io
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import func

from core.database import get_db
from core.security import require_auth, require_role
from modules.core.models import Setting, ActivityLog
from modules.core.schemas import SettingResponse, SettingUpdateRequest, DashboardStats
from modules.core.service import get_dashboard_stats, get_member_dashboard_stats, generate_report, generate_report_pdf

router = APIRouter(tags=["core"])


@router.get("/health")
def health_check():
    return {"status": "ok", "app": "HADIMA Africa MMS"}


@router.get("/dashboard")
def dashboard(
    auth: dict = Depends(require_role("super_admin", "treasurer", "chairperson", "secretary")),
    db: Session = Depends(get_db)
):
    return get_dashboard_stats(db)


@router.get("/dashboard/member")
def member_dashboard(
    auth: dict = Depends(require_auth),
    db: Session = Depends(get_db)
):
    return get_member_dashboard_stats(db, int(auth["sub"]))


@router.get("/settings")
def list_settings(
    auth: dict = Depends(require_auth),
    db: Session = Depends(get_db)
):
    return db.query(Setting).order_by(Setting.key).all()


@router.put("/settings")
def update_setting(
    req: SettingUpdateRequest,
    auth: dict = Depends(require_role("super_admin")),
    db: Session = Depends(get_db)
):
    setting = db.query(Setting).filter(Setting.key == req.key).first()
    if setting:
        setting.value = req.value
    else:
        setting = Setting(key=req.key, value=req.value)
        db.add(setting)
    db.commit()
    db.refresh(setting)
    return setting


@router.get("/admin/reports/members")
def report_members(
    auth: dict = Depends(require_role("super_admin", "treasurer", "secretary")),
    db: Session = Depends(get_db)
):
    return generate_report(db, "members")


@router.get("/admin/reports/invoices")
def report_invoices(
    auth: dict = Depends(require_role("super_admin", "treasurer", "secretary")),
    db: Session = Depends(get_db)
):
    return generate_report(db, "invoices")


@router.get("/admin/reports/payments")
def report_payments(
    auth: dict = Depends(require_role("super_admin", "treasurer", "secretary")),
    db: Session = Depends(get_db)
):
    return generate_report(db, "payments")


@router.get("/admin/reports/sms")
def report_sms(
    auth: dict = Depends(require_role("super_admin", "treasurer", "secretary")),
    db: Session = Depends(get_db)
):
    return generate_report(db, "sms")


@router.get("/admin/reports/audit")
def report_audit(
    auth: dict = Depends(require_role("super_admin", "treasurer", "secretary")),
    db: Session = Depends(get_db)
):
    return generate_report(db, "audit")


@router.get("/admin/reports/reconciliation")
def report_reconciliation(
    auth: dict = Depends(require_role("super_admin", "treasurer", "secretary")),
    db: Session = Depends(get_db)
):
    return generate_report(db, "reconciliation")


@router.get("/admin/reports/export/{report_type}/{fmt}")
def export_report(
    report_type: str,
    fmt: str,
    auth: dict = Depends(require_role("super_admin", "treasurer", "secretary")),
    db: Session = Depends(get_db)
):
    supported_types = {"members", "invoices", "payments", "sms", "audit", "reconciliation"}
    if report_type not in supported_types:
        raise HTTPException(status_code=400, detail=f"Unsupported report type: {report_type}")

    data = generate_report(db, report_type)

    if fmt == "csv":
        return _export_csv(report_type, data)
    elif fmt == "pdf":
        return _export_pdf(report_type, data)
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported format: {fmt}")


def _export_csv(report_type: str, data: list[dict]) -> StreamingResponse:
    output = io.StringIO()
    writer = csv.writer(output)

    field_map = {
        "members": ["id", "name", "email", "phone", "role", "status", "member_number", "created_at"],
        "invoices": ["id", "user_id", "type", "reference", "amount", "status", "due_date", "paid_at", "created_at"],
        "payments": ["id", "invoice_id", "user_id", "channel", "transaction_code", "status", "submitted_at", "verified_by", "verified_at"],
        "sms": ["id", "user_id", "phone", "message", "trigger_event", "status", "sent_at", "created_at"],
        "audit": ["id", "log_name", "description", "subject_type", "subject_id", "causer_id", "causer_type", "event", "created_at"],
        "reconciliation": ["id", "transaction_reference", "matched_amount", "match_status", "category", "description", "sender_phone", "sender_name", "confirmed_at", "upload_file", "created_at"],
    }

    fields = field_map.get(report_type, [])
    if fields:
        writer.writerow(fields)

    for row in data:
        if "_totals" in row:
            continue
        writer.writerow([row.get(f, "") for f in fields])

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={report_type}_report.csv"},
    )


def _export_pdf(report_type: str, data: list[dict]) -> HTMLResponse:
    html = generate_report_pdf(report_type, data)
    return HTMLResponse(content=html, headers={
        "Content-Disposition": f"attachment; filename={report_type}_report.html",
    })
