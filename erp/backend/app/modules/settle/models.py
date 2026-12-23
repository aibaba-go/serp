import datetime as dt
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...kernel.db import Base, Timestamps, Versioned
from ...kernel.models import Json


class Source(Base, Timestamps):
    __tablename__ = 'stl_source'
    __table_args__ = (UniqueConstraint('source_type', 'source_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int | None] = mapped_column(Integer, unique=True)
    source_type: Mapped[str] = mapped_column(String(80))
    source_id: Mapped[int] = mapped_column(Integer)
    number: Mapped[str] = mapped_column(String(40))
    side: Mapped[str] = mapped_column(String(2))
    partner_id: Mapped[int] = mapped_column(Integer)
    partner_name: Mapped[str] = mapped_column(String(200))
    currency_code: Mapped[str] = mapped_column(String(3))
    currency_decimals: Mapped[int] = mapped_column(Integer)
    posted_date: Mapped[dt.date] = mapped_column(Date)
    due_date: Mapped[dt.date] = mapped_column(Date)
    net_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    snapshot: Mapped[dict] = mapped_column(Json)
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class SourceLine(Base):
    __tablename__ = 'stl_source_line'
    __table_args__ = (UniqueConstraint('source_id', 'origin_line_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey('stl_source.id'))
    origin_line_id: Mapped[int] = mapped_column(Integer)
    order_type: Mapped[str] = mapped_column(String(80))
    order_id: Mapped[int] = mapped_column(Integer)
    order_line_id: Mapped[int] = mapped_column(Integer)
    product_id: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(400))
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    net_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))


class Settlement(Base, Timestamps, Versioned):
    __tablename__ = 'stl_settlement'
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    side: Mapped[str] = mapped_column(String(2))
    partner_id: Mapped[int] = mapped_column(Integer)
    partner_name: Mapped[str] = mapped_column(String(200))
    currency_code: Mapped[str] = mapped_column(String(3))
    currency_decimals: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    source_kind: Mapped[str] = mapped_column(String(20), default='business')
    original_id: Mapped[int | None] = mapped_column(ForeignKey('stl_settlement.id'))
    due_date: Mapped[dt.date] = mapped_column(Date)
    confirmed_date: Mapped[dt.date | None] = mapped_column(Date)
    invoice_number: Mapped[str | None] = mapped_column(String(80))
    invoice_date: Mapped[dt.date | None] = mapped_column(Date)
    invoice_status: Mapped[str] = mapped_column(String(20), default='not_received')
    note: Mapped[str | None] = mapped_column(Text)
    reject_reason: Mapped[str | None] = mapped_column(Text)
    net_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    variance_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), default=0)
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class SettlementLine(Base):
    __tablename__ = 'stl_settlement_line'
    id: Mapped[int] = mapped_column(primary_key=True)
    settlement_id: Mapped[int] = mapped_column(ForeignKey('stl_settlement.id'), index=True)
    source_line_id: Mapped[int] = mapped_column(ForeignKey('stl_source_line.id'), index=True)
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    net_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))


class Debt(Base, Timestamps):
    __tablename__ = 'stl_debt'
    __table_args__ = (CheckConstraint('amount > 0', name='positive_amount'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    settlement_id: Mapped[int] = mapped_column(ForeignKey('stl_settlement.id'), unique=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    side: Mapped[str] = mapped_column(String(2))
    kind: Mapped[str] = mapped_column(String(10))
    partner_id: Mapped[int] = mapped_column(Integer)
    partner_name: Mapped[str] = mapped_column(String(200))
    currency_code: Mapped[str] = mapped_column(String(3))
    currency_decimals: Mapped[int] = mapped_column(Integer)
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    confirmed_date: Mapped[dt.date] = mapped_column(Date)
    due_date: Mapped[dt.date] = mapped_column(Date)
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Payment(Base, Timestamps):
    __tablename__ = 'stl_payment'
    __table_args__ = (UniqueConstraint('side', 'partner_id', 'reference'), CheckConstraint('amount > 0', name='positive_amount'))
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    side: Mapped[str] = mapped_column(String(2))
    kind: Mapped[str] = mapped_column(String(20))
    partner_id: Mapped[int] = mapped_column(Integer)
    partner_name: Mapped[str] = mapped_column(String(200))
    currency_code: Mapped[str] = mapped_column(String(3))
    currency_decimals: Mapped[int] = mapped_column(Integer)
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    reference: Mapped[str] = mapped_column(String(80))
    paid_date: Mapped[dt.date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(Text)
    refund_of_id: Mapped[int | None] = mapped_column(ForeignKey('stl_payment.id'), index=True)
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Allocation(Base, Timestamps):
    __tablename__ = 'stl_allocation'
    __table_args__ = (CheckConstraint('amount > 0', name='positive_amount'),
        CheckConstraint('(payment_id IS NOT NULL AND credit_id IS NULL) OR (payment_id IS NULL AND credit_id IS NOT NULL)', name='one_resource'))
    id: Mapped[int] = mapped_column(primary_key=True)
    debt_id: Mapped[int] = mapped_column(ForeignKey('stl_debt.id'), index=True)
    payment_id: Mapped[int | None] = mapped_column(ForeignKey('stl_payment.id'), index=True)
    credit_id: Mapped[int | None] = mapped_column(ForeignKey('stl_debt.id'), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    allocated_date: Mapped[dt.date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(Text)
    user_id: Mapped[int] = mapped_column(Integer)


class AllocationReversal(Base, Timestamps):
    __tablename__ = 'stl_allocation_reversal'
    id: Mapped[int] = mapped_column(primary_key=True)
    allocation_id: Mapped[int] = mapped_column(ForeignKey('stl_allocation.id'), unique=True)
    reversed_date: Mapped[dt.date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(Text)
    user_id: Mapped[int] = mapped_column(Integer)
