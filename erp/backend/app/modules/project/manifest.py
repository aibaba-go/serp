from sqlalchemy import text

from ...kernel.i18n import L
from ...kernel.plugin import AppDef, ApprovalHandler, Manifest, PermissionDef, create_tables, grant_roles
from . import api, service


def protect_history(conn):
    for table, terminal in (('project_agreement', 'active'), ('project_measurement', 'approved')):
        allowed = "'status','version','reject_reason','updated_at'"
        measurement_guard = ''
        if table == 'project_measurement':
            allowed = "'status','version','review_reason','approved_by','approved_at','basis','lines','updated_at'"
            measurement_guard = """
              IF OLD.status = 'pending' AND (
                (SELECT jsonb_agg(item - ARRAY['recognized_qty','disputed_qty'] ORDER BY position)
                  FROM jsonb_array_elements(NEW.lines::jsonb) WITH ORDINALITY AS entry(item, position)) IS DISTINCT FROM
                (SELECT jsonb_agg(item - ARRAY['recognized_qty','disputed_qty'] ORDER BY position)
                  FROM jsonb_array_elements(OLD.lines::jsonb) WITH ORDINALITY AS entry(item, position)) OR
                (NEW.status <> 'approved' AND (NEW.lines IS DISTINCT FROM OLD.lines OR NEW.basis IS DISTINCT FROM OLD.basis))
              ) THEN RAISE EXCEPTION 'Declared measurement evidence is immutable'; END IF;
            """
        conn.execute(text(f"""CREATE FUNCTION {table}_protect() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
              IF OLD.status = '{terminal}' OR (OLD.status = 'pending' AND TG_OP = 'DELETE') THEN
                RAISE EXCEPTION 'Submitted or approved engineering history is immutable';
              END IF;
              IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
              IF OLD.status = 'pending' AND (NEW.status NOT IN ('pending','{terminal}','rejected') OR
                (to_jsonb(NEW) - ARRAY[{allowed}]) IS DISTINCT FROM
                (to_jsonb(OLD) - ARRAY[{allowed}])) THEN
                RAISE EXCEPTION 'Submitted engineering scope is immutable';
              END IF;
              {measurement_guard}
              RETURN NEW;
            END; $$"""))
        conn.execute(text(f'CREATE TRIGGER {table}_history BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION {table}_protect()'))


MANIFEST = Manifest(id='PROJECT', version='1.1.0', requires={'BOQ': '>=1.0,<2.0', 'TRADE': '>=1.0,<2.0'},
    name=L('工程项目', 'Engineering projects', 'โครงการวิศวกรรม'),
    description=L('合同工作范围、工程申报认可及进度结算依据', 'Contracted work, declared and recognized measurements and progress settlement evidence', 'ขอบเขตสัญญา ปริมาณยื่นและรับรอง และหลักฐานชำระตามความก้าวหน้า'),
    permissions=[PermissionDef('project.read', L('查看工程项目', 'View engineering projects', 'ดูโครงการวิศวกรรม')),
        PermissionDef('project.write', L('维护工程申报', 'Maintain engineering claims', 'จัดการคำขอวิศวกรรม')),
        PermissionDef('project.approve', L('认可工程量', 'Recognize engineering work', 'รับรองปริมาณงาน'))],
    apps=[AppDef('project', 'operations', 'briefcase', '/project', L('工程项目', 'Engineering projects', 'โครงการวิศวกรรม'),
        L('工作任务、计量认可与历史更正', 'Work tasks, recognition and historical corrections', 'งาน ปริมาณรับรองและแก้ไขประวัติ'), 'project.read')],
    routers=[api.router], migrations=[('m0001_tables', create_tables('project_')), ('m0002_history', protect_history),
        ('m0003_roles', grant_roles({'owner': ['project.read', 'project.write', 'project.approve'], 'engineering': ['project.read'],
            'finance': ['project.read', 'project.write', 'project.approve']}))],
    approval_handlers={'project.agreement': ApprovalHandler('PROJECT', L('工程合同工作范围', 'Engineering contract scope', 'ขอบเขตงานสัญญาวิศวกรรม'),
        service.approve, service.reject, '/project/projects/{id}', amount_permission='field.cost')},
    attachment_owners={'project.agreement': service.project_attachment, 'project.measurement': service.measurement_attachment})
