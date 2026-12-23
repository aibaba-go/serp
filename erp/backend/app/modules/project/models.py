import datetime as dt
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ...kernel.db import Base, Timestamps, Versioned
from ...kernel.models import Json


class Project(Base, Timestamps, Versioned):
    __tablename__ = 'project_agreement'
    __table_args__ = (CheckConstraint("status IN ('draft','pending','active','rejected')", name='status_valid'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    boq_revision_id: Mapped[int] = mapped_column(ForeignKey('boq_revision.id'))
    contract_id: Mapped[int] = mapped_column(ForeignKey('trd_contract.id'))
    scope: Mapped[dict] = mapped_column(Json)
    contract: Mapped[dict] = mapped_column(Json)
    tasks: Mapped[list] = mapped_column(Json)
    retention_percent: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    advance_recovery_percent: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    advance_cap_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    status: Mapped[str] = mapped_column(String(20), default='draft')
    note: Mapped[str | None] = mapped_column(Text)
    reject_reason: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[int] = mapped_column()
    department_id: Mapped[int | None] = mapped_column()


class Measurement(Base, Timestamps, Versioned):
    __tablename__ = 'project_measurement'
    __table_args__ = (CheckConstraint("status IN ('draft','pending','approved','rejected')", name='status_valid'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    project_id: Mapped[int] = mapped_column(ForeignKey('project_agreement.id'), index=True)
    correction_of_id: Mapped[int | None] = mapped_column(ForeignKey('project_measurement.id'), index=True)
    period: Mapped[str] = mapped_column(String(7))
    location: Mapped[str] = mapped_column(String(200))
    reason: Mapped[str] = mapped_column(Text)
    lines: Mapped[list] = mapped_column(Json)
    deduction_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), default=0)
    basis: Mapped[dict | None] = mapped_column(Json)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    review_reason: Mapped[str | None] = mapped_column(Text)
    approved_by: Mapped[int | None] = mapped_column()
    approved_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    owner_id: Mapped[int] = mapped_column()
    department_id: Mapped[int | None] = mapped_column()
