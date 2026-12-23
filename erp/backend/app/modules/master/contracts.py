"""Public MASTER contract. Other modules may only use these functions."""
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select

from ...kernel.errors import DomainError, NotFound
from .models import Currency, Partner, Product, Tax, Uom

KINDS = ('raw', 'part', 'semi', 'finished', 'auxiliary', 'service')


def product_snapshot(db, product_id: int, *, require_active: bool = True, mark_used: bool = False) -> dict:
    row = db.execute(select(Product, Uom).join(Uom, Uom.id == Product.uom_id).where(Product.id == product_id)).first()
    if row is None:
        raise NotFound('product', product_id)
    product, uom = row
    if require_active and not product.active:
        raise DomainError('product_inactive', f'Product {product.code} is inactive', field='product_id')
    if mark_used and not product.used:
        product.used = True
    return {'id': product.id, 'code': product.code, 'name': product.name, 'spec': product.spec, 'kind': product.kind, 'tracking': product.tracking,
            'uom_id': uom.id, 'uom_code': uom.code, 'uom_decimals': uom.decimals, 'is_service': product.kind == 'service',
            'standard_cost': product.standard_cost, 'sales_price': product.sales_price, 'default_tax_id': product.default_tax_id,
            'min_qty': product.min_qty, 'max_qty': product.max_qty}


def partner_snapshot(db, partner_id: int, role: str, *, require_active: bool = True) -> dict:
    partner = db.get(Partner, partner_id)
    if partner is None:
        raise NotFound('partner', partner_id)
    if require_active and not partner.active:
        raise DomainError('partner_inactive', f'Partner {partner.code} is inactive', field='partner_id')
    if role == 'customer' and not partner.is_customer or role == 'supplier' and not partner.is_supplier:
        raise DomainError('partner_role', f'Partner {partner.code} is not a {role}', field='partner_id')
    return {'id': partner.id, 'code': partner.code, 'name': partner.name, 'tax_id': partner.tax_id, 'currency_code': partner.currency_code,
            'payment_terms_days': partner.payment_terms_days, 'address': partner.address, 'delivery_address': partner.delivery_address}


def partner_names(db, ids) -> dict[int, str]:
    ids = set(i for i in ids if i)
    return dict(db.execute(select(Partner.id, Partner.name).where(Partner.id.in_(ids))).all()) if ids else {}


def product_labels(db, ids) -> dict[int, dict]:
    ids = set(i for i in ids if i)
    if not ids:
        return {}
    rows = db.execute(select(Product.id, Product.code, Product.name, Product.min_qty, Uom.code).join(Uom, Uom.id == Product.uom_id).where(Product.id.in_(ids))).all()
    return {r[0]: {'code': r[1], 'name': r[2], 'min_qty': r[3], 'uom_code': r[4]} for r in rows}


def stock_targets(db) -> list[dict]:
    rows = db.execute(select(Product.id, Product.min_qty, Product.max_qty).where(Product.active.is_(True), Product.kind != 'service',
        (Product.min_qty > 0) | (Product.max_qty > 0))).all()
    return [{'product_id': r.id, 'min_qty': r.min_qty, 'max_qty': r.max_qty} for r in rows]


def uom_snapshot(db, ident: int) -> dict:
    unit = db.get(Uom, ident)
    if unit is None:
        raise NotFound('uom', ident)
    if not unit.active:
        raise DomainError('uom_inactive', 'Unit is not active', field='uom_id')
    return {'id': unit.id, 'code': unit.code, 'name': unit.name, 'category_id': unit.category_id,
        'factor': unit.factor, 'decimals': unit.decimals, 'version': unit.version}


def currency_decimals(db, code: str) -> int:
    currency = db.get(Currency, code)
    if currency is None or not currency.active:
        raise DomainError('currency_unknown', f'Currency {code} is not active', field='currency_code')
    return currency.decimals


def round_amount(value: Decimal, decimals: int) -> Decimal:
    return Decimal(value).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)


def round_qty(value: Decimal, decimals: int) -> Decimal:
    return Decimal(value).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)


def convert_qty(db, qty: Decimal, from_uom_id: int, to_uom_id: int) -> Decimal:
    if from_uom_id == to_uom_id:
        return Decimal(qty)
    source, target = db.get(Uom, from_uom_id), db.get(Uom, to_uom_id)
    if source is None or target is None:
        raise NotFound('uom', from_uom_id if source is None else to_uom_id)
    if source.category_id != target.category_id:
        raise DomainError('uom_incompatible', f'Cannot convert {source.code} to {target.code}', field='uom_id')
    return Decimal(qty) * source.factor / target.factor


def tax_rate(db, tax_id: int | None) -> Decimal:
    if not tax_id:
        return Decimal('0')
    tax = db.get(Tax, tax_id)
    if tax is None or not tax.active:
        raise DomainError('tax_unknown', 'Tax is not active', field='tax_id')
    return tax.rate
