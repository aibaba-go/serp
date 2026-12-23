from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ...kernel.db import Base, Timestamps, Versioned
from ...kernel.models import Json


class Standard(Base, Timestamps, Versioned):
    __tablename__ = 'qlt_standard'
    __table_args__ = (CheckConstraint("status IN ('draft','published')", name='status_valid'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    checks: Mapped[list] = mapped_column(Json)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    reason: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[int] = mapped_column()
    department_id: Mapped[int | None] = mapped_column()


class Inspection(Base, Timestamps, Versioned):
    __tablename__ = 'qlt_inspection'
    __table_args__ = (CheckConstraint("status IN ('draft','pending','approved','rejected')", name='status_valid'),
        CheckConstraint('qty > 0', name='qty_positive'))
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    standard_id: Mapped[int] = mapped_column(ForeignKey('qlt_standard.id'))
    standard: Mapped[dict] = mapped_column(Json)
    source_move_id: Mapped[int | None] = mapped_column(index=True)
    source: Mapped[dict] = mapped_column(Json)
    product_id: Mapped[int] = mapped_column(index=True)
    location_id: Mapped[int | None] = mapped_column(index=True)
    lot_id: Mapped[int | None] = mapped_column()
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    checks: Mapped[list] = mapped_column(Json)
    result: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default='draft')
    reason: Mapped[str] = mapped_column(Text)
    review_reason: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[int] = mapped_column()
    department_id: Mapped[int | None] = mapped_column()


class Disposition(Base, Timestamps, Versioned):
    __tablename__ = 'qlt_disposition'
    __table_args__ = (CheckConstraint("status IN ('draft','pending','approved','rejected')", name='status_valid'),
        CheckConstraint("kind IN ('release','concession','return','scrap','rework')", name='kind_valid'),
        CheckConstraint('qty > 0', name='qty_positive'))
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    inspection_id: Mapped[int] = mapped_column(ForeignKey('qlt_inspection.id'), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    reject_reason: Mapped[str | None] = mapped_column(Text)
    move_id: Mapped[int | None] = mapped_column()
    to_location_id: Mapped[int | None] = mapped_column()
    owner_id: Mapped[int] = mapped_column()
    department_id: Mapped[int | None] = mapped_column()
