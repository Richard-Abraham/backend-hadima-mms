import secrets
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session, joinedload
from datetime import datetime, timedelta, timezone
from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)

from core.config import Settings
from core.database import get_db
from core.security import hash_password, verify_password, create_access_token, require_auth, require_role

settings = Settings()
from modules.identity.models import User, MemberProfile, NextOfKin, Guarantor, UserStatus, UserRole
from modules.identity.schemas import (
    RegisterRequest, LoginRequest, TokenResponse, UserResponse, ProfileUpdateRequest,
    ProfileResponse, AdminUserUpdateRequest, RegistrationApprovalRequest,
    PasswordResetRequest, PasswordResetConfirm,
    GuarantorResponse, GuarantorCreateRequest, GuarantorUpdateRequest,
)
from modules.core.models import ActivityLog


def log_activity(db: Session, log_name: str, description: str, subject_type: str | None = None,
                 subject_id: int | None = None, causer_id: int | None = None,
                 causer_type: str | None = None, event: str | None = None):
    log = ActivityLog(
        log_name=log_name,
        description=description,
        subject_type=subject_type,
        subject_id=subject_id,
        causer_id=causer_id,
        causer_type=causer_type or "User",
        event=event,
        created_at=datetime.now(timezone.utc),
    )
    db.add(log)

router = APIRouter(tags=["identity"])


@router.post("/auth/register", status_code=201)
@limiter.limit("3/minute")
def register(req: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    existing = db.query(User).filter(
        (User.email == req.email) | (User.phone == req.phone)
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail="Email or phone already registered")

    try:
        user = User(
            name=req.name,
            email=req.email,
            phone=req.phone,
            password=hash_password(req.password),
            role=UserRole.MEMBER.value,
            status=UserStatus.PENDING_PAYMENT.value,
        )
        db.add(user)
        db.flush()

        db.add(MemberProfile(user_id=user.id))

        from modules.billing.service import create_joining_invoice
        invoice = create_joining_invoice(db, user)

        db.commit()
        db.refresh(user)

        from modules.communication.service import send_email, render_email_html
        if user.email:
            reg_html = render_email_html("registration_confirmed", {
                "name": user.name, "amount": f"{invoice.amount:,.2f}",
                "reference": invoice.reference, "app_url": settings.APP_URL,
            })
            send_email(user.email, "Registration Received - HADIMA Africa", reg_html)
            inv_html = render_email_html("invoice_generated", {
                "name": user.name, "type": "joining", "reference": invoice.reference,
                "amount": f"{invoice.amount:,.2f}", "due_date": invoice.due_date,
                "app_url": settings.APP_URL,
            })
            send_email(user.email, f"New Invoice: {invoice.reference}", inv_html)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Registration failed")
    return {"message": "Registration successful", "user_id": user.id}


@router.post("/auth/login", response_model=TokenResponse)
@limiter.limit("5/minute")
def login(req: LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email).first()
    if not user or not verify_password(req.password, user.password):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if user.status == UserStatus.SUSPENDED.value:
        raise HTTPException(status_code=403, detail="Account suspended")
    token = create_access_token(user.id, user.role)
    return TokenResponse(access_token=token)


@router.get("/auth/me", response_model=UserResponse)
def get_me(auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == int(auth["sub"])).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.get("/profile", response_model=ProfileResponse)
def get_profile(auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == int(auth["sub"])).first()
    profile = user.profile
    if not profile:
        profile = MemberProfile(user_id=user.id)
        db.add(profile)
        db.commit()
        db.refresh(profile)

    kin = user.next_of_kin
    return {
        "user": user,
        "national_id": profile.national_id,
        "dob": profile.dob,
        "gender": profile.gender,
        "county": profile.county,
        "ward": profile.ward,
        "address": profile.address,
        "sub_location": profile.sub_location,
        "occupation": profile.occupation,
        "employer": profile.employer,
        "photo_path": profile.photo_path,
        "profile_completion_percent": profile.profile_completion_percent,
        "kin_name": kin.full_name if kin else None,
        "kin_relationship": kin.kin_relationship if kin else None,
        "kin_phone": kin.phone if kin else None,
    }


@router.put("/profile")
def update_profile(req: ProfileUpdateRequest, auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == int(auth["sub"])).first()
    profile = user.profile
    if not profile:
        profile = MemberProfile(user_id=user.id)
        db.add(profile)

    if req.name is not None:
        user.name = req.name
    if req.email is not None:
        user.email = req.email
    if req.phone is not None:
        user.phone = req.phone

    if req.date_of_birth is not None:
        profile.dob = req.date_of_birth
    if req.gender is not None:
        profile.gender = req.gender
    if req.county is not None:
        profile.county = req.county
    if req.address is not None:
        profile.address = req.address
    if req.sub_location is not None:
        profile.sub_location = req.sub_location
    if req.occupation is not None:
        profile.occupation = req.occupation
    if req.employer is not None:
        profile.employer = req.employer
    if req.id_number is not None:
        profile.national_id = req.id_number
    if req.ward is not None:
        profile.ward = req.ward

    if req.kin_name is not None or req.kin_relationship is not None or req.kin_phone is not None:
        kin = user.next_of_kin
        if not kin:
            kin = NextOfKin(user_id=user.id)
            db.add(kin)
        if req.kin_name is not None:
            kin.full_name = req.kin_name
        if req.kin_relationship is not None:
            kin.kin_relationship = req.kin_relationship
        if req.kin_phone is not None:
            kin.phone = req.kin_phone

    if req.declaration_accepted:
        profile.declaration_accepted_at = datetime.now(timezone.utc)

    profile.profile_completion_percent = calculate_completion(profile)
    db.commit()
    db.refresh(user)
    return {"message": "Profile updated", "user": user}


@router.post("/profile/submit")
def submit_profile_for_approval(auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == int(auth["sub"])).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.status not in (UserStatus.PAYMENT_VERIFIED.value, UserStatus.PENDING_PAYMENT.value):
        raise HTTPException(status_code=400, detail="Cannot submit for approval at current status")

    user.status = UserStatus.PENDING_APPROVAL.value
    log_activity(db, "registration", f"User {user.name} submitted profile for approval",
                 "User", user.id, user.id, event="submitted_for_approval")
    db.commit()

    admin_users = db.query(User).filter(
        User.role.in_([UserRole.SUPER_ADMIN.value, UserRole.CHAIRPERSON.value])
    ).all()
    for admin in admin_users:
        from modules.communication.service import send_sms, render_sms_template
        if admin.phone:
            sms = render_sms_template("announcement", {"title": "New Registration", "body": f"{user.name} submitted their profile for approval."})
            send_sms(admin.phone, sms)
    db.commit()

    return {"message": "Profile submitted for approval"}


def calculate_completion(profile: MemberProfile) -> int:
    fields = [
        profile.national_id, profile.dob, profile.gender, profile.address,
        profile.sub_location, profile.county, profile.occupation, profile.employer,
        profile.photo_path,
    ]
    filled = sum(1 for f in fields if f)
    return int(round((filled / len(fields)) * 100))


@router.get("/admin/users")
def list_users(auth: dict = Depends(require_role(UserRole.SUPER_ADMIN.value)), db: Session = Depends(get_db)):
    users = db.query(User).options(joinedload(User.profile)).order_by(User.created_at.desc()).all()
    return users


@router.get("/admin/users/{user_id}", response_model=UserResponse)
def get_user(user_id: int, auth: dict = Depends(require_role(UserRole.SUPER_ADMIN.value)), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.put("/admin/users/{user_id}")
def update_user(user_id: int, req: AdminUserUpdateRequest, auth: dict = Depends(require_role(UserRole.SUPER_ADMIN.value)), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if req.name is not None:
        user.name = req.name
    if req.email is not None:
        user.email = req.email
    if req.phone is not None:
        user.phone = req.phone
    if req.role is not None:
        user.role = req.role
    if req.status is not None:
        user.status = req.status
    if req.member_number is not None:
        user.member_number = req.member_number
    db.commit()
    return {"message": "User updated"}


@router.get("/admin/registrations")
def list_pending_registrations(auth: dict = Depends(require_role(UserRole.SUPER_ADMIN.value, UserRole.CHAIRPERSON.value)), db: Session = Depends(get_db)):
    users = db.query(User).options(
        joinedload(User.profile),
        joinedload(User.next_of_kin),
    ).filter(User.status == UserStatus.PENDING_APPROVAL.value).order_by(User.created_at.desc()).all()
    return [{
        "id": u.id,
        "name": u.name,
        "email": u.email,
        "phone": u.phone,
        "status": u.status,
        "created_at": u.created_at.isoformat() if u.created_at else None,
        "profile": {
            "national_id": u.profile.national_id if u.profile else None,
            "county": u.profile.county if u.profile else None,
            "occupation": u.profile.occupation if u.profile else None,
            "employer": u.profile.employer if u.profile else None,
        } if u.profile else None,
        "next_of_kin": {
            "full_name": u.next_of_kin.full_name if u.next_of_kin else None,
            "relationship": u.next_of_kin.kin_relationship if u.next_of_kin else None,
            "phone": u.next_of_kin.phone if u.next_of_kin else None,
        } if u.next_of_kin else None,
    } for u in users]


@router.post("/admin/registrations/{user_id}/approve")
def approve_registration(user_id: int, auth: dict = Depends(require_role(UserRole.SUPER_ADMIN.value, UserRole.CHAIRPERSON.value)), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user or user.status != UserStatus.PENDING_APPROVAL.value:
        raise HTTPException(status_code=400, detail="Invalid registration")

    last = db.query(User).filter(User.member_number.isnot(None)).order_by(User.id.desc()).first()
    num = 1
    if last and last.member_number:
        try:
            num = int(last.member_number.split("-")[-1]) + 1
        except (ValueError, IndexError):
            pass

    user.member_number = f"HAD-{datetime.now(timezone.utc).year}-{num:05d}"
    user.status = UserStatus.ACTIVE.value
    user.approved_at = datetime.now(timezone.utc)

    from modules.communication.service import send_sms, send_email, render_sms_template, render_email_html
    sms_msg = render_sms_template("membership_approved", {"name": user.name, "member_number": user.member_number})
    if user.phone:
        send_sms(user.phone, sms_msg)
    email_html = render_email_html("membership_approved", {
        "name": user.name, "member_number": user.member_number, "app_url": settings.APP_URL,
    })
    send_email(user.email, "Welcome to HADIMA Africa!", email_html)

    db.commit()
    return {"message": "Registration approved", "member_number": user.member_number}


@router.post("/admin/registrations/{user_id}/reject")
def reject_registration(user_id: int, req: RegistrationApprovalRequest, auth: dict = Depends(require_role(UserRole.SUPER_ADMIN.value, UserRole.CHAIRPERSON.value)), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.status = UserStatus.INACTIVE.value

    from modules.communication.service import send_email, render_email_html
    if user.email:
        email_html = render_email_html("registration_rejected", {
            "name": user.name, "reason": req.reason or "No reason provided",
        })
        send_email(user.email, "HADIMA Africa Registration Update", email_html)

    db.commit()
    return {"message": "Registration rejected", "reason": req.reason}


@router.post("/admin/impersonate/{user_id}")
def impersonate(user_id: int, auth: dict = Depends(require_role(UserRole.SUPER_ADMIN.value)), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.role == UserRole.SUPER_ADMIN.value and int(auth["sub"]) == user_id:
        raise HTTPException(status_code=400, detail="Cannot impersonate yourself")
    token = create_access_token(user.id, user.role)
    log_activity(db, "auth", f"Super admin impersonated user {user.name} ({user.email})",
                 "User", user_id, int(auth["sub"]), event="impersonate")
    db.commit()
    return TokenResponse(access_token=token)


# ── Password Reset ──────────────────────────────────────


@router.post("/auth/forgot-password")
def forgot_password(req: PasswordResetRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email).first()
    if not user:
        return {"message": "If the email exists, a reset link has been sent"}
    reset_token = secrets.token_urlsafe(32)
    user.reset_token = reset_token
    user.reset_token_expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
    db.commit()
    log_activity(db, "auth", f"Password reset requested for {user.email}",
                 "User", user.id, event="password_reset_requested")
    db.commit()
    return {"message": "If the email exists, a reset link has been sent"}


@router.post("/auth/reset-password")
def reset_password(req: PasswordResetConfirm, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not user.reset_token or not user.reset_token_expires_at:
        raise HTTPException(status_code=400, detail="No reset requested")
    if user.reset_token != req.token:
        raise HTTPException(status_code=400, detail="Invalid token")
    if datetime.now(timezone.utc) > user.reset_token_expires_at:
        raise HTTPException(status_code=400, detail="Token expired")
    user.password = hash_password(req.password)
    user.reset_token = None
    user.reset_token_expires_at = None
    db.commit()
    log_activity(db, "auth", f"Password reset completed for {user.email}",
                 "User", user.id, event="password_reset_completed")
    db.commit()
    return {"message": "Password reset successful"}


# ── Guarantors ──────────────────────────────────────────


@router.get("/guarantors", response_model=list[GuarantorResponse])
def list_guarantors(auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == int(auth["sub"])).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    guarantors = db.query(Guarantor).filter(Guarantor.user_id == user.id).all()
    return guarantors


@router.post("/guarantors", response_model=GuarantorResponse, status_code=201)
def create_guarantor(req: GuarantorCreateRequest, auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == int(auth["sub"])).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    guarantor = Guarantor(
        user_id=user.id,
        full_name=req.full_name,
        phone=req.phone,
        email=req.email,
        guarantor_relationship=req.relationship,
    )
    db.add(guarantor)
    db.commit()
    db.refresh(guarantor)
    return guarantor


@router.put("/guarantors/{guarantor_id}", response_model=GuarantorResponse)
def update_guarantor(guarantor_id: int, req: GuarantorUpdateRequest,
                     auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    guarantor = db.query(Guarantor).filter(Guarantor.id == guarantor_id).first()
    if not guarantor:
        raise HTTPException(status_code=404, detail="Guarantor not found")
    if guarantor.user_id != int(auth["sub"]):
        raise HTTPException(status_code=403, detail="Not your guarantor")
    if req.full_name is not None:
        guarantor.full_name = req.full_name
    if req.phone is not None:
        guarantor.phone = req.phone
    if req.email is not None:
        guarantor.email = req.email
    if req.relationship is not None:
        guarantor.guarantor_relationship = req.relationship
    db.commit()
    db.refresh(guarantor)
    return guarantor


@router.delete("/guarantors/{guarantor_id}", status_code=204)
def delete_guarantor(guarantor_id: int, auth: dict = Depends(require_auth), db: Session = Depends(get_db)):
    guarantor = db.query(Guarantor).filter(Guarantor.id == guarantor_id).first()
    if not guarantor:
        raise HTTPException(status_code=404, detail="Guarantor not found")
    if guarantor.user_id != int(auth["sub"]):
        raise HTTPException(status_code=403, detail="Not your guarantor")
    db.delete(guarantor)
    db.commit()
