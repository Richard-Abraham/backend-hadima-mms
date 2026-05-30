from datetime import datetime, date
from sqlalchemy import String, Integer, Float, Date, DateTime, Text, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from core.database import Base


class ReconciliationUpload(Base):
    __tablename__ = "reconciliation_uploads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    uploaded_by: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"))
    file_path: Mapped[str] = mapped_column(String(255))
    upload_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(50), default="processing")
    matched_count: Mapped[int] = mapped_column(Integer, default=0)
    unmatched_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.now, onupdate=datetime.now)

    uploader: Mapped["User"] = relationship("User", foreign_keys=[uploaded_by])
    matches: Mapped[list["ReconciliationMatch"]] = relationship(back_populates="upload")


class ReconciliationMatch(Base):
    __tablename__ = "reconciliation_matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    upload_id: Mapped[int] = mapped_column(Integer, ForeignKey("reconciliation_uploads.id"))
    invoice_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("invoices.id"), nullable=True)
    transaction_reference: Mapped[str] = mapped_column(String(100))
    matched_amount: Mapped[float] = mapped_column(Float)
    match_status: Mapped[str] = mapped_column(String(50), default="unmatched")
    confirmed_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sender_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    sender_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    category: Mapped[str | None] = mapped_column(String(50), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.now, onupdate=datetime.now)

    upload: Mapped["ReconciliationUpload"] = relationship(back_populates="matches")


# Import cross-module models for SQLAlchemy relationship resolution
from modules.identity.models import User  # noqa: E402, F401
from modules.billing.models import Invoice  # noqa: E402, F401
