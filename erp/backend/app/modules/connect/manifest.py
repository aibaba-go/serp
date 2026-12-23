from sqlalchemy import text

from ...kernel.i18n import L
from ...kernel.plugin import AppDef, Manifest, PermissionDef, create_tables, grant_roles
from . import api


def protect_history(conn):
    conn.execute(text("""CREATE FUNCTION con_inbox_protect() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN
        IF TG_OP = 'DELETE' OR
          OLD.status = 'imported' OR
          (to_jsonb(NEW) - ARRAY['status','version','updated_at','mapping','mapped_document','validation_errors','target','target_id','target_route','reason']) IS DISTINCT FROM
          (to_jsonb(OLD) - ARRAY['status','version','updated_at','mapping','mapped_document','validation_errors','target','target_id','target_route','reason']) THEN
          RAISE EXCEPTION 'Received source evidence is immutable';
        END IF;
        RETURN NEW;
      END; $$"""))
    conn.execute(text('CREATE TRIGGER con_inbox_history BEFORE UPDATE OR DELETE ON con_inbox FOR EACH ROW EXECUTE FUNCTION con_inbox_protect()'))
    conn.execute(text("""CREATE FUNCTION con_conflict_protect() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN RAISE EXCEPTION 'Received source evidence is immutable'; END; $$"""))
    conn.execute(text('CREATE TRIGGER con_conflict_history BEFORE UPDATE OR DELETE ON con_conflict FOR EACH ROW EXECUTE FUNCTION con_conflict_protect()'))


MANIFEST = Manifest(id='CONNECT', version='1.0.0', requires={'CORE': '>=1.0,<2.0'},
    name=L('文档接收箱', 'Document inbox', 'กล่องรับเอกสาร'),
    description=L('持久化来源快照与可靠回执', 'Persistent source evidence and durable acknowledgements', 'หลักฐานต้นทางและการยืนยันที่บันทึกถาวร'),
    permissions=[PermissionDef('connect.read', L('查看接收状态', 'View inbox metadata', 'ดูสถานะเอกสาร')),
        PermissionDef('connect.manage', L('管理授权来源', 'Manage authorized sources', 'จัดการต้นทางที่อนุญาต'), sensitive=True),
        PermissionDef('connect.receive', L('提交来源文档', 'Deliver source documents', 'ส่งเอกสารต้นทาง')),
        PermissionDef('connect.payload', L('查看来源正文', 'View source payloads', 'ดูเนื้อหาต้นทาง'), sensitive=True),
        PermissionDef('connect.transform', L('映射与生成业务草稿', 'Map and create business drafts', 'จับคู่และสร้างฉบับร่างธุรกิจ'), sensitive=True)],
    apps=[AppDef('connect', 'data', 'inbox', '/connect', L('文档接收箱', 'Document inbox', 'กล่องรับเอกสาร'),
        L('来源、版本与异常', 'Sources, versions and conflicts', 'ต้นทาง รุ่นและข้อขัดแย้ง'), 'connect.read')],
    routers=[api.router], migrations=[('m0001_tables', create_tables('con_')), ('m0002_history', protect_history),
        ('m0003_roles', grant_roles({'owner': ['connect.read', 'connect.manage', 'connect.receive', 'connect.payload', 'connect.transform']}))])
