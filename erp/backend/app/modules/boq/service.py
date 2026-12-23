from copy import deepcopy
from decimal import Decimal

from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select

from ...kernel import approvals, clock
from ...kernel.context import Ctx, check_scope, check_version, mask
from ...kernel.errors import Conflict, DomainError, InvalidState
from ...kernel.services import audit, emit
from ..master.contracts import currency_decimals, uom_snapshot
from . import engine
from .models import Boq, Revision, ScopeUse


PRICE_FIELDS = {f'{kind}_unit_price': 'field.cost' for kind in engine.PRICE_KINDS}
AMOUNT_FIELDS = {f'{prefix}{kind}_amount': 'field.cost' for kind in engine.PRICE_KINDS for prefix in ('', 'known_')}


def revision_doc(ctx: Ctx, ident: int, perm='boq.read') -> Revision:
    doc = ctx.get(Revision, ident)
    check_scope(doc, ctx.user, perm)
    return doc


def locked_revision(ctx, ident, perm):
    doc = revision_doc(ctx, ident, perm)
    identity = ctx.get(Boq, doc.boq_id, lock=True)
    doc = ctx.db.execute(select(Revision).where(Revision.id == ident).with_for_update()
        .execution_options(populate_existing=True)).scalar_one()
    check_scope(doc, ctx.user, perm)
    return identity, doc


def revision_out(ctx, doc):
    identity = ctx.get(Boq, doc.boq_id)
    lines, summary = deepcopy(doc.lines), deepcopy(doc.summary)
    for line in lines:
        mask(line, ctx.user, PRICE_FIELDS)
    mask(summary, ctx.user, AMOUNT_FIELDS)
    for group in summary['groups'].values():
        mask(group, ctx.user, AMOUNT_FIELDS)
    return {'id': doc.id, 'boq_id': identity.id, 'code': identity.code, 'project_ref': identity.project_ref,
        'direction': identity.direction, 'currency_code': identity.currency_code, 'tax_basis': identity.tax_basis,
        'original_revision_id': identity.original_revision_id, 'effective_revision_id': identity.effective_revision_id,
        'revision': doc.revision, 'source_revision_id': doc.source_revision_id, 'baseline_revision_id': doc.baseline_revision_id,
        'title': doc.title, 'status': doc.status, 'version': doc.version, 'note': doc.note, 'reason': doc.reason,
        'reject_reason': doc.reject_reason, 'published_at': doc.published_at, 'owner_id': doc.owner_id,
        'department_id': doc.department_id, 'lines': lines, 'summary': summary}


def save_scope(ctx, doc, body):
    if doc.status not in ('draft', 'rejected'):
        raise InvalidState('Only draft or rejected BOQ revisions can be edited')
    lines = [line.model_dump(mode='json') for line in body.lines]
    if not any(line['kind'] == 'item' for line in lines):
        raise DomainError('boq_empty', 'A BOQ requires at least one item', field='lines')
    engine.validate(lines)
    for line in lines:
        line['uom'] = jsonable_encoder(uom_snapshot(ctx.db, line['uom_id'])) if line['kind'] == 'item' else None
    doc.title, doc.note, doc.lines = body.title.strip(), body.note, lines
    doc.summary = jsonable_encoder(engine.summarize(lines))
    doc.status, doc.reject_reason = 'draft', None
    ctx.db.flush()
    audit(ctx, 'BOQ', 'revision.save', doc.title, entity='boq.revision', entity_id=doc.id)
    return revision_out(ctx, doc)


def create(ctx, body):
    currency_decimals(ctx.db, body.currency_code)
    identity = Boq(code=body.code.strip(), project_ref=body.project_ref.strip(), direction=body.direction,
        currency_code=body.currency_code, tax_basis=body.tax_basis, owner_id=ctx.user.user_id,
        department_id=ctx.user.department_id)
    ctx.db.add(identity)
    ctx.db.flush()
    doc = Revision(boq_id=identity.id, revision=1, title=body.title, lines=[], summary={},
        owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(doc)
    ctx.db.flush()
    return save_scope(ctx, doc, body)


def update(ctx, ident, body):
    _, doc = locked_revision(ctx, ident, 'boq.write')
    check_version(doc, body.version)
    return save_scope(ctx, doc, body)


def check_baseline(identity, doc):
    if identity.effective_revision_id != doc.baseline_revision_id:
        raise Conflict('boq_baseline_conflict', 'The effective BOQ baseline changed; derive a new revision')


def check_obligations(ctx, identity, doc):
    if identity.effective_revision_id is None:
        return
    quantities = {}
    for use in ctx.db.execute(select(ScopeUse).where(ScopeUse.boq_id == identity.id)).scalars():
        for key, qty in use.quantities.items():
            quantities[key] = quantities.get(key, Decimal(0)) + Decimal(qty)
    before = ctx.get(Revision, identity.effective_revision_id)
    engine.check_reduction(before.lines, doc.lines, {key: {'contracted': qty} for key, qty in quantities.items()})


def submit(ctx, ident, body):
    identity, doc = locked_revision(ctx, ident, 'boq.write')
    if doc.status != 'draft':
        raise InvalidState('Only draft BOQ revisions can be submitted')
    check_version(doc, body.version)
    check_baseline(identity, doc)
    check_obligations(ctx, identity, doc)
    currency_decimals(ctx.db, identity.currency_code)
    for line in doc.lines:
        if line['kind'] == 'item':
            uom_snapshot(ctx.db, line['uom_id'])
    doc.status = 'pending'
    amount = Decimal(doc.summary['known_budget_amount'])
    if doc.summary['budget_amount'] is None:
        from ...kernel.models import ApprovalPolicy
        policy = ctx.db.execute(select(ApprovalPolicy).where(ApprovalPolicy.doc_type == 'boq.revision',
            ApprovalPolicy.active.is_(True))).scalar_one_or_none()
        amount = max([amount, *(Decimal(level.get('min_amount', '0')) for level in (policy.levels if policy else []))])
    approvals.submit(ctx, 'boq.revision', ident, f'{identity.code} R{doc.revision}', 'BOQ baseline',
        amount, identity.currency_code, doc.department_id)
    return revision_out(ctx, doc)


def approve(ctx, ident):
    ctx.require('boq.approve', 'field.cost')
    identity, doc = locked_revision(ctx, ident, 'boq.approve')
    if doc.status != 'pending':
        raise InvalidState('BOQ revision is not awaiting approval')
    check_baseline(identity, doc)
    check_obligations(ctx, identity, doc)
    doc.status, doc.published_at = 'published', clock.now()
    doc.version += 1
    identity.effective_revision_id = doc.id
    if identity.original_revision_id is None:
        identity.original_revision_id = doc.id
    ctx.db.flush()
    audit(ctx, 'BOQ', 'revision.publish', f'{identity.code} R{doc.revision}', entity='boq.revision', entity_id=ident)
    emit(ctx, 'BOQ', 'boq.published', {'boq_id': identity.id, 'revision_id': ident, 'version': doc.version},
        dedupe_key=f'boq.revision:{ident}:published')


def reject(ctx, ident, reason):
    ctx.require('boq.approve')
    _, doc = locked_revision(ctx, ident, 'boq.approve')
    if doc.status != 'pending':
        raise InvalidState('BOQ revision is not awaiting approval')
    doc.status, doc.reject_reason = 'rejected', reason
    doc.version += 1


def derive(ctx, ident, body):
    identity, source = locked_revision(ctx, ident, 'boq.write')
    if source.status != 'published' or identity.effective_revision_id != source.id:
        raise InvalidState('Derive BOQ changes from the current published baseline')
    if source.version != body.version:
        raise Conflict('version_conflict', 'Source BOQ changed; reload and retry')
    number = ctx.db.execute(select(func.max(Revision.revision)).where(Revision.boq_id == identity.id)).scalar_one() + 1
    doc = Revision(boq_id=identity.id, revision=number, source_revision_id=source.id, baseline_revision_id=source.id,
        title=source.title, lines=deepcopy(source.lines), summary=deepcopy(source.summary), note=source.note,
        reason=body.reason, owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(doc)
    ctx.db.flush()
    audit(ctx, 'BOQ', 'revision.derive', f'{identity.code} R{number}', entity='boq.revision', entity_id=doc.id,
        detail={'source_revision_id': source.id, 'reason': body.reason})
    return revision_out(ctx, doc)


def comparison(ctx, ident, other_id):
    doc, other = revision_doc(ctx, ident), revision_doc(ctx, other_id)
    if doc.boq_id != other.boq_id:
        raise DomainError('boq_compare_identity', 'Compare revisions of the same BOQ')
    before, after = deepcopy(other.lines), deepcopy(doc.lines)
    for line in [*before, *after]:
        mask(line, ctx.user, PRICE_FIELDS)
    return {'from_revision': other.revision, 'to_revision': doc.revision, 'lines': engine.compare(before, after)}


def attachment_owner(ctx, ident, write):
    perm = 'boq.write' if write else 'boq.read'
    ctx.require(perm)
    doc = revision_doc(ctx, ident, perm)
    if write:
        _, doc = locked_revision(ctx, ident, perm)
        if doc.status not in ('draft', 'rejected'):
            raise InvalidState('Submitted BOQ attachments are immutable; derive a new revision')
