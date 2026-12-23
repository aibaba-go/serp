from sqlalchemy import Connection, select
from sqlalchemy.dialects.postgresql import insert

from ...kernel.i18n import L
from ...kernel.models import Role


ROLE_TEMPLATES = [
    ('owner', L('企业负责人', 'Business owner', 'เจ้าของกิจการ'), 'all',
     ['field.cost', 'field.margin', 'field.quote', 'field.sales_price', 'field.payment', 'data.export', 'attachment.download', 'system.audit']),
    ('sales', L('销售／商务', 'Sales', 'ฝ่ายขาย'), 'own', ['field.sales_price', 'attachment.download']),
    ('project', L('项目／造价', 'Project and estimating', 'โครงการและประมาณราคา'), 'own', ['attachment.download']),
    ('engineering', L('技术／BOM 管理', 'Engineering and BOM', 'วิศวกรรมและ BOM'), 'all', ['attachment.download']),
    ('purchasing', L('采购／外协', 'Purchasing', 'จัดซื้อ'), 'department', ['field.quote', 'attachment.download']),
    ('planning', L('计划／生产', 'Planning and production', 'วางแผนและผลิต'), 'all', []),
    ('warehouse', L('仓库', 'Warehouse', 'คลังสินค้า'), 'all', []),
    ('quality', L('质量', 'Quality', 'คุณภาพ'), 'all', []),
    ('finance', L('财务／结算', 'Finance and settlement', 'การเงินและชำระบัญชี'), 'all',
     ['field.cost', 'field.quote', 'field.sales_price', 'field.payment', 'data.export', 'attachment.download']),
    ('sysadmin', L('系统管理员', 'System administrator', 'ผู้ดูแลระบบ'), 'all', ['system.admin', 'system.audit', 'system.ops']),
    ('external_ops', L('外部运维', 'External operations', 'ทีมดูแลระบบภายนอก'), 'all', ['system.ops']),
]


def seed_roles(conn: Connection) -> None:
    for code, name, scope, perms in ROLE_TEMPLATES:
        conn.execute(insert(Role).values(code=code, name=name, scope=scope, permissions=perms, is_system=True, active=True, version=1).on_conflict_do_nothing())


def role_ids(conn: Connection) -> dict[str, int]:
    return dict(conn.execute(select(Role.code, Role.id)).all())
