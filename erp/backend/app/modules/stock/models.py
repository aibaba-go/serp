import datetime as dt
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from ...kernel.db import Base, Timestamps, Versioned

STOCKED = ('internal', 'quality', 'transit')
VIRTUAL = ('supplier', 'customer', 'adjustment', 'scrap', 'production', 'subcontract')


class Warehouse(Base, Versioned):
    __tablename__ = 'stk_warehouse'
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    address: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Location(Base, Versioned):
    __tablename__ = 'stk_location'
    id: Mapped[int] = mapped_column(primary_key=True)
    warehouse_id: Mapped[int | None] = mapped_column(ForeignKey('stk_warehouse.id'))
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20))
    usable: Mapped[bool] = mapped_column(Boolean, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Lot(Base):
    __tablename__ = 'stk_lot'
    __table_args__ = (UniqueConstraint('product_id', 'code'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(Integer, index=True)
    code: Mapped[str] = mapped_column(String(60))
    expiry_date: Mapped[dt.date | None] = mapped_column(Date)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Quant(Base):
    __tablename__ = 'stk_quant'
    __table_args__ = (UniqueConstraint('product_id', 'location_id', 'lot_key'), CheckConstraint('qty >= 0', name='qty_non_negative'))
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(Integer, index=True)
    location_id: Mapped[int] = mapped_column(ForeignKey('stk_location.id'))
    lot_id: Mapped[int | None] = mapped_column(ForeignKey('stk_lot.id'))
    lot_key: Mapped[int] = mapped_column(Integer, default=0)
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)


class Valuation(Base):
    """One row per product: serialisation point for every stock mutation and company-wide moving average."""
    __tablename__ = 'stk_valuation'
    __table_args__ = (CheckConstraint('qty >= 0', name='qty_non_negative'),)
    product_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    value: Mapped[Decimal] = mapped_column(Numeric(24, 6), default=0)
    avg_cost: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Move(Base):
    __tablename__ = 'stk_move'
    __table_args__ = (Index('ix_stk_move_origin', 'origin_module', 'origin_type', 'origin_id'), CheckConstraint('qty > 0', name='qty_positive'))
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    posted_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    product_id: Mapped[int] = mapped_column(Integer, index=True)
    lot_id: Mapped[int | None] = mapped_column(ForeignKey('stk_lot.id'))
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    from_location_id: Mapped[int] = mapped_column(ForeignKey('stk_location.id'))
    to_location_id: Mapped[int] = mapped_column(ForeignKey('stk_location.id'))
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    value: Mapped[Decimal] = mapped_column(Numeric(24, 6), default=0)
    valuation: Mapped[str] = mapped_column(String(10))
    origin_module: Mapped[str] = mapped_column(String(40))
    origin_type: Mapped[str] = mapped_column(String(60))
    origin_id: Mapped[int | None] = mapped_column(Integer)
    origin_line_id: Mapped[int | None] = mapped_column(Integer)
    reference: Mapped[str | None] = mapped_column(String(80))
    reversal_of_id: Mapped[int | None] = mapped_column(ForeignKey('stk_move.id'), unique=True)
    note: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[int | None] = mapped_column(Integer)


class Reservation(Base):
    __tablename__ = 'stk_reservation'
    __table_args__ = (Index('ix_stk_res_origin', 'origin_module', 'origin_type', 'origin_id', 'origin_line_id'), CheckConstraint('qty >= 0', name='qty_non_negative'))
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(Integer, index=True)
    location_id: Mapped[int] = mapped_column(ForeignKey('stk_location.id'))
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    status: Mapped[str] = mapped_column(String(12), default='active')
    origin_module: Mapped[str] = mapped_column(String(40))
    origin_type: Mapped[str] = mapped_column(String(60))
    origin_id: Mapped[int] = mapped_column(Integer)
    origin_line_id: Mapped[int | None] = mapped_column(Integer)
    reference: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Transfer(Base, Timestamps, Versioned):
    __tablename__ = 'stk_transfer'
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    kind: Mapped[str] = mapped_column(String(20))
    from_location_id: Mapped[int] = mapped_column(ForeignKey('stk_location.id'))
    to_location_id: Mapped[int] = mapped_column(ForeignKey('stk_location.id'))
    status: Mapped[str] = mapped_column(String(20), default='draft')
    planned_date: Mapped[dt.date | None] = mapped_column(Date)
    done_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class TransferLine(Base):
    __tablename__ = 'stk_transfer_line'
    id: Mapped[int] = mapped_column(primary_key=True)
    transfer_id: Mapped[int] = mapped_column(ForeignKey('stk_transfer.id', ondelete='CASCADE'), index=True)
    product_id: Mapped[int] = mapped_column(Integer)
    lot_code: Mapped[str | None] = mapped_column(String(60))
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    note: Mapped[str | None] = mapped_column(String(200))


class Count(Base, Timestamps, Versioned):
    __tablename__ = 'stk_count'
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    location_id: Mapped[int] = mapped_column(ForeignKey('stk_location.id'))
    status: Mapped[str] = mapped_column(String(20), default='draft')
    note: Mapped[str | None] = mapped_column(Text)
    reject_reason: Mapped[str | None] = mapped_column(Text)
    posted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class CountLine(Base):
    __tablename__ = 'stk_count_line'
    __table_args__ = (UniqueConstraint('count_id', 'product_id', 'lot_key'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    count_id: Mapped[int] = mapped_column(ForeignKey('stk_count.id', ondelete='CASCADE'), index=True)
    product_id: Mapped[int] = mapped_column(Integer)
    lot_id: Mapped[int | None] = mapped_column(ForeignKey('stk_lot.id'))
    lot_key: Mapped[int] = mapped_column(Integer, default=0)
    system_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    counted_qty: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
