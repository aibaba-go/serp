from ...kernel.errors import Conflict, DomainError
from .models import Disposition, Inspection


def reinspection_source(ctx, ident: int, move_id: int, *, lock=False):
    ctx.require('quality.read')
    from .service import disposition_doc
    row = disposition_doc(ctx, ident, lock=lock)
    if row.kind != 'rework' or row.status != 'approved' or row.move_id != move_id:
        raise DomainError('quality_reinspection_source', 'Reinspection requires an approved scoped rework movement')
    return row.qty


def authorize_movement(ctx, *, product_id, lot_id, qty, from_location_id, to_location_id,
                       origin_module, origin_type, origin_id):
    if origin_module != 'QUALITY' or origin_type != 'quality.disposition':
        raise Conflict('quality_hold', 'Quarantined stock requires an approved inspection and authorized disposition')
    decision = ctx.db.get(Disposition, origin_id)
    inspection = ctx.db.get(Inspection, decision.inspection_id) if decision else None
    if (not decision or not inspection or decision.status != 'pending' or inspection.status != 'approved'
            or decision.move_id is not None or inspection.product_id != product_id or inspection.lot_id != lot_id
            or inspection.location_id != from_location_id or decision.to_location_id != to_location_id
            or decision.qty != qty or decision.kind == 'release' and inspection.result != 'pass'):
        raise Conflict('quality_hold', 'Movement does not match an authorized quality disposition')
