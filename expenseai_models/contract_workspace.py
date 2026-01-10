"""Contract workspace model for managing contractor agreements and invoices."""
from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Date, DateTime, Index, Integer, JSON, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from expenseai_ext.db import db

if TYPE_CHECKING:  # pragma: no cover - hints only
    from expenseai_models.invoice import Invoice
    from expenseai_models.organization import Organization
    from expenseai_models.user import User


class ContractWorkspace(db.Model):
    """Represents a contract-bound workspace that groups invoices."""

    __tablename__ = "contract_workspaces"
    __table_args__ = (Index("ix_contract_workspaces_org_name", "organization_id", "name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    organization_id: Mapped[int] = mapped_column(Integer, db.ForeignKey("organizations.id"), index=True, nullable=False)
    created_by_user_id: Mapped[int | None] = mapped_column(Integer, db.ForeignKey("users.id"), index=True, nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    contractor_name: Mapped[str] = mapped_column(String(255), nullable=False)
    contractor_gst: Mapped[str | None] = mapped_column(String(64), nullable=True)
    contractor_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    contractor_phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    contractor_user_id: Mapped[int | None] = mapped_column(Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    quotation_amount: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    payment_duration_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payment_cycle: Mapped[str | None] = mapped_column(String(64), nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    contract_scope: Mapped[str | None] = mapped_column(Text, nullable=True)
    items: Mapped[dict | list | None] = mapped_column(JSON, nullable=True)
    payment_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    payment_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    payment_confirmed_by_id: Mapped[int | None] = mapped_column(Integer, db.ForeignKey("users.id"), index=True, nullable=True)
    last_payment_reminder_days_left: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_payment_reminder_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    final_vendor_notice_sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    organization: Mapped["Organization | None"] = relationship("Organization", back_populates="contract_workspaces")
    created_by_user: Mapped["User | None"] = relationship(
        "User",
        foreign_keys="ContractWorkspace.created_by_user_id",
    )
    contractor_user: Mapped["User | None"] = relationship(
        "User",
        back_populates="contract_workspaces",
        foreign_keys="ContractWorkspace.contractor_user_id",
    )
    payment_confirmer: Mapped["User | None"] = relationship(
        "User",
        foreign_keys="ContractWorkspace.payment_confirmed_by_id",
    )
    invoices: Mapped[list["Invoice"]] = relationship(
        "Invoice",
        back_populates="workspace",
        order_by="Invoice.created_at.desc()",
    )

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-serializable representation for APIs."""
        return {
            "id": self.id,
            "name": self.name,
            "contractor_name": self.contractor_name,
            "contractor_gst": self.contractor_gst,
            "contractor_email": self.contractor_email,
            "contractor_phone": self.contractor_phone,
            "contractor_user_id": self.contractor_user_id,
            "quotation_amount": float(self.quotation_amount) if self.quotation_amount is not None else None,
            "payment_duration_days": self.payment_duration_days,
            "payment_cycle": self.payment_cycle,
            "start_date": self.start_date.isoformat() if self.start_date else None,
            "end_date": self.end_date.isoformat() if self.end_date else None,
            "contract_scope": self.contract_scope,
            "items": self.items,
            "payment_confirmed": self.payment_confirmed,
            "payment_confirmed_at": self.payment_confirmed_at.isoformat() + "Z" if self.payment_confirmed_at else None,
            "payment_confirmed_by_id": self.payment_confirmed_by_id,
            "last_payment_reminder_days_left": self.last_payment_reminder_days_left,
            "last_payment_reminder_at": self.last_payment_reminder_at.isoformat() + "Z" if self.last_payment_reminder_at else None,
            "final_vendor_notice_sent_at": self.final_vendor_notice_sent_at.isoformat() + "Z" if self.final_vendor_notice_sent_at else None,
            "created_by_user_id": self.created_by_user_id,
            "created_at": self.created_at.isoformat() + "Z" if self.created_at else None,
            "updated_at": self.updated_at.isoformat() + "Z" if self.updated_at else None,
        }

    def build_prompt_context(self) -> str:
        """Construct a concise context string for Gemini prompts."""
        parts: list[str] = [f"Contractor: {self.contractor_name}"]
        if self.contractor_gst:
            parts.append(f"GST: {self.contractor_gst}")
        if self.quotation_amount is not None:
            parts.append(f"Quotation amount: {float(self.quotation_amount):.2f}")
        if self.payment_duration_days is not None:
            parts.append(f"Payment due: {self.payment_duration_days} day(s) from invoice")
        if self.payment_cycle:
            parts.append(f"Payment cycle: {self.payment_cycle}")
        if self.start_date or self.end_date:
            window = f"{self.start_date.isoformat() if self.start_date else 'unspecified'} to {self.end_date.isoformat() if self.end_date else 'unspecified'}"
            parts.append(f"Contract window: {window}")
        if self.items:
            if isinstance(self.items, dict):
                item_text = ", ".join(f"{k}: {v}" for k, v in self.items.items())
            elif isinstance(self.items, list):
                item_text = ", ".join(str(item) for item in self.items)
            else:
                item_text = str(self.items)
            if item_text:
                parts.append(f"Items expected: {item_text}")
        if self.contract_scope:
            parts.append(f"Scope: {self.contract_scope}")
        return " | ".join(parts)
