from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func
from datetime import date, datetime

from core.database import get_db
from core.security import require_auth, require_role
from modules.finance.models import ReconciliationUpload, ReconciliationMatch
from modules.finance.service import process_reconciliation

router = APIRouter(tags=["finance"])

VALID_CATEGORIES = ["welfare", "contribution", "monthly", "fine", "fundraise", "emergency"]


@router.post("/admin/reconciliations")
def upload_reconciliation(
    file: UploadFile = File(...),
    auth: dict = Depends(require_role("super_admin", "treasurer")),
    db: Session = Depends(get_db)
):
    if not file.filename or not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files are accepted")
    content = file.file.read().decode("utf-8")

    upload = ReconciliationUpload(
        uploaded_by=int(auth["sub"]),
        file_path=file.filename,
        upload_date=date.today(),
        status="processing",
    )
    db.add(upload)
    db.commit()
    db.refresh(upload)

    try:
        result = process_reconciliation(upload.id, content, db)
    except Exception as e:
        upload.status = "failed"
        db.commit()
        raise HTTPException(status_code=500, detail=str(e))

    return {"upload_id": upload.id, **result}


@router.get("/admin/reconciliations")
def list_reconciliations(
    auth: dict = Depends(require_role("super_admin", "treasurer")),
    db: Session = Depends(get_db)
):
    return db.query(ReconciliationUpload).order_by(ReconciliationUpload.created_at.desc()).all()


@router.get("/admin/reconciliations/{id}")
def view_reconciliation(
    id: int,
    auth: dict = Depends(require_role("super_admin", "treasurer")),
    db: Session = Depends(get_db)
):
    upload = db.query(ReconciliationUpload).filter(ReconciliationUpload.id == id).first()
    if not upload:
        raise HTTPException(status_code=404, detail="Reconciliation not found")

    matches = db.query(ReconciliationMatch).filter(
        ReconciliationMatch.upload_id == id
    ).order_by(ReconciliationMatch.created_at.desc()).all()

    return {"upload": upload, "matches": matches}


@router.post("/admin/reconciliations/matches/{id}/confirm")
def confirm_match(
    id: int,
    auth: dict = Depends(require_role("super_admin", "treasurer")),
    db: Session = Depends(get_db)
):
    match = db.query(ReconciliationMatch).filter(ReconciliationMatch.id == id).first()
    if not match:
        raise HTTPException(status_code=404, detail="Match not found")

    match.match_status = "confirmed"
    match.confirmed_by = int(auth["sub"])
    match.confirmed_at = datetime.now()
    db.commit()
    return {"message": "Match confirmed"}


@router.post("/admin/reconciliations/matches/{id}/conflict")
def mark_conflict(
    id: int,
    auth: dict = Depends(require_role("super_admin", "treasurer")),
    db: Session = Depends(get_db)
):
    match = db.query(ReconciliationMatch).filter(ReconciliationMatch.id == id).first()
    if not match:
        raise HTTPException(status_code=404, detail="Match not found")

    match.match_status = "conflict"
    db.commit()
    return {"message": "Marked as conflict"}


@router.post("/admin/reconciliations/matches/{id}/unmark")
def unmark_match(
    id: int,
    auth: dict = Depends(require_role("super_admin", "treasurer")),
    db: Session = Depends(get_db)
):
    match = db.query(ReconciliationMatch).filter(ReconciliationMatch.id == id).first()
    if not match:
        raise HTTPException(status_code=404, detail="Match not found")

    match.match_status = "unmatched"
    match.confirmed_by = None
    match.confirmed_at = None
    db.commit()
    return {"message": "Match unmarked"}


@router.put("/admin/reconciliations/matches/{id}/categorize")
def categorize_match(
    id: int,
    req: dict,
    auth: dict = Depends(require_role("super_admin", "treasurer", "secretary")),
    db: Session = Depends(get_db)
):
    match = db.query(ReconciliationMatch).filter(ReconciliationMatch.id == id).first()
    if not match:
        raise HTTPException(status_code=404, detail="Match not found")

    category = req.get("category")
    if category and category not in VALID_CATEGORIES:
        raise HTTPException(status_code=400, detail=f"Invalid category. Valid: {', '.join(VALID_CATEGORIES)}")

    if category:
        match.category = category
    if req.get("description"):
        match.description = req.get("description")
    if not match.invoice_id and category:
        match.match_status = "manual"
        match.confirmed_by = int(auth["sub"])
        match.confirmed_at = datetime.now()

    db.commit()
    return {"message": "Match categorized", "category": match.category, "description": match.description}


@router.get("/reconciliation/totals")
def reconciliation_totals(
    auth: dict = Depends(require_auth),
    db: Session = Depends(get_db)
):
    from datetime import timedelta
    thirty_days_ago = datetime.now() - timedelta(days=30)

    totals = db.query(
        ReconciliationMatch.category,
        func.sum(ReconciliationMatch.matched_amount).label("total"),
        func.count(ReconciliationMatch.id).label("count"),
    ).filter(
        ReconciliationMatch.match_status.in_(["auto", "manual", "confirmed"]),
        ReconciliationMatch.created_at >= thirty_days_ago,
    ).group_by(ReconciliationMatch.category).all()

    result = {"total_amount": 0, "total_count": 0, "by_category": {}}
    for cat, total, count in totals:
        key = cat or "uncategorized"
        result["by_category"][key] = {"total": float(total), "count": count}
        result["total_amount"] += float(total)
        result["total_count"] += count

    return result


@router.get("/reconciliation/member-contributions")
def member_contributions(
    auth: dict = Depends(require_auth),
    db: Session = Depends(get_db)
):
    user_id = int(auth["sub"])
    from datetime import timedelta
    thirty_days_ago = datetime.now() - timedelta(days=30)

    matches = db.query(ReconciliationMatch).options(
        joinedload(ReconciliationMatch.upload),
    ).filter(
        ReconciliationMatch.invoice_id.isnot(None),
        ReconciliationMatch.match_status.in_(["auto", "manual", "confirmed"]),
        ReconciliationMatch.created_at >= thirty_days_ago,
    ).order_by(ReconciliationMatch.created_at.desc()).all()

    user_matches = [m for m in matches if m.invoice and m.invoice.user_id == user_id] if hasattr(m, 'invoice') else []

    from modules.billing.models import Invoice
    user_matches = db.query(ReconciliationMatch).options(
        joinedload(ReconciliationMatch.invoice),
    ).join(Invoice, ReconciliationMatch.invoice_id == Invoice.id).filter(
        Invoice.user_id == user_id,
        ReconciliationMatch.match_status.in_(["auto", "manual", "confirmed"]),
        ReconciliationMatch.created_at >= thirty_days_ago,
    ).all()

    return [{
        "id": m.id,
        "amount": m.matched_amount,
        "reference": m.transaction_reference,
        "invoice_ref": m.invoice.reference if m.invoice else None,
        "category": m.category,
        "description": m.description,
        "date": m.created_at.isoformat() if m.created_at else None,
    } for m in user_matches]
