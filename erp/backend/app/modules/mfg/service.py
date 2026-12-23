from copy import deepcopy
from decimal import ROUND_CEILING, Decimal, localcontext

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select, text

from ...kernel import approvals
from ...kernel.context import check_scope, check_version, mask
from ...kernel.errors import Conflict, DomainError, InvalidState
from ...kernel.services import audit, next_number
from ..bom.contracts import material_requirements, technical_snapshot
from ..master.contracts import product_snapshot, round_qty
from ..stock.contracts import consume, location_snapshot, lock_stock, post_stock, release_stock, reservation_qty, reserve_stock, return_stock, virtual_location
from .models import Allocation, Material, Movement, Order, Receipt

ZERO = Decimal(0)
Q6 = Decimal('0.000001')
OPEN = ('released', 'partial')
COST_FIELDS = {key: 'field.cost' for key in ('standard_cost', 'value', 'material_value', 'stock_value', 'unallocated_material_value')}


def lock(ctx):
    ctx.db.execute(text('SELECT pg_advisory_xact_lock(734200026)'))


def order_doc(ctx, ident, perm='mfg.read', *, locked=False):
    doc = ctx.get(Order, ident, lock=locked, entity='manufacturing_order')
    check_scope(doc, ctx.user, perm)
    return doc


def materials(ctx, ident):
    return list(ctx.db.execute(select(Material).where(Material.order_id == ident).order_by(Material.id)).scalars())


def movements(ctx, ident):
    return list(ctx.db.execute(select(Movement).where(Movement.order_id == ident).order_by(Movement.id)).scalars())


def allocations(ctx, ident):
    return list(ctx.db.execute(select(Allocation).join(Receipt, Receipt.id == Allocation.receipt_id).where(Receipt.order_id == ident)).scalars())


def issued(rows, material_id):
    return sum((row.qty * (1 if row.kind == 'issue' else -1) for row in rows if row.material_id == material_id), ZERO)


def tree_out(ctx, tree):
    result = deepcopy(tree)
    stack = [result]
    while stack:
        node = stack.pop()
        mask(node['product'], ctx.user, COST_FIELDS)
        for line in node['lines']:
            mask(line['product'], ctx.user, COST_FIELDS)
            if line['child']:
                stack.append(line['child'])
    return result


def order_out(ctx, doc):
    rows, allocated = movements(ctx, doc.id), allocations(ctx, doc.id)
    result = {key: getattr(doc, key) for key in ('id', 'number', 'product_id', 'bom_revision_id', 'qty', 'completed_qty', 'batches', 'location_id',
        'start_date', 'due_date', 'status', 'plan_suggestion_id', 'note', 'reason', 'owner_id', 'department_id', 'version')}
    result.update(snapshot=tree_out(ctx, doc.snapshot), consumption_mode='issue_consumes', cost_completeness='material_only',
        unallocated_material_value=sum((r.value * (1 if r.kind == 'issue' else -1) for r in rows), ZERO) - sum((a.value for a in allocated), ZERO))
    result['materials'] = []
    for row in materials(ctx, doc.id):
        result['materials'].append(mask({'id': row.id, 'key': row.key, 'product_id': row.product_id, 'code': row.product['code'],
            'name': row.product['name'], 'uom_code': row.product['uom_code'], 'standard_cost': row.product.get('standard_cost'), 'planned_qty': row.planned_qty,
            'issued_qty': issued(rows, row.id), 'allocated_qty': sum((a.qty for a in allocated if any(m.id == a.issue_id and m.material_id == row.id for m in rows)), ZERO),
            'reserved_qty': reservation_qty(ctx.db, 'MFG', 'mfg.order', doc.id, row.id)}, ctx.user, COST_FIELDS))
    result['movements'] = [mask({key: getattr(r, key) for key in ('id', 'material_id', 'kind', 'issue_id', 'qty', 'value', 'stock_move_id', 'lot_code',
        'supplemental', 'reason', 'created_at')}, ctx.user, COST_FIELDS) for r in rows]
    result['receipts'] = [mask({key: getattr(r, key) for key in ('id', 'number', 'qty', 'material_value', 'stock_value', 'stock_move_id', 'lot_code', 'created_at')},
        ctx.user, COST_FIELDS) for r in ctx.db.execute(select(Receipt).where(Receipt.order_id == doc.id).order_by(Receipt.id)).scalars()]
    result['allocations'] = [mask({key: getattr(a, key) for key in ('receipt_id', 'issue_id', 'qty', 'value')}, ctx.user, COST_FIELDS) for a in allocated]
    return mask(result, ctx.user, COST_FIELDS)


def rounded_need(value, decimals):
    return value.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_CEILING)


def create_order(ctx, body, *, plan_suggestion_id=None):
    lock(ctx)
    tree = technical_snapshot(ctx, body.bom_revision_id)
    item = product_snapshot(ctx.db, tree['product']['id'])
    if round_qty(body.qty, item['uom_decimals']) != body.qty:
        raise DomainError('qty_precision', 'Quantity exceeds unit precision', field='qty')
    loc = location_snapshot(ctx.db, body.location_id)
    if not loc['active'] or not loc['usable'] or loc['kind'] != 'internal':
        raise DomainError('mfg_location', 'Manufacturing requires a usable internal stock location', field='location_id')
    doc = Order(number=next_number(ctx, 'mfg.order', 'MO'), product_id=item['id'], snapshot=tree, plan_suggestion_id=plan_suggestion_id,
        owner_id=ctx.user.user_id, department_id=ctx.user.department_id, **body.model_dump())
    ctx.db.add(doc)
    ctx.db.flush()
    direct = {row['path'][0]: row for row in material_requirements(tree, body.qty, batches=body.batches)['structure'] if row['depth'] == 0}
    for line in tree['lines']:
        product = line['product']
        ctx.db.add(Material(order_id=doc.id, key=line['key'], product_id=product['id'], product=product,
            planned_qty=rounded_need(Decimal(direct[line['key']]['qty']), product['uom_decimals'])))
    ctx.db.flush()
    audit(ctx, 'MFG', 'order.create', doc.number, entity='mfg.order', entity_id=doc.id)
    return order_out(ctx, doc)


def approve_order(ctx, ident):
    lock(ctx)
    doc = ctx.get(Order, ident, lock=True)
    if doc.status != 'pending':
        raise InvalidState('Manufacturing order is not pending approval')
    for pid in sorted({doc.product_id, *(r.product_id for r in materials(ctx, ident))}):
        product_snapshot(ctx.db, pid, mark_used=True)
    doc.status = 'released'
    doc.version += 1
    audit(ctx, 'MFG', 'order.release', doc.number, entity='mfg.order', entity_id=ident)


def reject_order(ctx, ident, reason):
    lock(ctx)
    doc = ctx.get(Order, ident, lock=True)
    doc.status, doc.reason = 'rejected', reason
    doc.version += 1


def prepare(ctx, ident, body, perm):
    lock(ctx)
    doc = order_doc(ctx, ident, perm, locked=True)
    check_version(doc, body.version)
    return doc


def submit(ctx, ident, body):
    doc = prepare(ctx, ident, body, 'mfg.write')
    if doc.status not in ('draft', 'rejected'):
        raise InvalidState('Only draft or rejected manufacturing orders can be submitted')
    doc.status = 'pending'
    approvals.submit(ctx, 'mfg.order', ident, doc.number, doc.snapshot['product']['name'], ZERO, None, doc.department_id)
    return order_out(ctx, doc)


def execute_doc(ctx, ident, body):
    doc = prepare(ctx, ident, body, 'mfg.execute')
    if doc.status not in OPEN:
        raise InvalidState('Manufacturing order must be released and open')
    return doc


def reserve(ctx, ident, body):
    doc = execute_doc(ctx, ident, body)
    rows = materials(ctx, ident)
    lock_stock(ctx.db, [r.product_id for r in rows])
    facts = movements(ctx, ident)
    for row in rows:
        remaining = row.planned_qty - issued(facts, row.id) - reservation_qty(ctx.db, 'MFG', 'mfg.order', ident, row.id)
        if remaining > 0:
            reserve_stock(ctx, product_id=row.product_id, location_id=doc.location_id, qty=remaining,
                origin_module='MFG', origin_type='mfg.order', origin_id=ident, origin_line_id=row.id, reference=doc.number, partial=True)
    audit(ctx, 'MFG', 'order.reserve', doc.number, entity='mfg.order', entity_id=ident)
    return order_out(ctx, doc)


def issue(ctx, ident, body):
    doc = execute_doc(ctx, ident, body)
    row = ctx.get(Material, body.material_id)
    if row.order_id != ident:
        raise DomainError('mfg_material', 'Material does not belong to this order')
    remaining = row.planned_qty - issued(movements(ctx, ident), row.id)
    if body.supplemental and not (body.reason or '').strip():
        raise DomainError('reason_required', 'Supplemental consumption requires a reason', field='reason')
    if body.qty > remaining and not body.supplemental:
        raise Conflict('mfg_issue_exceeds_plan', 'Consumption exceeds the plan; use supplemental issue with a reason')
    for move in consume(ctx, product_id=row.product_id, location_id=doc.location_id, to_location_id=virtual_location(ctx.db, 'production'), qty=body.qty,
        origin_module='MFG', origin_type='mfg.issue', origin_id=ident, origin_line_id=row.id, reservation_origin_type='mfg.order',
        reservation_origin_id=ident, lot_code=body.lot_code, reference=doc.number):
        ctx.db.add(Movement(order_id=ident, material_id=row.id, kind='issue', qty=move['qty'], value=move['value'], stock_move_id=move['id'],
            lot_code=body.lot_code, supplemental=body.supplemental, reason=body.reason, user_id=ctx.user.user_id))
    ctx.db.flush()
    audit(ctx, 'MFG', 'material.issue', doc.number, entity='mfg.order', entity_id=ident, detail={'reason': body.reason, 'supplemental': body.supplemental})
    return order_out(ctx, doc)


def return_material(ctx, ident, body):
    doc = execute_doc(ctx, ident, body)
    original = ctx.get(Movement, body.issue_id)
    if original.order_id != ident or original.kind != 'issue':
        raise DomainError('mfg_issue', 'Return must reference an original issue in this order')
    returned = [r for r in movements(ctx, ident) if r.issue_id == original.id]
    allocated = [a for a in allocations(ctx, ident) if a.issue_id == original.id]
    remaining = original.qty - sum((r.qty for r in returned), ZERO) - sum((a.qty for a in allocated), ZERO)
    if body.qty > remaining:
        raise Conflict('mfg_return_allocated', 'Return exceeds unreturned material not yet allocated to finished output')
    used_qty = original.qty - remaining
    used_value = sum((r.value for r in returned), ZERO) + sum((a.value for a in allocated), ZERO)
    with localcontext() as lc:
        lc.prec = 40
        value = original.value - used_value if body.qty == remaining else (original.value * (used_qty + body.qty) / original.qty).quantize(Q6) - used_value
    move = return_stock(ctx, move_id=original.stock_move_id, qty=body.qty, origin_module='MFG', origin_type='mfg.return', origin_id=ident,
        origin_line_id=original.material_id, reference=doc.number, note=body.reason, value=value)
    ctx.db.add(Movement(order_id=ident, material_id=original.material_id, kind='return', issue_id=original.id, qty=body.qty, value=move['value'],
        stock_move_id=move['id'], lot_code=original.lot_code, reason=body.reason, user_id=ctx.user.user_id))
    ctx.db.flush()
    audit(ctx, 'MFG', 'material.return', doc.number, entity='mfg.order', entity_id=ident, detail={'reason': body.reason})
    return order_out(ctx, doc)


def finish(ctx, ident, body):
    doc = execute_doc(ctx, ident, body)
    destination = location_snapshot(ctx.db, body.to_location_id or doc.location_id)
    if not destination['active'] or not (destination['kind'] == 'quality' or destination['kind'] == 'internal' and destination['usable']):
        raise DomainError('mfg_completion_location', 'Completion requires a usable internal or active quarantine location', field='to_location_id')
    target = doc.completed_qty + body.qty
    if target > doc.qty:
        raise Conflict('mfg_over_completion', 'Completion exceeds manufacturing order quantity')
    from ...kernel.plugin import registry
    if registry.get('ROUTE'):
        from ..route.contracts import check_completion
        check_completion(ctx, ident, target)
    item = doc.snapshot['product']
    if round_qty(body.qty, item['uom_decimals']) != body.qty:
        raise DomainError('qty_precision', 'Quantity exceeds unit precision', field='qty')
    rows, facts, assigned = materials(ctx, ident), movements(ctx, ident), allocations(ctx, ident)
    lock_stock(ctx.db, [doc.product_id, *(r.product_id for r in rows)])
    planned, total_value = [], ZERO
    with localcontext() as lc:
        lc.prec = 40
        for row in rows:
            issues = [f for f in facts if f.material_id == row.id and f.kind == 'issue']
            allocated_qty = sum((a.qty for a in assigned if a.issue_id in {i.id for i in issues}), ZERO)
            required = rounded_need(row.planned_qty * target / doc.qty, row.product['uom_decimals']) - allocated_qty
            available = issued(facts, row.id) - allocated_qty
            if available < required:
                raise Conflict('mfg_material_shortage', 'Consume required materials before posting this completion', details={'material_id': row.id, 'required_qty': required, 'available_qty': available})
            left = available if target == doc.qty else max(required, ZERO)
            for original in issues:
                used = [f for f in facts if f.issue_id == original.id] + [a for a in assigned if a.issue_id == original.id]
                used_qty, used_value = sum((a.qty for a in used), ZERO), sum((a.value for a in used), ZERO)
                remaining = original.qty - used_qty
                take = min(left, remaining)
                if take <= 0:
                    continue
                value = original.value - used_value if take == remaining else (original.value * (used_qty + take) / original.qty).quantize(Q6) - used_value
                planned.append({'issue_id': original.id, 'qty': take, 'value': value})
                total_value += value
                left -= take
    number = next_number(ctx, 'mfg.receipt', 'MF')
    move = post_stock(ctx, product_id=doc.product_id, qty=body.qty, from_location_id=virtual_location(ctx.db, 'production'), to_location_id=destination['id'],
        unit_cost=(total_value / body.qty).quantize(Q6), stock_value=total_value, lot_code=body.lot_code, origin_module='MFG', origin_type='mfg.receipt',
        origin_id=ident, reference=number)
    receipt = Receipt(order_id=ident, number=number, qty=body.qty, material_value=total_value, stock_value=move['value'],
        stock_move_id=move['id'], lot_code=body.lot_code, user_id=ctx.user.user_id)
    ctx.db.add(receipt)
    ctx.db.flush()
    for allocation in planned:
        ctx.db.add(Allocation(receipt_id=receipt.id, **allocation))
    doc.completed_qty = target
    doc.status = 'done' if target == doc.qty else 'partial'
    if doc.status == 'done':
        release_stock(ctx, 'MFG', 'mfg.order', ident)
    ctx.db.flush()
    audit(ctx, 'MFG', 'receipt.post', number, entity='mfg.order', entity_id=ident)
    return order_out(ctx, doc)


def cancel(ctx, ident, body):
    doc = prepare(ctx, ident, body, 'mfg.write')
    if doc.status not in ('draft', 'rejected', 'pending', 'released') or doc.completed_qty or any(issued(movements(ctx, ident), r.id) for r in materials(ctx, ident)):
        raise InvalidState('Cancel only before completion and after returning all issued material')
    release_stock(ctx, 'MFG', 'mfg.order', ident)
    approvals.cancel_pending(ctx, 'mfg.order', ident, body.reason)
    doc.status, doc.reason = 'cancelled', body.reason
    audit(ctx, 'MFG', 'order.cancel', doc.number, entity='mfg.order', entity_id=ident, detail={'reason': body.reason})
    return order_out(ctx, doc)


def close(ctx, ident, body):
    doc = execute_doc(ctx, ident, body)
    if doc.completed_qty == 0:
        raise InvalidState('Return all material and cancel an uncompleted order instead')
    if any(issued(movements(ctx, ident), r.id) != sum((a.qty for a in allocations(ctx, ident) if a.issue_id in {m.id for m in movements(ctx, ident) if m.material_id == r.id}), ZERO) for r in materials(ctx, ident)):
        raise Conflict('mfg_unallocated_material', 'Return unallocated material before closing a partial manufacturing order')
    release_stock(ctx, 'MFG', 'mfg.order', ident)
    doc.status, doc.reason = 'closed', body.reason
    audit(ctx, 'MFG', 'order.close', doc.number, entity='mfg.order', entity_id=ident, detail={'reason': body.reason})
    return order_out(ctx, doc)
