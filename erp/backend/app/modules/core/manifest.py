import logging
import os
import secrets

from sqlalchemy import func, select

from ...kernel.config import get_settings
from ...kernel.models import Role, User, UserRole
from ...kernel.plugin import AppDef, Manifest, PermissionDef, create_tables
from ...kernel.security import hash_password
from . import api
from ...kernel.i18n import L
from .roles import seed_roles

log = logging.getLogger('erp.core')


def bootstrap_admin(db) -> None:
    if db.execute(select(func.count()).select_from(User)).scalar():
        return
    settings = get_settings()
    password = settings.bootstrap_admin_password or secrets.token_urlsafe(12) + '7a'
    admin = User(login=settings.bootstrap_admin_login, name='System Administrator', password_hash=hash_password(password), must_change_password=True)
    db.add(admin)
    db.flush()
    db.add(UserRole(user_id=admin.id, role_id=db.execute(select(Role.id).where(Role.code == 'sysadmin')).scalar_one()))
    if not settings.bootstrap_admin_password:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        target = settings.data_dir / 'bootstrap-admin.txt'
        target.write_text(f'login={admin.login}\npassword={password}\n', encoding='utf-8')
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
        log.warning('Bootstrap administrator created; one-time credentials written to %s', target)


MANIFEST = Manifest(
    id='CORE', version='1.0.0', required=True,
    name=L('平台内核', 'Platform core', 'แกนหลักของระบบ'),
    description=L('权限、审批、附件、审计、编号和插件生命周期', 'Access, approvals, attachments, audit, numbering and plugin lifecycle', 'สิทธิ์ การอนุมัติ ไฟล์แนบ บันทึกตรวจสอบ เลขเอกสาร และวงจรปลั๊กอิน'),
    permissions=[
        PermissionDef('system.admin', L('用户、角色与配置管理', 'Manage users, roles and configuration', 'จัดการผู้ใช้ บทบาท และการตั้งค่า')),
        PermissionDef('system.audit', L('查看审计日志', 'View audit trail', 'ดูบันทึกการตรวจสอบ')),
        PermissionDef('system.ops', L('运维与事件重放', 'Operations and event replay', 'งานระบบและส่งเหตุการณ์ซ้ำ')),
        PermissionDef('data.export', L('导出业务数据', 'Export business data', 'ส่งออกข้อมูลธุรกิจ'), sensitive=True),
        PermissionDef('attachment.download', L('下载业务附件', 'Download business attachments', 'ดาวน์โหลดไฟล์แนบ'), sensitive=True),
        PermissionDef('field.cost', L('查看成本与库存价值', 'View cost and stock value', 'ดูต้นทุนและมูลค่าสต็อก'), sensitive=True),
        PermissionDef('field.margin', L('查看毛利', 'View margin', 'ดูกำไรขั้นต้น'), sensitive=True),
        PermissionDef('field.quote', L('查看供应商报价与采购价格', 'View supplier quotes and purchase prices', 'ดูราคาเสนอผู้ขายและราคาซื้อ'), sensitive=True),
        PermissionDef('field.sales_price', L('查看销售价格', 'View sales prices', 'ดูราคาขาย'), sensitive=True),
        PermissionDef('field.payment', L('查看收付款与银行资料', 'View payments and bank details', 'ดูการรับจ่ายและข้อมูลธนาคาร'), sensitive=True),
    ],
    apps=[
        AppDef('approvals', 'workspace', 'check', '/approvals', L('审批与待办', 'Approvals', 'อนุมัติและงานค้าง'), L('集中审核，追踪每一次决策', 'Review and trace every decision', 'ตรวจทานและติดตามทุกการตัดสินใจ'), ''),
        AppDef('people', 'system', 'users', '/people', L('人员与账号', 'People and access', 'บุคลากรและบัญชี'), L('员工、账号、兼岗与临时访问', 'Staff, accounts, shared roles and temporary access', 'พนักงาน บัญชี บทบาทร่วม และสิทธิ์ชั่วคราว'), 'system.admin'),
        AppDef('org', 'system', 'org', '/org', L('组织与部门', 'Organization', 'องค์กรและแผนก'), L('部门层级、负责人和成员', 'Departments, managers and members', 'โครงสร้างแผนก ผู้รับผิดชอบ และสมาชิก'), 'system.admin'),
        AppDef('roles', 'system', 'shield', '/roles', L('角色与权限', 'Roles and permissions', 'บทบาทและสิทธิ์'), L('功能、数据范围与敏感字段', 'Functions, data scope and sensitive fields', 'ฟังก์ชัน ขอบเขตข้อมูล และฟิลด์อ่อนไหว'), 'system.admin'),
        AppDef('workflows', 'system', 'route', '/workflows', L('审批配置', 'Approval policies', 'นโยบายการอนุมัติ'), L('按金额与单据类型设置规则', 'Rules by amount and document type', 'กำหนดกฎตามยอดเงินและประเภทเอกสาร'), 'system.admin'),
        AppDef('audit', 'system', 'clock', '/audit', L('审计日志', 'Audit trail', 'บันทึกการตรวจสอบ'), L('查询操作、导出与授权变更', 'Operations, exports and authorization changes', 'การทำงาน การส่งออก และการเปลี่ยนสิทธิ์'), 'system.audit'),
        AppDef('plugins', 'system', 'puzzle', '/plugins', L('应用与插件', 'Application management', 'แอปและปลั๊กอิน'), L('模块依赖、版本与兼容性', 'Module dependencies, versions and compatibility', 'การพึ่งพาโมดูล เวอร์ชัน และความเข้ากันได้'), 'system.admin'),
        AppDef('settings', 'system', 'sliders', '/settings', L('企业设置', 'Company settings', 'ตั้งค่าบริษัท'), L('企业资料、币种和通知偏好', 'Company profile, currency and notifications', 'ข้อมูลบริษัท สกุลเงิน และการแจ้งเตือน'), 'system.admin'),
        AppDef('operations', 'system', 'server', '/operations', L('运维与备份', 'Instance operations', 'งานระบบและสำรองข้อมูล'), L('实例健康、事件队列与备份状态', 'Health, event queue and backup status', 'สถานะระบบ คิวเหตุการณ์ และการสำรองข้อมูล'), 'system.ops'),
    ],
    routers=[api.router],
    migrations=[('m0001_tables', create_tables('core_')), ('m0002_roles', seed_roles)],
    seed=bootstrap_admin,
)
