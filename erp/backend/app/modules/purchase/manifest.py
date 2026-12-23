from ...kernel.i18n import L
from ...kernel.plugin import AppDef, ApprovalHandler, DashboardProvider, Manifest, PermissionDef, create_tables, grant_roles
from . import api, dashboard, service


MANIFEST = Manifest(
    id='PURCHASE', version='1.0.0', required=True, requires={'MASTER': '>=1.0,<2.0', 'TRADE': '>=1.0,<2.0', 'STOCK': '>=1.0,<2.0'},
    name=L('采购管理', 'Purchasing', 'จัดซื้อ'),
    description=L('采购订单、分批收退货、供应商承诺与结算来源', 'Purchase orders, receipts, returns, supplier promises and settlement sources',
                  'คำสั่งซื้อ รับสินค้า คืนสินค้า กำหนดส่งผู้ขาย และที่มาชำระบัญชี'),
    permissions=[PermissionDef('purchase.read', L('查看采购', 'View purchasing', 'ดูการจัดซื้อ')),
                 PermissionDef('purchase.write', L('维护采购订单', 'Manage purchase orders', 'จัดการคำสั่งซื้อ')),
                 PermissionDef('purchase.receive', L('收货与采购退货', 'Receive and return purchases', 'รับและคืนสินค้าจัดซื้อ'))],
    apps=[AppDef('purchase', 'supply', 'cart', '/purchase', L('采购管理', 'Purchasing', 'จัดซื้อ'),
                 L('订单、收货、退货、延期与余额关闭', 'Orders, receipts, returns, delays and balance closure', 'คำสั่งซื้อ รับสินค้า คืนสินค้า เลื่อนส่ง และปิดยอดคงค้าง'), 'purchase.read')],
    routers=[api.router], migrations=[('m0001_tables', create_tables('pur_')),
        ('m0002_roles', grant_roles({'owner': ['purchase.read', 'purchase.write', 'purchase.receive'],
             'purchasing': ['purchase.read', 'purchase.write'], 'warehouse': ['purchase.read', 'purchase.receive'],
             'quality': ['purchase.read', 'purchase.receive'], 'planning': ['purchase.read'], 'finance': ['purchase.read']}))],
    approval_handlers={'purchase.order': ApprovalHandler('PURCHASE', L('采购订单', 'Purchase order', 'คำสั่งซื้อ'),
            service.approve_order, service.reject_order, '/purchase/{id}', amount_permission='field.quote')},
    attachment_owners={'purchase.order': service.attachment_owner},
    dashboard_providers=[DashboardProvider('supply', 'PURCHASE', 'purchase.read', dashboard.collect)],
)
