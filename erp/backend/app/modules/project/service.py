from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from ...kernel import approvals, clock
from ...kernel.context import check_scope, check_version, mask
from ...kernel.errors import Conflict, DomainError, InvalidState
from ...kernel.services import audit, emit, next_number
from ..boq.contracts import published_snapshot, reserve_scope
from ..master.contracts import currency_decimals, product_snapshot, tax_rate
from ..stock.contracts import location_snapshot
from ..trade.contracts import scoped_contract_snapshot
from .models import Measurement, Project

ZERO = Decimal(0)
MONEY = ('net_work_amount', 'tax_work_amount', 'gross_work_amount', 'retention_amount', 'advance_recovery_amount', 'deduction_amount', 'payable_amount')


def project_doc(ctx, ident, perm='project.read', lock=False):
    row = ctx.db.execute(select(Project).where(Project.id == ident).with_for_update().execution_options(populate_existing=True)).scalar_one_or_none() if lock else ctx.db.get(Project, ident)
    if row is None:
        row = ctx.get(Project, ident)
    check_scope(row, ctx.user, perm)
    return row


def measurement_doc(ctx, ident, perm='project.read', lock=False):
    row = ctx.get(Measurement, ident)
    project_doc(ctx, row.project_id, perm, lock=lock)
    if lock:
        row = ctx.db.execute(select(Measurement).where(Measurement.id == ident).with_for_update().execution_options(populate_existing=True)).scalar_one()
    check_scope(row, ctx.user, perm)
    return row


def approved(ctx, project_id):
    return list(ctx.db.execute(select(Measurement).where(Measurement.project_id == project_id, Measurement.status == 'approved').order_by(Measurement.id)).scalars())


def progress(ctx, project):
    values = {line['key']: ZERO for line in project.tasks}
    for doc in approved(ctx, project.id):
        for key, qty in doc.basis['delta_qty'].items():
            values[key] += Decimal(qty)
    return {line['key']: {'contracted_qty': line['qty'], 'recognized_qty': values[line['key']],
        'remaining_qty': Decimal(line['qty']) - values[line['key']]} for line in project.tasks}


def project_out(ctx, row):
    data = {key: getattr(row, key) for key in ('id', 'code', 'title', 'boq_revision_id', 'contract_id', 'status', 'version', 'note', 'reject_reason',
        'retention_percent', 'advance_recovery_percent', 'advance_cap_amount', 'tax_rate', 'owner_id', 'department_id')}
    data['tasks'], data['contract'], data['scope'] = deepcopy(row.tasks), deepcopy(row.contract), deepcopy(row.scope)
    data['progress'] = progress(ctx, row)
    for task in data['tasks']:
        mask(task, ctx.user, {'unit_price': 'field.cost'})
    mask(data['contract'], ctx.user, {'terms': 'field.cost'})
    return mask(data, ctx.user, {key: 'field.cost' for key in ('scope', 'retention_percent', 'advance_recovery_percent', 'advance_cap_amount', 'tax_rate')})


def measurement_out(ctx, row):
    data = {key: getattr(row, key) for key in ('id', 'number', 'project_id', 'correction_of_id', 'period', 'location', 'reason', 'deduction_amount',
        'status', 'version', 'review_reason', 'approved_by', 'approved_at', 'owner_id', 'department_id')}
    data['lines'] = deepcopy(row.lines)
    for line in data['lines']:
        mask(line, ctx.user, {'unit_price': 'field.cost'})
    data['basis'] = deepcopy(row.basis)
    data['delta_qty'] = deepcopy(row.basis['delta_qty']) if row.basis else None
    data.update({key: row.basis[key] if row.basis else None for key in MONEY})
    return mask(data, ctx.user, {key: 'field.cost' for key in (*MONEY, 'basis')})


def tasks(ctx, scope, incoming):
    materials = [material for line in incoming for material in line.materials]
    if len(materials) > 1000 or len({material.key for material in materials}) != len(materials):
        raise DomainError('project_material_identity', 'A project supports at most 1,000 uniquely identified material lines')
    if len({line.key for line in incoming}) != len(incoming):
        raise DomainError('project_duplicate_task', 'Task identities must be unique')
    items = {line['key']: line for line in scope['lines'] if line['kind'] == 'item'}
    result = []
    for task in incoming:
        source = items.get(task.key)
        if source is None or task.qty > Decimal(source['qty']):
            raise DomainError('project_scope', 'Tasks must use published BOQ items within their quantities')
        if source['contract_unit_price'] is None:
            raise DomainError('project_price_unknown', 'Contracted work requires an explicit agreed unit price')
        mapped = []
        for material in task.materials:
            product = product_snapshot(ctx.db, material.product_id, mark_used=True)
            location = location_snapshot(ctx.db, material.location_id)
            if product['is_service'] or not location['active'] or not location['usable'] or location['kind'] != 'internal':
                raise DomainError('project_material_scope', 'Project materials require active physical products and usable internal locations')
            if material.qty.quantize(Decimal(1).scaleb(-product['uom_decimals'])) != material.qty:
                raise DomainError('project_material_precision', 'Material quantity exceeds its unit precision')
            mapped.append({**material.model_dump(mode='json'), 'product': {key: product[key] for key in ('id', 'code', 'name', 'uom_id', 'uom_code', 'uom_decimals')}})
        result.append({**task.model_dump(mode='json'), 'materials': mapped, 'name': source['name'], 'uom_id': source['uom_id'],
            'uom': source['uom'], 'unit_price': source['contract_unit_price']})
    return result


def create(ctx, body):
    scope = published_snapshot(ctx, body.boq_revision_id)
    contract = scoped_contract_snapshot(ctx, body.contract_id)
    if scope['direction'] != 'income' or contract['kind'] != 'sales' or scope['currency_code'] != contract['currency_code']:
        raise DomainError('project_contract_mismatch', 'Engineering scope requires a sales contract in the same currency')
    row = Project(code=body.code.strip(), title=body.title.strip(), boq_revision_id=body.boq_revision_id, contract_id=body.contract_id,
        scope=scope, contract=contract, tasks=tasks(ctx, scope, body.tasks), retention_percent=body.retention_percent,
        advance_recovery_percent=body.advance_recovery_percent, advance_cap_amount=body.advance_cap_amount,
        tax_rate=tax_rate(ctx.db, body.tax_id), note=body.note, owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'PROJECT', 'agreement.create', row.code, entity='project.agreement', entity_id=row.id)
    return project_out(ctx, row)


def update(ctx, ident, body):
    row = project_doc(ctx, ident, 'project.write', lock=True)
    if row.status not in ('draft', 'rejected'):
        raise InvalidState('Only draft or rejected project agreements can be edited')
    check_version(row, body.version)
    row.title, row.tasks, row.note = body.title.strip(), tasks(ctx, row.scope, body.tasks), body.note
    row.status, row.reject_reason = 'draft', None
    ctx.db.flush()
    audit(ctx, 'PROJECT', 'agreement.save', row.code, entity='project.agreement', entity_id=row.id)
    return project_out(ctx, row)


def submit(ctx, ident, body):
    row = project_doc(ctx, ident, 'project.write', lock=True)
    if row.status != 'draft':
        raise InvalidState('Only draft project agreements can be submitted')
    check_version(row, body.version)
    published_snapshot(ctx, row.boq_revision_id)
    current = scoped_contract_snapshot(ctx, row.contract_id)
    if current['version'] != row.contract['version']:
        raise Conflict('project_contract_changed', 'Contract changed; recreate the draft agreement')
    row.status = 'pending'
    amount = sum((Decimal(task['qty']) * Decimal(task['unit_price']) for task in row.tasks), ZERO)
    approvals.submit(ctx, 'project.agreement', row.id, row.code, row.title, amount, row.contract['currency_code'], row.department_id)
    return project_out(ctx, row)


def approve(ctx, ident):
    ctx.require('project.approve', 'field.cost')
    row = project_doc(ctx, ident, 'project.approve', lock=True)
    if row.status != 'pending':
        raise InvalidState('Project agreement is not awaiting approval')
    reserve_scope(ctx, row.boq_revision_id, 'PROJECT', 'project.agreement', row.id, {task['key']: task['qty'] for task in row.tasks})
    row.status = 'active'
    row.version += 1
    ctx.db.flush()
    audit(ctx, 'PROJECT', 'agreement.activate', row.code, entity='project.agreement', entity_id=row.id)


def reject(ctx, ident, reason):
    ctx.require('project.approve')
    row = project_doc(ctx, ident, 'project.approve', lock=True)
    if row.status != 'pending':
        raise InvalidState('Project agreement is not awaiting approval')
    row.status, row.reject_reason = 'rejected', reason
    row.version += 1


def correction_target(ctx, project_id, ident):
    target = measurement_doc(ctx, ident, 'project.write')
    if target.project_id != project_id or target.status != 'approved':
        raise DomainError('project_correction_target', 'Correct an approved measurement in the same project')
    successor = ctx.db.execute(select(Measurement.id).where(Measurement.correction_of_id == ident, Measurement.status == 'approved')).first()
    if successor:
        raise Conflict('project_correction_conflict', 'This historical measurement already has an approved correction')
    return target


def create_measurement(ctx, ident, body):
    project = project_doc(ctx, ident, 'project.write', lock=True)
    if project.status != 'active':
        raise InvalidState('Measurements require an active project agreement')
    target = correction_target(ctx, ident, body.correction_of_id) if body.correction_of_id else None
    if len({line.key for line in body.lines}) != len(body.lines):
        raise DomainError('project_duplicate_line', 'Measurement identities must be unique')
    scope = {task['key']: task for task in project.tasks}
    if any(line.key not in scope for line in body.lines):
        raise DomainError('project_measurement_scope', 'Measure only contracted tasks')
    if target and {line.key for line in body.lines} != {line['key'] for line in target.lines}:
        raise DomainError('project_correction_scope', 'A correction must replace exactly the original measured items')
    current = progress(ctx, project)
    lines = []
    for line in body.lines:
        if target and line.mode == 'cumulative':
            raise DomainError('project_cumulative_correction', 'Historical replacements require incremental declarations')
        prior = Decimal(current[line.key]['recognized_qty'])
        declared = line.declared_qty - prior if line.mode == 'cumulative' else line.declared_qty
        if declared < ZERO:
            raise DomainError('project_cumulative_below_recognized', 'Cumulative declaration cannot be below already recognized work; correct historical measurements instead')
        lines.append({**scope[line.key], **line.model_dump(mode='json'), 'declared_input_qty': str(line.declared_qty),
            'prior_recognized_qty': str(prior), 'declared_qty': str(declared), 'recognized_qty': None, 'disputed_qty': None})
    row = Measurement(number=next_number(ctx, 'project.measurement', 'MSR'), project_id=ident, correction_of_id=body.correction_of_id,
        period=body.period, location=body.location.strip(), reason=body.reason.strip(), deduction_amount=body.deduction_amount,
        lines=lines,
        owner_id=ctx.user.user_id, department_id=project.department_id)
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'PROJECT', 'measurement.create', row.number, entity='project.measurement', entity_id=row.id,
        detail={'correction_of_id': row.correction_of_id, 'reason': row.reason})
    return measurement_out(ctx, row)


def submit_measurement(ctx, ident, body):
    row = measurement_doc(ctx, ident, 'project.write', lock=True)
    if row.status != 'draft':
        raise InvalidState('Only draft measurements can be submitted')
    check_version(row, body.version)
    row.status = 'pending'
    ctx.db.flush()
    audit(ctx, 'PROJECT', 'measurement.submit', row.number, entity='project.measurement', entity_id=row.id)
    return measurement_out(ctx, row)


def approve_measurement(ctx, ident, body):
    row = measurement_doc(ctx, ident, 'project.approve', lock=True)
    project = project_doc(ctx, row.project_id, 'project.approve')
    if row.status != 'pending':
        raise InvalidState('Only pending measurements can be recognized')
    check_version(row, body.version)
    if len({line.key for line in body.lines}) != len(body.lines) or {line.key for line in body.lines} != {line['key'] for line in row.lines}:
        raise DomainError('project_recognition_scope', 'Recognize exactly the declared items once')
    recognized = {line.key: line.recognized_qty for line in body.lines}
    lines = deepcopy(row.lines)
    for line in lines:
        qty = recognized[line['key']]
        if qty > Decimal(line['declared_qty']):
            raise DomainError('project_undeclared_work', 'Recognized quantity cannot exceed declared quantity')
        line['recognized_qty'], line['disputed_qty'] = str(qty), str(Decimal(line['declared_qty']) - qty)
    target = correction_target_for_review(ctx, project.id, row.correction_of_id) if row.correction_of_id else None
    old_qty = {line['key']: Decimal(line['recognized_qty']) for line in target.lines} if target else {}
    delta_qty = {key: qty - old_qty.get(key, ZERO) for key, qty in recognized.items()}
    current = progress(ctx, project)
    if any(line['mode'] == 'cumulative' and Decimal(line['prior_recognized_qty']) != Decimal(current[line['key']]['recognized_qty']) for line in lines):
        raise Conflict('project_cumulative_baseline_changed', 'Recognized work changed; declare a new cumulative measurement against the current baseline')
    if any(not ZERO <= Decimal(current[key]['recognized_qty']) + qty <= Decimal(current[key]['contracted_qty']) for key, qty in delta_qty.items()):
        raise Conflict('project_over_scope', 'Cumulative recognized work must remain within contracted quantities')
    precision = Decimal(1).scaleb(-currency_decimals(ctx.db, project.contract['currency_code']))
    rounded = lambda value: value.quantize(precision, rounding=ROUND_HALF_UP)
    line_amounts = {}
    for line in lines:
        base = rounded(recognized[line['key']] * Decimal(line['unit_price']))
        if project.scope['tax_basis'] == 'inclusive':
            net = rounded(base / (1 + project.tax_rate / 100))
            gross = base
        else:
            net = base
            gross = net + rounded(net * project.tax_rate / 100)
        line_amounts[line['key']] = {'net_amount': net, 'tax_amount': gross - net, 'gross_amount': gross}
    gross = sum((value['gross_amount'] for value in line_amounts.values()), ZERO)
    retention = rounded(gross * project.retention_percent / 100)
    recovered = sum((Decimal(doc.basis['advance_recovery_amount']) for doc in approved(ctx, project.id)), ZERO)
    old_full = target.basis['full_basis'] if target else {key: '0' for key in MONEY}
    available = max(ZERO, project.advance_cap_amount - recovered + Decimal(old_full['advance_recovery_amount']))
    recovery = min(rounded(gross * project.advance_recovery_percent / 100), available)
    deduction = rounded(row.deduction_amount)
    if retention + recovery + deduction > gross:
        raise DomainError('project_negative_payable', 'Retention, advance recovery and deductions cannot exceed recognized work')
    full = {'net_work_amount': sum((value['net_amount'] for value in line_amounts.values()), ZERO),
        'tax_work_amount': sum((value['tax_amount'] for value in line_amounts.values()), ZERO), 'gross_work_amount': gross,
        'retention_amount': retention, 'advance_recovery_amount': recovery, 'deduction_amount': deduction,
        'payable_amount': gross - retention - recovery - deduction}
    old_lines = target.basis['full_line_amounts'] if target else {}
    delta_lines = {key: {field: amount - Decimal(old_lines.get(key, {}).get(field, '0')) for field, amount in value.items()} for key, value in line_amounts.items()}
    row.lines = lines
    row.basis = jsonable_encoder({**{key: full[key] - Decimal(old_full[key]) for key in MONEY}, 'delta_qty': delta_qty,
        'full_basis': full, 'full_line_amounts': line_amounts, 'delta_line_amounts': delta_lines})
    row.status, row.review_reason = 'approved', body.reason.strip()
    row.approved_by, row.approved_at = ctx.user.user_id, clock.now()
    ctx.db.flush()
    emit_source(ctx, project, row)
    audit(ctx, 'PROJECT', 'measurement.approve', row.number, entity='project.measurement', entity_id=row.id,
        detail={'reason': body.reason, 'correction_of_id': row.correction_of_id, 'delta_qty': jsonable_encoder(delta_qty)})
    return measurement_out(ctx, row)


def correction_target_for_review(ctx, project_id, ident):
    target = measurement_doc(ctx, ident, 'project.approve')
    if target.project_id != project_id or target.status != 'approved':
        raise DomainError('project_correction_target', 'Correct an approved measurement in the same project')
    if ctx.db.execute(select(Measurement.id).where(Measurement.correction_of_id == ident, Measurement.status == 'approved')).first():
        raise Conflict('project_correction_conflict', 'This historical measurement already has an approved correction')
    return target


def emit_source(ctx, project, row):
    lines = []
    for index, line in enumerate(row.lines, 1):
        key = line['key']
        lines.append({'id': index, 'order_type': 'project.measurement', 'order_id': row.id, 'order_line_id': index,
            'product_id': None, 'description': line['name'], 'qty': row.basis['delta_qty'][key], 'unit_price': line['unit_price'],
            'tax_rate': str(project.tax_rate), **row.basis['delta_line_amounts'][key]})
    for field in ('retention_amount', 'advance_recovery_amount', 'deduction_amount'):
        amount = -Decimal(row.basis[field])
        lines.append({'id': len(lines) + 1, 'order_type': 'project.measurement', 'order_id': row.id, 'order_line_id': len(lines) + 1,
            'product_id': None, 'description': field, 'qty': '0', 'unit_price': '0', 'tax_rate': '0',
            'net_amount': str(amount), 'tax_amount': '0', 'gross_amount': str(amount)})
    emit(ctx, 'PROJECT', 'settlement.source.confirmed', jsonable_encoder({'source_type': 'project.measurement', 'source_id': row.id,
        'number': row.number, 'side': 'AR', 'partner_id': project.contract['partner_id'], 'currency_code': project.contract['currency_code'],
        'posted_date': clock.today().isoformat(), 'payment_terms_days': project.contract['payment_terms_days'],
        'owner_id': row.owner_id, 'department_id': row.department_id, 'lines': lines}), dedupe_key=f'project.measurement:{row.id}:approved')


def reject_measurement(ctx, ident, body):
    row = measurement_doc(ctx, ident, 'project.approve', lock=True)
    if row.status != 'pending':
        raise InvalidState('Only pending measurements can be rejected')
    check_version(row, body.version)
    row.status, row.review_reason = 'rejected', body.reason.strip()
    ctx.db.flush()
    audit(ctx, 'PROJECT', 'measurement.reject', row.number, entity='project.measurement', entity_id=row.id, detail={'reason': body.reason})
    return measurement_out(ctx, row)


def project_attachment(ctx, ident, write):
    perm = 'project.write' if write else 'project.read'
    ctx.require(perm)
    row = project_doc(ctx, ident, perm, lock=write)
    if write and row.status not in ('draft', 'rejected'):
        raise InvalidState('Submitted project attachments are immutable')


def measurement_attachment(ctx, ident, write):
    perm = 'project.write' if write else 'project.read'
    ctx.require(perm)
    row = measurement_doc(ctx, ident, perm, lock=write)
    if write and row.status != 'draft':
        raise InvalidState('Submitted measurement attachments are immutable')
