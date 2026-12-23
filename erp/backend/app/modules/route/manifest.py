from sqlalchemy import text

from ...kernel.i18n import L
from ...kernel.plugin import AppDef, ApprovalHandler, Manifest, PermissionDef, create_tables, grant_roles
from . import api, service


def protect_history(conn):
    conn.execute(text("""CREATE FUNCTION route_protect_revision() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.status IN ('published', 'inactive') THEN
            IF TG_OP = 'DELETE' OR (to_jsonb(NEW) - ARRAY['status','version','reason','updated_at']) IS DISTINCT FROM
                (to_jsonb(OLD) - ARRAY['status','version','reason','updated_at']) OR
                (OLD.status = 'published' AND NEW.status NOT IN ('published','inactive')) OR
                (OLD.status = 'inactive' AND NEW.status <> 'inactive') THEN
              RAISE EXCEPTION 'Published routing is immutable';
            END IF;
          END IF;
          IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
          RETURN NEW;
        END; $$"""))
    conn.execute(text('CREATE TRIGGER route_revision_history BEFORE UPDATE OR DELETE ON route_revision FOR EACH ROW EXECUTE FUNCTION route_protect_revision()'))
    conn.execute(text("""CREATE FUNCTION route_protect_execution() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' OR (to_jsonb(NEW) - 'version') IS DISTINCT FROM (to_jsonb(OLD) - 'version') THEN
            RAISE EXCEPTION 'Bound manufacturing routing is immutable';
          END IF;
          RETURN NEW;
        END; $$"""))
    conn.execute(text('CREATE TRIGGER route_execution_history BEFORE UPDATE OR DELETE ON route_execution FOR EACH ROW EXECUTE FUNCTION route_protect_execution()'))
    conn.execute(text("""CREATE FUNCTION route_protect_report() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Routing reports are immutable; append a reversal'; END; $$"""))
    conn.execute(text('CREATE TRIGGER route_report_history BEFORE UPDATE OR DELETE ON route_report FOR EACH ROW EXECUTE FUNCTION route_protect_report()'))


MANIFEST = Manifest(
    id='ROUTE', version='1.0.0', requires={'MASTER': '>=1.0,<2.0'},
    name=L('工艺与报工', 'Routing & reporting', 'เส้นทางและรายงานการผลิต'),
    description=L('工艺版本、资源负荷与不可变报工事实', 'Routing revisions, resource load and immutable production reports', 'เวอร์ชันเส้นทาง ภาระทรัพยากร และรายงานการผลิตที่เปลี่ยนไม่ได้'),
    permissions=[PermissionDef('route.read', L('查看工艺及报工', 'View routing and reports', 'ดูเส้นทางและรายงาน')),
        PermissionDef('route.write', L('维护工艺和资源', 'Maintain routing and resources', 'จัดการเส้นทางและทรัพยากร')),
        PermissionDef('route.publish', L('发布工艺', 'Publish routing', 'เผยแพร่เส้นทาง')),
        PermissionDef('route.execute', L('报工及冲销', 'Report and reverse production', 'รายงานและกลับรายการการผลิต'))],
    apps=[AppDef('route', 'manufacturing', 'workflow', '/route', L('工艺与报工', 'Routing & reporting', 'เส้นทางและรายงานการผลิต'),
        L('工艺版本、资源及顺序报工', 'Routing revisions, resources and sequential reporting', 'เวอร์ชันเส้นทาง ทรัพยากร และรายงานตามลำดับ'), 'route.read')],
    routers=[api.router], migrations=[('m0001_tables', create_tables('route_')), ('m0002_history', protect_history),
        ('m0003_roles', grant_roles({'owner': ['route.read', 'route.write', 'route.publish', 'route.execute'],
            'engineering': ['route.read', 'route.write', 'route.publish'], 'planning': ['route.read', 'route.write'],
            'warehouse': ['route.read', 'route.execute'], 'finance': ['route.read']}))],
    approval_handlers={'route.revision': ApprovalHandler('ROUTE', L('工艺发布', 'Routing publication', 'เผยแพร่เส้นทาง'),
        service.approve, service.reject, '/route/revisions/{id}')},
)
