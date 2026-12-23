from sqlalchemy import select

from ...kernel.errors import DomainError, NotFound
from .models import Contract


def contract_snapshot(db, ident: int, *, partner_id: int, kind: str) -> dict:
    row = db.get(Contract, ident)
    if row is None:
        raise NotFound('trade_contract', ident)
    if row.partner_id != partner_id or row.kind != kind:
        raise DomainError('contract_mismatch', 'Contract partner or direction does not match this document', field='contract_id')
    if row.status != 'confirmed':
        raise DomainError('contract_not_confirmed', 'Contract must be confirmed before use', field='contract_id')
    return {'id': row.id, 'number': row.number, 'partner_id': row.partner_id, 'partner_name': row.partner_name, 'kind': row.kind,
            'title': row.title, 'currency_code': row.currency_code, 'payment_terms_days': row.payment_terms_days, 'terms': row.terms,
            'start_date': row.start_date.isoformat() if row.start_date else None, 'end_date': row.end_date.isoformat() if row.end_date else None,
            'version': row.version}


def scoped_contract_snapshot(ctx, ident: int) -> dict:
    from ...kernel.context import check_scope
    ctx.require('trade.read', 'field.cost')
    row = ctx.get(Contract, ident, lock=True)
    check_scope(row, ctx.user, 'trade.read')
    return contract_snapshot(ctx.db, ident, partner_id=row.partner_id, kind=row.kind)


def planning_demands(ctx, location_id: int, end_date) -> list[dict]:
    from ...kernel.context import scoped
    from ...kernel.errors import DomainError
    from .models import Sale, SaleLine
    ctx.require('trade.read')
    stmt = scoped(select(Sale, SaleLine).join(SaleLine, SaleLine.sale_id == Sale.id), Sale, ctx.user, 'trade.read').where(
        Sale.kind == 'order', Sale.status.in_(('confirmed', 'partial', 'done')), Sale.location_id == location_id,
        Sale.delivery_date <= end_date).order_by(Sale.id, SaleLine.id).limit(1001)
    rows = ctx.db.execute(stmt).all()
    if len(rows) > 1000:
        raise DomainError('plan_size_limit', 'More than 1,000 sales lines match the planning window')
    return [{'source_key': f'sales:{line.id}', 'business_key': f'sales:{line.id}', 'kind': 'firm', 'product_id': line.product_id,
             'location_id': location_id, 'due_date': order.delivery_date.isoformat(), 'qty': line.qty - line.cancelled_qty - line.return_closed_qty,
             'delivered_qty': line.delivered_qty - line.returned_qty, 'customer_key': str(order.partner_id), 'forecast_group': 'sales',
             'source_version': order.version, 'active': True, 'origin': ('TRADE', 'trade.order', order.id, line.id)}
            for order, line in rows if line.product_kind != 'service']


def create_contract_draft(ctx, body) -> dict:
    ctx.require('trade.write')
    from .api import ContractIn
    from .service import save_contract
    return save_contract(ctx, ContractIn.model_validate(body))


def available_contracts(db, partner_id: int, kind: str) -> list[dict]:
    ids = db.execute(select(Contract.id).where(Contract.partner_id == partner_id, Contract.kind == kind, Contract.status == 'confirmed')).scalars()
    return [contract_snapshot(db, ident, partner_id=partner_id, kind=kind) for ident in ids]
