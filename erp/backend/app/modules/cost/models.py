from decimal import Decimal

from sqlalchemy import ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from ...kernel.db import Base, Timestamps, Versioned
from ...kernel.models import Json


class CostObject(Base, Timestamps, Versioned):
    __tablename__ = 'cost_object'
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    base_currency: Mapped[str] = mapped_column(String(3))
    lines: Mapped[list] = mapped_column(Json)
    owner_id: Mapped[int] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Snapshot(Base, Timestamps, Versioned):
    __tablename__ = 'cost_snapshot'
    id: Mapped[int] = mapped_column(primary_key=True)
    object_id: Mapped[int] = mapped_column(ForeignKey('cost_object.id'), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    basis: Mapped[dict] = mapped_column(Json)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default='draft')


class Fact(Base, Timestamps):
    __tablename__ = 'cost_fact'
    __table_args__ = (UniqueConstraint('object_id', 'source_key'), UniqueConstraint('reverses_id'),
        Index('uq_cost_external_source', 'source_key', unique=True, postgresql_where=text("kind IN ('manufacturing','labor')")),
        Index('uq_cost_subcontract_source', 'source_key', unique=True, postgresql_where=text("kind='subcontract'")))
    id: Mapped[int] = mapped_column(primary_key=True)
    object_id: Mapped[int] = mapped_column(ForeignKey('cost_object.id'), index=True)
    key: Mapped[str | None] = mapped_column(String(60))
    source_key: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(20))
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    currency_code: Mapped[str] = mapped_column(String(3))
    reason: Mapped[str] = mapped_column(Text)
    basis: Mapped[dict] = mapped_column(Json, default=dict)
    reverses_id: Mapped[int | None] = mapped_column(ForeignKey('cost_fact.id'))
    adjusts_id: Mapped[int | None] = mapped_column(ForeignKey('cost_fact.id'))
    expense_id: Mapped[int | None] = mapped_column(ForeignKey('cost_fact.id'), index=True)


class Forecast(Base, Timestamps):
    __tablename__ = 'cost_forecast'
    id: Mapped[int] = mapped_column(primary_key=True)
    object_id: Mapped[int] = mapped_column(ForeignKey('cost_object.id'), index=True)
    reason: Mapped[str] = mapped_column(Text)
    basis: Mapped[dict] = mapped_column(Json)
