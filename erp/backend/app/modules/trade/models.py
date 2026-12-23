import datetime as dt
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ...kernel.db import Base, Timestamps, Versioned
from ...kernel.models import Json


class Contract(Base, Timestamps, Versioned):
    __tablename__ = 'trd_contract'
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    kind: Mapped[str] = mapped_column(String(12))
    partner_id: Mapped[int] = mapped_column(Integer)
    partner_name: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(200))
    currency_code: Mapped[str] = mapped_column(String(3))
    payment_terms_days: Mapped[int] = mapped_column(Integer)
    terms: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[dt.date | None] = mapped_column(Date)
    end_date: Mapped[dt.date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    reject_reason: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Sale(Base, Timestamps, Versioned):
    __tablename__ = 'trd_sale'
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    kind: Mapped[str] = mapped_column(String(10))
    partner_id: Mapped[int] = mapped_column(Integer)
    partner_name: Mapped[str] = mapped_column(String(200))
    currency_code: Mapped[str] = mapped_column(String(3))
    currency_decimals: Mapped[int] = mapped_column(Integer, default=2)
    location_id: Mapped[int] = mapped_column(Integer)
    contract_id: Mapped[int | None] = mapped_column(ForeignKey('trd_contract.id'))
    contract_terms: Mapped[dict | None] = mapped_column(Json)
    customer_reference: Mapped[str | None] = mapped_column(String(80))
    payment_terms_days: Mapped[int] = mapped_column(Integer)
    delivery_date: Mapped[dt.date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    reject_reason: Mapped[str | None] = mapped_column(Text)
    net_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), default=0)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), default=0)
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), default=0)
    converted_to_id: Mapped[int | None] = mapped_column(ForeignKey('trd_sale.id'), unique=True)
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class SaleLine(Base):
    __tablename__ = 'trd_sale_line'
    __table_args__ = (CheckConstraint('qty > 0 AND delivered_qty >= 0 AND returned_qty >= 0 AND cancelled_qty >= 0 AND return_closed_qty >= 0', name='quantities_valid'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey('trd_sale.id', ondelete='CASCADE'), index=True)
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
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(8, 4), default=0)
    net_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    delivered_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    returned_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    cancelled_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    return_closed_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)


class Delivery(Base, Timestamps, Versioned):
    __tablename__ = 'trd_delivery'
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey('trd_sale.id'), index=True)
    location_id: Mapped[int] = mapped_column(Integer)
    posted_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default='done')
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class DeliveryLine(Base):
    __tablename__ = 'trd_delivery_line'
    id: Mapped[int] = mapped_column(primary_key=True)
    delivery_id: Mapped[int] = mapped_column(ForeignKey('trd_delivery.id'), index=True)
    order_line_id: Mapped[int] = mapped_column(ForeignKey('trd_sale_line.id'))
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    returned_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    move_ids: Mapped[list] = mapped_column(Json, default=list)
    lot_code: Mapped[str | None] = mapped_column(String(60))
    net_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))


class SalesReturn(Base, Timestamps):
    __tablename__ = 'trd_return'
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    delivery_id: Mapped[int] = mapped_column(ForeignKey('trd_delivery.id'))
    disposition: Mapped[str] = mapped_column(String(10))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default='done')
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class ReturnLine(Base):
    __tablename__ = 'trd_return_line'
    id: Mapped[int] = mapped_column(primary_key=True)
    return_id: Mapped[int] = mapped_column(ForeignKey('trd_return.id'))
    delivery_line_id: Mapped[int] = mapped_column(ForeignKey('trd_delivery_line.id'))
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    move_ids: Mapped[list] = mapped_column(Json, default=list)
    net_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
