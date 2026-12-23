import datetime as dt
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ...kernel.db import Base, Timestamps, Versioned
from ...kernel.models import Json


class Order(Base, Timestamps, Versioned):
    __tablename__ = 'pur_order'
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    partner_id: Mapped[int] = mapped_column(Integer)
    partner_name: Mapped[str] = mapped_column(String(200))
    currency_code: Mapped[str] = mapped_column(String(3))
    currency_decimals: Mapped[int] = mapped_column(Integer)
    exchange_rate: Mapped[Decimal] = mapped_column(Numeric(20, 10))
    contract_id: Mapped[int | None] = mapped_column(Integer)
    contract_terms: Mapped[dict | None] = mapped_column(Json)
    payment_terms_days: Mapped[int] = mapped_column(Integer)
    requested_date: Mapped[dt.date | None] = mapped_column(Date)
    supplier_reference: Mapped[str | None] = mapped_column(String(80))
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    reject_reason: Mapped[str | None] = mapped_column(Text)
    net_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), default=0)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), default=0)
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), default=0)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class OrderLine(Base):
    __tablename__ = 'pur_order_line'
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('pur_order.id', ondelete='CASCADE'), index=True)
    product_id: Mapped[int] = mapped_column(Integer)
    product_code: Mapped[str] = mapped_column(String(60))
    product_name: Mapped[str] = mapped_column(String(200))
    spec: Mapped[str | None] = mapped_column(String(400))
    product_kind: Mapped[str] = mapped_column(String(20))
    uom_code: Mapped[str] = mapped_column(String(20))
    uom_decimals: Mapped[int] = mapped_column(Integer)
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    tax_id: Mapped[int | None] = mapped_column(Integer)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    net_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    received_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    returned_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    closed_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    supplier_confirmed_date: Mapped[dt.date | None] = mapped_column(Date)


class Receipt(Base, Timestamps, Versioned):
    __tablename__ = 'pur_receipt'
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('pur_order.id'), index=True)
    location_id: Mapped[int] = mapped_column(Integer)
    posted_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default='done')
    note: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class ReceiptLine(Base):
    __tablename__ = 'pur_receipt_line'
    id: Mapped[int] = mapped_column(primary_key=True)
    receipt_id: Mapped[int] = mapped_column(ForeignKey('pur_receipt.id'), index=True)
    order_line_id: Mapped[int] = mapped_column(ForeignKey('pur_order_line.id'))
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    returned_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    lot_code: Mapped[str | None] = mapped_column(String(60))
    move_id: Mapped[int | None] = mapped_column(Integer)
    net_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))


class PurchaseReturn(Base, Timestamps):
    __tablename__ = 'pur_return'
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    receipt_id: Mapped[int] = mapped_column(ForeignKey('pur_receipt.id'))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default='done')
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class ReturnLine(Base):
    __tablename__ = 'pur_return_line'
    id: Mapped[int] = mapped_column(primary_key=True)
    return_id: Mapped[int] = mapped_column(ForeignKey('pur_return.id'))
    receipt_line_id: Mapped[int] = mapped_column(ForeignKey('pur_receipt_line.id'))
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    move_id: Mapped[int | None] = mapped_column(Integer)
    net_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))


class Revision(Base):
    __tablename__ = 'pur_revision'
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('pur_order.id'))
    revision: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(Json)
    reason: Mapped[str] = mapped_column(Text)
    user_id: Mapped[int] = mapped_column(Integer)
