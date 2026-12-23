from sqlalchemy import text

from ...kernel.i18n import L
from ...kernel.plugin import AppDef, ApprovalHandler, DashboardProvider, Manifest, PermissionDef, create_tables, grant_roles
from . import api, dashboard, service


def protect_history(conn):
    conn.execute(text("""CREATE FUNCTION bom_protect_revision() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.status IN ('published', 'inactive') OR (OLD.snapshot IS NOT NULL AND OLD.snapshot <> 'null'::jsonb) THEN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'Published BOM history is immutable'; END IF;
            IF (to_jsonb(NEW) - ARRAY['status', 'version', 'updated_at']) IS DISTINCT FROM
               (to_jsonb(OLD) - ARRAY['status', 'version', 'updated_at']) OR
               NOT (NEW.status = OLD.status OR (OLD.status = 'published' AND NEW.status = 'inactive')) THEN
              RAISE EXCEPTION 'Published BOM history is immutable';
            END IF;
          END IF;
          IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
          RETURN NEW;
        END; $$"""))
    conn.execute(text('CREATE TRIGGER bom_revision_history BEFORE UPDATE OR DELETE ON bom_revision FOR EACH ROW EXECUTE FUNCTION bom_protect_revision()'))
    conn.execute(text("""CREATE FUNCTION bom_protect_line() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE revision_state text;
        BEGIN
          IF TG_OP <> 'INSERT' THEN
            SELECT status INTO revision_state FROM bom_revision WHERE id = OLD.revision_id;
            IF revision_state NOT IN ('draft', 'rejected') THEN RAISE EXCEPTION 'Submitted BOM components are immutable'; END IF;
          END IF;
          IF TG_OP <> 'DELETE' THEN
            SELECT status INTO revision_state FROM bom_revision WHERE id = NEW.revision_id;
            IF revision_state NOT IN ('draft', 'rejected') THEN RAISE EXCEPTION 'Submitted BOM components are immutable'; END IF;
            RETURN NEW;
          END IF;
          RETURN OLD;
        END; $$"""))
    conn.execute(text('CREATE TRIGGER bom_line_history BEFORE INSERT OR UPDATE OR DELETE ON bom_line FOR EACH ROW EXECUTE FUNCTION bom_protect_line()'))


MANIFEST = Manifest(
    id='BOM', version='1.0.0', requires={'MASTER': '>=1.0,<2.0'},
    name=L('BOM 产品结构', 'Bill of materials', 'รายการวัสดุ BOM'),
    description=L('多层结构、技术发布、锁版展开与引用追溯', 'Multilevel structures, publication, frozen explosion and references',
                  'โครงสร้างหลายระดับ เผยแพร่รุ่น ขยายรุ่นที่ล็อก และติดตามการอ้างอิง'),
    permissions=[PermissionDef('bom.read', L('查看 BOM', 'View BOMs', 'ดู BOM')),
                 PermissionDef('bom.write', L('编辑 BOM 草稿', 'Edit BOM drafts', 'แก้ไขร่าง BOM')),
                 PermissionDef('bom.publish', L('发布和停用 BOM', 'Publish and retire BOMs', 'เผยแพร่และหยุดใช้ BOM'))],
    apps=[AppDef('bom', 'manufacturing', 'layers', '/bom', L('BOM 产品结构', 'Bill of materials', 'รายการวัสดุ BOM'),
        L('独立技术版本、多层用量与变更对比', 'Technical revisions, multilevel quantities and comparisons',
          'รุ่นเทคนิค ปริมาณหลายระดับ และเปรียบเทียบการเปลี่ยนแปลง'), 'bom.read')],
    routers=[api.router], migrations=[('m0001_tables', create_tables('bom_')), ('m0002_history', protect_history),
        ('m0003_roles', grant_roles({'owner': ['bom.read', 'bom.write', 'bom.publish'], 'engineering': ['bom.read', 'bom.write'],
            'planning': ['bom.read'], 'purchasing': ['bom.read'], 'quality': ['bom.read'], 'finance': ['bom.read']}))],
    approval_handlers={'bom.revision': ApprovalHandler('BOM', L('BOM 技术发布', 'BOM publication', 'เผยแพร่ BOM'),
        service.approve_revision, service.reject_revision, '/bom/revisions/{id}')},
    dashboard_providers=[DashboardProvider('bom', 'BOM', 'bom.read', dashboard.metrics)],
    attachment_owners={'bom.revision': service.attachment_owner},
)
