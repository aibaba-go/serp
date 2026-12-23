from decimal import Decimal

from sqlalchemy import select

from ...kernel import clock
from ...kernel.context import scoped
from ...kernel.i18n import L
from ...kernel.plugin import Metric
from ..master.contracts import round_amount
from .models import Sale, SaleLine
from .service import remaining


def collect(ctx):
    orders = ctx.db.execute(scoped(select(Sale).where(Sale.kind == 'order', Sale.status.in_(('confirmed', 'partial'))),
        Sale, ctx.user, 'trade.read')).scalars().all()
    overdue = sum(1 for r in orders if r.delivery_date and r.delivery_date < clock.today())
    undated = sum(1 for r in orders if r.delivery_date is None)
    metrics = [Metric('trade.open_orders', L('未完成销售订单', 'Open sales orders', 'คำสั่งขายคงค้าง'), len(orders), 'count',
        'TRADE: confirmed/partial sales orders within the current data scope', '', drilldown='/sales?status=open'),
        Metric('trade.overdue_orders', L('销售交付逾期', 'Overdue sales deliveries', 'การส่งมอบขายเกินกำหนด'), overdue, 'count',
            'TRADE: open orders past their delivery date; undated orders are excluded', '', completeness='partial' if undated else 'complete',
            drilldown='/sales?filter=overdue', note=L(f'{undated} 张未设置交付日期', f'{undated} orders have no delivery date', f'{undated} คำสั่งยังไม่กำหนดวันส่งมอบ'))]
    if ctx.user.has('field.sales_price'):
        by_currency = {}
        docs = {r.id: r for r in orders}
        for line in ctx.db.execute(select(SaleLine).where(SaleLine.sale_id.in_(docs))).scalars():
            doc = docs[line.sale_id]
            amount = round_amount(line.gross_amount * remaining(line) / line.qty, doc.currency_decimals)
            by_currency[doc.currency_code] = by_currency.get(doc.currency_code, Decimal(0)) + amount
        for currency, amount in sorted(by_currency.items()):
            metrics.append(Metric(f'trade.open_amount.{currency}', L('待交付订单金额', 'Open delivery commitment value', 'มูลค่าคำสั่งรอส่งมอบ'), amount, currency,
                'TRADE: historical order gross value proportional to remaining demand; currencies are not mixed', '', drilldown=f'/sales?status=open&currency={currency}',
                note=L('含税承诺金额，不是收入、利润或应收债项', 'Tax-inclusive commitment, not revenue, profit or confirmed receivables', 'ยอดผูกพันรวมภาษี ไม่ใช่รายได้ กำไร หรือลูกหนี้ที่ยืนยัน')))
    return metrics
