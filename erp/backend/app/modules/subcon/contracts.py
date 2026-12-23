from sqlalchemy import select

from ...kernel.errors import DomainError
from . import service
from .models import Receipt


def quality_receipt(ctx, task_id: int, move_id: int, *, lock=False) -> dict:
    ctx.require('subcon.read')
    service.task_doc(ctx, task_id, lock=lock)
    receipt = ctx.db.execute(select(Receipt).where(Receipt.task_id == task_id, Receipt.stock_move_id == move_id)).scalar_one_or_none()
    if receipt is None:
        raise DomainError('quality_subcon_receipt_source', 'Movement must belong to the scoped subcontract receipt')
    return {'receipt_id': receipt.id, 'qty': receipt.qty}


def cost_facts(ctx, task_id: int, *, lock=False) -> dict:
    ctx.require('subcon.read', 'field.cost')
    doc = service.task_doc(ctx, task_id, lock=lock)
    rows = service.materials(ctx, task_id)
    facts = [{'source_key': f'subcon.movement:{row.id}', 'material_id': row.material_id, 'qty': row.qty, 'amount': row.value,
        'basis': {'source_kind': row.kind, 'stock_move_id': row.stock_move_id, 'receipt_number': row.receipt_number}}
        for row in service.movements(ctx, task_id) if row.kind in ('consume', 'loss')]
    facts += [{'source_key': f'subcon.receipt:{row.id}', 'material_id': None, 'qty': row.service_qty, 'amount': row.fee_value,
        'basis': {'source_kind': 'processing', 'receipt_id': row.id, 'purchase_order_id': doc.purchase_order_id,
            'purchase_receipt_id': row.purchase_receipt_id, 'purchase_receipt_line_id': row.purchase_receipt_line_id}} for row in service.receipts(ctx, task_id)]
    return {'task_id': doc.id, 'version': doc.version, 'materials': [{'id': row.id, 'product_id': row.product_id} for row in rows], 'facts': facts}
