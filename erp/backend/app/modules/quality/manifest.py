from sqlalchemy import text

from ...kernel.i18n import L
from ...kernel.plugin import AppDef, ApprovalHandler, Manifest, PermissionDef, create_tables, grant_roles
from . import api, service


def protect_history(conn):
    for table, terminal, allowed in (
        ('qlt_standard', 'published', "'status','version','reason','updated_at'"),
        ('qlt_inspection', 'approved', "'status','version','review_reason','updated_at'"),
        ('qlt_disposition', 'approved', "'status','version','reject_reason','move_id','updated_at'"),
    ):
        conn.execute(text(f"""CREATE FUNCTION {table}_protect() RETURNS trigger LANGUAGE plpgsql AS $$
          BEGIN
            IF OLD.status IN ('{terminal}','rejected') OR (OLD.status = 'pending' AND TG_OP = 'DELETE') THEN
              RAISE EXCEPTION 'Submitted quality evidence is immutable';
            END IF;
            IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
            IF OLD.status = 'pending' AND (NEW.status NOT IN ('pending','{terminal}','rejected') OR
              (to_jsonb(NEW) - ARRAY[{allowed}]) IS DISTINCT FROM (to_jsonb(OLD) - ARRAY[{allowed}])) THEN
              RAISE EXCEPTION 'Submitted quality evidence is immutable';
            END IF;
            RETURN NEW;
          END; $$"""))
        conn.execute(text(f'CREATE TRIGGER {table}_history BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION {table}_protect()'))


MANIFEST = Manifest(id='QUALITY', version='1.0.0', requires={'MASTER': '>=1.0,<2.0'},
    name=L('质量管理', 'Quality management', 'จัดการคุณภาพ'),
    description=L('标准、检验结果与授权处置', 'Standards, inspection evidence and authorized dispositions', 'มาตรฐาน ผลตรวจและการจัดการที่อนุมัติ'),
    permissions=[PermissionDef('quality.read', L('查看质量记录', 'View quality evidence', 'ดูข้อมูลคุณภาพ')),
        PermissionDef('quality.write', L('录入质量检验', 'Record inspections', 'บันทึกการตรวจ')),
        PermissionDef('quality.approve', L('批准检验与处置', 'Approve inspections and dispositions', 'อนุมัติผลตรวจและการจัดการ')),
        PermissionDef('quality.concession', L('授权让步接收', 'Authorize concessions', 'อนุมัติรับแบบผ่อนผัน'), sensitive=True)],
    apps=[AppDef('quality', 'operations', 'shield', '/quality', L('质量管理', 'Quality management', 'จัดการคุณภาพ'),
        L('检验、隔离与授权放行', 'Inspections, quarantine and controlled release', 'การตรวจ กักกันและปล่อยที่อนุมัติ'), 'quality.read')],
    routers=[api.router], migrations=[('m0001_tables', create_tables('qlt_')), ('m0002_history', protect_history),
        ('m0003_roles', grant_roles({'owner': ['quality.read', 'quality.write', 'quality.approve', 'quality.concession'],
            'quality': ['quality.read', 'quality.write'], 'warehouse': ['quality.read'], 'engineering': ['quality.read'],
            'purchasing': ['quality.read'], 'finance': ['quality.read']}))],
    approval_handlers={'quality.disposition': ApprovalHandler('QUALITY', L('质量处置', 'Quality disposition', 'การจัดการคุณภาพ'),
        service.approve_disposition, service.reject_disposition, '/quality/dispositions/{id}')},
    attachment_owners={'quality.inspection': lambda ctx, ident, write: service.attachment_owner(ctx, ident, write),
        'quality.disposition': lambda ctx, ident, write: service.attachment_owner(ctx, ident, write, disposition=True)})
