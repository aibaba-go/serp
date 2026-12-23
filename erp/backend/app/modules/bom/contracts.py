from copy import deepcopy
from decimal import Decimal

from ...kernel.context import Ctx
from ...kernel.errors import InvalidState
from .engine import explode
from .service import revision_doc


def technical_snapshot(ctx: Ctx, revision_id: int, *, for_new_use: bool = True) -> dict:
    doc = revision_doc(ctx, revision_id)
    if not doc.snapshot or for_new_use and doc.status != 'published':
        raise InvalidState('An active published BOM is required for new execution')
    result = deepcopy(doc.snapshot)
    if not ctx.user.has('field.cost'):
        stack = [result]
        while stack:
            node = stack.pop()
            node['product']['standard_cost'] = None
            for line in node['lines']:
                line['product']['standard_cost'] = None
                if line['child']:
                    stack.append(line['child'])
    return result


def material_requirements(snapshot: dict, qty: Decimal, *, batches: int = 1) -> dict:
    return explode(snapshot, qty, batches)


def create_import_draft(ctx, body):
    from .api import CreateIn
    from .service import create_bom
    ctx.require('bom.read', 'bom.write')
    return create_bom(ctx, CreateIn.model_validate(body))


def validate_import_draft(ctx, body):
    with ctx.db.begin_nested() as transaction:
        create_import_draft(ctx, body)
        transaction.rollback()


def imported_draft(ctx, ident):
    from ...kernel.context import check_scope
    doc = revision_doc(ctx, ident)
    check_scope(doc, ctx.user, 'bom.write')
    return doc.id
