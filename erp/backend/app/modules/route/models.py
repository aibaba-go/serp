import datetime as dt
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...kernel.db import Base, Timestamps, Versioned
from ...kernel.models import Json


class Resource(Base, Timestamps, Versioned):
    __tablename__ = 'route_resource'
    __table_args__ = (CheckConstraint('daily_minutes > 0 AND (hourly_rate IS NULL OR hourly_rate >= 0)', name='values_valid'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    daily_minutes: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    hourly_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    owner_id: Mapped[int] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Revision(Base, Timestamps, Versioned):
    __tablename__ = 'route_revision'
    __table_args__ = (UniqueConstraint('code', 'revision'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(60), index=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    source_revision_id: Mapped[int | None] = mapped_column(ForeignKey('route_revision.id'))
    product_id: Mapped[int] = mapped_column(Integer)
    product: Mapped[dict] = mapped_column(Json)
    operations: Mapped[list] = mapped_column(Json)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    note: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[int] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Execution(Base, Versioned):
    __tablename__ = 'route_execution'
    order_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey('route_revision.id'))
    number: Mapped[str] = mapped_column(String(60))
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    snapshot: Mapped[dict] = mapped_column(Json)
    start_date: Mapped[dt.date] = mapped_column(Date)
    due_date: Mapped[dt.date] = mapped_column(Date)
    owner_id: Mapped[int] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


    @property
    def id(self):
        return self.order_id


class Report(Base, Timestamps):
    __tablename__ = 'route_report'
    __table_args__ = (CheckConstraint('good_qty >= 0 AND scrap_qty >= 0 AND minutes >= 0', name='values_valid'),
        UniqueConstraint('reverses_id'))
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('route_execution.order_id'), index=True)
    operation_key: Mapped[str] = mapped_column(String(60))
    good_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    scrap_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    minutes: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    value: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    rework: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str | None] = mapped_column(Text)
    reverses_id: Mapped[int | None] = mapped_column(ForeignKey('route_report.id'))
    user_id: Mapped[int] = mapped_column(Integer)
