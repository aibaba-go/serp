import datetime as dt

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...kernel.db import Base, Timestamps, Versioned
from ...kernel.models import Json


class Boq(Base, Timestamps):
    __tablename__ = 'boq_identity'
    __table_args__ = (CheckConstraint("direction IN ('income','expense')", name='direction_valid'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    project_ref: Mapped[str] = mapped_column(String(120))
    direction: Mapped[str] = mapped_column(String(12))
    currency_code: Mapped[str] = mapped_column(ForeignKey('md_currency.code'))
    tax_basis: Mapped[str] = mapped_column(String(12))
    original_revision_id: Mapped[int | None] = mapped_column(ForeignKey('boq_revision.id', use_alter=True))
    effective_revision_id: Mapped[int | None] = mapped_column(ForeignKey('boq_revision.id', use_alter=True))
    owner_id: Mapped[int] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Revision(Base, Timestamps, Versioned):
    __tablename__ = 'boq_revision'
    __table_args__ = (UniqueConstraint('boq_id', 'revision'),
        CheckConstraint("status IN ('draft','pending','published','rejected')", name='status_valid'))
    id: Mapped[int] = mapped_column(primary_key=True)
    boq_id: Mapped[int] = mapped_column(ForeignKey('boq_identity.id'), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    source_revision_id: Mapped[int | None] = mapped_column(ForeignKey('boq_revision.id'))
    baseline_revision_id: Mapped[int | None] = mapped_column(ForeignKey('boq_revision.id'))
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default='draft')
    lines: Mapped[list] = mapped_column(Json)
    summary: Mapped[dict] = mapped_column(Json)
    note: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    reject_reason: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    owner_id: Mapped[int] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class ScopeUse(Base, Timestamps):
    __tablename__ = 'boq_scope_use'
    __table_args__ = (UniqueConstraint('origin_module', 'origin_type', 'origin_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    boq_id: Mapped[int] = mapped_column(ForeignKey('boq_identity.id'), index=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey('boq_revision.id'))
    origin_module: Mapped[str] = mapped_column(String(30))
    origin_type: Mapped[str] = mapped_column(String(60))
    origin_id: Mapped[int] = mapped_column(Integer)
    quantities: Mapped[dict] = mapped_column(Json)
