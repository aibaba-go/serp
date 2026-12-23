from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import or_, select

from ...kernel.context import Ctx, check_version, mask
from ...kernel.csvio import csv_response, read_csv
from ...kernel.errors import Conflict, DomainError, Forbidden
from ...kernel.http import authed, need
from ...kernel.query import like, paginate
from ...kernel.services import audit, next_number
from .contracts import KINDS
from .models import Contact, Currency, ExternalCode, Partner, Product, Tax, Uom, UomCategory

router = APIRouter(prefix='/master', tags=['master'])
PARTNER_MASK = {'bank_name': 'field.payment', 'bank_account': 'field.payment', 'bank_account_name': 'field.payment', 'credit_limit': 'field.payment'}
PRODUCT_MASK = {'standard_cost': 'field.cost', 'sales_price': 'field.sales_price'}
Money = Field(default=None, ge=0, max_digits=20, decimal_places=6)


def guard_fields(ctx: Ctx, body: BaseModel, rules: dict[str, str]) -> None:
    for name in body.model_fields_set & set(rules):
        if not ctx.user.has(rules[name]):
            raise Forbidden(rules[name])


# ---------- reference data ----------

class CurrencyIn(BaseModel):
    name: dict[str, str]
    decimals: int = Field(2, ge=0, le=4)
    active: bool = True


@router.get('/currencies')
def currencies(ctx: Ctx = Depends(authed)):
    return [{'code': c.code, 'name': c.name, 'decimals': c.decimals, 'active': c.active} for c in ctx.db.execute(select(Currency).order_by(Currency.code)).scalars()]


@router.put('/currencies/{code}')
def put_currency(code: str, body: CurrencyIn, ctx: Ctx = Depends(need('master.write'))):
    code = code.upper()
    if len(code) != 3 or not code.isalpha():
        raise DomainError('invalid_code', 'Currency code must be 3 letters', field='code')
    row = ctx.db.get(Currency, code, with_for_update=True)
    if row is None:
        row = Currency(code=code)
        ctx.db.add(row)
    elif row.decimals != body.decimals:
        raise DomainError('currency_decimals_locked', 'Currency precision cannot be changed after creation', field='decimals')
    row.name, row.decimals, row.active = body.name, body.decimals, body.active
    audit(ctx, 'MASTER', 'currency.save', f'Currency {code}', entity='md.currency', entity_id=code)
    return {'code': code}


class UomIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: dict[str, str]
    category_id: int
    factor: Decimal = Field(gt=0)
    decimals: int = Field(3, ge=0, le=6)
    active: bool = True
    version: int | None = None


def uom_out(u: Uom) -> dict:
    return {'id': u.id, 'code': u.code, 'name': u.name, 'category_id': u.category_id, 'factor': u.factor, 'decimals': u.decimals, 'active': u.active, 'version': u.version}


@router.get('/uoms')
def uoms(ctx: Ctx = Depends(authed)):
    cats = ctx.db.execute(select(UomCategory).order_by(UomCategory.id)).scalars()
    return {'categories': [{'id': c.id, 'code': c.code, 'name': c.name} for c in cats],
            'uoms': [uom_out(u) for u in ctx.db.execute(select(Uom).order_by(Uom.category_id, Uom.factor)).scalars()]}


@router.post('/uoms')
def create_uom(body: UomIn, ctx: Ctx = Depends(need('master.write'))):
    ctx.get(UomCategory, body.category_id, entity='uom_category')
    uom = Uom(**body.model_dump(exclude={'version'}))
    ctx.db.add(uom)
    ctx.db.flush()
    audit(ctx, 'MASTER', 'uom.create', f'UoM {uom.code}', entity='md.uom', entity_id=uom.id)
    return uom_out(uom)


@router.put('/uoms/{uom_id}')
def update_uom(uom_id: int, body: UomIn, ctx: Ctx = Depends(need('master.write'))):
    uom = ctx.get(Uom, uom_id, lock=True, entity='uom')
    check_version(uom, body.version)
    in_use = ctx.db.execute(select(Product.id).where(Product.uom_id == uom.id).limit(1)).first() is not None
    if in_use and (body.factor != uom.factor or body.category_id != uom.category_id or body.decimals < uom.decimals):
        raise DomainError('uom_in_use', 'Factor, category or precision cannot change while products use this unit', field='factor')
    for k, v in body.model_dump(exclude={'version'}).items():
        setattr(uom, k, v)
    audit(ctx, 'MASTER', 'uom.update', f'UoM {uom.code}', entity='md.uom', entity_id=uom.id)
    return uom_out(uom)


class TaxIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: dict[str, str]
    rate: Decimal = Field(ge=0, le=100)
    scope: Literal['sale', 'purchase', 'both'] = 'both'
    active: bool = True
    version: int | None = None


def tax_out(t: Tax) -> dict:
    return {'id': t.id, 'code': t.code, 'name': t.name, 'rate': t.rate, 'scope': t.scope, 'active': t.active, 'version': t.version}


@router.get('/taxes')
def taxes(ctx: Ctx = Depends(authed)):
    return [tax_out(t) for t in ctx.db.execute(select(Tax).order_by(Tax.code)).scalars()]


@router.post('/taxes')
def create_tax(body: TaxIn, ctx: Ctx = Depends(need('master.write'))):
    tax = Tax(**body.model_dump(exclude={'version'}))
    ctx.db.add(tax)
    ctx.db.flush()
    audit(ctx, 'MASTER', 'tax.create', f'Tax {tax.code}', entity='md.tax', entity_id=tax.id)
    return tax_out(tax)


@router.put('/taxes/{tax_id}')
def update_tax(tax_id: int, body: TaxIn, ctx: Ctx = Depends(need('master.write'))):
    tax = ctx.get(Tax, tax_id, lock=True, entity='tax')
    check_version(tax, body.version)
    if body.rate != tax.rate:
        raise DomainError('tax_rate_locked', 'Create a new tax code instead of changing an existing rate', field='rate')
    tax.name, tax.scope, tax.active = body.name, body.scope, body.active
    audit(ctx, 'MASTER', 'tax.update', f'Tax {tax.code}', entity='md.tax', entity_id=tax.id)
    return tax_out(tax)


# ---------- partners ----------

class ContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    title: str | None = Field(None, max_length=80)
    phone: str | None = Field(None, max_length=60)
    email: str | None = Field(None, max_length=160)


class PartnerIn(BaseModel):
    code: str | None = Field(None, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    tax_id: str | None = Field(None, max_length=40)
    is_customer: bool = False
    is_supplier: bool = False
    phone: str | None = Field(None, max_length=60)
    email: str | None = Field(None, max_length=160)
    address: str | None = None
    delivery_address: str | None = None
    country: str | None = Field(None, max_length=2)
    currency_code: str | None = None
    payment_terms_days: int = Field(30, ge=0, le=365)
    credit_limit: Decimal | None = Field(None, ge=0)
    bank_name: str | None = Field(None, max_length=120)
    bank_account: str | None = Field(None, max_length=60)
    bank_account_name: str | None = Field(None, max_length=160)
    notes: str | None = None
    active: bool = True
    contacts: list[ContactIn] = Field(default_factory=list, max_length=50)
    version: int | None = None


def partner_out(ctx: Ctx, p: Partner, contacts: bool = False) -> dict:
    data = {k: getattr(p, k) for k in ('id', 'code', 'name', 'tax_id', 'is_customer', 'is_supplier', 'phone', 'email', 'address', 'delivery_address', 'country',
                                       'currency_code', 'payment_terms_days', 'credit_limit', 'bank_name', 'bank_account', 'bank_account_name', 'notes',
                                       'active', 'owner_id', 'version', 'updated_at')}
    if contacts:
        rows = ctx.db.execute(select(Contact).where(Contact.partner_id == p.id).order_by(Contact.id)).scalars()
        data['contacts'] = [{'id': c.id, 'name': c.name, 'title': c.title, 'phone': c.phone, 'email': c.email} for c in rows]
    return mask(data, ctx.user, PARTNER_MASK)


def _apply_partner(ctx: Ctx, p: Partner, body: PartnerIn) -> None:
    if not body.is_customer and not body.is_supplier:
        raise DomainError('partner_role_required', 'A partner must be a customer, a supplier or both', field='is_customer')
    if body.currency_code and ctx.db.get(Currency, body.currency_code) is None:
        raise DomainError('currency_unknown', 'Unknown currency', field='currency_code')
    fields = body.model_dump(exclude={'code', 'contacts', 'version'})
    for k, v in fields.items():
        if k in PARTNER_MASK and k not in body.model_fields_set:
            continue
        setattr(p, k, v)
    ctx.db.flush()
    ctx.db.execute(Contact.__table__.delete().where(Contact.partner_id == p.id))
    for c in body.contacts:
        ctx.db.add(Contact(partner_id=p.id, **c.model_dump()))


@router.get('/partners')
def list_partners(q: str | None = None, role: Literal['customer', 'supplier'] | None = None, active: bool | None = True,
                  limit: int = Query(50, le=500), offset: int = 0, ctx: Ctx = Depends(need('master.read'))):
    stmt = select(Partner).order_by(Partner.code)
    if q:
        stmt = stmt.where(or_(Partner.code.ilike(like(q)), Partner.name.ilike(like(q)), Partner.tax_id.ilike(like(q))))
    if role:
        stmt = stmt.where(Partner.is_customer.is_(True) if role == 'customer' else Partner.is_supplier.is_(True))
    if active is not None:
        stmt = stmt.where(Partner.active.is_(active))
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [partner_out(ctx, p) for p in rows], 'total': total}


@router.get('/partners/export')
def export_partners(ctx: Ctx = Depends(need('master.read', 'data.export'))):
    rows = ctx.db.execute(select(Partner).order_by(Partner.code)).scalars().all()
    audit(ctx, 'MASTER', 'partner.export', f'Exported {len(rows)} partners', category='export', entity='md.partner')
    cols = ['code', 'name', 'tax_id', 'is_customer', 'is_supplier', 'phone', 'email', 'address', 'currency_code', 'payment_terms_days']
    return csv_response('partners.csv', cols, ([getattr(p, c) for c in cols] for p in rows))


@router.get('/partners/{partner_id}')
def get_partner(partner_id: int, ctx: Ctx = Depends(need('master.read'))):
    return partner_out(ctx, ctx.get(Partner, partner_id, entity='partner'), contacts=True)


@router.post('/partners')
def create_partner(body: PartnerIn, ctx: Ctx = Depends(need('master.write'))):
    guard_fields(ctx, body, PARTNER_MASK)

    def run():
        code = (body.code or '').strip() or next_number(ctx, 'md.partner', 'BP')
        if ctx.db.execute(select(Partner.id).where(Partner.code == code)).first():
            raise Conflict('duplicate_code', f'Partner code {code} already exists', field='code')
        p = Partner(code=code, name=body.name, owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
        ctx.db.add(p)
        _apply_partner(ctx, p, body)
        audit(ctx, 'MASTER', 'partner.create', f'Partner {code}', entity='md.partner', entity_id=p.id)
        return partner_out(ctx, p, contacts=True)
    return ctx.idempotent(body.model_dump(), run)


@router.put('/partners/{partner_id}')
def update_partner(partner_id: int, body: PartnerIn, ctx: Ctx = Depends(need('master.write'))):
    guard_fields(ctx, body, PARTNER_MASK)
    p = ctx.get(Partner, partner_id, lock=True, entity='partner')
    check_version(p, body.version)
    _apply_partner(ctx, p, body)
    audit(ctx, 'MASTER', 'partner.update', f'Partner {p.code}', entity='md.partner', entity_id=p.id,
          detail={'fields': sorted(body.model_fields_set - {'version', 'contacts'})})
    return partner_out(ctx, p, contacts=True)


# ---------- products ----------

class ProductIn(BaseModel):
    code: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=200)
    spec: str | None = Field(None, max_length=400)
    kind: Literal['raw', 'part', 'semi', 'finished', 'auxiliary', 'service']
    procurement: Literal['buy', 'make', 'subcontract'] = 'buy'
    tracking: Literal['none', 'lot'] = 'none'
    uom_id: int
    barcode: str | None = Field(None, max_length=60)
    standard_cost: Decimal | None = Money
    sales_price: Decimal | None = Money
    min_qty: Decimal | None = Field(None, ge=0)
    max_qty: Decimal | None = Field(None, ge=0)
    multiple_qty: Decimal | None = Field(None, gt=0)
    lead_time_days: int | None = Field(None, ge=0, le=3650)
    default_tax_id: int | None = None
    active: bool = True
    notes: str | None = None
    version: int | None = None


def product_out(ctx: Ctx, p: Product, codes: bool = False) -> dict:
    data = {k: getattr(p, k) for k in ('id', 'code', 'name', 'spec', 'kind', 'procurement', 'tracking', 'uom_id', 'barcode', 'standard_cost', 'sales_price',
                                       'min_qty', 'max_qty', 'multiple_qty', 'lead_time_days', 'default_tax_id', 'used', 'active', 'notes', 'version', 'updated_at')}
    uom = ctx.db.get(Uom, p.uom_id)
    data['uom_code'] = uom.code if uom else None
    if codes:
        rows = ctx.db.execute(select(ExternalCode, Partner.name).join(Partner, Partner.id == ExternalCode.partner_id).where(ExternalCode.product_id == p.id)).all()
        data['external_codes'] = [{'id': e.id, 'partner_id': e.partner_id, 'partner_name': name, 'code': e.code, 'description': e.description} for e, name in rows]
    return mask(data, ctx.user, PRODUCT_MASK)


def _apply_product(ctx: Ctx, p: Product, body: ProductIn) -> None:
    uom = ctx.get(Uom, body.uom_id, entity='uom')
    if not uom.active:
        raise DomainError('uom_inactive', 'Unit is inactive', field='uom_id')
    if body.kind == 'service' and body.tracking != 'none':
        raise DomainError('service_tracking', 'Services cannot be lot tracked', field='tracking')
    if body.min_qty is not None and body.max_qty is not None and body.max_qty < body.min_qty:
        raise DomainError('min_max', 'Maximum stock must not be below minimum stock', field='max_qty')
    if body.default_tax_id:
        ctx.get(Tax, body.default_tax_id, entity='tax')
    if p.used and (p.uom_id != body.uom_id or p.tracking != body.tracking or (p.kind == 'service') != (body.kind == 'service')):
        raise DomainError('product_in_use', 'Unit, tracking or stock type cannot change after the product has transactions', field='uom_id')
    for k, v in body.model_dump(exclude={'code', 'version'}).items():
        if k in PRODUCT_MASK and k not in body.model_fields_set:
            continue
        setattr(p, k, v)


@router.get('/products')
def list_products(q: str | None = None, kind: str | None = None, active: bool | None = True, limit: int = Query(50, le=500), offset: int = 0,
                  ctx: Ctx = Depends(need('master.read'))):
    stmt = select(Product).order_by(Product.code)
    if q:
        codes = select(ExternalCode.product_id).where(ExternalCode.code.ilike(like(q)))
        stmt = stmt.where(or_(Product.code.ilike(like(q)), Product.name.ilike(like(q)), Product.spec.ilike(like(q)), Product.barcode == q, Product.id.in_(codes)))
    if kind:
        stmt = stmt.where(Product.kind.in_([k for k in kind.split(',') if k in KINDS]))
    if active is not None:
        stmt = stmt.where(Product.active.is_(active))
    rows, total = paginate(ctx.db, stmt, limit, offset)
    return {'items': [product_out(ctx, p) for p in rows], 'total': total}


@router.get('/products/export')
def export_products(ctx: Ctx = Depends(need('master.read', 'data.export'))):
    rows = ctx.db.execute(select(Product, Uom.code).join(Uom, Uom.id == Product.uom_id).order_by(Product.code)).all()
    cols = ['code', 'name', 'spec', 'kind', 'procurement', 'tracking', 'uom', 'barcode', 'min_qty', 'max_qty', 'lead_time_days']
    if ctx.user.has('field.cost'):
        cols.append('standard_cost')
    if ctx.user.has('field.sales_price'):
        cols.append('sales_price')
    audit(ctx, 'MASTER', 'product.export', f'Exported {len(rows)} products', category='export', entity='md.product', detail={'columns': cols})
    return csv_response('products.csv', cols, ([uom if c == 'uom' else getattr(p, c) for c in cols] for p, uom in rows))


@router.get('/products/{product_id}')
def get_product(product_id: int, ctx: Ctx = Depends(need('master.read'))):
    return product_out(ctx, ctx.get(Product, product_id, entity='product'), codes=True)


@router.post('/products')
def create_product(body: ProductIn, ctx: Ctx = Depends(need('master.write'))):
    guard_fields(ctx, body, PRODUCT_MASK)

    def run():
        code = body.code.strip()
        if ctx.db.execute(select(Product.id).where(Product.code == code)).first():
            raise Conflict('duplicate_code', f'Product code {code} already exists', field='code')
        p = Product(code=code)
        _apply_product(ctx, p, body)
        ctx.db.add(p)
        ctx.db.flush()
        audit(ctx, 'MASTER', 'product.create', f'Product {code}', entity='md.product', entity_id=p.id)
        return product_out(ctx, p, codes=True)
    return ctx.idempotent(body.model_dump(), run)


@router.put('/products/{product_id}')
def update_product(product_id: int, body: ProductIn, ctx: Ctx = Depends(need('master.write'))):
    guard_fields(ctx, body, PRODUCT_MASK)
    p = ctx.get(Product, product_id, lock=True, entity='product')
    check_version(p, body.version)
    if body.code.strip() != p.code:
        raise DomainError('code_locked', 'Product code cannot be changed', field='code')
    _apply_product(ctx, p, body)
    audit(ctx, 'MASTER', 'product.update', f'Product {p.code}', entity='md.product', entity_id=p.id, detail={'fields': sorted(body.model_fields_set - {'version'})})
    return product_out(ctx, p, codes=True)


class CodeIn(BaseModel):
    partner_id: int
    code: str = Field(min_length=1, max_length=80)
    description: str | None = Field(None, max_length=200)


@router.post('/products/{product_id}/codes')
def add_code(product_id: int, body: CodeIn, ctx: Ctx = Depends(need('master.write'))):
    p = ctx.get(Product, product_id, entity='product')
    ctx.get(Partner, body.partner_id, entity='partner')
    if ctx.db.execute(select(ExternalCode.id).where(ExternalCode.partner_id == body.partner_id, ExternalCode.code == body.code)).first():
        raise Conflict('duplicate_code', 'This partner code is already mapped', field='code')
    ctx.db.add(ExternalCode(product_id=p.id, **body.model_dump()))
    audit(ctx, 'MASTER', 'product.code_add', f'{p.code} ↔ {body.code}', entity='md.product', entity_id=p.id)
    return product_out(ctx, p, codes=True)


@router.delete('/products/{product_id}/codes/{code_id}')
def delete_code(product_id: int, code_id: int, ctx: Ctx = Depends(need('master.write'))):
    row = ctx.get(ExternalCode, code_id, entity='external_code')
    if row.product_id != product_id:
        raise DomainError('not_found', 'Code not found', status=404)
    ctx.db.delete(row)
    audit(ctx, 'MASTER', 'product.code_remove', f'Removed code {row.code}', entity='md.product', entity_id=product_id)
    return {'ok': True}


# ---------- import ----------

class ImportIn(BaseModel):
    csv: str = Field(max_length=5_000_000)


def _dec(value: str, field: str, errors: list) -> Decimal | None:
    if value == '':
        return None
    try:
        result = Decimal(value.replace(',', ''))
        if result < 0 or not result.is_finite():
            raise InvalidOperation
        return result
    except InvalidOperation:
        errors.append(f'{field}: invalid number')
        return None


def _validate_products(ctx: Ctx, rows: list[dict]) -> list[dict]:
    uoms = {u.code.lower(): u.id for u in ctx.db.execute(select(Uom).where(Uom.active.is_(True))).scalars()}
    existing = set(ctx.db.execute(select(Product.code)).scalars())
    seen, out = set(), []
    for i, row in enumerate(rows, start=2):
        errors, code = [], row.get('code', '')
        if not code:
            errors.append('code: required')
        elif code in existing:
            errors.append('code: already exists')
        elif code in seen:
            errors.append('code: duplicated in file')
        seen.add(code)
        if not row.get('name'):
            errors.append('name: required')
        kind = row.get('kind') or 'part'
        if kind not in KINDS:
            errors.append('kind: invalid')
        procurement = row.get('procurement') or 'buy'
        if procurement not in ('buy', 'make', 'subcontract'):
            errors.append('procurement: invalid')
        tracking = row.get('tracking') or 'none'
        if tracking not in ('none', 'lot'):
            errors.append('tracking: invalid')
        uom_id = uoms.get((row.get('uom') or '').lower())
        if not uom_id:
            errors.append('uom: unknown')
        values = {'code': code, 'name': row.get('name', ''), 'spec': row.get('spec') or None, 'kind': kind, 'procurement': procurement,
                  'tracking': tracking, 'uom_id': uom_id, 'barcode': row.get('barcode') or None}
        for f in ('min_qty', 'max_qty', 'standard_cost', 'sales_price'):
            values[f] = _dec(row.get(f, ''), f, errors)
        for f, perm in PRODUCT_MASK.items():
            if values[f] is not None and not ctx.user.has(perm):
                errors.append(f'{f}: no permission')
        lead = row.get('lead_time_days', '')
        values['lead_time_days'] = int(lead) if lead.isdigit() else None
        if lead and not lead.isdigit():
            errors.append('lead_time_days: invalid')
        try:
            body = ProductIn(**values)
            _apply_product(ctx, Product(), body)
        except ValidationError as error:
            errors.extend(f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in error.errors())
        except DomainError as error:
            errors.append(f'{error.field or error.code}: {error.message}')
        out.append({'line': i, 'values': values, 'errors': errors})
    return out


def _validate_partners(ctx: Ctx, rows: list[dict]) -> list[dict]:
    currencies = set(ctx.db.execute(select(Currency.code).where(Currency.active.is_(True))).scalars())
    existing = set(ctx.db.execute(select(Partner.code)).scalars())
    truthy = {'1', 'y', 'yes', 'true', 'x', 'ใช่', '是'}
    seen, out = set(), []
    for i, row in enumerate(rows, start=2):
        errors, code = [], row.get('code', '')
        if code and code in existing:
            errors.append('code: already exists')
        elif code and code in seen:
            errors.append('code: duplicated in file')
        seen.add(code)
        if not row.get('name'):
            errors.append('name: required')
        is_customer, is_supplier = row.get('is_customer', '').lower() in truthy, row.get('is_supplier', '').lower() in truthy
        if not is_customer and not is_supplier:
            errors.append('is_customer/is_supplier: at least one required')
        currency = (row.get('currency') or '').upper() or None
        if currency and currency not in currencies:
            errors.append('currency: unknown')
        terms = row.get('payment_terms_days', '')
        if terms and not terms.isdigit():
            errors.append('payment_terms_days: invalid')
        values = {
            'code': code or None, 'name': row.get('name', ''), 'tax_id': row.get('tax_id') or None, 'is_customer': is_customer, 'is_supplier': is_supplier,
            'phone': row.get('phone') or None, 'email': row.get('email') or None, 'address': row.get('address') or None, 'currency_code': currency,
            'payment_terms_days': int(terms) if terms.isdigit() else 30}
        try:
            PartnerIn(**values)
        except ValidationError as error:
            errors.extend(f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in error.errors())
        out.append({'line': i, 'errors': errors, 'values': values})
    return out


VALIDATORS = {'products': _validate_products, 'partners': _validate_partners}


@router.post('/import/{kind}/preview')
def import_preview(kind: Literal['products', 'partners'], body: ImportIn, ctx: Ctx = Depends(need('master.write'))):
    rows = VALIDATORS[kind](ctx, read_csv(body.csv))
    return {'rows': rows, 'total': len(rows), 'invalid': sum(1 for r in rows if r['errors'])}


@router.post('/import/{kind}/commit')
def import_commit(kind: Literal['products', 'partners'], body: ImportIn, ctx: Ctx = Depends(need('master.write'))):
    def run():
        rows = VALIDATORS[kind](ctx, read_csv(body.csv))
        if not rows:
            raise DomainError('import_empty', 'The file has no data rows')
        bad = [r for r in rows if r['errors']]
        if bad:
            raise DomainError('import_invalid', f'{len(bad)} rows have errors; nothing was imported', details={'rows': bad[:200]})
        for r in rows:
            values = r['values']
            if kind == 'products':
                product = Product(code=values['code'])
                _apply_product(ctx, product, ProductIn(**values))
                ctx.db.add(product)
            else:
                partner = Partner(code=values['code'] or next_number(ctx, 'md.partner', 'BP'), owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
                ctx.db.add(partner)
                _apply_partner(ctx, partner, PartnerIn(**values))
        ctx.db.flush()
        audit(ctx, 'MASTER', f'{kind}.import', f'Imported {len(rows)} {kind}', entity=f'md.{kind[:-1]}', detail={'rows': len(rows)})
        return {'imported': len(rows)}
    return ctx.idempotent({'kind': kind, 'csv': body.csv}, run)
