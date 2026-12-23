from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ...kernel.plugin import AppDef, Manifest, PermissionDef, create_tables, grant_roles
from ...kernel.i18n import L
from . import api
from .models import Currency, Tax, Uom, UomCategory

UNITS = {
    'count': (L('数量', 'Count', 'จำนวน'), [('pcs', L('件', 'Piece', 'ชิ้น'), '1', 0), ('dozen', L('打', 'Dozen', 'โหล'), '12', 0)]),
    'set': (L('套', 'Set', 'ชุด'), [('set', L('套', 'Set', 'ชุด'), '1', 0)]),
    'weight': (L('重量', 'Weight', 'น้ำหนัก'), [('g', L('克', 'Gram', 'กรัม'), '0.001', 0), ('kg', L('千克', 'Kilogram', 'กิโลกรัม'), '1', 3), ('t', L('吨', 'Tonne', 'ตัน'), '1000', 3)]),
    'length': (L('长度', 'Length', 'ความยาว'), [('mm', L('毫米', 'Millimetre', 'มิลลิเมตร'), '0.001', 0), ('cm', L('厘米', 'Centimetre', 'เซนติเมตร'), '0.01', 1), ('m', L('米', 'Metre', 'เมตร'), '1', 3)]),
    'area': (L('面积', 'Area', 'พื้นที่'), [('m2', L('平方米', 'Square metre', 'ตารางเมตร'), '1', 3)]),
    'volume': (L('体积', 'Volume', 'ปริมาตร'), [('ml', L('毫升', 'Millilitre', 'มิลลิลิตร'), '0.001', 0), ('l', L('升', 'Litre', 'ลิตร'), '1', 3), ('m3', L('立方米', 'Cubic metre', 'ลูกบาศก์เมตร'), '1000', 3)]),
    'time': (L('时间', 'Time', 'เวลา'), [('h', L('小时', 'Hour', 'ชั่วโมง'), '1', 2)]),
    'service': (L('服务', 'Service', 'บริการ'), [('job', L('项', 'Job', 'งาน'), '1', 2)]),
}


def seed_reference(conn) -> None:
    for code, name, decimals in (('CNY', L('人民币', 'Chinese yuan', 'หยวนจีน'), 2), ('THB', L('泰铢', 'Thai baht', 'บาท'), 2), ('USD', L('美元', 'US dollar', 'ดอลลาร์สหรัฐ'), 2)):
        conn.execute(insert(Currency).values(code=code, name=name, decimals=decimals).on_conflict_do_nothing())
    for cat_code, (cat_name, units) in UNITS.items():
        conn.execute(insert(UomCategory).values(code=cat_code, name=cat_name).on_conflict_do_nothing())
        cat_id = conn.execute(select(UomCategory.id).where(UomCategory.code == cat_code)).scalar_one()
        for code, name, factor, decimals in units:
            conn.execute(insert(Uom).values(code=code, name=name, category_id=cat_id, factor=Decimal(factor), decimals=decimals, version=1).on_conflict_do_nothing())
    for code, name, rate in (('VAT7', L('泰国增值税 7%', 'Thai VAT 7%', 'ภาษีมูลค่าเพิ่ม 7%'), '7'), ('VAT13', L('增值税 13%', 'VAT 13%', 'ภาษีมูลค่าเพิ่ม 13%'), '13'),
                             ('ZERO', L('零税率', 'Zero rated', 'อัตราศูนย์'), '0')):
        conn.execute(insert(Tax).values(code=code, name=name, rate=Decimal(rate), scope='both', version=1).on_conflict_do_nothing())


READ = ['master.read']
MANIFEST = Manifest(
    id='MASTER', version='1.0.0', required=True, requires={'CORE': '>=1.0,<2.0'},
    name=L('主数据', 'Master data', 'ข้อมูลหลัก'),
    description=L('客户、供应商、物料、单位、币种与税率', 'Customers, suppliers, items, units, currencies and taxes', 'ลูกค้า ผู้ขาย สินค้า หน่วย สกุลเงิน และภาษี'),
    permissions=[
        PermissionDef('master.read', L('查看主数据', 'View master data', 'ดูข้อมูลหลัก')),
        PermissionDef('master.write', L('维护主数据', 'Maintain master data', 'แก้ไขข้อมูลหลัก')),
    ],
    apps=[
        AppDef('crm', 'business', 'users', '/crm', L('客户与供应商', 'Customers and suppliers', 'ลูกค้าและผู้ขาย'), L('往来单位、联系人与付款条件', 'Partners, contacts and payment terms', 'คู่ค้า ผู้ติดต่อ และเงื่อนไขการชำระ'), 'master.read'),
        AppDef('products', 'manufacturing', 'box', '/products', L('物料与产品', 'Items and products', 'วัสดุและสินค้า'), L('编码、规格、单位与补货参数', 'Codes, specs, units and replenishment', 'รหัส สเปก หน่วย และพารามิเตอร์เติมสต็อก'), 'master.read'),
        AppDef('master', 'data', 'database', '/master', L('基础资料', 'Reference data', 'ข้อมูลอ้างอิง'), L('单位、币种与税率', 'Units, currencies and taxes', 'หน่วย สกุลเงิน และภาษี'), 'master.read'),
        AppDef('imports', 'data', 'upload', '/imports', L('数据导入', 'Data import', 'นำเข้าข้อมูล'), L('先预检再整批提交', 'Preview, then commit as one batch', 'ตรวจสอบก่อนแล้วนำเข้าทั้งชุด'), 'master.write'),
    ],
    routers=[api.router],
    migrations=[
        ('m0001_tables', create_tables('md_')),
        ('m0002_reference', seed_reference),
        ('m0003_roles', grant_roles({'owner': READ, 'sales': READ, 'project': READ, 'engineering': ['master.read', 'master.write'],
                                     'purchasing': ['master.read', 'master.write'], 'planning': READ, 'warehouse': READ, 'quality': READ, 'finance': READ})),
    ],
)
