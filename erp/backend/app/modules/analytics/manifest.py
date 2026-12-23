from ...kernel.i18n import L
from ...kernel.plugin import AppDef, Manifest, PermissionDef, grant_roles
from .api import router

MANIFEST = Manifest(
    id='ANALYTICS', version='1.0.0', required=True, requires={'CORE': '>=1.0,<2.0'},
    name=L('经营看板', 'Business dashboard', 'แดชบอร์ดธุรกิจ'),
    description=L('权限感知、来源可追溯的经营主题', 'Permission-aware metrics with traceable sources', 'ตัวชี้วัดตามสิทธิ์พร้อมที่มาที่ตรวจสอบได้'),
    permissions=[PermissionDef('analytics.read', L('查看经营看板', 'View business dashboard', 'ดูแดชบอร์ดธุรกิจ'))],
    apps=[AppDef('analytics', 'business', 'chart', '/analytics', L('经营看板', 'Business dashboard', 'แดชบอร์ดธุรกิจ'),
        L('购销存、延期、债项与资金的真实指标', 'Sales, supply, inventory, overdue items and cash', 'ขาย จัดซื้อ สต็อก รายการเกินกำหนด และเงินทุน'), 'analytics.read')],
    routers=[router], migrations=[('m0001_roles', grant_roles({code: ['analytics.read'] for code in
        ('owner', 'sales', 'project', 'engineering', 'purchasing', 'planning', 'warehouse', 'quality', 'finance')}))],
)
