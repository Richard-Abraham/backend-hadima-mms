from sqlalchemy.orm import Session

from modules.contribution.models import ContributionPayment


def create_contribution_payment(
    db: Session,
    user_id: int,
    contribution_id: int,
    amount: float,
    channel: str | None = None,
    transaction_code: str | None = None,
) -> ContributionPayment:
    payment = ContributionPayment(
        contribution_id=contribution_id,
        user_id=user_id,
        amount=amount,
        payment_channel=channel,
        transaction_code=transaction_code,
        status="pending",
    )
    db.add(payment)
    db.commit()
    db.refresh(payment)
    return payment
