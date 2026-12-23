from sqlalchemy import text

from ...kernel.i18n import L
from ...kernel.plugin import AppDef, ApprovalHandler, Manifest, PermissionDef, create_tables, grant_roles
from . import api, service


def protect_history(conn):
    conn.execute(text("""CREATE FUNCTION sub_protect_task() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' OR (OLD.status NOT IN ('draft','rejected') AND
             (to_jsonb(NEW) - ARRAY['status','completed_qty','version','reason','updated_at']) IS DISTINCT FROM
             (to_jsonb(OLD) - ARRAY['status','completed_qty','version','reason','updated_at'])) THEN
            RAISE EXCEPTION 'Subcontract approved basis is immutable';
          END IF;
          RETURN NEW;
        END; $$"""))
    conn.execute(text('CREATE TRIGGER sub_task_history BEFORE UPDATE OR DELETE ON sub_task FOR EACH ROW EXECUTE FUNCTION sub_protect_task()'))
    conn.execute(text("""CREATE FUNCTION sub_protect_fact() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Subcontract facts are immutable'; END; $$"""))
    for table in ('sub_material', 'sub_movement', 'sub_receipt'):
        conn.execute(text(f'CREATE TRIGGER {table}_history BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION sub_protect_fact()'))


MANIFEST = Manifest(
    id='SUBCON', version='1.0.0', requires={'PURCHASE': '>=1.0,<2.0', 'STOCK': '>=1.0,<2.0'},
    name=L('外协加工', 'Subcontract processing', 'การจ้างผลิต'),
    description=L('供料所有权、分批回货及真实加工费', 'Material ownership, partial receipts and actual processing fees', 'กรรมสิทธิ์วัสดุ รับสินค้าบางส่วน และค่าจ้างผลิตจริง'),
    permissions=[PermissionDef('subcon.read', L('查看外协加工', 'View subcontract processing', 'ดูการจ้างผลิต')),
        PermissionDef('subcon.write', L('创建和提交外协任务', 'Create and submit subcontract tasks', 'สร้างและส่งงานจ้างผลิต')),
        PermissionDef('subcon.execute', L('发料退料及回货', 'Supply, return and receive processing', 'ส่ง คืนวัสดุ และรับงานผลิต')),
        PermissionDef('subcon.approve', L('确认外协损耗', 'Authorize subcontract loss', 'อนุมัติการสูญเสียวัสดุ'))],
    apps=[AppDef('subcon', 'manufacturing', 'factory', '/subcon', L('外协加工', 'Subcontract processing', 'การจ้างผลิต'),
        L('供料、外协处余料与加工收货追溯', 'Supply, custody balances and processing receipt traceability', 'ติดตามวัสดุคงเหลือที่ผู้รับจ้างและรับงานผลิต'), 'subcon.read')],
    routers=[api.router], migrations=[('m0001_tables', create_tables('sub_')), ('m0002_history', protect_history),
        ('m0003_roles', grant_roles({'owner': ['subcon.read', 'subcon.write', 'subcon.execute', 'subcon.approve'],
            'purchasing': ['subcon.read', 'subcon.write', 'subcon.execute'], 'warehouse': ['subcon.read', 'subcon.execute'],
            'planning': ['subcon.read'], 'engineering': ['subcon.read'], 'finance': ['subcon.read'], 'quality': ['subcon.read']}))],
    approval_handlers={'subcon.task': ApprovalHandler('SUBCON', L('外协任务下达', 'Subcontract task release', 'ปล่อยงานจ้างผลิต'),
        service.approve_task, service.reject_task, '/subcon/tasks/{id}', amount_permission='field.quote')},
)
