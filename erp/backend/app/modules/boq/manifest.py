from sqlalchemy import text

from ...kernel.i18n import L
from ...kernel.plugin import AppDef, ApprovalHandler, Manifest, PermissionDef, create_tables, grant_roles
from . import api, service


def protect_history(conn):
    conn.execute(text("""CREATE FUNCTION boq_protect_revision() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.status = 'published' OR (OLD.status = 'pending' AND (TG_OP = 'DELETE' OR
            (to_jsonb(NEW) - ARRAY['status','version','reject_reason','published_at','updated_at']) IS DISTINCT FROM
            (to_jsonb(OLD) - ARRAY['status','version','reject_reason','published_at','updated_at']))) THEN
            RAISE EXCEPTION 'Submitted or published BOQ scope is immutable';
          END IF;
          IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
          RETURN NEW;
        END; $$"""))
    conn.execute(text('CREATE TRIGGER boq_revision_history BEFORE UPDATE OR DELETE ON boq_revision FOR EACH ROW EXECUTE FUNCTION boq_protect_revision()'))
    conn.execute(text("""CREATE FUNCTION boq_protect_identity() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' OR (to_jsonb(NEW) - ARRAY['original_revision_id','effective_revision_id','updated_at']) IS DISTINCT FROM
            (to_jsonb(OLD) - ARRAY['original_revision_id','effective_revision_id','updated_at']) OR
            (OLD.original_revision_id IS NOT NULL AND NEW.original_revision_id IS DISTINCT FROM OLD.original_revision_id) THEN
            RAISE EXCEPTION 'BOQ identity and original baseline are immutable';
          END IF;
          RETURN NEW;
        END; $$"""))
    conn.execute(text('CREATE TRIGGER boq_identity_history BEFORE UPDATE OR DELETE ON boq_identity FOR EACH ROW EXECUTE FUNCTION boq_protect_identity()'))


def protect_scope_use(conn):
    create_tables('boq_scope_use')(conn)
    conn.execute(text("""CREATE FUNCTION boq_scope_use_protect() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Contracted BOQ scope history is immutable'; END; $$"""))
    conn.execute(text('CREATE TRIGGER boq_scope_use_history BEFORE UPDATE OR DELETE ON boq_scope_use FOR EACH ROW EXECUTE FUNCTION boq_scope_use_protect()'))


MANIFEST = Manifest(
    id='BOQ', version='1.0.0', requires={'MASTER': '>=1.0,<2.0'},
    name=L('BOQ 工程清单', 'BOQ scope', 'รายการปริมาณงาน BOQ'),
    description=L('工程分层清单、原始与有效基准及受控变更', 'Hierarchical engineering scope, original and effective baselines and controlled changes', 'ขอบเขตงานตามลำดับ ฐานเดิมและปัจจุบัน และการเปลี่ยนแปลงควบคุม'),
    permissions=[PermissionDef('boq.read', L('查看工程清单', 'View BOQ', 'ดู BOQ')),
        PermissionDef('boq.write', L('维护工程清单', 'Maintain BOQ', 'จัดการ BOQ')),
        PermissionDef('boq.approve', L('批准工程基准', 'Approve BOQ baseline', 'อนุมัติฐาน BOQ'))],
    apps=[AppDef('boq', 'operations', 'list', '/boq', L('BOQ 工程清单', 'BOQ scope', 'รายการปริมาณงาน BOQ'),
        L('清单版本、三种价格与批准基准', 'Scope revisions, three price bases and approved baselines', 'เวอร์ชันขอบเขต ฐานราคาสามแบบและฐานอนุมัติ'), 'boq.read')],
    routers=[api.router], migrations=[('m0001_tables', create_tables('boq_')), ('m0002_history', protect_history),
        ('m0003_roles', grant_roles({'owner': ['boq.read', 'boq.write', 'boq.approve'], 'engineering': ['boq.read'],
            'purchasing': ['boq.read'], 'finance': ['boq.read', 'boq.write', 'boq.approve']})), ('m0004_scope_use', protect_scope_use)],
    approval_handlers={'boq.revision': ApprovalHandler('BOQ', L('工程清单基准', 'BOQ baseline', 'ฐาน BOQ'),
        service.approve, service.reject, '/boq/revisions/{id}', amount_permission='field.cost')},
    attachment_owners={'boq.revision': service.attachment_owner},
)
