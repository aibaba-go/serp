import datetime as dt
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from ...kernel.db import Base, Timestamps, Versioned
from ...kernel.models import Json


class Task(Base, Timestamps, Versioned):
    __tablename__ = 'sub_task'
    __table_args__ = (CheckConstraint('qty > 0 AND completed_qty >= 0 AND completed_qty <= qty', name='output_balance'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    partner_id: Mapped[int] = mapped_column(Integer)
    partner_name: Mapped[str] = mapped_column(String(200))
    product_id: Mapped[int] = mapped_column(Integer)
    product: Mapped[dict] = mapped_column(Json)
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    completed_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    location_id: Mapped[int] = mapped_column(Integer)
    custody_location_id: Mapped[int] = mapped_column(Integer)
    due_date: Mapped[dt.date] = mapped_column(Date)
    purchase_order_id: Mapped[int] = mapped_column(Integer, index=True)
    purchase_order_line_id: Mapped[int] = mapped_column(Integer, index=True)
    service_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    fee_basis: Mapped[dict] = mapped_column(Json)
    reference: Mapped[str] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    reason: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Material(Base):
    __tablename__ = 'sub_material'
    __table_args__ = (UniqueConstraint('task_id', 'product_id'), CheckConstraint('qty > 0', name='qty_positive'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey('sub_task.id'), index=True)
    product_id: Mapped[int] = mapped_column(Integer)
    product: Mapped[dict] = mapped_column(Json)
    ownership: Mapped[str] = mapped_column(String(20))
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))


class Movement(Base):
    __tablename__ = 'sub_movement'
    __table_args__ = (CheckConstraint('qty > 0', name='qty_positive'), UniqueConstraint('stock_move_id'))
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey('sub_task.id'), index=True)
    material_id: Mapped[int] = mapped_column(ForeignKey('sub_material.id'))
    kind: Mapped[str] = mapped_column(String(20))
    send_id: Mapped[int | None] = mapped_column(ForeignKey('sub_movement.id'))
    receipt_number: Mapped[str | None] = mapped_column(String(40), index=True)
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    value: Mapped[Decimal] = mapped_column(Numeric(24, 6), default=0)
    stock_move_id: Mapped[int | None] = mapped_column(Integer)
    lot_code: Mapped[str | None] = mapped_column(String(60))
    reason: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Receipt(Base):
    __tablename__ = 'sub_receipt'
    __table_args__ = (UniqueConstraint('stock_move_id'), UniqueConstraint('purchase_receipt_line_id'), CheckConstraint('qty > 0 AND service_qty > 0', name='qty_positive'))
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey('sub_task.id'), index=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    service_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    material_value: Mapped[Decimal] = mapped_column(Numeric(24, 6), default=0)
    fee_value: Mapped[Decimal] = mapped_column(Numeric(24, 6), default=0)
    stock_value: Mapped[Decimal] = mapped_column(Numeric(24, 6), default=0)
    fee: Mapped[dict] = mapped_column(Json)
    stock_move_id: Mapped[int | None] = mapped_column(Integer)
    purchase_receipt_id: Mapped[int | None] = mapped_column(Integer)
    purchase_receipt_line_id: Mapped[int | None] = mapped_column(Integer)
    lot_code: Mapped[str | None] = mapped_column(String(60))
    reason: Mapped[str] = mapped_column(Text)
    user_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
