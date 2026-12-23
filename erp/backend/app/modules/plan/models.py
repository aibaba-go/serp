import datetime as dt
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...kernel.db import Base, Timestamps, Versioned
from ...kernel.models import Json


class Demand(Base, Timestamps, Versioned):
    __tablename__ = 'plan_demand'
    __table_args__ = (CheckConstraint('qty > 0 AND delivered_qty >= 0 AND delivered_qty <= qty', name='quantities_valid'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str] = mapped_column(String(100), unique=True)
    source_version: Mapped[int] = mapped_column(Integer, default=1)
    kind: Mapped[str] = mapped_column(String(20))
    product_id: Mapped[int] = mapped_column(Integer, index=True)
    location_id: Mapped[int] = mapped_column(Integer, index=True)
    due_date: Mapped[dt.date] = mapped_column(Date)
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    delivered_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    customer_key: Mapped[str] = mapped_column(String(100), default='')
    forecast_group: Mapped[str] = mapped_column(String(100), default='')
    business_key: Mapped[str | None] = mapped_column(String(100))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    history: Mapped[list] = mapped_column(Json, default=list)
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Policy(Base, Timestamps, Versioned):
    __tablename__ = 'plan_policy'
    __table_args__ = (UniqueConstraint('product_id', 'location_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(Integer)
    location_id: Mapped[int] = mapped_column(Integer)
    supply_kind: Mapped[str] = mapped_column(String(20), default='purchase')
    strategy: Mapped[str] = mapped_column(String(10), default='MTS')
    bom_revision_id: Mapped[int | None] = mapped_column(Integer)
    min_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    max_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    min_lot_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    multiple_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    batch_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    lead_days: Mapped[int] = mapped_column(Integer, default=0)
    weekdays: Mapped[list] = mapped_column(Json, default=lambda: [0, 1, 2, 3, 4])
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Run(Base, Timestamps, Versioned):
    __tablename__ = 'plan_run'
    id: Mapped[int] = mapped_column(primary_key=True)
    location_id: Mapped[int] = mapped_column(Integer, index=True)
    start_date: Mapped[dt.date] = mapped_column(Date)
    end_date: Mapped[dt.date] = mapped_column(Date)
    include_sales: Mapped[bool] = mapped_column(Boolean)
    include_purchase: Mapped[bool] = mapped_column(Boolean)
    include_project: Mapped[bool] = mapped_column(Boolean, default=False, server_default='false')
    status: Mapped[str] = mapped_column(String(20), default='success')
    input_hash: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(Json)
    result: Mapped[dict] = mapped_column(Json)
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Suggestion(Base, Timestamps, Versioned):
    __tablename__ = 'plan_suggestion'
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey('plan_run.id'), index=True)
    product_id: Mapped[int] = mapped_column(Integer)
    supply_kind: Mapped[str] = mapped_column(String(20))
    due_date: Mapped[dt.date] = mapped_column(Date)
    release_date: Mapped[dt.date] = mapped_column(Date)
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    net_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    excess_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    bom_revision_id: Mapped[int | None] = mapped_column(Integer)
    sources: Mapped[list] = mapped_column(Json)
    status: Mapped[str] = mapped_column(String(20), default='proposed')
    purchase_order_id: Mapped[int | None] = mapped_column(Integer)
    purchase_order_version: Mapped[int | None] = mapped_column(Integer)
    manufacturing_order_id: Mapped[int | None] = mapped_column(Integer)
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)
