from sqlalchemy import text

from ...kernel.i18n import L
from ...kernel.plugin import AppDef, ApprovalHandler, Manifest, PermissionDef, create_tables, grant_roles
from . import api, service


def protect_history(conn):
    conn.execute(text("""CREATE FUNCTION mfg_protect_order() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' OR (to_jsonb(NEW) - ARRAY['status','completed_qty','version','reason','updated_at']) IS DISTINCT FROM
             (to_jsonb(OLD) - ARRAY['status','completed_qty','version','reason','updated_at']) THEN
            RAISE EXCEPTION 'Manufacturing technical and quantity basis is immutable';
          END IF;
          RETURN NEW;
        END; $$"""))
    conn.execute(text('CREATE TRIGGER mfg_order_history BEFORE UPDATE OR DELETE ON mfg_order FOR EACH ROW EXECUTE FUNCTION mfg_protect_order()'))
    conn.execute(text("""CREATE FUNCTION mfg_protect_fact() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Manufacturing facts are immutable'; END; $$"""))
    for table in ('mfg_material', 'mfg_movement', 'mfg_receipt', 'mfg_allocation'):
        conn.execute(text(f'CREATE TRIGGER {table}_history BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION mfg_protect_fact()'))


MANIFEST = Manifest(
    id='MFG', version='1.0.0', requires={'BOM': '>=1.0,<2.0', 'STOCK': '>=1.0,<2.0'},
    name=L('制造执行', 'Manufacturing', 'การผลิต'),
    description=L('冻结生产单、材料耗用及部分完工', 'Frozen orders, material consumption and partial completion', 'ใบสั่งผลิตที่ล็อก การใช้วัสดุ และผลิตเสร็จบางส่วน'),
    permissions=[PermissionDef('mfg.read', L('查看制造执行', 'View manufacturing', 'ดูการผลิต')),
        PermissionDef('mfg.write', L('创建和下达生产单', 'Create and release manufacturing orders', 'สร้างและปล่อยใบสั่งผลิต')),
        PermissionDef('mfg.execute', L('领退料及完工', 'Consume, return and complete production', 'ใช้วัสดุ คืน และผลิตเสร็จ'))],
    apps=[AppDef('mfg', 'manufacturing', 'factory', '/mfg', L('制造执行', 'Manufacturing', 'การผลิต'),
        L('生产单、领退料与部分完工追溯', 'Orders, material consumption and completion traceability', 'ใบสั่งผลิต การใช้วัสดุ และติดตามการผลิตเสร็จ'), 'mfg.read')],
    routers=[api.router], migrations=[('m0001_tables', create_tables('mfg_')), ('m0002_history', protect_history),
        ('m0003_roles', grant_roles({'owner': ['mfg.read', 'mfg.write', 'mfg.execute'], 'planning': ['mfg.read', 'mfg.write'],
            'engineering': ['mfg.read'], 'warehouse': ['mfg.read', 'mfg.execute'], 'finance': ['mfg.read']}))],
    approval_handlers={'mfg.order': ApprovalHandler('MFG', L('生产下达', 'Manufacturing release', 'ปล่อยการผลิต'),
        service.approve_order, service.reject_order, '/mfg/orders/{id}')},
)
