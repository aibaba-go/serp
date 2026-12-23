from sqlalchemy import text

from ...kernel.i18n import L
from ...kernel.plugin import AppDef, Manifest, PermissionDef, create_tables, grant_roles
from . import api


def protect_runs(conn):
    conn.execute(text("""CREATE FUNCTION plan_protect_run() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' OR (to_jsonb(NEW) - ARRAY['status','version','input_hash','updated_at']) IS DISTINCT FROM
             (to_jsonb(OLD) - ARRAY['status','version','input_hash','updated_at']) THEN
            RAISE EXCEPTION 'Planning run snapshots are immutable';
          END IF;
          RETURN NEW;
        END; $$"""))
    conn.execute(text('CREATE TRIGGER plan_run_history BEFORE UPDATE OR DELETE ON plan_run FOR EACH ROW EXECUTE FUNCTION plan_protect_run()'))


def manufacturing_links(conn):
    conn.execute(text('ALTER TABLE plan_suggestion ADD COLUMN IF NOT EXISTS manufacturing_order_id integer'))


def project_sources(conn):
    conn.execute(text('ALTER TABLE plan_run ADD COLUMN IF NOT EXISTS include_project boolean NOT NULL DEFAULT false'))


MANIFEST = Manifest(
    id='PLAN', version='1.2.0', requires={'BOM': '>=1.0,<2.0', 'STOCK': '>=1.0,<2.0'},
    name=L('MRP 物料需求计划', 'MRP · Material Requirements Planning', 'MRP · การวางแผนความต้องการวัสดุ'),
    description=L('需求净算、锁版结构、分日供需和人工采购转单', 'Net demand, frozen BOMs, daily supply and controlled purchasing',
                  'ความต้องการสุทธิ BOM ที่ล็อก อุปทานรายวัน และจัดซื้อแบบควบคุม'),
    permissions=[PermissionDef('plan.read', L('查看物料计划', 'View material plans', 'ดูแผนวัสดุ')),
        PermissionDef('plan.write', L('维护需求与策略', 'Maintain demands and policies', 'ดูแลความต้องการและนโยบาย')),
        PermissionDef('plan.run', L('运行物料净算', 'Run material planning', 'คำนวณแผนวัสดุ')),
        PermissionDef('plan.convert', L('确认计划转单', 'Convert planning suggestions', 'แปลงข้อเสนอแผน'))],
    apps=[AppDef('plan', 'manufacturing', 'calendar', '/plan',
        L('MRP 物料需求计划', 'MRP · Material Requirements Planning', 'MRP · การวางแผนความต้องการวัสดุ'),
        L('需求、供需日历、建议与来源追溯', 'Demands, supply calendar, suggestions and traceability', 'ความต้องการ ปฏิทินอุปทาน ข้อเสนอ และการติดตาม'), 'plan.read')],
    routers=[api.router], migrations=[('m0001_tables', create_tables('plan_')), ('m0002_history', protect_runs),
        ('m0003_roles', grant_roles({'owner': ['plan.read', 'plan.write', 'plan.run', 'plan.convert'],
            'planning': ['plan.read', 'plan.write', 'plan.run'], 'engineering': ['plan.read'], 'purchasing': ['plan.read', 'plan.convert'],
            'warehouse': ['plan.read'], 'finance': ['plan.read']})), ('m0004_manufacturing', manufacturing_links), ('m0005_project_sources', project_sources)],
)
