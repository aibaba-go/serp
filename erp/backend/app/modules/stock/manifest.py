from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from ...kernel.plugin import AppDef, ApprovalHandler, DashboardProvider, Manifest, PermissionDef, create_tables, grant_roles
from ...kernel.i18n import L
from . import api, dashboard, service
from .models import Location, Warehouse


def seed_locations(conn):
    conn.execute(insert(Warehouse).values(code='MAIN', name='คลังสินค้าหลัก', active=True, version=1).on_conflict_do_nothing())
    warehouse = conn.execute(select(Warehouse.id).where(Warehouse.code == 'MAIN')).scalar_one()
    for code, name, kind in [('MAIN', 'คลังสินค้าหลัก', 'internal'), ('QUALITY', 'พื้นที่ตรวจสอบ', 'quality'), ('TRANSIT', 'ระหว่างทาง', 'transit')]:
        conn.execute(insert(Location).values(code=code, name=name, kind=kind, warehouse_id=warehouse, usable=kind == 'internal',
                     is_default=kind == 'internal', active=True, version=1).on_conflict_do_nothing())
    for code, name, kind in [('SUPPLIER', 'ผู้ขาย', 'supplier'), ('CUSTOMER', 'ลูกค้า', 'customer'),
                              ('ADJUSTMENT', 'ปรับปรุงสต็อก', 'adjustment'), ('SCRAP', 'ของเสีย', 'scrap')]:
        conn.execute(insert(Location).values(code=code, name=name, kind=kind, usable=False, active=True, version=1).on_conflict_do_nothing())


def seed_production(conn):
    conn.execute(insert(Location).values(code='PRODUCTION', name='การผลิต', kind='production', usable=False, active=True, version=1).on_conflict_do_nothing())


def immutable_ledger(conn):
    conn.execute(text("""CREATE FUNCTION stk_reject_move_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Posted stock moves are immutable; post a reversal instead'; END; $$"""))
    conn.execute(text('CREATE TRIGGER stk_move_immutable BEFORE UPDATE OR DELETE ON stk_move FOR EACH ROW EXECUTE FUNCTION stk_reject_move_mutation()'))


def transfer_attachment(ctx, ident, write):
    service.attachment_owner(ctx, ident, write, 'transfer')


def count_attachment(ctx, ident, write):
    service.attachment_owner(ctx, ident, write, 'count')


MANIFEST = Manifest(
    id='STOCK', version='1.1.0', required=True, requires={'MASTER': '>=1.0,<2.0'},
    name=L('库存管理', 'Inventory', 'จัดการสต็อก'),
    description=L('库存流水、预留、移动平均计价、调拨与盘点', 'Ledger, reservations, moving average, transfers and counts',
                  'รายการสต็อก การจอง ต้นทุนถัวเฉลี่ย การย้าย และตรวจนับ'),
    permissions=[PermissionDef('stock.read', L('查看库存', 'View inventory', 'ดูสต็อก')),
                 PermissionDef('stock.write', L('执行库存业务', 'Manage inventory operations', 'จัดการงานสต็อก')),
                 PermissionDef('stock.approve', L('批准库存调整与冲销', 'Approve stock adjustments and reversals', 'อนุมัติปรับปรุงและย้อนรายการสต็อก'))],
    apps=[AppDef('stock', 'supply', 'warehouse', '/stock', L('库存与仓库', 'Inventory and warehouses', 'สต็อกและคลังสินค้า'),
                 L('实物余额、预留、调拨、批次与盘点', 'Balances, reservations, transfers, lots and counts', 'ยอดคงเหลือ การจอง การย้าย ล็อต และตรวจนับ'), 'stock.read')],
    routers=[api.router], migrations=[('m0001_tables', create_tables('stk_')), ('m0002_locations', seed_locations),
        ('m0003_roles', grant_roles({'owner': ['stock.read', 'stock.write', 'stock.approve'], 'warehouse': ['stock.read', 'stock.write'],
            'sales': ['stock.read'], 'project': ['stock.read'], 'engineering': ['stock.read'], 'purchasing': ['stock.read'],
            'planning': ['stock.read'], 'quality': ['stock.read', 'stock.write'], 'finance': ['stock.read']})),
        ('m0004_immutable_ledger', immutable_ledger), ('m0005_production_location', seed_production)],
    approval_handlers={'stock.count': ApprovalHandler('STOCK', L('库存盘点', 'Inventory count', 'ตรวจนับสต็อก'),
                        service.approve_count, service.reject_count, '/stock/counts/{id}', amount_permission='field.cost')},
    attachment_owners={'stock.transfer': transfer_attachment, 'stock.count': count_attachment},
    dashboard_providers=[DashboardProvider('inventory', 'STOCK', 'stock.read', dashboard.collect)],
)
