from sqlalchemy import text

from ...kernel.i18n import L
from ...kernel.plugin import AppDef, ApprovalHandler, DashboardProvider, Manifest, PermissionDef, create_tables, grant_roles
from . import api, dashboard, service


def immutable_facts(conn):
    conn.execute(text("""CREATE FUNCTION stl_reject_fact_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Posted settlement facts are immutable; use linked adjustments'; END; $$"""))
    for table in ('stl_source', 'stl_source_line', 'stl_debt', 'stl_payment', 'stl_allocation', 'stl_allocation_reversal'):
        conn.execute(text(f'CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION stl_reject_fact_mutation()'))


def protect_documents(conn):
    conn.execute(text('ALTER TABLE stl_payment ADD COLUMN IF NOT EXISTS refund_of_id integer REFERENCES stl_payment(id)'))
    conn.execute(text('CREATE INDEX IF NOT EXISTS ix_stl_payment_refund_of_id ON stl_payment (refund_of_id)'))
    conn.execute(text("""CREATE FUNCTION stl_protect_document() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.status = 'confirmed' THEN RAISE EXCEPTION 'Confirmed settlement documents are immutable; create an adjustment'; END IF;
            IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END; $$"""))
    conn.execute(text('CREATE TRIGGER stl_settlement_immutable BEFORE UPDATE OR DELETE ON stl_settlement FOR EACH ROW EXECUTE FUNCTION stl_protect_document()'))
    conn.execute(text("""CREATE FUNCTION stl_protect_document_line() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE state text;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                SELECT status INTO state FROM stl_settlement WHERE id = OLD.settlement_id FOR UPDATE;
                IF state = 'confirmed' THEN RAISE EXCEPTION 'Confirmed settlement lines are immutable'; END IF;
            END IF;
            IF TG_OP <> 'DELETE' THEN
                SELECT status INTO state FROM stl_settlement WHERE id = NEW.settlement_id FOR UPDATE;
                IF state = 'confirmed' THEN RAISE EXCEPTION 'Confirmed settlement lines are immutable'; END IF;
                RETURN NEW;
            END IF;
            RETURN OLD;
        END; $$"""))
    conn.execute(text('CREATE TRIGGER stl_settlement_line_immutable BEFORE INSERT OR UPDATE OR DELETE ON stl_settlement_line FOR EACH ROW EXECUTE FUNCTION stl_protect_document_line()'))


def manual_origins(conn):
    conn.execute(text('ALTER TABLE stl_source ALTER COLUMN event_id DROP NOT NULL'))
    conn.execute(text('ALTER TABLE stl_source_line ALTER COLUMN product_id DROP NOT NULL'))
    conn.execute(text("ALTER TABLE stl_settlement ADD COLUMN IF NOT EXISTS source_kind varchar(20) NOT NULL DEFAULT 'business'"))
    conn.execute(text('ALTER TABLE stl_settlement ADD COLUMN IF NOT EXISTS original_id integer REFERENCES stl_settlement(id)'))


MANIFEST = Manifest(
    id='SETTLE', version='1.0.0', required=True, requires={'MASTER': '>=1.0,<2.0'},
    name=L('结算与资金', 'Settlement and cash', 'ชำระบัญชีและเงินทุน'),
    description=L('业务结算、债项、收付款与可追溯核销', 'Business settlement, open items, payments and traceable allocations', 'ชำระบัญชี ลูกหนี้เจ้าหนี้ รับจ่ายเงิน และการตัดยอด'),
    permissions=[PermissionDef('settle.read', L('查看结算', 'View settlement', 'ดูการชำระบัญชี')),
                 PermissionDef('settle.write', L('维护结算与核销', 'Manage settlements and allocations', 'จัดการชำระบัญชีและตัดยอด'))],
    apps=[AppDef('settle', 'business', 'wallet', '/settle', L('结算与资金', 'Settlement and cash', 'ชำระบัญชีและเงินทุน'),
        L('对账、应收应付、收付款与核销', 'Reconciliation, AR/AP, payments and allocations', 'กระทบยอด ลูกหนี้เจ้าหนี้ รับจ่ายเงิน และตัดยอด'), 'settle.read')],
    routers=[api.router], migrations=[('m0001_tables', create_tables('stl_')),
        ('m0002_roles', grant_roles({'owner': ['settle.read', 'settle.write'], 'finance': ['settle.read', 'settle.write']})),
        ('m0003_immutable_facts', immutable_facts), ('m0004_protect_documents', protect_documents), ('m0005_manual_origins', manual_origins)],
    event_consumers={'settlement.source.confirmed': service.consume_source},
    approval_handlers={'settle.document': ApprovalHandler('SETTLE', L('业务结算', 'Business settlement', 'ชำระบัญชีธุรกิจ'),
        service.approve_settlement, service.reject_settlement, '/settle/{id}', amount_permission='field.payment'),
        'settle.variance': ApprovalHandler('SETTLE', L('结算差异', 'Settlement variance', 'ผลต่างชำระบัญชี'),
            service.approve_variance, service.reject_settlement, '/settle/{id}', amount_permission='field.payment')},
    attachment_owners={'settle.document': service.attachment_owner, 'settle.payment': service.payment_attachment_owner},
    dashboard_providers=[DashboardProvider('cash', 'SETTLE', 'settle.read', dashboard.collect)],
)
