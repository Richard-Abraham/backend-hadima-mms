from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, EmailStr, Field, field_validator
import re


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    email: str = Field(..., max_length=255)
    phone: str = Field(..., max_length=20)
    password: str = Field(..., min_length=8)

    @field_validator("phone")
    @classmethod
    def standardize_phone(cls, v: str) -> str:
        v = re.sub(r"^0", "+254", v)
        v = re.sub(r"^254", "+254", v)
        if not re.match(r"^\+254[17]\d{8}$", v):
            raise ValueError("Must be a valid Kenyan mobile number")
        return v

    @field_validator("password")
    @classmethod
    def strong_password(cls, v: str) -> str:
        if not re.search(r"[A-Z]", v):
            raise ValueError("Password must contain at least one uppercase letter")
        if not re.search(r"[a-z]", v):
            raise ValueError("Password must contain at least one lowercase letter")
        if not re.search(r"\d", v):
            raise ValueError("Password must contain at least one number")
        if not re.search(r"[!@#$%^&*(),.?\":{}|<>_\-+]", v):
            raise ValueError("Password must contain at least one symbol")
        return v


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    id: int
    name: str
    email: str
    phone: str
    role: str
    status: str
    member_number: Optional[str] = None
    approved_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ProfileUpdateRequest(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    date_of_birth: Optional[date] = None
    gender: Optional[str] = None
    county: Optional[str] = None
    address: Optional[str] = None
    sub_location: Optional[str] = None
    ward: Optional[str] = None
    occupation: Optional[str] = None
    employer: Optional[str] = None
    id_number: Optional[str] = None
    kin_name: Optional[str] = None
    kin_relationship: Optional[str] = None
    kin_phone: Optional[str] = None
    declaration_accepted: Optional[bool] = None

    @field_validator("phone")
    @classmethod
    def standardize_phone(cls, v: Optional[str]) -> Optional[str]:
        if v:
            v = re.sub(r"^0", "+254", v)
            if not re.match(r"^\+254[17]\d{8}$", v):
                raise ValueError("Must be a valid Kenyan mobile number")
        return v


class ProfileResponse(BaseModel):
    user: UserResponse
    national_id: Optional[str] = None
    dob: Optional[date] = None
    gender: Optional[str] = None
    county: Optional[str] = None
    ward: Optional[str] = None
    address: Optional[str] = None
    sub_location: Optional[str] = None
    occupation: Optional[str] = None
    employer: Optional[str] = None
    photo_path: Optional[str] = None
    profile_completion_percent: int = 0
    kin_name: Optional[str] = None
    kin_relationship: Optional[str] = None
    kin_phone: Optional[str] = None

    model_config = {"from_attributes": True}


class AdminUserUpdateRequest(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    role: Optional[str] = None
    status: Optional[str] = None
    member_number: Optional[str] = None


class RegistrationApprovalRequest(BaseModel):
    action: str = Field(..., pattern="^(approve|reject)$")
    reason: Optional[str] = None


class PasswordResetRequest(BaseModel):
    email: str


class PasswordResetConfirm(BaseModel):
    email: str
    token: Optional[str] = None
    password: str = Field(..., min_length=8)

    @field_validator("password")
    @classmethod
    def strong_password(cls, v: str) -> str:
        if not re.search(r"[A-Z]", v):
            raise ValueError("Password must contain at least one uppercase letter")
        if not re.search(r"[a-z]", v):
            raise ValueError("Password must contain at least one lowercase letter")
        if not re.search(r"\d", v):
            raise ValueError("Password must contain at least one number")
        return v


class GuarantorResponse(BaseModel):
    id: int
    user_id: int
    full_name: str
    phone: str
    email: Optional[str] = None
    relationship: str
    created_at: datetime

    model_config = {"from_attributes": True}


class GuarantorCreateRequest(BaseModel):
    full_name: str
    phone: str
    email: Optional[str] = None
    relationship: str


class GuarantorUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    relationship: Optional[str] = None
