from copy import deepcopy
from decimal import Decimal

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from ...kernel.errors import Conflict, DomainError, InvalidState
from .models import ScopeUse
from .service import locked_revision, revision_out


def create_import_draft(ctx, body):
    from .api import CreateIn
    from .service import create
    ctx.require('boq.read', 'boq.write', 'field.cost')
    return create(ctx, CreateIn.model_validate(body))


def validate_import_draft(ctx, body):
    with ctx.db.begin_nested() as transaction:
        create_import_draft(ctx, body)
        transaction.rollback()


def imported_draft(ctx, ident):
    from ...kernel.context import check_scope
    from .service import revision_doc
    doc = revision_doc(ctx, ident)
    check_scope(doc, ctx.user, 'boq.write')
    return doc.id


def published_snapshot(ctx, ident):
    ctx.require('boq.read', 'field.cost')
    identity, doc = locked_revision(ctx, ident, 'boq.read')
    if doc.status != 'published' or identity.effective_revision_id != doc.id:
        raise InvalidState('Use the current published BOQ revision')
    return jsonable_encoder(revision_out(ctx, doc))


def reserve_scope(ctx, ident, module, origin_type, origin_id, quantities):
    snapshot = published_snapshot(ctx, ident)
    existing = ctx.db.execute(select(ScopeUse).where(ScopeUse.origin_module == module, ScopeUse.origin_type == origin_type,
        ScopeUse.origin_id == origin_id)).scalar_one_or_none()
    if existing:
        if existing.revision_id != ident or existing.quantities != quantities:
            raise Conflict('boq_scope_use_conflict', 'Approved contracted scope cannot be changed')
        return
    scope = {line['key']: line for line in snapshot['lines'] if line['kind'] == 'item'}
    totals = {key: Decimal(0) for key in quantities}
    for use in ctx.db.execute(select(ScopeUse).where(ScopeUse.boq_id == snapshot['boq_id'])).scalars():
        for key in totals:
            totals[key] += Decimal(use.quantities.get(key, '0'))
    for key, qty in quantities.items():
        if key not in scope or Decimal(qty) <= 0 or totals[key] + Decimal(qty) > Decimal(scope[key]['qty']):
            raise DomainError('boq_scope_overcommitted', 'Contracted quantities exceed the published BOQ scope')
    ctx.db.add(ScopeUse(boq_id=snapshot['boq_id'], revision_id=ident, origin_module=module,
        origin_type=origin_type, origin_id=origin_id, quantities=deepcopy(quantities)))
    ctx.db.flush()
