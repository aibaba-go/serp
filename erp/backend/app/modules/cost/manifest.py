from sqlalchemy import text

from ...kernel.i18n import L
from ...kernel.plugin import AppDef, ApprovalHandler, Manifest, PermissionDef, create_tables, grant_roles
from . import api, service


def protect_history(conn):
    conn.execute(text("""CREATE FUNCTION cost_protect_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Cost facts and forecast snapshots are immutable'; END; $$"""))
    for table in ('cost_fact', 'cost_forecast'):
        conn.execute(text(f'CREATE TRIGGER {table}_history BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION cost_protect_immutable()'))
    conn.execute(text("""CREATE FUNCTION cost_protect_scope() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' OR (to_jsonb(NEW) - ARRAY['version','updated_at']) IS DISTINCT FROM
            (to_jsonb(OLD) - ARRAY['version','updated_at']) THEN RAISE EXCEPTION 'Cost object scope is immutable'; END IF;
          RETURN NEW;
        END; $$"""))
    conn.execute(text('CREATE TRIGGER cost_object_history BEFORE UPDATE OR DELETE ON cost_object FOR EACH ROW EXECUTE FUNCTION cost_protect_scope()'))
    conn.execute(text("""CREATE FUNCTION cost_protect_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' OR (to_jsonb(NEW) - ARRAY['version','status','updated_at']) IS DISTINCT FROM
            (to_jsonb(OLD) - ARRAY['version','status','updated_at']) OR
            (OLD.status = 'approved' AND NEW.status <> 'approved') THEN RAISE EXCEPTION 'Saved cost basis is immutable'; END IF;
          RETURN NEW;
        END; $$"""))
    conn.execute(text('CREATE TRIGGER cost_snapshot_history BEFORE UPDATE OR DELETE ON cost_snapshot FOR EACH ROW EXECUTE FUNCTION cost_protect_snapshot()'))


MANIFEST = Manifest(
    id='COST', version='1.0.0', requires={'MASTER': '>=1.0,<2.0'},
    name=L('成本控制', 'Cost control', 'ควบคุมต้นทุน'),
    description=L('冻结测算、批准预算、实际归集与互斥剩余预测', 'Frozen estimates, approved budgets, actual facts and exclusive remaining forecasts', 'ประมาณที่ล็อก งบที่อนุมัติ ต้นทุนจริง และคาดการณ์คงเหลือไม่ซ้ำ'),
    permissions=[PermissionDef('cost.read', L('查看成本', 'View costs', 'ดูต้นทุน')),
        PermissionDef('cost.write', L('维护成本', 'Maintain costs', 'จัดการต้นทุน')),
        PermissionDef('cost.approve', L('批准预算', 'Approve budgets', 'อนุมัติงบประมาณ'))],
    apps=[AppDef('cost', 'operations', 'chart', '/cost', L('成本控制', 'Cost control', 'ควบคุมต้นทุน'),
        L('估算、预算与实际分开，不重复归集', 'Separate estimates, budgets and actuals without duplicate cost', 'แยกประมาณ งบและต้นทุนจริงโดยไม่ซ้ำ'), 'cost.read')],
    routers=[api.router], migrations=[('m0001_tables', create_tables('cost_')), ('m0002_history', protect_history),
        ('m0003_roles', grant_roles({'owner': ['cost.read', 'cost.write', 'cost.approve'], 'finance': ['cost.read', 'cost.write', 'cost.approve']})),
        ('m0004_subcontract_sources', lambda conn: conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_cost_subcontract_source ON cost_fact (source_key) WHERE kind='subcontract'")))],
    approval_handlers={'cost.budget': ApprovalHandler('COST', L('成本预算及变更', 'Cost budget and changes', 'งบต้นทุนและการเปลี่ยนแปลง'),
        service.approve, service.reject, '/cost/snapshots/{id}', amount_permission='field.cost')},
)
