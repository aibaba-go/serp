from decimal import Decimal

from sqlalchemy import select

from ...kernel import clock
from ...kernel.context import scoped
from ...kernel.i18n import L
from ...kernel.plugin import Metric
from ..master.contracts import round_amount
from .models import Order, OrderLine
from .service import open_qty


def collect(ctx):
    orders = ctx.db.execute(scoped(select(Order).where(Order.status.in_(('confirmed', 'partial'))), Order, ctx.user, 'purchase.read')).scalars().all()
    docs = {r.id: r for r in orders}
    lines = ctx.db.execute(select(OrderLine).where(OrderLine.order_id.in_(docs))).scalars().all()
    overdue, undated, values = set(), set(), {}
    for line in lines:
        qty = open_qty(line)
        if qty <= 0:
            continue
        doc = docs[line.order_id]
        due = line.supplier_confirmed_date or doc.requested_date
        if due is None:
            undated.add(doc.id)
        elif due < clock.today():
            overdue.add(doc.id)
        if ctx.user.has('field.quote'):
            values[doc.currency_code] = values.get(doc.currency_code, Decimal(0)) + round_amount(line.gross_amount * qty / line.qty, doc.currency_decimals)
    metrics = [Metric('purchase.open_orders', L('未完成采购订单', 'Open purchase orders', 'คำสั่งซื้อคงค้าง'), len(orders), 'count',
        'PURCHASE: confirmed/partial orders in the current data scope', '', drilldown='/purchase?status=open'),
        Metric('purchase.overdue_orders', L('供应履约逾期', 'Overdue supplier commitments', 'กำหนดส่งผู้ขายเกินกำหนด'), len(overdue), 'count',
            'PURCHASE: open lines past supplier-confirmed date, otherwise original requested date; undated orders excluded', '',
            completeness='partial' if undated else 'complete', drilldown='/purchase?filter=overdue',
            note=L(f'{len(undated)} 张订单存在未定交期的行', f'{len(undated)} orders contain undated open lines', f'{len(undated)} คำสั่งมีรายการที่ยังไม่กำหนดส่ง'))]
    for currency, amount in sorted(values.items()):
        metrics.append(Metric(f'purchase.open_amount.{currency}', L('采购剩余承诺金额', 'Remaining purchase commitment', 'ยอดผูกพันจัดซื้อคงเหลือ'), amount, currency,
            'PURCHASE: historical order gross value proportional to unreceived demand; separated by currency', '',
            drilldown=f'/purchase?status=open&currency={currency}', note=L('不是实际成本或应付债项', 'Not actual cost or confirmed payables', 'ไม่ใช่ต้นทุนจริงหรือเจ้าหนี้ที่ยืนยัน')))
    return metrics
