from apscheduler.schedulers.background import BackgroundScheduler
from modules.billing.service import generate_monthly_invoices, mark_overdue_invoices

scheduler = BackgroundScheduler()


def send_contribution_reminders():
    from datetime import datetime, timedelta
    from core.database import SessionLocal
    from modules.contribution.models import Contribution, ContributionPayment
    from modules.identity.models import User
    from modules.communication.service import render_sms_template

    db = SessionLocal()
    try:
        now = datetime.now()
        upcoming = db.query(Contribution).filter(
            Contribution.status == "active",
            Contribution.deleted_at.is_(None),
            Contribution.deadline.between(now, now + timedelta(days=3)),
        ).all()

        for contribution in upcoming:
            members = db.query(User).filter(
                User.deleted_at.is_(None),
                User.status.in_(["active", "pending_approval"]),
            ).all()

            for member in members:
                paid = db.query(ContributionPayment).filter(
                    ContributionPayment.contribution_id == contribution.id,
                    ContributionPayment.user_id == member.id,
                    ContributionPayment.status == "approved",
                ).first()
                if paid:
                    continue

                message = render_sms_template("announcement", {
                    "title": f"Contribution Reminder: {contribution.title}",
                    "body": f"Dear {member.name}, contribution '{contribution.title}' of KES {contribution.member_amount:,.0f} is due by {contribution.deadline.strftime('%d/%m/%Y')}. Please pay on time.",
                })

                from modules.communication.models import SmsLog
                log = SmsLog(
                    user_id=member.id,
                    phone=member.phone,
                    message=message,
                    trigger_event="contribution_reminder",
                    status="queued",
                )
                db.add(log)

        db.commit()
        print(f"[Scheduler] Contribution reminders queued")
    finally:
        db.close()


def start_scheduler():
    scheduler.add_job(generate_monthly_invoices, "cron", day=1, hour=0, minute=0)
    scheduler.add_job(mark_overdue_invoices, "cron", hour=6, minute=0)
    scheduler.add_job(send_contribution_reminders, "cron", hour=8, minute=0)
    scheduler.start()
