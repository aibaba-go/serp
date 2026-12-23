from copy import deepcopy

from ...kernel.errors import Conflict, InvalidState
from . import service
from .models import Execution


def check_completion(ctx, order_id, target):
    doc = ctx.db.get(Execution, order_id)
    if doc and service.totals(doc, service.facts(ctx, order_id))[-1]['good_qty'] < target:
        raise Conflict('route_incomplete', 'Report sufficient final-operation good output before manufacturing completion')


def technical_snapshot(ctx, ident):
    ctx.require('route.read', 'field.cost')
    doc = service.revision_doc(ctx, ident)
    if doc.status != 'published':
        raise InvalidState('New routing estimates require a published revision')
    return {'revision_id': doc.id, 'revision': doc.revision, 'product_id': doc.product_id, 'operations': deepcopy(doc.operations)}


def labor_facts(ctx, order_id):
    ctx.require('route.read', 'field.cost')
    doc = service.execution_doc(ctx, order_id)
    rows = service.facts(ctx, doc.order_id)
    return [{'source_key': f'route.report:{row.id}', 'amount': row.value, 'qty': row.minutes, 'category': 'labor',
        'reverses': f'route.report:{row.reverses_id}' if row.reverses_id else None} for row in rows]
