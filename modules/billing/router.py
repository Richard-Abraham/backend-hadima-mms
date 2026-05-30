from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload
from typing import Optional
from datetime import datetime, timezone

from core.config import Settings
from core.database import get_db
from core.security import require_auth, require_role
from modules.billing.models import Invoice, PaymentVerification
from modules.identity.models import User

settings = Settings()
from modules.billing.schemas import (
    InvoiceResponse, InvoiceDetailResponse, InvoiceCreateRequest,
    PayInvoiceRequest, PaymentVerificationResponse, PaymentReviewRequest,
    StatementEntry, ReconcileRequest, BulkReconcileRequest,
)
from modules.billing.service import generate_invoice_reference

router = APIRouter(tags=["billing"])


@router.get("/invoices")
def my_invoices(
    status: Optional[str] = None,
    type: Optional[str] = None,
    auth: dict = Depends(require_auth),
    db: Session = Depends(get_db)
):
    q = db.query(Invoice).options(joinedload(Invoice.payment_verifications)).filter(Invoice.user_id == int(auth["sub"]), Invoice.deleted_at.is_(None))
    if status:
        q = q.filter(Invoice.status == status)
    if type:
        q = q.filter(Invoice.type == type)
    return q.order_by(Invoice.created_at.desc()).all()


@router.get("/invoices/{reference}")
def invoice_detail(reference: str, auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    invoice = db.query(Invoice).filter(Invoice.reference == reference).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if invoice.user_id != int(auth["sub"]) and auth["role"] not in ("super_admin", "treasurer"):
        raise HTTPException(status_code=403, detail="Forbidden")
    return InvoiceDetailResponse(
        **{k: getattr(invoice, k) for k in InvoiceResponse.model_fields.keys()},
        user_name=invoice.user.name if invoice.user else "",
        user_phone=invoice.user.phone if invoice.user else "",
        user_email=invoice.user.email if invoice.user else "",
    )


@router.post("/invoices/{reference}/pay")
def pay_invoice(reference: str, req: PayInvoiceRequest, auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    invoice = db.query(Invoice).filter(Invoice.reference == reference).first()
    if not invoice or invoice.user_id != int(auth["sub"]):
        raise HTTPException(status_code=404, detail="Invoice not found")
    if invoice.status != "pending":
        raise HTTPException(status_code=400, detail="Invoice is not pending")
    
    existing = db.query(PaymentVerification).filter(
        PaymentVerification.invoice_id == invoice.id,
        PaymentVerification.status == "pending"
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="Payment already submitted")
    
    try:
        payment = PaymentVerification(
            invoice_id=invoice.id,
            user_id=int(auth["sub"]),
            channel=req.channel,
            transaction_code=req.transaction_code,
            status="pending"
        )
        db.add(payment)
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Payment submission failed")
    return {"message": "Payment submitted for verification"}


@router.patch("/invoices/{invoice_id}/reconcile")
def reconcile_invoice(invoice_id: int, auth: dict = Depends(require_role("super_admin", "treasurer")), db: Session = Depends(get_db)):
    invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    invoice.status = "paid"
    invoice.paid_at = datetime.now(timezone.utc)
    db.commit()
    return {"message": "Invoice reconciled"}


@router.post("/invoices/bulk-reconcile")
def bulk_reconcile(req: BulkReconcileRequest, auth: dict = Depends(require_role("super_admin", "treasurer")), db: Session = Depends(get_db)):
    updated = 0
    q = db.query(Invoice).filter(Invoice.status == "pending")
    if req.from_date:
        q = q.filter(Invoice.created_at >= datetime.fromisoformat(req.from_date))
    if req.to_date:
        q = q.filter(Invoice.created_at <= datetime.fromisoformat(req.to_date))
    for invoice in q.all():
        invoice.status = "paid"
        invoice.paid_at = datetime.now(timezone.utc)
        updated += 1
    db.commit()
    return {"message": f"{updated} invoices reconciled"}


# Admin endpoints
@router.get("/admin/invoices")
def admin_list_invoices(
    status: Optional[str] = None,
    type: Optional[str] = None,
    user_id: Optional[int] = None,
    auth: dict = Depends(require_role("super_admin", "treasurer")),
    db: Session = Depends(get_db)
):
    q = db.query(Invoice).filter(Invoice.deleted_at.is_(None))
    if status:
        q = q.filter(Invoice.status == status)
    if type:
        q = q.filter(Invoice.type == type)
    if user_id:
        q = q.filter(Invoice.user_id == user_id)
    return q.order_by(Invoice.created_at.desc()).limit(100).all()


@router.post("/admin/invoices")
def admin_create_invoice(req: InvoiceCreateRequest, auth: dict = Depends(require_role("super_admin", "treasurer")), db: Session = Depends(get_db)):
    existing = db.query(Invoice).filter(
        Invoice.user_id == req.user_id,
        Invoice.type == req.type,
        Invoice.status == "pending",
        Invoice.created_at >= datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0),
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail="A pending invoice already exists for this user and type")

    try:
        invoice = Invoice(
            user_id=req.user_id,
            type=req.type,
            reference=generate_invoice_reference(req.type, db),
            amount=req.amount,
            status="pending",
            due_date=req.due_date,
            notes=req.notes,
        )
        db.add(invoice)
        db.commit()
        db.refresh(invoice)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Invoice creation failed")

    user = db.query(User).filter(User.id == req.user_id).first()
    if user and user.email:
        from modules.communication.service import send_email, render_email_html
        email_html = render_email_html("invoice_generated", {
            "name": user.name, "type": req.type, "reference": invoice.reference,
            "amount": f"{req.amount:,.2f}", "due_date": req.due_date,
            "app_url": settings.APP_URL,
        })
        send_email(user.email, f"New Invoice: {invoice.reference}", email_html)
    return invoice


@router.get("/admin/payments")
def admin_list_payments(
    status: Optional[str] = None,
    auth: dict = Depends(require_role("super_admin", "treasurer")),
    db: Session = Depends(get_db)
):
    q = db.query(PaymentVerification).options(
        joinedload(PaymentVerification.user),
        joinedload(PaymentVerification.invoice),
    )
    if status:
        q = q.filter(PaymentVerification.status == status)
    return q.order_by(PaymentVerification.submitted_at.desc()).all()


@router.put("/admin/payments/{payment_id}")
def admin_review_payment(payment_id: int, req: PaymentReviewRequest, auth: dict = Depends(require_role("super_admin", "treasurer")), db: Session = Depends(get_db)):
    payment = db.query(PaymentVerification).filter(PaymentVerification.id == payment_id).first()
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")
    payment.status = req.action
    payment.verified_by = int(auth["sub"])
    payment.verified_at = datetime.now(timezone.utc)
    if req.notes:
        payment.notes = req.notes
    if req.action == "approve" and payment.invoice:
        payment.invoice.status = "paid"
        payment.invoice.paid_at = datetime.now(timezone.utc)
        if payment.invoice.type == "joining" and payment.user and payment.user.status == "pending_payment":
            payment.user.status = "payment_verified"

    user = payment.user or (db.query(User).filter(User.id == payment.user_id).first())
    if user and user.email:
        from modules.communication.service import send_email, render_email_html
        if req.action == "approve":
            email_html = render_email_html("payment_verified", {
                "name": user.name, "reference": payment.invoice.reference if payment.invoice else payment.transaction_code,
                "app_url": settings.APP_URL,
            })
            send_email(user.email, "Payment Verified - HADIMA Africa", email_html)
    db.commit()
    return {"message": f"Payment {req.action}d"}


@router.get("/admin/invoices/recon-template")
def download_template(auth: dict = Depends(require_role("super_admin", "treasurer"))):
    import io
    import csv
    from fastapi.responses import StreamingResponse
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Transaction Code", "Amount", "Sender Phone", "Sender Name", "Date"])
    writer.writerow(["EXAMPLE123", "500", "254712345678", "John Doe", "2024-01-01"])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=reconciliation_template.csv"}
    )


@router.post("/admin/invoices/upload-recon")
def upload_recon(auth: dict = Depends(require_role("super_admin", "treasurer"))):
    # Placeholder — actual CSV parsing and matching will be in Phase 5
    return {"message": "CSV uploaded (placeholder)"}


@router.get("/statements")
def get_statement(auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    invoices = db.query(Invoice).filter(
        Invoice.user_id == int(auth["sub"]),
        Invoice.deleted_at.is_(None)
    ).order_by(Invoice.created_at).all()
    
    entries = []
    balance = 0.0
    for inv in invoices:
        balance += inv.amount
        entries.append(StatementEntry(
            date=inv.created_at,
            description=f"Invoice {inv.reference} ({inv.type})",
            reference=inv.reference,
            debit=inv.amount,
            credit=0,
            balance=round(balance, 2)
        ))
        if inv.status == "paid":
            balance -= inv.amount
            entries.append(StatementEntry(
                date=inv.paid_at or inv.created_at,
                description=f"Payment for {inv.reference}",
                reference=inv.reference,
                debit=0,
                credit=inv.amount,
                balance=round(balance, 2)
            ))
    return {"entries": entries, "current_balance": round(balance, 2)}


@router.get("/statements/export/csv")
def export_statement_csv(auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    import io
    import csv
    from fastapi.responses import StreamingResponse
    invoices = db.query(Invoice).filter(
        Invoice.user_id == int(auth["sub"]),
        Invoice.deleted_at.is_(None)
    ).order_by(Invoice.created_at).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Reference", "Description", "Debit", "Credit", "Balance"])
    balance = 0.0
    for inv in invoices:
        balance += inv.amount
        writer.writerow([inv.created_at.isoformat(), inv.reference, f"Invoice ({inv.type})", inv.amount, 0, round(balance, 2)])
        if inv.status == "paid":
            balance -= inv.amount
            writer.writerow([(inv.paid_at or inv.created_at).isoformat(), inv.reference, "Payment", 0, inv.amount, round(balance, 2)])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=statement.csv"}
    )
