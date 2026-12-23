import datetime as dt

from sqlalchemy import Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...kernel.db import Base, Timestamps, Versioned
from ...kernel.models import Json


class Package(Base, Timestamps, Versioned):
    __tablename__ = 'rfq_package'
    __table_args__ = (UniqueConstraint('code', 'revision'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(60), index=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    source_id: Mapped[int | None] = mapped_column(ForeignKey('rfq_package.id'))
    title: Mapped[str] = mapped_column(String(200))
    lines: Mapped[list] = mapped_column(Json)
    base_currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(20), default='draft')
    note: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[int] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Quote(Base, Timestamps):
    __tablename__ = 'rfq_quote'
    __table_args__ = (UniqueConstraint('package_id', 'partner_id', 'round'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    package_id: Mapped[int] = mapped_column(ForeignKey('rfq_package.id'), index=True)
    partner_id: Mapped[int] = mapped_column(Integer)
    partner: Mapped[dict] = mapped_column(Json)
    round: Mapped[int] = mapped_column(Integer)
    valid_until: Mapped[dt.date] = mapped_column(Date)
    raw: Mapped[dict] = mapped_column(Json)
    comparison: Mapped[dict] = mapped_column(Json)


class Estimate(Base, Timestamps, Versioned):
    __tablename__ = 'rfq_estimate'
    id: Mapped[int] = mapped_column(primary_key=True)
    package_id: Mapped[int] = mapped_column(ForeignKey('rfq_package.id'), index=True)
    lines: Mapped[list] = mapped_column(Json)
    basis: Mapped[dict] = mapped_column(Json)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    owner_id: Mapped[int] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Award(Base, Timestamps, Versioned):
    __tablename__ = 'rfq_award'
    id: Mapped[int] = mapped_column(primary_key=True)
    package_id: Mapped[int] = mapped_column(ForeignKey('rfq_package.id'), index=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey('rfq_quote.id'))
    lines: Mapped[list] = mapped_column(Json)
    basis: Mapped[dict] = mapped_column(Json)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    contract_id: Mapped[int | None] = mapped_column(Integer)
    order_id: Mapped[int | None] = mapped_column(Integer)
    owner_id: Mapped[int] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)
