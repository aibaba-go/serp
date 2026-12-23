from copy import deepcopy
from decimal import Decimal

from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select, text

from ...kernel import approvals
from ...kernel.context import check_scope, check_version, mask, scoped
from ...kernel.errors import Conflict, DomainError, InvalidState
from ...kernel.services import audit
from ..master.contracts import product_snapshot, round_qty
from .models import Execution, Report, Resource, Revision

ZERO = Decimal(0)
Q6 = Decimal('0.000001')


def lock(ctx):
    ctx.db.execute(text('SELECT pg_advisory_xact_lock(734200026)'))


def revision_doc(ctx, ident, perm='route.read', locked=False):
    doc = ctx.get(Revision, ident, lock=locked)
    check_scope(doc, ctx.user, perm)
    return doc


def revision_out(ctx, doc):
    result = {key: getattr(doc, key) for key in ('id', 'code', 'revision', 'source_revision_id', 'product_id', 'status', 'version', 'note', 'reason')}
    result['product'] = mask(deepcopy(doc.product), ctx.user, {'standard_cost': 'field.cost', 'sales_price': 'field.sales_price'})
    result['operations'] = [mask(dict(op), ctx.user, {'hourly_rate': 'field.cost'}) for op in doc.operations]
    return result


def resource_out(ctx, doc):
    return mask({key: getattr(doc, key) for key in ('id', 'code', 'name', 'daily_minutes', 'hourly_rate', 'active', 'version')}, ctx.user, {'hourly_rate': 'field.cost'})


def save_resource(ctx, body, ident=None):
    if ident:
        doc = ctx.get(Resource, ident, lock=True)
        check_scope(doc, ctx.user, 'route.write')
        check_version(doc, body.version)
    else:
        doc = Resource(owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
        ctx.db.add(doc)
    for key, value in body.model_dump(exclude={'version'}).items():
        setattr(doc, key, value)
    ctx.db.flush()
    audit(ctx, 'ROUTE', 'resource.save', doc.code, entity='route.resource', entity_id=doc.id)
    return resource_out(ctx, doc)


def operations(ctx, values):
    if len({op.key for op in values}) != len(values):
        raise DomainError('route_duplicate_operation', 'Operation identities must be unique', field='operations')
    result = []
    for value in values:
        station = ctx.get(Resource, value.resource_id)
        check_scope(station, ctx.user, 'route.read')
        if not station.active:
            raise DomainError('route_resource_inactive', 'Operation resource is inactive', field='resource_id')
        op = value.model_dump()
        op.update(resource_code=station.code, resource_name=station.name, hourly_rate=station.hourly_rate)
        result.append(jsonable_encoder(op))
    return result


def save_revision(ctx, body, ident=None):
    lock(ctx)
    if ident:
        doc = revision_doc(ctx, ident, 'route.write', locked=True)
        check_version(doc, body.version)
        if doc.status not in ('draft', 'rejected'):
            raise InvalidState('Only draft or rejected routing revisions can be edited')
    else:
        item = product_snapshot(ctx.db, body.product_id, mark_used=True)
        if item['is_service']:
            raise DomainError('route_service', 'Routing requires a physical product')
        doc = Revision(code=body.code, product_id=body.product_id, product=jsonable_encoder(item),
            owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    doc.operations, doc.note, doc.status = operations(ctx, body.operations), body.note, 'draft'
    ctx.db.add(doc)
    ctx.db.flush()
    audit(ctx, 'ROUTE', 'revision.save', doc.code, entity='route.revision', entity_id=doc.id)
    return revision_out(ctx, doc)


def submit(ctx, ident, body):
    doc = revision_doc(ctx, ident, 'route.write', locked=True)
    check_version(doc, body.version)
    if doc.status != 'draft' or not doc.operations:
        raise InvalidState('Submit a draft with at least one operation')
    doc.status = 'pending'
    approvals.submit(ctx, 'route.revision', ident, doc.code, 'Routing publication', ZERO, None, doc.department_id)
    return revision_out(ctx, doc)


def approve(ctx, ident):
    ctx.require('route.publish')
    doc = revision_doc(ctx, ident, 'route.publish', locked=True)
    if doc.status != 'pending':
        raise InvalidState('Routing is not pending approval')
    product_snapshot(ctx.db, doc.product_id, mark_used=True)
    from .api import OperationIn
    doc.operations = operations(ctx, [OperationIn(**{key: value for key, value in op.items() if key in OperationIn.model_fields}) for op in doc.operations])
    doc.status, doc.version = 'published', doc.version + 1
    audit(ctx, 'ROUTE', 'revision.publish', doc.code, entity='route.revision', entity_id=ident)


def reject(ctx, ident, reason):
    doc = ctx.get(Revision, ident, lock=True)
    doc.status, doc.reason, doc.version = 'rejected', reason, doc.version + 1


def derive(ctx, ident, body):
    lock(ctx)
    source = revision_doc(ctx, ident, 'route.write', locked=True)
    if source.status not in ('published', 'inactive'):
        raise InvalidState('Derive from a published routing revision')
    if source.version != body.version:
        raise Conflict('version_conflict', 'Routing changed; reload and retry')
    number = ctx.db.execute(select(func.max(Revision.revision)).where(Revision.code == source.code)).scalar_one() + 1
    doc = Revision(code=source.code, revision=number, source_revision_id=source.id, product_id=source.product_id, product=deepcopy(source.product),
        operations=deepcopy(source.operations), note=source.note, reason=body.reason, owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(doc)
    ctx.db.flush()
    audit(ctx, 'ROUTE', 'revision.derive', doc.code, entity='route.revision', entity_id=doc.id, detail={'reason': body.reason})
    return revision_out(ctx, doc)


def retire(ctx, ident, body):
    doc = revision_doc(ctx, ident, 'route.publish', locked=True)
    check_version(doc, body.version)
    if doc.status != 'published':
        raise InvalidState('Only published routing can be retired')
    doc.status, doc.reason = 'inactive', body.reason
    audit(ctx, 'ROUTE', 'revision.retire', doc.code, entity='route.revision', entity_id=ident, detail={'reason': body.reason})
    return revision_out(ctx, doc)


def basis(ctx, ident, perm):
    from ...kernel.plugin import registry
    if not registry.get('MFG'):
        raise InvalidState('Manufacturing execution is not installed')
    from ..mfg.contracts import execution_basis
    return execution_basis(ctx, ident, perm)


def bind(ctx, ident, body):
    lock(ctx)
    order = basis(ctx, ident, 'mfg.write')
    if order['version'] != body.order_version:
        raise Conflict('version_conflict', 'Manufacturing order changed; reload and retry')
    if order['status'] not in ('draft', 'rejected'):
        raise InvalidState('Bind routing before manufacturing release')
    if ctx.db.get(Execution, ident):
        raise Conflict('route_already_bound', 'Manufacturing routing is already frozen')
    revision = revision_doc(ctx, body.revision_id)
    if revision.status != 'published':
        raise InvalidState('Bind a published routing revision')
    if revision.product_id != order['product_id']:
        raise DomainError('route_product_mismatch', 'Routing product does not match manufacturing output')
    doc = Execution(order_id=ident, revision_id=revision.id, number=order['number'], qty=order['qty'], snapshot={
        'code': revision.code, 'revision': revision.revision, 'product': deepcopy(revision.product), 'operations': deepcopy(revision.operations)},
        start_date=order['start_date'], due_date=order['due_date'], owner_id=order['owner_id'], department_id=order['department_id'])
    ctx.db.add(doc)
    ctx.db.flush()
    audit(ctx, 'ROUTE', 'execution.bind', doc.number, entity='mfg.order', entity_id=ident)
    return execution_out(ctx, doc)


def execution_doc(ctx, ident, perm='route.read', locked=False):
    doc = ctx.get(Execution, ident, lock=locked)
    check_scope(doc, ctx.user, perm)
    return doc


def facts(ctx, ident):
    return list(ctx.db.execute(select(Report).where(Report.order_id == ident).order_by(Report.id)).scalars())


def totals(doc, reports):
    result = []
    for op in doc.snapshot['operations']:
        row = dict(op)
        for key in ('good_qty', 'scrap_qty', 'minutes'):
            row[key] = sum((getattr(r, key) * (-1 if r.reverses_id else 1) for r in reports if r.operation_key == op['key']), ZERO)
        row['normal_qty'] = sum(((r.good_qty + r.scrap_qty) * (-1 if r.reverses_id else 1) for r in reports
            if r.operation_key == op['key'] and not r.rework), ZERO)
        row['planned_minutes'] = (Decimal(op['setup_minutes']) + Decimal(op['unit_minutes']) * doc.qty).quantize(Q6)
        result.append(row)
    return result


def execution_out(ctx, doc):
    result = {key: getattr(doc, key) for key in ('order_id', 'number', 'revision_id', 'qty', 'start_date', 'due_date', 'version')}
    reports = facts(ctx, doc.order_id)
    result['operations'] = [mask(row, ctx.user, {'hourly_rate': 'field.cost'}) for row in totals(doc, reports)]
    result['reports'] = [mask({key: getattr(row, key) for key in ('id', 'operation_key', 'good_qty', 'scrap_qty', 'minutes', 'value',
        'rework', 'reason', 'reverses_id', 'created_at')}, ctx.user, {'value': 'field.cost'}) for row in reports]
    result['code'], result['revision'] = doc.snapshot['code'], doc.snapshot['revision']
    return result


def report(ctx, ident, body):
    lock(ctx)
    order = basis(ctx, ident, 'mfg.execute')
    doc = execution_doc(ctx, ident, 'route.execute', locked=True)
    check_version(doc, body.version)
    if order['status'] not in ('released', 'partial'):
        raise InvalidState('Manufacturing order must be released and open')
    rows = totals(doc, facts(ctx, ident))
    index = next((i for i, op in enumerate(rows) if op['key'] == body.operation_key), None)
    if index is None:
        raise DomainError('route_operation', 'Operation is not part of the frozen routing')
    op = rows[index]
    decimals = doc.snapshot['product']['uom_decimals']
    if any(round_qty(qty, decimals) != qty for qty in (body.good_qty, body.scrap_qty)):
        raise DomainError('qty_precision', 'Output exceeds unit precision')
    target = op['good_qty'] + body.good_qty
    normal = op['normal_qty'] + (ZERO if body.rework else body.good_qty + body.scrap_qty)
    if target > doc.qty or normal > doc.qty:
        raise Conflict('route_over_report', 'Reported output exceeds planned quantity; replacements require explicit rework')
    if index and max(target, normal) > rows[index - 1]['good_qty']:
        raise Conflict('route_sequence', 'Complete sufficient good output in the preceding operation first')
    rate = op['hourly_rate']
    value = (body.minutes * Decimal(rate) / 60).quantize(Q6) if rate is not None else None
    row = Report(order_id=ident, user_id=ctx.user.user_id, value=value, **body.model_dump(exclude={'version'}))
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'ROUTE', 'execution.report', doc.number, entity='mfg.order', entity_id=ident, detail={'report_id': row.id, 'reason': body.reason})
    return execution_out(ctx, doc)


def reverse(ctx, ident, body):
    lock(ctx)
    order = basis(ctx, ident, 'mfg.execute')
    doc = execution_doc(ctx, ident, 'route.execute', locked=True)
    check_version(doc, body.version)
    original = ctx.get(Report, body.report_id)
    reports = facts(ctx, ident)
    if order['status'] not in ('released', 'partial') or original.order_id != ident or original.reverses_id or any(row.reverses_id == original.id for row in reports):
        raise InvalidState('Reverse an unreversed report on an open manufacturing order')
    row = Report(order_id=ident, operation_key=original.operation_key, good_qty=original.good_qty, scrap_qty=original.scrap_qty,
        minutes=original.minutes, value=original.value, rework=original.rework, reverses_id=original.id, reason=body.reason, user_id=ctx.user.user_id)
    rows = totals(doc, [*reports, row])
    if rows[-1]['good_qty'] < order['completed_qty'] or any(max(rows[i]['good_qty'], rows[i]['normal_qty']) > rows[i - 1]['good_qty'] for i in range(1, len(rows))):
        raise Conflict('route_reversal_used', 'Reversal would invalidate downstream output or posted completion')
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'ROUTE', 'execution.reverse', doc.number, entity='mfg.order', entity_id=ident, detail={'reason': body.reason, 'report_id': original.id})
    return execution_out(ctx, doc)


def load(ctx, start, end):
    if (end - start).days > 366 or end < start:
        raise DomainError('route_load_range', 'Select an ordered date range of at most 366 days')
    docs = list(ctx.db.execute(scoped(select(Execution), Execution, ctx.user, 'route.read').where(
        Execution.start_date >= start, Execution.start_date <= end).order_by(Execution.order_id).limit(1001)).scalars())
    if len(docs) > 1000:
        raise DomainError('route_load_size', 'Load view is limited to 1,000 manufacturing orders')
    groups = {}
    for doc in docs:
        order = basis(ctx, doc.order_id, 'mfg.read')
        if order['status'] not in ('released', 'partial'):
            continue
        for op in totals(doc, facts(ctx, doc.order_id)):
            key = (op['resource_id'], doc.start_date)
            group = groups.setdefault(key, {'resource_id': op['resource_id'], 'resource_code': op['resource_code'], 'date': doc.start_date,
                'planned_minutes': ZERO, 'reported_minutes': ZERO, 'remaining_minutes': ZERO, 'order_ids': []})
            group['planned_minutes'] += op['planned_minutes']
            group['reported_minutes'] += op['minutes']
            group['remaining_minutes'] += max(op['planned_minutes'] - op['minutes'], ZERO)
            if doc.order_id not in group['order_ids']:
                group['order_ids'].append(doc.order_id)
    for (ident, date), row in groups.items():
        station = ctx.get(Resource, ident)
        check_scope(station, ctx.user, 'route.read')
        row.update(daily_minutes=station.daily_minutes, overloaded=row['planned_minutes'] > station.daily_minutes)
    return {'items': list(groups.values()), 'mode': 'release_date_load_not_automatic_scheduling'}
