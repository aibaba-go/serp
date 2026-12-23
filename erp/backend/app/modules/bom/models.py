import datetime as dt
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...kernel.db import Base, Timestamps, Versioned
from ...kernel.models import Json


class Bom(Base, Timestamps):
    __tablename__ = 'bom_identity'
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    product_id: Mapped[int] = mapped_column(ForeignKey('md_product.id'))
    owner_id: Mapped[int] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Revision(Base, Timestamps, Versioned):
    __tablename__ = 'bom_revision'
    __table_args__ = (UniqueConstraint('bom_id', 'revision'), CheckConstraint('base_qty > 0', name='positive_base'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    bom_id: Mapped[int] = mapped_column(ForeignKey('bom_identity.id'), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    source_revision_id: Mapped[int | None] = mapped_column(ForeignKey('bom_revision.id'))
    base_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    uom_id: Mapped[int] = mapped_column(ForeignKey('md_uom.id'))
    product_snapshot: Mapped[dict] = mapped_column(Json)
    status: Mapped[str] = mapped_column(String(20), default='draft')
    note: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    reject_reason: Mapped[str | None] = mapped_column(Text)
    snapshot: Mapped[dict | None] = mapped_column(Json)
    published_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    owner_id: Mapped[int] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Line(Base):
    __tablename__ = 'bom_line'
    __table_args__ = (UniqueConstraint('revision_id', 'key'),
        CheckConstraint("qty > 0 AND fixed_qty >= 0 AND loss_rate >= 0 AND loss_rate <= 1", name='quantities_valid'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey('bom_revision.id'), index=True)
    key: Mapped[str] = mapped_column(String(60))
    position: Mapped[int] = mapped_column(Integer)
    product_id: Mapped[int] = mapped_column(ForeignKey('md_product.id'))
    child_revision_id: Mapped[int | None] = mapped_column(ForeignKey('bom_revision.id'))
    qty: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    loss_type: Mapped[str] = mapped_column(String(12), default='none')
    loss_rate: Mapped[Decimal] = mapped_column(Numeric(8, 6), default=0)
    fixed_qty: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=0)
    product_snapshot: Mapped[dict] = mapped_column(Json)
