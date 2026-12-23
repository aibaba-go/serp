from copy import deepcopy
from decimal import Decimal

from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select

from ...kernel import approvals, clock
from ...kernel.context import Ctx, check_scope, check_version, mask
from ...kernel.errors import Conflict, DomainError, InvalidState
from ...kernel.services import audit, emit
from ..master.contracts import convert_qty, product_snapshot
from .engine import explode, validate_tree
from .models import Bom, Line, Revision

PRODUCT_FIELDS = ('id', 'code', 'name', 'spec', 'kind', 'uom_id', 'uom_code', 'uom_decimals', 'standard_cost')
LINE_FIELDS = ('key', 'product_id', 'child_revision_id', 'qty', 'loss_type', 'loss_rate', 'fixed_qty')


def material_snapshot(ctx: Ctx, ident: int) -> dict:
    snap = product_snapshot(ctx.db, ident, mark_used=True)
    if snap['is_service']:
        raise DomainError('bom_service', 'A BOM must reference physical products, not services', field='product_id')
    return jsonable_encoder({k: snap[k] for k in PRODUCT_FIELDS})


def revision_doc(ctx: Ctx, ident: int, perm: str = 'bom.read', lock: bool = False) -> Revision:
    doc = ctx.get(Revision, ident, lock=lock)
    check_scope(doc, ctx.user, perm)
    return doc


def lines_for(ctx: Ctx, ident: int) -> list[Line]:
    return ctx.db.execute(select(Line).where(Line.revision_id == ident).order_by(Line.position)).scalars().all()


def revision_out(ctx: Ctx, doc: Revision) -> dict:
    identity = ctx.get(Bom, doc.bom_id)
    product = mask(dict(doc.product_snapshot), ctx.user, {'standard_cost': 'field.cost'})
    lines = []
    for row in lines_for(ctx, doc.id):
        line = {k: getattr(row, k) for k in LINE_FIELDS}
        line.update({k: row.product_snapshot[k] for k in ('code', 'name', 'spec', 'uom_code')})
        lines.append(line)
    return {'id': doc.id, 'bom_id': doc.bom_id, 'code': identity.code, 'product_id': identity.product_id,
        'product_name': doc.product_snapshot['name'], 'product': product, 'revision': doc.revision,
        'source_revision_id': doc.source_revision_id, 'status': doc.status, 'base_qty': doc.base_qty, 'uom_id': doc.uom_id,
        'note': doc.note, 'reason': doc.reason, 'reject_reason': doc.reject_reason, 'published_at': doc.published_at,
        'owner_id': doc.owner_id, 'department_id': doc.department_id, 'version': doc.version, 'lines': lines}


def build_tree(ctx: Ctx, doc: Revision, *, refresh: bool = False) -> dict:
    identity = ctx.get(Bom, doc.bom_id)
    product = material_snapshot(ctx, identity.product_id) if refresh else doc.product_snapshot
    base_qty = convert_qty(ctx.db, doc.base_qty, doc.uom_id, product['uom_id'])
    result = {'revision_id': doc.id, 'revision': doc.revision, 'code': identity.code,
        'product': product, 'base_qty': str(base_qty), 'lines': []}
    for line in lines_for(ctx, doc.id):
        snap = material_snapshot(ctx, line.product_id) if refresh else line.product_snapshot
        child = None
        if line.child_revision_id:
            child_doc = revision_doc(ctx, line.child_revision_id)
            if child_doc.status != 'published' or not child_doc.snapshot:
                raise InvalidState('Child BOM must be an active published revision')
            if child_doc.snapshot['product']['id'] != line.product_id:
                raise DomainError('bom_child_product', 'Child BOM product does not match the component', field='child_revision_id')
            child = child_doc.snapshot
        result['lines'].append({'key': line.key, 'product': snap, 'qty': str(line.qty), 'loss_type': line.loss_type,
            'loss_rate': str(line.loss_rate), 'fixed_qty': str(line.fixed_qty), 'child': child})
    validate_tree(result)
    return result


def save_revision(ctx: Ctx, body, doc: Revision) -> dict:
    if doc.status not in ('draft', 'rejected'):
        raise InvalidState('Only draft or rejected BOM revisions can be edited')
    keys = [line.key for line in body.lines]
    if len(keys) != len(set(keys)):
        raise DomainError('bom_duplicate_line', 'Component line identities must be unique', field='lines')
    identity = ctx.get(Bom, doc.bom_id)
    doc.product_snapshot = material_snapshot(ctx, identity.product_id)
    convert_qty(ctx.db, body.base_qty, body.uom_id, doc.product_snapshot['uom_id'])
    doc.base_qty, doc.uom_id, doc.note = body.base_qty, body.uom_id, body.note
    ctx.db.execute(Line.__table__.delete().where(Line.revision_id == doc.id))
    for position, line in enumerate(body.lines):
        snap = material_snapshot(ctx, line.product_id)
        ctx.db.add(Line(revision_id=doc.id, position=position, product_snapshot=snap, **line.model_dump()))
    doc.status, doc.reject_reason = 'draft', None
    ctx.db.flush()
    build_tree(ctx, doc)
    audit(ctx, 'BOM', 'revision.save', f'{identity.code} R{doc.revision}', entity='bom.revision', entity_id=doc.id)
    return revision_out(ctx, doc)


def create_bom(ctx: Ctx, body) -> dict:
    identity = Bom(code=body.code.strip(), product_id=body.product_id, owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    if not identity.code:
        raise DomainError('bom_code_required', 'BOM code cannot be blank', field='code')
    ctx.db.add(identity)
    ctx.db.flush()
    doc = Revision(bom_id=identity.id, revision=1, base_qty=body.base_qty, uom_id=body.uom_id,
        product_snapshot=material_snapshot(ctx, body.product_id), owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(doc)
    ctx.db.flush()
    return save_revision(ctx, body, doc)


def update_revision(ctx: Ctx, ident: int, body) -> dict:
    doc = revision_doc(ctx, ident, 'bom.write', lock=True)
    check_version(doc, body.version)
    return save_revision(ctx, body, doc)


def submit_revision(ctx: Ctx, ident: int, version: int) -> dict:
    doc = revision_doc(ctx, ident, 'bom.write', lock=True)
    if doc.status != 'draft':
        raise InvalidState('Only draft BOM revisions can be submitted')
    if not lines_for(ctx, ident):
        raise DomainError('bom_empty', 'Add at least one component before publication', field='lines')
    tree = build_tree(ctx, doc, refresh=True)
    check_version(doc, version)
    doc.product_snapshot = tree['product']
    by_key = {line['key']: line for line in tree['lines']}
    for row in lines_for(ctx, ident):
        row.product_snapshot = by_key[row.key]['product']
    ctx.db.flush()
    doc.status = 'pending'
    identity = ctx.get(Bom, doc.bom_id)
    approvals.submit(ctx, 'bom.revision', ident, f'{identity.code} R{doc.revision}', 'BOM publication', Decimal(0), None, doc.department_id)
    return revision_out(ctx, doc)


def approve_revision(ctx: Ctx, ident: int) -> None:
    ctx.require('bom.publish')
    doc = revision_doc(ctx, ident, 'bom.publish', lock=True)
    if doc.status != 'pending':
        raise InvalidState('BOM revision is not awaiting approval')
    identity = ctx.get(Bom, doc.bom_id)
    material_snapshot(ctx, identity.product_id)
    for row in lines_for(ctx, ident):
        material_snapshot(ctx, row.product_id)
    tree = build_tree(ctx, doc)
    doc.snapshot, doc.published_at, doc.status = tree, clock.now(), 'published'
    doc.version += 1
    audit(ctx, 'BOM', 'revision.publish', f'{tree["code"]} R{doc.revision}', entity='bom.revision', entity_id=ident)
    emit(ctx, 'BOM', 'bom.published', {'revision_id': ident, 'bom_id': doc.bom_id, 'version': doc.version},
        dedupe_key=f'bom.revision:{ident}:published')


def reject_revision(ctx: Ctx, ident: int, reason: str) -> None:
    doc = ctx.get(Revision, ident, lock=True)
    doc.status, doc.reject_reason = 'rejected', reason
    doc.version += 1


def derive_revision(ctx: Ctx, ident: int, body) -> dict:
    source = revision_doc(ctx, ident)
    if source.status not in ('published', 'inactive'):
        raise InvalidState('Derive a new revision from published technical history')
    identity = ctx.get(Bom, source.bom_id, lock=True)
    ctx.db.refresh(source)
    if source.version != body.version:
        raise Conflict('version_conflict', 'Source BOM changed; reload and retry')
    number = ctx.db.execute(select(func.max(Revision.revision)).where(Revision.bom_id == identity.id)).scalar_one() + 1
    doc = Revision(bom_id=identity.id, revision=number, source_revision_id=source.id, base_qty=source.base_qty, uom_id=source.uom_id,
        product_snapshot=deepcopy(source.product_snapshot), note=source.note, reason=body.reason,
        owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(doc)
    ctx.db.flush()
    for row in lines_for(ctx, ident):
        ctx.db.add(Line(revision_id=doc.id, position=row.position, product_snapshot=deepcopy(row.product_snapshot),
            **{k: getattr(row, k) for k in LINE_FIELDS}))
    ctx.db.flush()
    audit(ctx, 'BOM', 'revision.derive', f'{identity.code} R{number}', entity='bom.revision', entity_id=doc.id,
        detail={'source_revision_id': ident, 'reason': body.reason})
    return revision_out(ctx, doc)


def retire_revision(ctx: Ctx, ident: int, body) -> dict:
    doc = revision_doc(ctx, ident, 'bom.publish', lock=True)
    if doc.status != 'published':
        raise InvalidState('Only published revisions can stop new use')
    check_version(doc, body.version)
    doc.status = 'inactive'
    audit(ctx, 'BOM', 'revision.retire', body.reason, entity='bom.revision', entity_id=ident)
    return revision_out(ctx, doc)


def expansion(ctx: Ctx, ident: int, qty: Decimal, batches: int) -> dict:
    doc = revision_doc(ctx, ident)
    if not doc.snapshot:
        raise InvalidState('Only published technical snapshots can be expanded')
    result = explode(doc.snapshot, qty, batches)
    if not ctx.user.has('field.cost'):
        for row in result['structure']:
            mask(row, ctx.user, {'unit_cost': 'field.cost', 'cost': 'field.cost'})
        mask(result, ctx.user, {'cost_total': 'field.cost'})
        result['completeness'] = 'restricted'
    return result


def comparison(ctx: Ctx, ident: int, other_id: int) -> dict:
    doc, other = revision_doc(ctx, ident), revision_doc(ctx, other_id)
    if doc.bom_id != other.bom_id:
        raise DomainError('bom_compare_identity', 'Compare revisions of the same BOM')
    left = {r.key: {k: getattr(r, k) for k in LINE_FIELDS} for r in lines_for(ctx, other_id)}
    right = {r.key: {k: getattr(r, k) for k in LINE_FIELDS} for r in lines_for(ctx, ident)}
    return {'from_revision': other.revision, 'to_revision': doc.revision,
        'header_changed': (other.base_qty, other.uom_id, other.note) != (doc.base_qty, doc.uom_id, doc.note),
        'lines': [{'key': key, 'change': 'added' if key not in left else 'removed' if key not in right else 'changed',
            'before': left.get(key), 'after': right.get(key)} for key in dict.fromkeys([*left, *right]) if left.get(key) != right.get(key)]}


def attachment_owner(ctx: Ctx, ident: int, write: bool) -> None:
    perm = 'bom.write' if write else 'bom.read'
    ctx.require(perm)
    doc = revision_doc(ctx, ident, perm, lock=write)
    if write and doc.status not in ('draft', 'rejected'):
        raise InvalidState('Technical attachments are locked after submission; create a new revision')
