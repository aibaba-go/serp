from decimal import Decimal

from sqlalchemy import func, select

from ...kernel.i18n import L
from ...kernel.plugin import Metric
from ...kernel.services import get_setting
from ..master.contracts import stock_targets
from .models import Location, Quant, Reservation, Valuation


def collect(ctx):
    stocked = ctx.db.execute(select(func.count(func.distinct(Quant.product_id))).where(Quant.qty > 0)).scalar_one()
    available_locations = select(Location.id).where(Location.kind == 'internal', Location.active.is_(True), Location.usable.is_(True))
    quantities = dict(ctx.db.execute(select(Quant.product_id, func.sum(Quant.qty)).where(Quant.location_id.in_(available_locations)).group_by(Quant.product_id)).all())
    reservations = dict(ctx.db.execute(select(Reservation.product_id, func.sum(Reservation.qty)).where(Reservation.location_id.in_(available_locations),
        Reservation.status == 'active').group_by(Reservation.product_id)).all())
    targets = stock_targets(ctx.db)
    low = sum(1 for r in targets if r['min_qty'] > 0 and quantities.get(r['product_id'], Decimal(0)) - reservations.get(r['product_id'], Decimal(0)) < r['min_qty'])
    metrics = [Metric('stock.stocked_products', L('有实物库存的物料数', 'Products with physical stock', 'จำนวนวัสดุที่มีสต็อกจริง'), stocked, 'count',
        'STOCK: positive internal/quality/transit quantities, distinct products', '', drilldown='/stock'),
        Metric('stock.low_stock_products', L('低于最低库存的物料数', 'Products below minimum stock', 'วัสดุต่ำกว่าสต็อกขั้นต่ำ'), low, 'count',
        'STOCK: usable internal stock minus active reservations, per product base UOM; MASTER: minimum stock', '', drilldown='/stock?filter=low'),
        Metric('stock.reserved_products', L('存在有效预留的物料数', 'Products with active reservations', 'วัสดุที่มีการจอง'), sum(1 for v in reservations.values() if v > 0),
            'count', 'STOCK: active reservations in usable internal locations, distinct products', '', drilldown='/stock?filter=reserved')]
    if ctx.user.has('field.cost'):
        value = ctx.db.execute(select(func.coalesce(func.sum(Valuation.value), 0))).scalar_one()
        metrics.append(Metric('stock.inventory_value', L('库存账面价值', 'Inventory ledger value', 'มูลค่าสต็อกตามบัญชี'), value,
            get_setting(ctx, 'company.base_currency'), 'STOCK: company-wide moving-average valuation ledger', '', drilldown='/stock?tab=valuations',
            note=L('按库存计价口径；发票价差另列，不自动重估库存', 'Stock valuation basis; invoice variances are separate and do not automatically revalue inventory',
                'ตามเกณฑ์มูลค่าสต็อก ผลต่างใบแจ้งหนี้แยกต่างหากและไม่ปรับมูลค่าสต็อกอัตโนมัติ')))
    return metrics
