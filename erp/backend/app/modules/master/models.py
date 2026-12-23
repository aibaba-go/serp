from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...kernel.db import Base, Timestamps, Versioned
from ...kernel.models import Json


class Currency(Base):
    __tablename__ = 'md_currency'
    code: Mapped[str] = mapped_column(String(3), primary_key=True)
    name: Mapped[dict] = mapped_column(Json)
    decimals: Mapped[int] = mapped_column(Integer, default=2)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class UomCategory(Base):
    __tablename__ = 'md_uom_category'
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[dict] = mapped_column(Json)


class Uom(Base, Versioned):
    __tablename__ = 'md_uom'
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[dict] = mapped_column(Json)
    category_id: Mapped[int] = mapped_column(ForeignKey('md_uom_category.id'))
    factor: Mapped[Decimal] = mapped_column(Numeric(24, 10))
    decimals: Mapped[int] = mapped_column(Integer, default=3)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Tax(Base, Versioned):
    __tablename__ = 'md_tax'
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[dict] = mapped_column(Json)
    rate: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    scope: Mapped[str] = mapped_column(String(10), default='both')
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Partner(Base, Timestamps, Versioned):
    __tablename__ = 'md_partner'
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    tax_id: Mapped[str | None] = mapped_column(String(40))
    is_customer: Mapped[bool] = mapped_column(Boolean, default=False)
    is_supplier: Mapped[bool] = mapped_column(Boolean, default=False)
    phone: Mapped[str | None] = mapped_column(String(60))
    email: Mapped[str | None] = mapped_column(String(160))
    address: Mapped[str | None] = mapped_column(Text)
    delivery_address: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(String(2))
    currency_code: Mapped[str | None] = mapped_column(ForeignKey('md_currency.code'))
    payment_terms_days: Mapped[int] = mapped_column(Integer, default=30)
    credit_limit: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    bank_name: Mapped[str | None] = mapped_column(String(120))
    bank_account: Mapped[str | None] = mapped_column(String(60))
    bank_account_name: Mapped[str | None] = mapped_column(String(160))
    notes: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    owner_id: Mapped[int | None] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)


class Contact(Base):
    __tablename__ = 'md_contact'
    id: Mapped[int] = mapped_column(primary_key=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey('md_partner.id', ondelete='CASCADE'), index=True)
    name: Mapped[str] = mapped_column(String(120))
    title: Mapped[str | None] = mapped_column(String(80))
    phone: Mapped[str | None] = mapped_column(String(60))
    email: Mapped[str | None] = mapped_column(String(160))


class Product(Base, Timestamps, Versioned):
    __tablename__ = 'md_product'
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    spec: Mapped[str | None] = mapped_column(String(400))
    kind: Mapped[str] = mapped_column(String(20))
    procurement: Mapped[str] = mapped_column(String(20), default='buy')
    tracking: Mapped[str] = mapped_column(String(10), default='none')
    uom_id: Mapped[int] = mapped_column(ForeignKey('md_uom.id'))
    barcode: Mapped[str | None] = mapped_column(String(60))
    standard_cost: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    sales_price: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    min_qty: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    max_qty: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    multiple_qty: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    lead_time_days: Mapped[int | None] = mapped_column(Integer)
    default_tax_id: Mapped[int | None] = mapped_column(ForeignKey('md_tax.id'))
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str | None] = mapped_column(Text)


class ExternalCode(Base):
    __tablename__ = 'md_external_code'
    __table_args__ = (UniqueConstraint('partner_id', 'code'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey('md_product.id'), index=True)
    partner_id: Mapped[int] = mapped_column(ForeignKey('md_partner.id'))
    code: Mapped[str] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(String(200))
