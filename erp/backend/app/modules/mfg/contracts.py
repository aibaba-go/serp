from decimal import Decimal

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.dialects.postgresql import JSONB, JSONPATH

from ...kernel.context import scoped
from ...kernel.errors import DomainError
from ...kernel.query import paginate
from . import service
from .api import OrderIn
from .models import Order, Receipt


def create_planned_order(ctx, body):
    ctx.require('mfg.write', 'bom.read')
    suggestion_id = body.pop('plan_suggestion_id')
    return service.create_order(ctx, OrderIn(**body), plan_suggestion_id=suggestion_id)


def planned_order(ctx, ident):
    ctx.require('mfg.read')
    return service.order_out(ctx, service.order_doc(ctx, ident))


def quality_receipt(ctx, order_id, move_id, *, lock=False):
    ctx.require('mfg.read')
    service.order_doc(ctx, order_id, locked=lock)
    receipt = ctx.db.execute(select(Receipt).where(Receipt.order_id == order_id, Receipt.stock_move_id == move_id)).scalar_one_or_none()
    if receipt is None:
        raise DomainError('quality_mfg_receipt_source', 'Movement must belong to the scoped manufacturing receipt')
    return {'receipt_id': receipt.id, 'qty': receipt.qty}


def execution_basis(ctx, ident, perm='mfg.read'):
    ctx.require(perm)
    doc = service.order_doc(ctx, ident, perm, locked=False)
    ctx.db.refresh(doc)
    return {key: getattr(doc, key) for key in ('id', 'number', 'product_id', 'qty', 'completed_qty', 'status',
        'version', 'start_date', 'due_date', 'owner_id', 'department_id')}


def planning_inputs(ctx, location_id, end_date):
    ctx.require('mfg.read')
    rows = list(ctx.db.execute(scoped(select(Order), Order, ctx.user, 'mfg.read').where(Order.location_id == location_id,
        Order.status.in_(('draft', 'rejected', 'pending', 'released', 'partial')), Order.start_date <= end_date).order_by(Order.id).limit(1001)).scalars())
    if len(rows) > 1000:
        raise DomainError('mfg_plan_size', 'Planning is limited to 1,000 open manufacturing orders')
    supplies, demands, origins = [], [], {}
    for doc in rows:
        if doc.due_date <= end_date:
            supplies.append({'source_key': f'mfg:supply:{doc.id}', 'product_id': doc.product_id, 'qty': doc.qty - doc.completed_qty,
                'due_date': doc.due_date.isoformat(), 'pending': doc.status in ('draft', 'rejected', 'pending'), 'order_id': doc.id, 'version': doc.version})
        facts = service.movements(ctx, doc.id)
        for row in service.materials(ctx, doc.id):
            remaining = max(row.planned_qty - service.issued(facts, row.id), Decimal(0))
            if remaining:
                key = f'mfg:material:{doc.id}:{row.id}'
                demands.append({'source_key': key, 'kind': 'component', 'product_id': row.product_id, 'location_id': location_id,
                    'due_date': doc.start_date.isoformat(), 'qty': remaining, 'delivered_qty': '0', 'customer_key': '', 'forecast_group': '',
                    'active': True, 'business_key': key})
                origins[key] = ('MFG', 'mfg.order', doc.id, row.id)
    return {'supplies': supplies, 'demands': demands, 'origins': origins}


def bom_activity_orders(ctx, revision_ids, params, exporting=False):
    ctx.require('mfg.read')
    revisions = revision_ids.subquery()
    reference = func.jsonb_path_exists(cast(Order.snapshot, JSONB), cast('$.**.revision_id ? (@ == $id)', JSONPATH),
        func.jsonb_build_object('id', revisions.c.id))
    referenced = select(revisions.c.id).where(reference).correlate(Order).exists()
    orders = scoped(select(Order), Order, ctx.user, 'mfg.read').where(or_(Order.bom_revision_id.in_(revision_ids), referenced))
    if params.location_id:
        orders = orders.where(Order.location_id == params.location_id)
    open_count = ctx.db.execute(select(func.count()).select_from(orders.where(Order.status.in_(('draft', 'pending', 'released', 'partial'))).subquery())).scalar_one()
    period_orders = orders.where(Order.start_date <= params.end_date, Order.due_date >= params.start_date)
    rows, total = paginate(ctx.db, period_orders.order_by(Order.id.desc()), 5000 if exporting else 50,
        0 if exporting else params.production_offset)
    data = {'state': 'available', 'total': total, 'open_count': open_count, 'items': [{
        **{key: getattr(row, key) for key in ('id', 'number', 'bom_revision_id', 'qty', 'completed_qty', 'status', 'start_date', 'due_date')},
        'revision': row.snapshot['revision'], 'uom_code': row.snapshot['product']['uom_code']} for row in rows]}
    return data, orders.with_only_columns(cast(Order.id, String))
