from datetime import datetime, timedelta
from pathlib import Path

from jinja2 import Template
from sqlalchemy.orm import Session
from weasyprint import HTML

from core.config import Settings
from modules.billing.models import Invoice
from modules.core.models import Setting

settings = Settings()


def generate_invoice_reference(invoice_type: str, db: Session) -> str:
    year = datetime.now().year
    if invoice_type == "joining":
        prefix = "HAD-JOIN"
    elif invoice_type == "monthly":
        prefix = f"HAD-MON-{datetime.now().strftime('%Y%m')}"
    else:
        prefix = f"HAD-{invoice_type.upper()[:3]}-{year}"

    last = db.query(Invoice).filter(Invoice.reference.like(f"{prefix}-%")).order_by(Invoice.id.desc()).first()
    num = 1
    if last and last.reference:
        try:
            num = int(last.reference.split("-")[-1]) + 1
        except (ValueError, IndexError):
            pass
    return f"{prefix}-{num:05d}"


def create_joining_invoice(db: Session, user) -> Invoice:
    existing = db.query(Invoice).filter(
        Invoice.user_id == user.id,
        Invoice.type == "joining",
    ).first()
    if existing:
        return existing

    amount = Setting.get_value(db, "joining_fee", 500)
    due_days = int(Setting.get_value(db, "joining_invoice_due_days", 7))

    invoice = Invoice(
        user_id=user.id,
        type="joining",
        reference=generate_invoice_reference("joining", db),
        amount=float(amount),
        status="pending",
        due_date=datetime.now() + timedelta(days=due_days),
    )
    db.add(invoice)
    db.flush()
    user.status = "pending_payment"
    return invoice


INVOICE_PDF_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  @page { margin: 20mm; }
  body { font-family: Helvetica, Arial, sans-serif; font-size: 12px; color: #333; }
  .header { text-align: center; margin-bottom: 30px; border-bottom: 3px solid #1a365d; padding-bottom: 15px; }
  .header h1 { color: #1a365d; font-size: 22px; margin: 0; }
  .header p { color: #2d3748; font-size: 13px; margin: 3px 0; }
  .title { font-size: 16px; color: #1a365d; margin: 20px 0; text-align: center; }
  .details { width: 100%; margin: 15px 0; }
  .details td { padding: 5px 10px; }
  .details td:first-child { font-weight: bold; width: 140px; color: #555; }
  .amount-box { text-align: center; font-size: 22px; font-weight: bold; color: #1a365d; padding: 15px; border: 2px solid #1a365d; margin: 20px 0; }
  .footer { margin-top: 40px; text-align: center; font-size: 10px; color: #718096; border-top: 1px solid #e2e8f0; padding-top: 10px; }
  .payment-info { background: #f7fafc; padding: 15px; margin: 20px 0; border-left: 4px solid #1a365d; font-size: 11px; }
  .payment-info h3 { margin: 0 0 8px 0; color: #1a365d; font-size: 13px; }
  .payment-info p { margin: 3px 0; }
</style>
</head>
<body>
<div class="header">
  <h1>HADIMA Africa</h1>
  <p>Members Welfare Association</p>
  <p>P.O. Box 12345, Nairobi, Kenya</p>
</div>
<div class="title">INVOICE</div>
<table class="details">
  <tr><td>Invoice No:</td><td>{{ reference }}</td></tr>
  <tr><td>Date:</td><td>{{ created_at }}</td></tr>
  <tr><td>Due Date:</td><td>{{ due_date }}</td></tr>
  <tr><td>Member:</td><td>{{ member_name }}</td></tr>
  <tr><td>Member No:</td><td>{{ member_number }}</td></tr>
  <tr><td>Phone:</td><td>{{ member_phone }}</td></tr>
  <tr><td>Invoice Type:</td><td>{{ invoice_type }}</td></tr>
</table>
<div class="amount-box">KES {{ amount }}</div>
{% if description %}
<p><strong>Description:</strong> {{ description }}</p>
{% endif %}
<div class="payment-info">
  <h3>Payment Instructions</h3>
  <p><strong>M-PESA Paybill:</strong> 247247</p>
  <p><strong>Account:</strong> {{ reference }}</p>
  <p><strong>Bank:</strong> KCB Bank &mdash; Account 1234567890</p>
  <p><strong>Amount:</strong> KES {{ amount }}</p>
</div>
<div class="footer">
  HADIMA Africa &mdash; Together We Thrive<br>
  Generated on {{ generated_at }}
</div>
</body>
</html>
"""


def generate_invoice_pdf(invoice: Invoice, member_name: str = "", member_number: str = "", member_phone: str = "") -> str:
    template = Template(INVOICE_PDF_TEMPLATE)
    html = template.render(
        reference=invoice.reference,
        created_at=invoice.created_at.strftime("%d/%m/%Y") if invoice.created_at else "",
        due_date=invoice.due_date.strftime("%d/%m/%Y") if invoice.due_date else "",
        member_name=member_name,
        member_number=member_number,
        member_phone=member_phone,
        invoice_type=invoice.type.capitalize(),
        amount=f"{invoice.amount:,.2f}",
        description=invoice.meta_data.get("description", "") if invoice.meta_data else "",
        generated_at=datetime.now().strftime("%d/%m/%Y %H:%M"),
    )

    pdf_dir = Path(settings.STORAGE_PATH) / "invoices"
    pdf_dir.mkdir(parents=True, exist_ok=True)

    pdf_path = str(pdf_dir / f"{invoice.reference}.pdf")
    HTML(string=html).write_pdf(pdf_path)
    return pdf_path


def generate_monthly_invoices():
    from core.database import SessionLocal
    from modules.identity.models import User, UserStatus

    db = SessionLocal()
    try:
        amount = float(Setting.get_value(db, "monthly_fee", 500))
        due_days = int(Setting.get_value(db, "monthly_invoice_due_days", 15))

        members = db.query(User).filter(
            User.status == UserStatus.ACTIVE.value,
            User.deleted_at.is_(None),
        ).all()

        count = 0
        for member in members:
            existing = db.query(Invoice).filter(
                Invoice.user_id == member.id,
                Invoice.type == "monthly",
                Invoice.created_at >= datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0),
            ).first()
            if existing:
                continue

            invoice = Invoice(
                user_id=member.id,
                type="monthly",
                reference=generate_invoice_reference("monthly", db),
                amount=amount,
                status="pending",
                due_date=datetime.now() + timedelta(days=due_days),
            )
            db.add(invoice)
            count += 1

        db.commit()
        print(f"[Scheduler] Generated {count} monthly invoices")
    finally:
        db.close()


def mark_overdue_invoices():
    from core.database import SessionLocal

    db = SessionLocal()
    try:
        now = datetime.now()
        count = db.query(Invoice).filter(
            Invoice.status == "pending",
            Invoice.due_date < now,
            Invoice.deleted_at.is_(None),
        ).update({"status": "overdue"})
        db.commit()
        print(f"[Scheduler] Marked {count} invoices as overdue")
    finally:
        db.close()
