from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func
from typing import Optional

from core.database import get_db
from core.security import require_auth, require_role
from modules.contribution.models import Contribution, ContributionPayment
from modules.contribution.schemas import (
    ContributionResponse, ContributionDetailResponse,
    ContributionCreateRequest, ContributionPayRequest,
)
from modules.contribution.service import create_contribution_payment

router = APIRouter(tags=["contribution"])


@router.get("/contributions")
def list_contributions(
    status: Optional[str] = None,
    auth: dict = Depends(require_auth),
    db: Session = Depends(get_db)
):
    q = db.query(Contribution).options(joinedload(Contribution.payments)).filter(Contribution.deleted_at.is_(None))
    if status:
        q = q.filter(Contribution.status == status)
    return q.order_by(Contribution.created_at.desc()).all()


@router.get("/contributions/{id}")
def contribution_detail(id: int, auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    contribution = db.query(Contribution).options(joinedload(Contribution.payments)).filter(Contribution.id == id, Contribution.deleted_at.is_(None)).first()
    if not contribution:
        raise HTTPException(status_code=404, detail="Contribution not found")

    collected = db.query(func.sum(ContributionPayment.amount)).filter(
        ContributionPayment.contribution_id == id,
        ContributionPayment.status == "approved"
    ).scalar() or 0.0

    percentage = round((collected / contribution.target_amount) * 100, 2) if contribution.target_amount > 0 else 0.0

    from modules.identity.models import User
    payers_data = db.query(
        ContributionPayment.user_id,
        User.name,
        ContributionPayment.amount,
        ContributionPayment.status
    ).join(
        User, ContributionPayment.user_id == User.id
    ).filter(
        ContributionPayment.contribution_id == id,
        ContributionPayment.status == "approved"
    ).all()

    payers = [
        {"user_name": name, "amount": amount, "status": status}
        for _, name, amount, status in payers_data
    ]

    return ContributionDetailResponse(
        **{k: getattr(contribution, k) for k in ContributionResponse.model_fields.keys()},
        collected_amount=float(collected),
        percentage=percentage,
        payers=payers,
    )


@router.post("/contributions/{id}/pay")
def pay_contribution(id: int, req: ContributionPayRequest, auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    contribution = db.query(Contribution).filter(Contribution.id == id, Contribution.deleted_at.is_(None)).first()
    if not contribution:
        raise HTTPException(status_code=404, detail="Contribution not found")
    if contribution.status != "active":
        raise HTTPException(status_code=400, detail="Contribution is not active")

    existing = db.query(ContributionPayment).filter(
        ContributionPayment.contribution_id == id,
        ContributionPayment.user_id == int(auth["sub"]),
        ContributionPayment.status == "pending"
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="Payment already submitted")

    try:
        payment = create_contribution_payment(
            db=db,
            user_id=int(auth["sub"]),
            contribution_id=id,
            amount=req.amount,
            channel=req.channel,
            transaction_code=req.transaction_code,
        )
    except Exception:
        raise HTTPException(status_code=500, detail="Payment creation failed")
    return {"message": "Payment submitted for verification", "payment_id": payment.id}


@router.get("/contributions/{id}/payers")
def list_payers(id: int, auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    contribution = db.query(Contribution).options(joinedload(Contribution.payments)).filter(Contribution.id == id, Contribution.deleted_at.is_(None)).first()
    if not contribution:
        raise HTTPException(status_code=404, detail="Contribution not found")

    results = db.query(ContributionPayment).options(
        joinedload(ContributionPayment.user),
    ).filter(
        ContributionPayment.contribution_id == id
    ).order_by(ContributionPayment.created_at.desc()).all()

    return [
        {
            "user_id": cp.user_id,
            "user_name": cp.user.name if cp.user else "Unknown",
            "amount": cp.amount,
            "channel": cp.payment_channel,
            "transaction_code": cp.transaction_code,
            "status": cp.status,
            "created_at": cp.created_at,
        }
        for cp in results
    ]


@router.get("/admin/contributions")
def admin_list_contributions(
    status: Optional[str] = None,
    auth: dict = Depends(require_role("super_admin", "treasurer")),
    db: Session = Depends(get_db)
):
    q = db.query(Contribution).options(joinedload(Contribution.payments)).filter(Contribution.deleted_at.is_(None))
    if status:
        q = q.filter(Contribution.status == status)
    return q.order_by(Contribution.created_at.desc()).all()


@router.post("/admin/contributions")
def admin_create_contribution(req: ContributionCreateRequest, auth: dict = Depends(require_role("super_admin", "treasurer")), db: Session = Depends(get_db)):
    contribution = Contribution(
        title=req.title,
        description=req.description,
        type=req.type,
        target_amount=req.target_amount,
        member_amount=req.member_amount,
        deadline=req.deadline,
        visibility=req.visibility,
        created_by=int(auth["sub"]),
    )
    db.add(contribution)
    db.commit()
    db.refresh(contribution)
    return contribution


@router.put("/admin/contributions/{id}")
def admin_update_contribution(id: int, req: ContributionCreateRequest, auth: dict = Depends(require_role("super_admin", "treasurer")), db: Session = Depends(get_db)):
    contribution = db.query(Contribution).filter(Contribution.id == id, Contribution.deleted_at.is_(None)).first()
    if not contribution:
        raise HTTPException(status_code=404, detail="Contribution not found")

    contribution.title = req.title
    contribution.description = req.description
    contribution.type = req.type
    contribution.target_amount = req.target_amount
    contribution.member_amount = req.member_amount
    contribution.deadline = req.deadline
    contribution.visibility = req.visibility
    db.commit()
    db.refresh(contribution)
    return contribution


@router.get("/admin/contributions/{id}/payments")
def admin_list_payments(id: int, auth: dict = Depends(require_role("super_admin", "treasurer")), db: Session = Depends(get_db)):
    results = db.query(ContributionPayment).options(
        joinedload(ContributionPayment.user),
    ).filter(
        ContributionPayment.contribution_id == id
    ).order_by(ContributionPayment.created_at.desc()).all()

    return [
        {
            "id": cp.id,
            "user_id": cp.user_id,
            "user_name": cp.user.name if cp.user else "Unknown",
            "user_phone": cp.user.phone if cp.user else None,
            "amount": cp.amount,
            "channel": cp.payment_channel,
            "transaction_code": cp.transaction_code,
            "status": cp.status,
            "created_at": cp.created_at,
        }
        for cp in results
    ]
