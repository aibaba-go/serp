from ...kernel.i18n import L
from ...kernel.plugin import AppDef, ApprovalHandler, DashboardProvider, Manifest, PermissionDef, create_tables, grant_roles
from . import api, dashboard, service


MANIFEST = Manifest(
    id='TRADE', version='1.0.0', required=True, requires={'MASTER': '>=1.0,<2.0', 'STOCK': '>=1.0,<2.0'},
    name=L('销售与合同', 'Sales and contracts', 'ขายและสัญญา'),
    description=L('报价、订单、合同、交付与退货', 'Quotations, orders, contracts, deliveries and returns', 'ใบเสนอราคา คำสั่งขาย สัญญา ส่งมอบ และคืนสินค้า'),
    permissions=[PermissionDef('trade.read', L('查看销售与合同', 'View sales and contracts', 'ดูการขายและสัญญา')),
                 PermissionDef('trade.write', L('维护销售与合同', 'Manage sales and contracts', 'จัดการการขายและสัญญา')),
                 PermissionDef('trade.deliver', L('执行交付与退货', 'Deliver and return goods', 'ส่งมอบและรับคืนสินค้า'))],
    apps=[AppDef('sales', 'business', 'cart', '/sales', L('销售与报价', 'Sales and quotations', 'ขายและเสนอราคา'),
                 L('报价转单、预留、分批交付与退货', 'Quote conversion, reservations, partial deliveries and returns', 'เปลี่ยนใบเสนอราคา จองสต็อก ส่งมอบบางส่วน และคืนสินค้า'), 'trade.read'),
          AppDef('contracts', 'business', 'file', '/contracts', L('合同管理', 'Contracts', 'จัดการสัญญา'),
                 L('客户与供应合同、条款及有效期', 'Customer and supplier contracts, terms and validity', 'สัญญาลูกค้าและผู้ขาย เงื่อนไขและอายุสัญญา'), 'trade.read')],
    routers=[api.router], migrations=[('m0001_tables', create_tables('trd_')),
         ('m0002_roles', grant_roles({'owner': ['trade.read', 'trade.write', 'trade.deliver'], 'sales': ['trade.read', 'trade.write'],
              'warehouse': ['trade.read', 'trade.deliver'], 'purchasing': ['trade.read', 'trade.write'],
              'project': ['trade.read', 'trade.write'], 'planning': ['trade.read'], 'finance': ['trade.read']}))],
    approval_handlers={
        'trade.sale': ApprovalHandler('TRADE', L('客户报价与销售订单', 'Quotation and sales order', 'ใบเสนอราคาและคำสั่งขาย'),
                       service.approve_sale, service.reject_sale, '/sales/{id}', amount_permission='field.sales_price'),
        'trade.contract': ApprovalHandler('TRADE', L('合同', 'Contract', 'สัญญา'), service.approve_contract, service.reject_contract, '/contracts/{id}')},
    attachment_owners={'trade.sale': service.sale_attachment, 'trade.contract': service.contract_attachment},
    dashboard_providers=[DashboardProvider('sales', 'TRADE', 'trade.read', dashboard.collect)],
)
