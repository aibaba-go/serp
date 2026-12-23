from sqlalchemy import select

from ...kernel.context import scoped
from ...kernel.errors import DomainError
from ..stock.contracts import stock_location
from .models import Order, OrderLine, Receipt, ReceiptLine
from .service import open_qty, order_doc, order_out, receive, return_receipt, save_order


def planning_supplies(ctx, location_id: int, end_date) -> list[dict]:
    ctx.require('purchase.read')
    if location_id != stock_location(ctx.db):
        raise DomainError('plan_purchase_location', 'Unassigned purchase supply can only be planned at the default stock location')
    stmt = scoped(select(Order, OrderLine).join(OrderLine, OrderLine.order_id == Order.id), Order, ctx.user, 'purchase.read').where(
        Order.status.in_(('confirmed', 'partial'))).order_by(Order.id, OrderLine.id).limit(1001)
    rows = ctx.db.execute(stmt).all()
    if len(rows) > 1000:
        raise DomainError('plan_size_limit', 'More than 1,000 open purchase lines match the planning scope')
    result = []
    for order, line in rows:
        day = line.supplier_confirmed_date or order.requested_date
        if day and day <= end_date and open_qty(line) > 0 and line.product_kind != 'service':
            result.append({'source_key': f'purchase:{line.id}', 'product_id': line.product_id, 'qty': open_qty(line),
                           'due_date': day.isoformat(), 'order_id': order.id, 'version': order.version, 'pending': False})
    return result


def create_planned_order(ctx, body) -> dict:
    ctx.require('purchase.write', 'field.quote')
    from .api import OrderIn
    return save_order(ctx, OrderIn.model_validate(body))


def create_awarded_order(ctx, body) -> dict:
    ctx.require('purchase.write', 'field.quote')
    from .api import OrderIn
    return save_order(ctx, OrderIn.model_validate(body))


def planned_order(ctx, ident: int) -> dict:
    ctx.require('purchase.read')
    return order_out(ctx, order_doc(ctx, ident, 'purchase.read'))


def service_order(ctx, order_id: int, order_line_id: int, partner_id: int, *, perm='purchase.read', lock=False) -> dict:
    ctx.require(perm, 'field.quote')
    doc = order_doc(ctx, order_id, perm, lock=lock)
    line = ctx.db.execute(select(OrderLine).where(OrderLine.order_id == order_id,
        OrderLine.id == order_line_id)).scalar_one_or_none()
    if line is None or line.product_kind != 'service' or doc.partner_id != partner_id:
        raise DomainError('purchase_service_basis', 'Processing requires a service line belonging to this supplier and order')
    return {'order_id': doc.id, 'order_line_id': line.id, 'partner_id': doc.partner_id, 'number': doc.number,
            'version': doc.version, 'revision': doc.revision, 'status': doc.status, 'currency_code': doc.currency_code,
            'exchange_rate': doc.exchange_rate, 'product_id': line.product_id, 'product_code': line.product_code,
            'product_name': line.product_name, 'uom_code': line.uom_code, 'uom_decimals': line.uom_decimals,
            'qty': line.qty, 'open_qty': open_qty(line), 'unit_price': line.unit_price, 'tax_rate': line.tax_rate,
            'net_amount': line.net_amount, 'tax_amount': line.tax_amount, 'gross_amount': line.gross_amount}


def receive_service(ctx, *, order_id: int, order_line_id: int, partner_id: int, qty, version: int,
                    location_id: int, reason: str) -> dict:
    basis = service_order(ctx, order_id, order_line_id, partner_id, perm='purchase.receive', lock=True)
    from .api import ReceiptIn, ReceiptLineIn
    record = receive(ctx, order_id, ReceiptIn(version=version, location_id=location_id, note=reason,
        lines=[ReceiptLineIn(order_line_id=order_line_id, qty=qty)]))
    line = ctx.db.execute(select(ReceiptLine).where(ReceiptLine.receipt_id == record['id'],
        ReceiptLine.order_line_id == order_line_id)).scalar_one()
    return {'receipt_id': record['id'], 'receipt_line_id': line.id, 'order_id': order_id, 'order_line_id': order_line_id,
            'partner_id': partner_id, 'qty': line.qty, 'currency_code': basis['currency_code'],
            'exchange_rate': basis['exchange_rate'], 'net_amount': line.net_amount,
            'tax_amount': line.tax_amount, 'gross_amount': line.gross_amount}


def quality_receipt(ctx, receipt_id: int, move_id: int, *, lock=False, perm='purchase.read') -> dict:
    ctx.require(perm)
    receipt = ctx.get(Receipt, receipt_id)
    order_doc(ctx, receipt.order_id, perm, lock=lock)
    line = ctx.db.execute(select(ReceiptLine).where(ReceiptLine.receipt_id == receipt_id,
        ReceiptLine.move_id == move_id)).scalar_one_or_none()
    if line is None:
        raise DomainError('quality_receipt_source', 'Movement must belong to the scoped purchase receipt')
    return {'receipt_id': receipt.id, 'receipt_line_id': line.id, 'qty': line.qty - line.returned_qty}


def quality_return(ctx, *, receipt_id: int, move_id: int, qty, disposition_id: int, reason: str) -> dict:
    source = quality_receipt(ctx, receipt_id, move_id, lock=True, perm='purchase.receive')
    from types import SimpleNamespace
    body = SimpleNamespace(reason=reason, lines=[SimpleNamespace(receipt_line_id=source['receipt_line_id'], qty=qty)])
    result = return_receipt(ctx, receipt_id, body, quality_disposition_id=disposition_id)
    return {'id': result['id'], 'move_id': result['lines'][0]['move_id']}
