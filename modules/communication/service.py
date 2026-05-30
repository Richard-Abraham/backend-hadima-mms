import smtplib
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any

import httpx
from core.config import Settings

settings = Settings()


def render_sms_template(template_name: str, context: dict[str, Any]) -> str:
    templates = {
        "invoice_created": (
            "Dear {name}, your {type} invoice of KES {amount} "
            "(Ref: {reference}) is due on {due_date}. "
            "Pay via M-PESA Paybill or bank. - HADIMA Africa"
        ),
        "payment_received": (
            "Dear {name}, your payment of KES {amount} "
            "(Ref: {reference}) has been received. Thank you! - HADIMA Africa"
        ),
        "payment_approved": (
            "Dear {name}, your payment of KES {amount} "
            "(Ref: {reference}) has been approved. - HADIMA Africa"
        ),
        "membership_approved": (
            "Dear {name}, your membership has been approved! "
            "Your member number is {member_number}. Welcome to HADIMA Africa!"
        ),
        "event_reminder": (
            "Reminder: {title} is on {event_date} at {location}. "
            "Don't miss it! - HADIMA Africa"
        ),
        "announcement": (
            "{title}\n\n{body}\n\n- HADIMA Africa"
        ),
    }

    template = templates.get(template_name, "{{message}}")
    if template_name not in templates:
        return str(context.get("message", ""))

    return template.format(**{
        k: v.strftime("%d/%m/%Y") if isinstance(v, datetime) else str(v)
        for k, v in context.items()
    })


def _get_sasa_token() -> str | None:
    if not settings.SASA_EMAIL or not settings.SASA_PASSWORD:
        return None

    try:
        resp = httpx.post(
            f"{settings.SASA_API_URL}/authenticate",
            json={"email": settings.SASA_EMAIL, "password": settings.SASA_PASSWORD},
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json().get("token") or resp.json().get("access_token")
    except httpx.HTTPError:
        return None


def send_sms(phone: str, message: str) -> dict:
    token = _get_sasa_token()
    if not token:
        return {"success": False, "error": "Failed to authenticate with Sasa Signal"}

    try:
        import uuid
        resp = httpx.post(
            f"{settings.SASA_API_URL}/sms/transactional/send",
            headers={
                "Authorization": f"Bearer {token}",
                "Idempotency-Key": str(uuid.uuid4()),
            },
            data={
                "sender_id": settings.SASA_SENDER_ID,
                "message": message,
                "recipient": phone,
            },
            timeout=15,
        )
        if resp.is_success and "application/json" in (resp.headers.get("content-type", "")):
            data = resp.json()
            return {"success": True, "data": data}
        return {"success": False, "error": f"Unexpected response: {resp.status_code}"}
    except httpx.HTTPError as e:
        return {"success": False, "error": str(e)}


def send_bulk_sms(recipients: list[tuple[str, str]]) -> list[dict]:
    results = []
    for phone, message in recipients:
        results.append(send_sms(phone, message))
    return results


def send_email(to_email: str, subject: str, html_body: str) -> dict:
    if not settings.MAIL_USERNAME or not settings.MAIL_PASSWORD:
        return {"success": False, "error": "Mail credentials not configured"}

    try:
        msg = MIMEMultipart("alternative")
        msg["From"] = f"{settings.MAIL_FROM_NAME} <{settings.MAIL_FROM_ADDRESS}>"
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.attach(MIMEText(html_body, "html"))

        with smtplib.SMTP(settings.MAIL_HOST, settings.MAIL_PORT, timeout=15) as server:
            server.starttls()
            server.login(settings.MAIL_USERNAME, settings.MAIL_PASSWORD)
            server.send_message(msg)

        return {"success": True}
    except Exception as e:
        return {"success": False, "error": str(e)}


def render_email_html(template_name: str, context: dict[str, Any]) -> str:
    base = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
        body{font-family:Inter,sans-serif;background:#f9fbfa;margin:0;padding:0}
        .wrap{max-width:600px;margin:0 auto;padding:24px}
        .card{background:#fff;border-radius:16px;padding:32px;box-shadow:0 1px 3px rgba(33,128,120,.08)}
        .logo{text-align:center;margin-bottom:24px}
        .logo img{height:48px}
        h1{font-family:Poppins,sans-serif;font-size:20px;color:#14564f;margin:0 0 8px}
        p{color:#4a6762;line-height:1.6;margin:0 0 12px}
        .btn{display:inline-block;padding:12px 28px;background:linear-gradient(135deg,#14564f,#218078);color:#fff;text-decoration:none;border-radius:9999px;font-weight:600;font-size:14px}
        .footer{text-align:center;color:#8aaaa3;font-size:12px;margin-top:24px}
        hr{border:none;border-top:1px solid #e4ece9;margin:20px 0}
    </style></head><body><div class="wrap"><div class="card">
    <div class="logo"><img src="https://hadimaafrica.or.ke/images/hadima-logo.png" alt="HADIMA Africa" style="height:48px"></div>
    """

    footer = """<hr><div class="footer"><p>HADIMA Africa — Fostering Resilience &amp; Hope</p></div></div></div></body></html>"""

    templates = {
        "invoice_generated": (
            "<h1>New Invoice</h1>"
            "<p>Dear {name},</p>"
            "<p>A new {type} invoice has been generated for your HADIMA Africa membership.</p>"
            "<p><strong>Reference:</strong> {reference}<br>"
            "<strong>Amount:</strong> KES {amount}<br>"
            "<strong>Due Date:</strong> {due_date}</p>"
            "<p style='text-align:center;margin-top:20px'><a class='btn' href='{app_url}/invoices/{reference}'>View Invoice</a></p>"
            "<p>Pay via M-PESA Paybill: <strong>522533</strong>, Account: <strong>7921091</strong></p>"
        ),
        "payment_verified": (
            "<h1>Payment Verified</h1>"
            "<p>Dear {name},</p>"
            "<p>Your payment for invoice <strong>{reference}</strong> has been verified successfully.</p>"
            "<p style='text-align:center;margin-top:20px'><a class='btn' href='{app_url}/invoices'>View My Invoices</a></p>"
        ),
        "membership_approved": (
            "<h1>Welcome to HADIMA Africa!</h1>"
            "<p>Dear {name},</p>"
            "<p>Your membership has been approved. Your member number is <strong>{member_number}</strong>.</p>"
            "<p style='text-align:center;margin-top:20px'><a class='btn' href='{app_url}/dashboard'>Go to Dashboard</a></p>"
        ),
        "registration_rejected": (
            "<h1>Registration Update</h1>"
            "<p>Dear {name},</p>"
            "<p>Your registration could not be approved at this time.</p>"
            "<p><strong>Reason:</strong> {reason}</p>"
            "<p>Please contact HADIMA Africa for more information.</p>"
        ),
        "registration_confirmed": (
            "<h1>Registration Received</h1>"
            "<p>Dear {name},</p>"
            "<p>Thank you for registering with HADIMA Africa.</p>"
            "<p>A joining invoice of <strong>KES {amount}</strong> has been generated (Ref: <strong>{reference}</strong>). "
            "Please pay via M-PESA Paybill: <strong>522533</strong>, Account: <strong>7921091</strong> to complete your registration.</p>"
            "<p>Once your payment is verified, you can complete your profile and submit it for approval.</p>"
            "<p style='text-align:center;margin-top:20px'><a class='btn' href='{app_url}/invoices/{reference}'>View Invoice</a></p>"
        ),
    }

    tmpl = templates.get(template_name, "<p>{message}</p>")
    body = tmpl.format(**{
        k: v.strftime("%d/%m/%Y") if isinstance(v, datetime) else str(v)
        for k, v in context.items()
    })

    return base + body + footer
