from copy import deepcopy
from decimal import Decimal, localcontext

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from ...kernel import approvals
from ...kernel.context import check_scope, check_version, mask
from ...kernel.errors import Conflict, DomainError, InvalidState
from ...kernel.services import audit, next_number
from ..master.contracts import partner_snapshot, product_snapshot, round_qty
from ..purchase.contracts import receive_service, service_order
from ..stock.contracts import location_snapshot, lock_stock, post_stock, return_stock, subcontract_location, virtual_location
from .models import Material, Movement, Receipt, Task

ZERO = Decimal('0')
Q6 = Decimal('0.000001')
OPEN = ('released', 'partial')
COST_FIELDS = {key: 'field.cost' for key in ('value', 'material_value', 'fee_value', 'stock_value')}
QUOTE_FIELDS = {key: 'field.quote' for key in ('unit_price', 'tax_rate', 'net_amount', 'tax_amount', 'gross_amount', 'exchange_rate')}


def task_doc(ctx, ident, perm='subcon.read', *, lock=False):
    row = ctx.get(Task, ident, lock=lock, entity='subcontract_task')
    check_scope(row, ctx.user, perm)
    return row


def materials(ctx, ident):
    return list(ctx.db.execute(select(Material).where(Material.task_id == ident).order_by(Material.id)).scalars())


def movements(ctx, ident):
    return list(ctx.db.execute(select(Movement).where(Movement.task_id == ident).order_by(Movement.id)).scalars())


def receipts(ctx, ident):
    return list(ctx.db.execute(select(Receipt).where(Receipt.task_id == ident).order_by(Receipt.id)).scalars())


def totals(facts, material_id):
    return {kind: sum((row.qty for row in facts if row.material_id == material_id and row.kind == kind), ZERO)
            for kind in ('send', 'return', 'consume', 'loss')}


def at_supplier(values):
    return values['send'] - values['return'] - values['consume'] - values['loss']


def mask_task(ctx, data):
    data = deepcopy(data)
    mask(data['fee_basis'], ctx.user, QUOTE_FIELDS)
    for row in data['movements']:
        mask(row, ctx.user, COST_FIELDS)
    for row in data['receipts']:
        mask(row, ctx.user, COST_FIELDS)
        mask(row['fee'], ctx.user, QUOTE_FIELDS)
    return data


def task_out(ctx, doc):
    data = {key: getattr(doc, key) for key in ('id', 'number', 'partner_id', 'partner_name', 'product_id', 'product', 'qty', 'completed_qty',
        'location_id', 'custody_location_id', 'due_date', 'purchase_order_id', 'purchase_order_line_id', 'service_qty', 'fee_basis',
        'reference', 'note', 'status', 'reason', 'owner_id', 'department_id', 'version')}
    facts = movements(ctx, doc.id)
    data['materials'] = []
    for row in materials(ctx, doc.id):
        values = totals(facts, row.id)
        data['materials'].append({'id': row.id, 'product_id': row.product_id, 'product': row.product, 'ownership': row.ownership,
            'qty': row.qty, 'sent_qty': values['send'], 'returned_qty': values['return'], 'consumed_qty': values['consume'],
            'lost_qty': values['loss'], 'at_supplier_qty': at_supplier(values) if row.ownership == 'company' else ZERO})
    data['movements'] = [{key: getattr(row, key) for key in ('id', 'material_id', 'kind', 'send_id', 'receipt_number', 'qty', 'value',
        'stock_move_id', 'lot_code', 'reason', 'created_at')} for row in facts]
    data['receipts'] = [{key: getattr(row, key) for key in ('id', 'number', 'qty', 'service_qty', 'material_value', 'fee_value', 'stock_value',
        'fee', 'stock_move_id', 'purchase_receipt_id', 'purchase_receipt_line_id', 'lot_code', 'reason', 'created_at')} for row in receipts(ctx, doc.id)]
    return mask_task(ctx, data)


def product_basis(db, ident):
    row = product_snapshot(db, ident)
    if row['kind'] == 'service':
        raise DomainError('subcon_physical_product', 'Subcontract output and materials must be physical products')
    return {key: row[key] for key in ('id', 'code', 'name', 'kind', 'tracking', 'uom_code', 'uom_decimals')}


def precision(qty, product):
    if round_qty(qty, product['uom_decimals']) != qty:
        raise DomainError('qty_precision', 'Quantity exceeds unit precision', field='qty')


def usable_location(ctx, ident):
    row = location_snapshot(ctx.db, ident)
    if not row['active'] or row['kind'] != 'internal' or not row['usable']:
        raise DomainError('subcon_location', 'Company supply requires an active usable internal location')
    return row


def create_preflight(ctx, body):
    service_order(ctx, body.purchase_order_id, body.purchase_order_line_id, body.partner_id)


def fee_preflight(ctx, doc, *, perm='purchase.read', lock=False):
    return service_order(ctx, doc.purchase_order_id, doc.purchase_order_line_id, doc.partner_id, perm=perm, lock=lock)


def valid_fee(doc, current):
    for key in ('revision', 'currency_code', 'exchange_rate', 'qty', 'unit_price', 'tax_rate'):
        if jsonable_encoder(current[key]) != doc.fee_basis[key]:
            raise Conflict('subcon_purchase_basis_changed', 'Processing purchase basis changed; create a new task for the revised agreement')
    if current['status'] not in ('confirmed', 'partial'):
        raise InvalidState('Processing requires an open confirmed service purchase order')


def create_task(ctx, body):
    partner = partner_snapshot(ctx.db, body.partner_id, 'supplier')
    fee = service_order(ctx, body.purchase_order_id, body.purchase_order_line_id, body.partner_id, lock=True)
    if fee['status'] not in ('confirmed', 'partial') or body.service_qty > fee['open_qty']:
        raise DomainError('subcon_service_basis', 'Processing requires a confirmed service purchase balance')
    precision(body.service_qty, fee)
    product = product_basis(ctx.db, body.product_id)
    precision(body.qty, product)
    usable_location(ctx, body.location_id)
    if len({row.product_id for row in body.materials}) != len(body.materials) or any(row.product_id == body.product_id for row in body.materials):
        raise DomainError('subcon_materials', 'Materials must be unique and different from the output')
    doc = Task(number=next_number(ctx, 'subcon.task', 'SC'), product=product, partner_name=partner['name'], fee_basis=jsonable_encoder(fee),
        custody_location_id=0, owner_id=ctx.user.user_id, department_id=ctx.user.department_id, **body.model_dump(exclude={'materials'}))
    ctx.db.add(doc)
    ctx.db.flush()
    doc.custody_location_id = subcontract_location(ctx, doc.id, doc.partner_id)
    for row in body.materials:
        snap = product_basis(ctx.db, row.product_id)
        precision(row.qty, snap)
        ctx.db.add(Material(task_id=doc.id, product=snap, **row.model_dump()))
    ctx.db.flush()
    audit(ctx, 'SUBCON', 'task.create', doc.number, entity='subcon.task', entity_id=doc.id)
    return task_out(ctx, doc)


def commitment(ctx, doc):
    fee = fee_preflight(ctx, doc, lock=True)
    valid_fee(doc, fee)
    tasks = ctx.db.execute(select(Task).where(Task.purchase_order_line_id == doc.purchase_order_line_id,
        Task.id != doc.id, Task.status.in_(('pending', 'released', 'partial')))).scalars()
    outstanding = doc.service_qty - sum((row.service_qty for row in receipts(ctx, doc.id)), ZERO)
    for task in tasks:
        outstanding += task.service_qty - sum((row.service_qty for row in receipts(ctx, task.id)), ZERO)
    if outstanding > fee['open_qty']:
        raise Conflict('subcon_service_overcommit', 'Subcontract commitments exceed the actual service purchase balance')


def approve_task(ctx, ident):
    doc = ctx.get(Task, ident, lock=True)
    if doc.status != 'pending':
        raise InvalidState('Subcontract task is not pending approval')
    commitment(ctx, doc)
    for ident in sorted({doc.product_id, *(row.product_id for row in materials(ctx, doc.id))}):
        product_snapshot(ctx.db, ident, mark_used=True)
    doc.status, doc.reason = 'released', None
    doc.version += 1
    audit(ctx, 'SUBCON', 'task.release', doc.number, entity='subcon.task', entity_id=doc.id)


def reject_task(ctx, ident, reason):
    doc = ctx.get(Task, ident, lock=True)
    doc.status, doc.reason = 'rejected', reason
    doc.version += 1


def prepare(ctx, ident, body, perm='subcon.execute', *, allow_done=False):
    doc = task_doc(ctx, ident, perm, lock=True)
    check_version(doc, body.version)
    if perm == 'subcon.execute' and doc.status not in (*OPEN, 'done' if allow_done else ''):
        raise InvalidState('Subcontract task must be released and open')
    return doc


def submit(ctx, ident, body):
    doc = prepare(ctx, ident, body, 'subcon.write')
    if doc.status not in ('draft', 'rejected'):
        raise InvalidState('Only draft or rejected tasks can be submitted')
    commitment(ctx, doc)
    doc.status = 'pending'
    amount = Decimal(doc.fee_basis['unit_price']) * doc.service_qty
    approvals.submit(ctx, 'subcon.task', doc.id, doc.number, doc.partner_name, amount, doc.fee_basis['currency_code'], doc.department_id)
    return task_out(ctx, doc)


def material_doc(ctx, doc, ident):
    row = ctx.get(Material, ident)
    if row.task_id != doc.id:
        raise DomainError('subcon_material', 'Material must belong to this subcontract task')
    return row


def custody(ctx, doc):
    ident = subcontract_location(ctx, doc.id, doc.partner_id)
    if ident != doc.custody_location_id:
        raise DomainError('subcon_custody_location', 'Task custody location does not match')
    return ident


def add_movement(ctx, doc, row, body, kind, *, move=None, send_id=None, receipt_number=None, lot_code=None):
    fact = Movement(task_id=doc.id, material_id=row.id, kind=kind, qty=body.qty, value=move['value'] if move else ZERO,
        stock_move_id=move['id'] if move else None, lot_code=lot_code or getattr(body, 'lot_code', None), reason=getattr(body, 'reason', None),
        send_id=send_id, receipt_number=receipt_number, user_id=ctx.user.user_id)
    ctx.db.add(fact)
    ctx.db.flush()
    return fact


def send(ctx, ident, body):
    doc = prepare(ctx, ident, body)
    row = material_doc(ctx, doc, body.material_id)
    if row.ownership != 'company':
        raise DomainError('subcon_supplier_owned', 'Supplier-owned material does not move through company inventory')
    values = totals(movements(ctx, ident), row.id)
    if values['send'] - values['return'] + body.qty > row.qty:
        raise Conflict('subcon_send_exceeds_plan', 'Supply exceeds the unreturned material plan')
    precision(body.qty, row.product)
    usable_location(ctx, doc.location_id)
    target = custody(ctx, doc)
    move = post_stock(ctx, product_id=row.product_id, qty=body.qty, from_location_id=doc.location_id, to_location_id=target,
        lot_code=body.lot_code, origin_module='SUBCON', origin_type='subcon.send', origin_id=ident, origin_line_id=row.id, reference=doc.number)
    add_movement(ctx, doc, row, body, 'send', move=move)
    audit(ctx, 'SUBCON', 'material.send', doc.number, entity='subcon.task', entity_id=ident)
    return task_out(ctx, doc)


def return_material(ctx, ident, body):
    doc = prepare(ctx, ident, body, allow_done=True)
    original = ctx.get(Movement, body.send_id)
    if original.task_id != ident or original.kind != 'send':
        raise DomainError('subcon_send', 'Return must reference an original supply in this task')
    row = material_doc(ctx, doc, original.material_id)
    facts = movements(ctx, ident)
    returned = sum((fact.qty for fact in facts if fact.send_id == original.id and fact.kind == 'return'), ZERO)
    if body.qty > original.qty - returned or body.qty > at_supplier(totals(facts, row.id)):
        raise Conflict('subcon_return_exceeds_balance', 'Return exceeds unconsumed company material at the supplier')
    precision(body.qty, row.product)
    custody(ctx, doc)
    usable_location(ctx, doc.location_id)
    move = return_stock(ctx, move_id=original.stock_move_id, qty=body.qty, origin_module='SUBCON', origin_type='subcon.return',
        origin_id=ident, origin_line_id=row.id, reference=doc.number, note=body.reason)
    add_movement(ctx, doc, row, body, 'return', move=move, send_id=original.id, lot_code=original.lot_code)
    audit(ctx, 'SUBCON', 'material.return', doc.number, entity='subcon.task', entity_id=ident, detail={'reason': body.reason})
    return task_out(ctx, doc)


def consume_material(ctx, doc, row, body, kind, *, receipt_number=None):
    values = totals(movements(ctx, doc.id), row.id)
    if values['consume'] + values['loss'] + body.qty > row.qty:
        raise Conflict('subcon_consumption_exceeds_plan', 'Consumption and loss exceed the frozen material plan')
    precision(body.qty, row.product)
    move = None
    if row.ownership == 'company':
        if body.qty > at_supplier(values):
            raise Conflict('subcon_material_balance', 'Consumption exceeds company material remaining at the supplier')
        move = post_stock(ctx, product_id=row.product_id, qty=body.qty, from_location_id=doc.custody_location_id,
            to_location_id=virtual_location(ctx.db, 'production' if kind == 'consume' else 'scrap'), lot_code=body.lot_code,
            origin_module='SUBCON', origin_type=f'subcon.{kind}', origin_id=doc.id, origin_line_id=row.id,
            reference=doc.number, note=getattr(body, 'reason', None))
    return add_movement(ctx, doc, row, body, kind, move=move, receipt_number=receipt_number)


def loss(ctx, ident, body):
    doc = prepare(ctx, ident, body, allow_done=True)
    row = material_doc(ctx, doc, body.material_id)
    custody(ctx, doc)
    consume_material(ctx, doc, row, body, 'loss')
    audit(ctx, 'SUBCON', 'material.loss', doc.number, entity='subcon.task', entity_id=ident, detail={'reason': body.reason})
    return task_out(ctx, doc)


def receive(ctx, ident, body):
    doc = prepare(ctx, ident, body)
    target = doc.completed_qty + body.qty
    if target > doc.qty:
        raise Conflict('subcon_over_receipt', 'Receipt exceeds the subcontract output balance')
    precision(body.qty, doc.product)
    rows = {row.id: row for row in materials(ctx, ident)}
    if len(body.consumption) != len(rows) or {row.material_id for row in body.consumption} != set(rows):
        raise DomainError('subcon_consumption_lines', 'Every frozen material must have one actual consumption line')
    current = fee_preflight(ctx, doc, perm='purchase.receive', lock=True)
    valid_fee(doc, current)
    if current['version'] != body.purchase_version:
        raise Conflict('version_conflict', 'The processing purchase order changed; reload and retry', details={'current_version': current['version']})
    destination = location_snapshot(ctx.db, body.to_location_id or doc.location_id)
    if not destination['active'] or not (destination['kind'] == 'quality' or destination['kind'] == 'internal' and destination['usable']):
        raise DomainError('subcon_receipt_location', 'Processed output requires a usable internal or quarantine destination')
    previous = sum((row.service_qty for row in receipts(ctx, ident)), ZERO)
    with localcontext() as lc:
        lc.prec = 40
        cumulative = doc.service_qty if target == doc.qty else round_qty(doc.service_qty * target / doc.qty, current['uom_decimals'])
    fee_qty = cumulative - previous
    if fee_qty <= 0:
        raise DomainError('subcon_service_precision', 'Partial output is too small for the service unit precision')
    fee = receive_service(ctx, order_id=doc.purchase_order_id, order_line_id=doc.purchase_order_line_id, partner_id=doc.partner_id,
        qty=fee_qty, version=body.purchase_version, location_id=doc.location_id, reason=body.reason)
    custody(ctx, doc)
    lock_stock(ctx.db, sorted({doc.product_id, *(row.product_id for row in rows.values() if row.ownership == 'company')}))
    number = next_number(ctx, 'subcon.receipt', 'SR')
    material_value = sum((consume_material(ctx, doc, rows[line.material_id], line, 'consume', receipt_number=number).value
        for line in body.consumption if line.qty), ZERO)
    fee_value = (fee['net_amount'] * fee['exchange_rate']).quantize(Q6)
    stock_value = material_value + fee_value
    move = post_stock(ctx, product_id=doc.product_id, qty=body.qty, from_location_id=virtual_location(ctx.db, 'production'),
        to_location_id=destination['id'], lot_code=body.lot_code, stock_value=stock_value, origin_module='SUBCON',
        origin_type='subcon.receipt', origin_id=ident, reference=number, note=body.reason)
    record = Receipt(task_id=ident, number=number, qty=body.qty, service_qty=fee_qty, material_value=material_value,
        fee_value=fee_value, stock_value=stock_value, stock_move_id=move['id'], fee=jsonable_encoder(fee),
        purchase_receipt_id=fee['receipt_id'], purchase_receipt_line_id=fee['receipt_line_id'],
        lot_code=body.lot_code, reason=body.reason, user_id=ctx.user.user_id)
    ctx.db.add(record)
    doc.completed_qty = target
    doc.status = 'done' if target == doc.qty else 'partial'
    ctx.db.flush()
    audit(ctx, 'SUBCON', 'receipt.post', record.number, entity='subcon.task', entity_id=ident, detail={'reason': body.reason})
    return task_out(ctx, doc)


def close(ctx, ident, body):
    doc = prepare(ctx, ident, body, allow_done=True)
    facts = movements(ctx, ident)
    if any(row.ownership == 'company' and at_supplier(totals(facts, row.id)) for row in materials(ctx, ident)):
        raise Conflict('subcon_material_remains', 'Return or account for all company material before closing the task')
    doc.status, doc.reason = 'closed', body.reason
    audit(ctx, 'SUBCON', 'task.close', doc.number, entity='subcon.task', entity_id=ident, detail={'reason': body.reason})
    return task_out(ctx, doc)


def cancel(ctx, ident, body):
    doc = prepare(ctx, ident, body, 'subcon.write')
    if doc.status not in ('draft', 'pending', 'rejected') or movements(ctx, ident) or receipts(ctx, ident):
        raise InvalidState('Executed tasks must close their balance, not erase business facts')
    approvals.cancel_pending(ctx, 'subcon.task', ident, body.reason)
    doc.status, doc.reason = 'cancelled', body.reason
    audit(ctx, 'SUBCON', 'task.cancel', doc.number, entity='subcon.task', entity_id=ident, detail={'reason': body.reason})
    return task_out(ctx, doc)
