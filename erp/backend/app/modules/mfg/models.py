import datetime as dt
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...kernel.db import Base, Timestamps, Versioned
from ...kernel.models import Json


class Order(Base, Timestamps, Versioned):
    __tablename__ = 'mfg_order'
    __table_args__ = (CheckConstraint('qty > 0 AND completed_qty >= 0 AND completed_qty <= qty AND batches > 0', name='quantities_valid'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(60), unique=True)
    product_id: Mapped[int] = mapped_column(Integer, index=True)
    bom_revision_id: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(Json)
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    completed_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    batches: Mapped[int] = mapped_column(Integer)
    location_id: Mapped[int] = mapped_column(Integer)
    start_date: Mapped[dt.date] = mapped_column(Date)
    due_date: Mapped[dt.date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    plan_suggestion_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    note: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[int] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Material(Base):
    __tablename__ = 'mfg_material'
    __table_args__ = (UniqueConstraint('order_id', 'key'), CheckConstraint('planned_qty > 0', name='quantity_positive'))
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('mfg_order.id'), index=True)
    key: Mapped[str] = mapped_column(String(60))
    product_id: Mapped[int] = mapped_column(Integer)
    product: Mapped[dict] = mapped_column(Json)
    planned_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))


class Movement(Base, Timestamps):
    __tablename__ = 'mfg_movement'
    __table_args__ = (CheckConstraint('qty > 0 AND value >= 0', name='quantities_valid'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('mfg_order.id'), index=True)
    material_id: Mapped[int] = mapped_column(ForeignKey('mfg_material.id'))
    kind: Mapped[str] = mapped_column(String(12))
    issue_id: Mapped[int | None] = mapped_column(ForeignKey('mfg_movement.id'))
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    value: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    stock_move_id: Mapped[int] = mapped_column(Integer, unique=True)
    lot_code: Mapped[str | None] = mapped_column(String(100))
    supplemental: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[int] = mapped_column(Integer)


class Receipt(Base, Timestamps):
    __tablename__ = 'mfg_receipt'
    __table_args__ = (CheckConstraint('qty > 0 AND material_value >= 0', name='quantities_valid'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('mfg_order.id'), index=True)
    number: Mapped[str] = mapped_column(String(60), unique=True)
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    material_value: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    stock_value: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    stock_move_id: Mapped[int] = mapped_column(Integer, unique=True)
    lot_code: Mapped[str | None] = mapped_column(String(100))
    user_id: Mapped[int] = mapped_column(Integer)


class Allocation(Base):
    __tablename__ = 'mfg_allocation'
    __table_args__ = (UniqueConstraint('receipt_id', 'issue_id'), CheckConstraint('qty > 0 AND value >= 0', name='quantities_valid'))
    id: Mapped[int] = mapped_column(primary_key=True)
    receipt_id: Mapped[int] = mapped_column(ForeignKey('mfg_receipt.id'))
    issue_id: Mapped[int] = mapped_column(ForeignKey('mfg_movement.id'))
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    value: Mapped[Decimal] = mapped_column(Numeric(20, 6))
