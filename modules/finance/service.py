import csv
import io
import re
from datetime import datetime
from typing import Optional
from sqlalchemy.orm import Session

from modules.finance.models import ReconciliationUpload, ReconciliationMatch
from modules.billing.models import Invoice, PaymentVerification
from modules.identity.models import User


def parse_kcb_csv(file_content: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(file_content))
    rows = []
    for row in reader:
        normalized = {}
        for k, v in row.items():
            key = k.strip().lower().replace(" ", "_").replace("-", "_")
            normalized[key] = v.strip() if v else ""

        money_in = _parse_float(normalized.get("money_in"))
        money_out = _parse_float(normalized.get("money_out"))
        amount = money_in if money_in > 0 else money_out

        rows.append({
            "date": normalized.get("transaction_date", normalized.get("posted_date", "")),
            "details": normalized.get("transaction_details", normalized.get("description", "")),
            "reference": normalized.get("reference_number", normalized.get("reference", "")),
            "amount": amount,
            "money_in": money_in,
            "money_out": money_out,
        })
    return rows


def _parse_float(val) -> float:
    if val is None:
        return 0.0
    cleaned = re.sub(r"[^0-9.]", "", str(val))
    try:
        return float(cleaned) if cleaned else 0.0
    except ValueError:
        return 0.0


def process_reconciliation(upload_id: int, file_content: str, db: Session) -> dict:
    upload = db.query(ReconciliationUpload).filter(ReconciliationUpload.id == upload_id).first()
    if not upload:
        raise ValueError("Reconciliation upload not found")

    csv_rows = parse_kcb_csv(file_content)
    matched = 0
    unmatched = 0

    for row in csv_rows:
        match = _tier1_match(row, db)
        if not match:
            match = _tier2_match(row, db)
        if not match:
            match = _tier3_match(row, db)

        if match:
            invoice, matched_by = match
            _create_auto_match(upload_id, invoice, row, matched_by, db)
            matched += 1
        else:
            _create_unmatched(upload_id, row, db)
            unmatched += 1

    upload.status = "completed"
    upload.matched_count = matched
    upload.unmatched_count = unmatched
    db.commit()
    return {"matched": matched, "unmatched": unmatched, "total": len(csv_rows)}


def _tier1_match(row: dict, db: Session) -> Optional[tuple]:
    csv_ref = row.get("reference", "").strip()
    csv_amount = row["amount"]
    if not csv_ref or csv_amount <= 0:
        return None

    pvs = db.query(PaymentVerification).filter(
        PaymentVerification.transaction_code == csv_ref,
        PaymentVerification.status == "pending",
    ).all()

    for pv in pvs:
        invoice = db.query(Invoice).filter(Invoice.id == pv.invoice_id).first()
        if invoice and abs(invoice.amount - csv_amount) <= 1:
            return (invoice, "tier1_transaction_code")

    pvs_like = db.query(PaymentVerification).filter(
        PaymentVerification.transaction_code.like(f"%{csv_ref}%"),
        PaymentVerification.status == "pending",
    ).all()

    for pv in pvs_like:
        invoice = db.query(Invoice).filter(Invoice.id == pv.invoice_id).first()
        if invoice and abs(invoice.amount - csv_amount) <= 1:
            return (invoice, "tier1_transaction_code")
    return None


def _tier2_match(row: dict, db: Session) -> Optional[tuple]:
    csv_details = row.get("details", "").strip()
    csv_ref = row.get("reference", "").strip()
    csv_amount = row["amount"]
    if csv_amount <= 0:
        return None

    search_terms = []
    if csv_ref:
        search_terms.append(csv_ref)
    if csv_details:
        refs_in_details = re.findall(r"HAD[-A-Z0-9]+", csv_details)
        search_terms.extend(refs_in_details)

    for term in search_terms:
        invoice = db.query(Invoice).filter(
            Invoice.reference == term,
            Invoice.status.in_(["pending", "overdue"]),
        ).first()
        if invoice and abs(invoice.amount - csv_amount) <= 1:
            return (invoice, "tier2_invoice_reference")

    if csv_details:
        invoices = db.query(Invoice).filter(
            Invoice.reference.ilike(f"%{csv_ref[:10]}%"),
            Invoice.status.in_(["pending", "overdue"]),
        ).all()
        for invoice in invoices:
            if abs(invoice.amount - csv_amount) <= 1:
                return (invoice, "tier2_invoice_reference")
    return None


def _tier3_match(row: dict, db: Session) -> Optional[tuple]:
    csv_amount = row["amount"]
    if csv_amount <= 0:
        return None

    invoice = db.query(Invoice).filter(
        Invoice.status.in_(["pending", "overdue"]),
        Invoice.amount == csv_amount,
    ).order_by(Invoice.due_date.asc()).first()
    if invoice:
        return (invoice, "tier3_amount_match")

    invoice = db.query(Invoice).filter(
        Invoice.status.in_(["pending", "overdue"]),
        Invoice.amount.between(csv_amount - 1, csv_amount + 1),
    ).order_by(Invoice.due_date.asc()).first()
    if invoice:
        return (invoice, "tier3_amount_match")
    return None


def _create_auto_match(upload_id: int, invoice: Invoice, row: dict, matched_by: str, db: Session):
    now = datetime.now()
    match = ReconciliationMatch(
        upload_id=upload_id,
        invoice_id=invoice.id,
        transaction_reference=row.get("reference", row.get("details", "")),
        matched_amount=row["amount"],
        match_status="auto",
        confirmed_at=now,
        sender_phone=_extract_phone(row.get("details", "")),
        sender_name=_extract_name(row.get("details", "")),
    )
    db.add(match)

    invoice.status = "paid"
    invoice.paid_at = datetime.now()

    existing_pv = db.query(PaymentVerification).filter(
        PaymentVerification.invoice_id == invoice.id,
        PaymentVerification.status == "pending",
    ).first()
    if not existing_pv:
        pv = PaymentVerification(
            invoice_id=invoice.id,
            user_id=invoice.user_id,
            channel="kcb",
            transaction_code=row.get("reference", "RECON_AUTO"),
            status="approved",
            verified_by=None,
            verified_at=datetime.now(),
        )
        db.add(pv)


def _create_unmatched(upload_id: int, row: dict, db: Session):
    match = ReconciliationMatch(
        upload_id=upload_id,
        invoice_id=None,
        transaction_reference=row.get("reference", row.get("details", "")),
        matched_amount=row["amount"],
        match_status="unmatched",
        sender_phone=_extract_phone(row.get("details", "")),
        sender_name=_extract_name(row.get("details", "")),
    )
    db.add(match)


def _extract_phone(details: str) -> Optional[str]:
    phones = re.findall(r"0\d{9}|254\d{9}|\+254\d{9}", details)
    return phones[0] if phones else None


def _extract_name(details: str) -> Optional[str]:
    parts = details.split("-")
    if len(parts) >= 2:
        name = parts[-1].strip()
        if name and not re.match(r"^[\d\s]+$", name):
            return name[:255]
    return None
