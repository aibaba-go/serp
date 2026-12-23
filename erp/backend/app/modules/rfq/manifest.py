from sqlalchemy import text

from ...kernel.i18n import L
from ...kernel.plugin import AppDef, ApprovalHandler, Manifest, PermissionDef, create_tables, grant_roles
from . import api, service


def protect_history(conn):
    conn.execute(text("""CREATE FUNCTION rfq_protect_scope() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.status = 'published' THEN RAISE EXCEPTION 'Published RFQ scope is immutable'; END IF;
          IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
          RETURN NEW;
        END; $$"""))
    conn.execute(text('CREATE TRIGGER rfq_scope_history BEFORE UPDATE OR DELETE ON rfq_package FOR EACH ROW EXECUTE FUNCTION rfq_protect_scope()'))
    conn.execute(text("""CREATE FUNCTION rfq_protect_quote() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Original supplier quotations are immutable'; END; $$"""))
    conn.execute(text('CREATE TRIGGER rfq_quote_history BEFORE UPDATE OR DELETE ON rfq_quote FOR EACH ROW EXECUTE FUNCTION rfq_protect_quote()'))
    conn.execute(text("""CREATE FUNCTION rfq_protect_award() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.status IN ('pending','approved','converted') THEN
            IF TG_OP = 'DELETE' OR (to_jsonb(NEW) - ARRAY['status','version','contract_id','order_id','updated_at']) IS DISTINCT FROM
              (to_jsonb(OLD) - ARRAY['status','version','contract_id','order_id','updated_at']) OR
              (OLD.status = 'converted' AND NEW.status <> 'converted') OR
              (OLD.status = 'approved' AND NEW.status NOT IN ('approved','converted')) OR
              (OLD.status = 'converted' AND (NEW.contract_id IS DISTINCT FROM OLD.contract_id OR NEW.order_id IS DISTINCT FROM OLD.order_id)) THEN
              RAISE EXCEPTION 'Reserved or approved supplier award basis is immutable';
            END IF;
          END IF;
          IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
          RETURN NEW;
        END; $$"""))
    conn.execute(text('CREATE TRIGGER rfq_award_history BEFORE UPDATE OR DELETE ON rfq_award FOR EACH ROW EXECUTE FUNCTION rfq_protect_award()'))


def protect_estimates(conn):
    conn.execute(text("""CREATE FUNCTION rfq_protect_estimate() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.status IN ('pending','approved') AND (TG_OP = 'DELETE' OR
            (to_jsonb(NEW) - ARRAY['status','version','updated_at']) IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['status','version','updated_at']) OR
            (OLD.status = 'approved' AND NEW.status <> 'approved')) THEN
            RAISE EXCEPTION 'Approved estimate basis is immutable';
          END IF;
          IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
          RETURN NEW;
        END; $$"""))
    conn.execute(text('CREATE TRIGGER rfq_estimate_history BEFORE UPDATE OR DELETE ON rfq_estimate FOR EACH ROW EXECUTE FUNCTION rfq_protect_estimate()'))


MANIFEST = Manifest(
    id='RFQ', version='1.0.0', requires={'MASTER': '>=1.0,<2.0'},
    name=L('询比价', 'Supplier quotations', 'ใบเสนอราคาผู้ขาย'),
    description=L('版本范围、多轮报价、同口径比较与受控拆分定标', 'Versioned scope, supplier rounds, normalized comparison and controlled split awards', 'ขอบเขตเวอร์ชัน ใบเสนอราคาหลายรอบ เปรียบเทียบและแบ่งการคัดเลือก'),
    permissions=[PermissionDef('rfq.read', L('查看询比价', 'View supplier quotations', 'ดูใบเสนอราคาผู้ขาย')),
        PermissionDef('rfq.write', L('维护询比价', 'Maintain supplier quotations', 'จัดการใบเสนอราคาผู้ขาย')),
        PermissionDef('rfq.approve', L('批准定标', 'Approve supplier awards', 'อนุมัติการคัดเลือกผู้ขาย'))],
    apps=[AppDef('rfq', 'supply', 'compare', '/rfq', L('询比价', 'Supplier quotations', 'ใบเสนอราคาผู้ขาย'),
        L('多轮报价、拆分定标及合同采购草稿', 'Quote rounds, split awards and controlled contract/purchase drafts', 'ใบเสนอราคาหลายรอบ แบ่งการคัดเลือก และร่างสัญญา/คำสั่งซื้อ'), 'rfq.read')],
    routers=[api.router], migrations=[('m0001_tables', create_tables('rfq_')), ('m0002_history', protect_history),
        ('m0003_roles', grant_roles({'owner': ['rfq.read', 'rfq.write', 'rfq.approve'], 'purchasing': ['rfq.read', 'rfq.write'],
            'engineering': ['rfq.read'], 'planning': ['rfq.read'], 'finance': ['rfq.read']})),
        ('m0004_estimate_history', protect_estimates)],
    approval_handlers={'rfq.award': ApprovalHandler('RFQ', L('供应商定标', 'Supplier award', 'คัดเลือกผู้ขาย'),
        service.approve, service.reject, '/rfq/awards/{id}', amount_permission='field.quote'),
        'rfq.estimate': ApprovalHandler('RFQ', L('缺项比较估价', 'Missing-scope comparison estimate', 'ประมาณราคาเปรียบเทียบขอบเขตที่ขาด'),
            service.approve_estimate, service.reject_estimate, '/rfq', amount_permission='field.quote')},
    attachment_owners={'rfq.package': service.attachment_owner},
)
