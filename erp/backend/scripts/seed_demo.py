import argparse
import asyncio
from copy import deepcopy
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlencode

PREFIX = 'DEMO'
DATASET = 'erp-demo-en-th-v1'


def guard_database(configured, actual, live_test):
    expected = 'aibaba_erp' if live_test else 'aibaba_erp_test'
    if configured != expected or actual != expected:
        raise RuntimeError('Demo writes are restricted to the explicitly selected dedicated ERP test database')


class Demo:
    def __init__(self, api, state, save=lambda: None):
        self.api, self.state, self.save = api, state, save
        state.setdefault('dataset', DATASET)
        if state['dataset'] != DATASET:
            raise RuntimeError('Unexpected demo checkpoint dataset')
        state.setdefault('date', dt.date.today().isoformat())
        state.setdefault('requests', {})
        self.today = dt.date.fromisoformat(state['date'])

    def request(self, method, label, path, body=None, params=None):
        if body and re.search(r'[\u3400-\u9fff]', json.dumps(body, ensure_ascii=False)):
            raise RuntimeError('New demo content must not contain Chinese text')
        signature = {'method': method, 'path': path, 'body': body, 'params': params}
        previous = self.state['requests'].get(label)
        if previous:
            if any(previous[key] != value for key, value in signature.items()):
                raise RuntimeError('Demo checkpoint content differs from the original request: ' + label)
            return deepcopy(previous['result'])
        if method == 'GET':
            result = self.api.get(path, params=params or {})
        else:
            key = DATASET + ':' + hashlib.sha256(label.encode()).hexdigest()[:40]
            result = self.api.post(path, json=body, key=key)
        self.state['requests'][label] = {**deepcopy(signature), 'result': deepcopy(result)}
        self.save()
        return result

    def get(self, label, path, params=None):
        return self.request('GET', label, path, params=params)

    def post(self, label, path, body):
        return self.request('POST', label, path, body)

    def action(self, label, base, doc, action, **extra):
        return self.post(label, f"{base}/{doc['id']}/{action}", {'version': doc['version'], **extra})

    def seed(self):
        if not self.state['requests']:
            for path in ('/master/products', '/master/partners', '/bom', '/rfq/packages', '/cost/objects', '/boq', '/project/projects'):
                if self.api.get(path, params={'q': 'DEMO-', 'limit': 1})['total']:
                    raise RuntimeError('DEMO identity already exists without its original checkpoint; no writes performed')
        units = self.get('units', '/master/uoms')['uoms']
        pcs = next(row['id'] for row in units if row['code'] == 'pcs')
        virtual = self.get('virtual', '/stock/locations')['items']
        adjustment = next(row['id'] for row in virtual if row['kind'] == 'adjustment' and row['active'])
        scenarios = [self.scenario(language, pcs, adjustment) for language in ('EN', 'TH')]
        for scenario in scenarios:
            planning = self.post(scenario['prefix'] + '-run', '/plan/runs', {
                'location_id': scenario['location'], 'start_date': scenario['dashboard']['start_date'],
                'end_date': scenario['dashboard']['end_date'], 'include_sales': True, 'include_purchase': False, 'include_project': True})
            scenario['planning'] = planning['id']
        return {'dataset': DATASET, 'scenarios': scenarios, 'counts': {
            'products': 24, 'partners': 12, 'warehouses': 2, 'locations': 4, 'purchase_orders': 12,
            'sales_documents': 8, 'contracts': 2, 'bom_revisions': 14, 'manufacturing': 8,
            'routing_revisions': 4, 'rfq_packages': 4, 'supplier_quotes': 6, 'cost_objects': 6,
            'boq_revisions': 6, 'projects': 4, 'measurements': 4, 'quality_standards': 4,
            'quality_inspections': 6, 'subcontract_tasks': 4, 'settlements': 6, 'payments': 6,
            'planning_demands': 6, 'planning_runs': 2, 'inbox_messages': 4, 'inventory_counts': 2}}

    def scenario(self, language, pcs, adjustment):
        prefix = f'{PREFIX}-{language}'
        thai = language == 'TH'
        def title(english, thai_text):
            return prefix + ' ' + (thai_text if thai else english)
        note = title('Training example only; not a real business transaction', 'ข้อมูลตัวอย่างสำหรับฝึกใช้งาน ไม่ใช่ธุรกรรมจริง')
        reason = title('Reviewed training evidence', 'ตรวจสอบหลักฐานตัวอย่างแล้ว')
        day = self.today.isoformat()
        due = (self.today + dt.timedelta(days=7)).isoformat()
        start = (self.today - dt.timedelta(days=30)).isoformat()
        def post(label, path, body):
            return self.post(prefix + '-' + label, path, body)
        def get(label, path, params=None):
            return self.get(prefix + '-' + label, path, params)
        def action(label, base, doc, name, **extra):
            return self.action(prefix + '-' + label, base, doc, name, **extra)
        existing_warehouses = get('warehouse-list', '/stock/warehouses')['items']
        warehouse = next((row for row in existing_warehouses if row['code'] == prefix), None)
        if warehouse is None:
            warehouse = post('warehouse', '/stock/warehouses', {'code': prefix, 'name': title('Training warehouse', 'คลังสินค้าตัวอย่าง')})
        elif warehouse['name'] != title('Training warehouse', 'คลังสินค้าตัวอย่าง'):
            raise RuntimeError('DEMO warehouse identity belongs to an unexpected record')
        existing_locations = get('location-list', '/stock/locations')['items']
        locs = {}
        for code, kind, english, translated in [('MAIN', 'internal', 'Available inventory', 'สินค้าพร้อมใช้'), ('QC', 'quality', 'Quarantine inspection', 'สินค้ารอตรวจสอบ')]:
            loc = next((row for row in existing_locations if row['code'] == prefix + '-' + code), None)
            if loc is None:
                loc = post('loc-' + code, '/stock/locations', {'code': prefix + '-' + code, 'name': title(english, translated),
                    'kind': kind, 'warehouse_id': warehouse['id'], 'usable': kind == 'internal', 'is_default': False})
            elif loc['warehouse_id'] != warehouse['id'] or loc['kind'] != kind:
                raise RuntimeError('DEMO location identity belongs to an unexpected record')
            locs[code] = loc['id']
        location, quality = locs['MAIN'], locs['QC']
        definitions = [
            ('PLATE', 'Steel plate', 'แผ่นเหล็ก', 'raw', 'buy', '8'),
            ('BOLT', 'Hex bolt M8', 'สลักเกลียว M8', 'raw', 'buy', '1'),
            ('WIRE', 'Cable harness', 'ชุดสายไฟ', 'raw', 'buy', '3'),
            ('PAINT', 'Protective coating', 'สีเคลือบป้องกัน', 'auxiliary', 'buy', '2'),
            ('PACK', 'Shipping carton', 'กล่องบรรจุสินค้า', 'auxiliary', 'buy', '1'),
            ('MOTOR', '24V drive motor', 'มอเตอร์ขับเคลื่อน 24V', 'part', 'buy', '20'),
            ('FRAME', 'Frame subassembly', 'ชุดโครงประกอบ', 'semi', 'make', '20'),
            ('PANEL', 'Drive control panel', 'ตู้ควบคุมมอเตอร์', 'finished', 'make', '100'),
            ('KIT', 'Installation kit', 'ชุดอุปกรณ์ติดตั้ง', 'finished', 'make', '40'),
            ('COATED', 'Coated bracket', 'ขายึดเคลือบสี', 'part', 'subcontract', '25'),
            ('PROCESS', 'Coating processing service', 'บริการเคลือบสี', 'service', 'buy', '4'),
            ('INSTALL', 'On-site installation service', 'บริการติดตั้งหน้างาน', 'service', 'buy', '50')]
        products = {}
        for code, english, translated, kind, procurement, cost in definitions:
            products[code] = post('product-' + code, '/master/products', {'code': prefix + '-' + code,
                'name': title(english, translated), 'spec': title('Standard training specification', 'ข้อกำหนดมาตรฐานตัวอย่าง'),
                'kind': kind, 'procurement': procurement, 'uom_id': pcs, 'standard_cost': cost,
                'sales_price': str(int(cost) * 2), 'lead_time_days': 3, 'notes': note})
        partners = []
        for index, (english, translated, supplier) in enumerate([
            ('Metal Supply Ltd.', 'บริษัทจำหน่ายโลหะตัวอย่าง', True), ('Electrical Supply Ltd.', 'บริษัทอุปกรณ์ไฟฟ้าตัวอย่าง', True),
            ('Coating Services Ltd.', 'บริษัทบริการเคลือบสีตัวอย่าง', True), ('Factory Customer Ltd.', 'บริษัทลูกค้าโรงงานตัวอย่าง', False),
            ('Retail Customer Ltd.', 'บริษัทลูกค้าค้าปลีกตัวอย่าง', False), ('Engineering Customer Ltd.', 'บริษัทลูกค้าวิศวกรรมตัวอย่าง', False)]):
            partners.append(post('partner-' + str(index), '/master/partners', {'code': prefix + '-PARTNER-' + str(index + 1),
                'name': title(english, translated), 'is_supplier': supplier, 'is_customer': not supplier,
                'currency_code': 'THB', 'country': 'TH', 'payment_terms_days': 30, 'notes': note,
                'address': title('Training business address, Bangkok', 'ที่อยู่ธุรกิจตัวอย่าง กรุงเทพฯ')}))
        def product_id(code):
            return products[code]['id']
        def purchase(label, supplier, lines, state='draft', receipt_qty=None, target=None):
            doc = post(label, '/purchase/orders', {'partner_id': partners[supplier]['id'], 'currency_code': 'THB', 'exchange_rate': '1',
                'requested_date': due, 'supplier_reference': prefix + '-' + label, 'note': note,
                'lines': [{'product_id': product_id(code), 'qty': str(qty), 'unit_price': cost} for code, qty, cost in lines]})
            if state != 'draft':
                doc = action(label + '-submit', '/purchase/orders', doc, 'submit')
                if doc['status'] != 'confirmed':
                    raise RuntimeError('Existing approval policy requires an independent review: ' + label)
            receipt = None
            if receipt_qty is not None:
                receipt = post(label + '-receive', f"/purchase/orders/{doc['id']}/receipts", {'version': doc['version'],
                    'location_id': target or location, 'lines': [{'order_line_id': line['id'], 'qty': str(receipt_qty if len(doc['lines']) == 1 else line['qty'])} for line in doc['lines']]})
            return doc, receipt
        purchase_orders = []
        inbound, received = purchase('purchase-done', 0, [('PLATE', 160, '8'), ('BOLT', 200, '1'), ('WIRE', 80, '3'), ('MOTOR', 40, '20'), ('PACK', 60, '1')], 'done', 1)
        purchase_orders.append(inbound['id'])
        partial, _ = purchase('purchase-partial', 0, [('PLATE', 80, '8')], 'partial', 20)
        purchase_orders.append(partial['id'])
        draft, _ = purchase('purchase-draft', 1, [('PAINT', 30, '2')])
        purchase_orders.append(draft['id'])
        confirmed, _ = purchase('purchase-open', 1, [('WIRE', 50, '3')], 'confirmed')
        purchase_orders.append(confirmed['id'])
        processing, _ = purchase('purchase-processing', 2, [('PROCESS', 5, '4')], 'confirmed')
        purchase_orders.append(processing['id'])
        processing_open, _ = purchase('purchase-processing-open', 2, [('PROCESS', 3, '4')], 'confirmed')
        purchase_orders.append(processing_open['id'])
        def bom(label, code, lines):
            return post(label, '/bom', {'code': prefix + '-BOM-' + code, 'product_id': product_id(code), 'base_qty': '1', 'uom_id': pcs, 'note': note, 'lines': lines})
        frame = bom('bom-frame', 'FRAME', [{'key': 'plate', 'product_id': product_id('PLATE'), 'qty': '2'}, {'key': 'bolts', 'product_id': product_id('BOLT'), 'qty': '4'}])
        frame = action('bom-frame-publish', '/bom/revisions', frame, 'submit')
        panel_lines = [{'key': 'frame', 'product_id': product_id('FRAME'), 'qty': '1', 'child_revision_id': frame['id']},
            {'key': 'motor', 'product_id': product_id('MOTOR'), 'qty': '1'}, {'key': 'wire', 'product_id': product_id('WIRE'), 'qty': '2'},
            {'key': 'pack', 'product_id': product_id('PACK'), 'qty': '1'}]
        original = action('bom-panel-publish', '/bom/revisions', bom('bom-panel', 'PANEL', panel_lines), 'submit')
        panel = action('bom-panel-derive', '/bom/revisions', original, 'derive', reason=reason)
        # Derivation preserves stable line identities and published history.
        revised_lines = deepcopy(panel_lines)
        revised_lines[2]['qty'] = '3'
        panel = self.put_checkpoint(prefix + '-bom-panel-edit', f"/bom/revisions/{panel['id']}", {'version': panel['version'], 'base_qty': '1', 'uom_id': pcs, 'note': note, 'lines': revised_lines})
        panel = action('bom-panel-v2-publish', '/bom/revisions', panel, 'submit')
        action('bom-panel-v3-draft', '/bom/revisions', panel, 'derive', reason=reason)
        kit = action('bom-kit-publish', '/bom/revisions', bom('bom-kit', 'KIT', [{'key': 'bolts', 'product_id': product_id('BOLT'), 'qty': '2'}, {'key': 'wire', 'product_id': product_id('WIRE'), 'qty': '1'}]), 'submit')
        action('bom-kit-draft', '/bom/revisions', kit, 'derive', reason=reason)
        bom('bom-coated-draft', 'COATED', [{'key': 'plate', 'product_id': product_id('PLATE'), 'qty': '1'}])
        station = post('resource', '/route/resources', {'code': prefix + '-WC', 'name': title('Assembly workstation', 'สถานีประกอบ'), 'daily_minutes': '480', 'hourly_rate': '12'})
        routing = post('routing', '/route/revisions', {'code': prefix + '-ROUTE', 'product_id': product_id('PANEL'), 'operations': [
            {'key': 'assemble', 'name': title('Assembly and electrical test', 'ประกอบและทดสอบไฟฟ้า'), 'resource_id': station['id'], 'setup_minutes': '10', 'unit_minutes': '2'}]})
        routing = action('routing-publish', '/route/revisions', routing, 'submit')
        action('routing-draft', '/route/revisions', routing, 'derive', reason=reason)
        manufacturing = []
        completed_panel = None
        for label, revision, qty, finish in [('frame', frame, '30', '30'), ('panel', panel, '10', '10'), ('panel-partial', panel, '8', '3'), ('panel-draft', panel, '5', None)]:
            order = post('mfg-' + label, '/mfg/orders', {'bom_revision_id': revision['id'], 'qty': qty, 'batches': 1,
                'location_id': location, 'start_date': day, 'due_date': due, 'note': note})
            if label == 'panel':
                execution = post('route-bind', f"/route/executions/{order['id']}/bind", {'revision_id': routing['id'], 'order_version': order['version']})
            if finish:
                order = action('mfg-' + label + '-submit', '/mfg/orders', order, 'submit')
                if order['status'] != 'released':
                    raise RuntimeError('Existing manufacturing approval requires review')
                order = action('mfg-' + label + '-reserve', '/mfg/orders', order, 'reserve')
                for material in order['materials']:
                    order = action('mfg-' + label + '-issue-' + str(material['product_id']), '/mfg/orders', order, 'issue', material_id=material['id'], qty=material['planned_qty'])
                if label == 'panel':
                    post('route-report', f"/route/executions/{order['id']}/report", {'version': execution['version'], 'operation_key': 'assemble', 'good_qty': qty, 'scrap_qty': '0', 'minutes': '30'})
                order = action('mfg-' + label + '-finish', '/mfg/orders', order, 'finish', qty=finish)
            manufacturing.append(order['id'])
            if label == 'panel':
                completed_panel = order
        sales = []
        delivered = None
        for label, kind, qty, ship in [('sales-done', 'order', '4', '4'), ('sales-partial', 'order', '4', '2'), ('sales-draft', 'order', '6', None), ('quote', 'quote', '12', None)]:
            sale = post(label, '/trade/sales', {'kind': kind, 'partner_id': partners[3]['id'], 'currency_code': 'THB',
                'location_id': location, 'customer_reference': prefix + '-' + label, 'delivery_date': due, 'note': note,
                'lines': [{'product_id': product_id('PANEL'), 'qty': qty, 'unit_price': '200'}]})
            if ship or kind == 'quote':
                sale = action(label + '-submit', '/trade/sales', sale, 'submit')
            if ship:
                shipment = post(label + '-deliver', f"/trade/sales/{sale['id']}/deliveries", {'version': sale['version'], 'location_id': location,
                    'lines': [{'order_line_id': sale['lines'][0]['id'], 'qty': ship}]})
                if label == 'sales-done':
                    delivered = shipment
            sales.append(sale['id'])
        subcontract = post('subcontract', '/subcon/tasks', {'partner_id': partners[2]['id'], 'product_id': product_id('COATED'), 'qty': '5', 'location_id': location,
            'due_date': due, 'purchase_order_id': processing['id'], 'purchase_order_line_id': processing['lines'][0]['id'], 'service_qty': '5', 'reference': prefix + '-SUBCON',
            'materials': [{'product_id': product_id('PLATE'), 'qty': '10', 'ownership': 'company'}]})
        subcontract = action('subcontract-submit', '/subcon/tasks', subcontract, 'submit')
        subcontract = action('subcontract-send', '/subcon/tasks', subcontract, 'send', material_id=subcontract['materials'][0]['id'], qty='10')
        subcontract = action('subcontract-receive', '/subcon/tasks', subcontract, 'receive', purchase_version=processing['version'], qty='5',
            consumption=[{'material_id': subcontract['materials'][0]['id'], 'qty': '10'}], reason=reason)
        post('subcontract-draft', '/subcon/tasks', {'partner_id': partners[2]['id'], 'product_id': product_id('COATED'), 'qty': '3', 'location_id': location,
            'due_date': due, 'purchase_order_id': processing_open['id'], 'purchase_order_line_id': processing_open['lines'][0]['id'], 'service_qty': '3',
            'reference': prefix + '-SUBCON-DRAFT', 'materials': [{'product_id': product_id('PLATE'), 'qty': '6', 'ownership': 'supplier'}]})
        standard = post('standard', '/quality/standards', {'code': prefix + '-QC', 'name': title('Incoming dimension inspection', 'การตรวจสอบขนาดรับเข้า'),
            'checks': [{'key': 'width', 'name': title('Width', 'ความกว้าง'), 'minimum': '9', 'maximum': '11'}]})
        standard = action('standard-publish', '/quality/standards', standard, 'publish', reason=reason)
        post('standard-draft', '/quality/standards', {'code': prefix + '-QC-DRAFT', 'name': title('Packaging inspection draft', 'ร่างการตรวจสอบบรรจุภัณฑ์'),
            'checks': [{'key': 'label', 'name': title('Label completeness', 'ความครบถ้วนของฉลาก'), 'minimum': '1', 'maximum': '1'}]})
        hold = post('quality-hold', '/stock/transfers', {'kind': 'quality', 'from_location_id': location, 'to_location_id': quality, 'note': note,
            'lines': [{'product_id': product_id('PLATE'), 'qty': '5'}]})
        hold = action('quality-hold-post', '/stock/transfers', hold, 'post')
        moves = get('quality-moves', '/stock/moves', {'product_id': product_id('PLATE'), 'limit': 200})['items']
        source_move = next(row['id'] for row in moves if row['origin_type'] == 'stock.transfer' and row['origin_id'] == hold['id'])
        inspection = post('inspection', '/quality/inspections', {'standard_id': standard['id'], 'source_move_id': source_move, 'qty': '5',
            'samples': [{'key': 'width', 'value': '10'}], 'reason': reason})
        inspection = action('inspection-submit', '/quality/inspections', inspection, 'submit')
        inspection = action('inspection-approve', '/quality/inspections', inspection, 'approve', reason=reason)
        for label, value, submit in [('failed', '12', True), ('draft', '10', False)]:
            evidence = post('inspection-' + label, '/quality/inspections', {'standard_id': standard['id'], 'product_id': product_id('COATED'), 'qty': '1',
                'samples': [{'key': 'width', 'value': value}], 'reason': reason})
            if submit:
                action('inspection-' + label + '-submit', '/quality/inspections', evidence, 'submit')
        count = post('count', '/stock/counts', {'location_id': location, 'product_ids': [product_id('PLATE'), product_id('BOLT')], 'note': note})
        contract = post('contract', '/trade/contracts', {'kind': 'sales', 'partner_id': partners[5]['id'], 'currency_code': 'THB',
            'title': title('Factory installation agreement', 'ข้อตกลงติดตั้งโรงงาน'), 'terms': title('Net 30; milestone acceptance', 'ชำระภายใน 30 วัน หลังตรวจรับงาน'), 'payment_terms_days': 30})
        contract = action('contract-submit', '/trade/contracts', contract, 'submit')
        boq = post('boq', '/boq', {'code': prefix + '-BOQ', 'title': title('Factory installation work', 'งานติดตั้งโรงงาน'), 'project_ref': prefix + '-PROJECT',
            'direction': 'income', 'currency_code': 'THB', 'tax_basis': 'exclusive', 'lines': [
                {'key': 'installation', 'kind': 'group', 'name': title('Installation scope', 'ขอบเขตงานติดตั้ง')},
                {'key': 'work', 'kind': 'item', 'parent_key': 'installation', 'name': title('Control panel installation', 'ติดตั้งตู้ควบคุม'), 'uom_id': pcs,
                    'qty': '20', 'budget_unit_price': '75', 'contract_unit_price': '100', 'estimate_unit_price': '80'}]})
        boq = action('boq-publish', '/boq/revisions', boq, 'submit')
        action('boq-draft', '/boq/revisions', boq, 'derive', reason=reason)
        post('boq-expense', '/boq', {'code': prefix + '-BOQ-EXPENSE', 'title': title('Installation expense baseline', 'งบต้นทุนงานติดตั้ง'), 'project_ref': prefix + '-PROJECT',
            'direction': 'expense', 'currency_code': 'THB', 'tax_basis': 'exclusive', 'lines': [{'key': 'work', 'kind': 'item', 'name': title('Installation labor', 'ค่าแรงติดตั้ง'),
                'uom_id': pcs, 'qty': '20', 'budget_unit_price': '75', 'estimate_unit_price': '80'}]})
        project = post('project', '/project/projects', {'code': prefix + '-PROJECT', 'title': title('Factory improvement project', 'โครงการปรับปรุงโรงงาน'),
            'boq_revision_id': boq['id'], 'contract_id': contract['id'], 'retention_percent': '5', 'advance_recovery_percent': '10', 'advance_cap_amount': '50', 'note': note,
            'tasks': [{'key': 'work', 'qty': '20', 'start_date': day, 'end_date': due, 'materials': [{'key': 'wire', 'product_id': product_id('WIRE'),
                'location_id': location, 'qty': '100', 'due_date': day, 'business_key': prefix + '-PROJECT-WIRE'}]}]})
        project = action('project-submit', '/project/projects', project, 'submit')
        post('project-draft', '/project/projects', {'code': prefix + '-PROJECT-DRAFT', 'title': title('Expansion project draft', 'ร่างโครงการขยายโรงงาน'),
            'boq_revision_id': boq['id'], 'contract_id': contract['id'], 'note': note, 'tasks': [{'key': 'work', 'qty': '10'}]})
        measurement = post('measurement', f"/project/projects/{project['id']}/measurements", {'period': day[:7], 'location': title('Assembly hall', 'อาคารประกอบ'),
            'reason': reason, 'lines': [{'key': 'work', 'declared_qty': '5'}]})
        measurement = action('measurement-submit', '/project/measurements', measurement, 'submit')
        measurement = action('measurement-approve', '/project/measurements', measurement, 'approve', reason=reason, lines=[{'key': 'work', 'recognized_qty': '4'}])
        post('measurement-draft', f"/project/projects/{project['id']}/measurements", {'period': day[:7], 'location': title('Warehouse annex', 'อาคารคลังสินค้า'),
            'reason': reason, 'lines': [{'key': 'work', 'declared_qty': '3'}]})
        package = post('rfq', '/rfq/packages', {'code': prefix + '-RFQ', 'title': title('Control panel materials RFQ', 'สอบราคาวัสดุตู้ควบคุม'), 'note': note,
            'lines': [{'key': 'plate', 'product_id': product_id('PLATE'), 'qty': '20'}, {'key': 'wire', 'product_id': product_id('WIRE'), 'qty': '30'}]})
        package = action('rfq-publish', '/rfq/packages', package, 'publish')
        for index, (supplier, price) in enumerate([(0, '8'), (1, '9'), (0, '7')]):
            post('rfq-quote-' + str(index), f"/rfq/packages/{package['id']}/quotes", {'package_version': package['version'], 'partner_id': partners[supplier]['id'],
                'currency_code': 'THB', 'exchange_rate': '1', 'valid_until': (self.today + dt.timedelta(days=60)).isoformat(), 'reference': prefix + '-BID-' + str(index + 1),
                'payment_terms_days': 30, 'delivery_days': 7, 'warranty': title('12 months', 'รับประกัน 12 เดือน'), 'lines': [
                    {'source_key': 'vendor-plate', 'targets': [{'key': 'plate', 'qty': '20'}], 'uom_id': pcs, 'unit_price': price, 'tax_recoverable': False},
                    {'source_key': 'vendor-wire', 'targets': [{'key': 'wire', 'qty': '30'}], 'uom_id': pcs, 'unit_price': '3', 'tax_recoverable': False}]})
        post('rfq-draft', '/rfq/packages', {'code': prefix + '-RFQ-DRAFT', 'title': title('Next batch motor RFQ', 'ร่างสอบราคามอเตอร์รอบถัดไป'), 'note': note,
            'lines': [{'key': 'motor', 'product_id': product_id('MOTOR'), 'qty': '10'}]})
        cost = post('cost', '/cost/objects', {'code': prefix + '-COST', 'title': title('Actual panel manufacturing cost', 'ต้นทุนผลิตตู้ควบคุมจริง'), 'lines': [
            {'key': 'frame', 'name': products['FRAME']['name'], 'category': 'material', 'product_id': product_id('FRAME'), 'qty': '10'},
            {'key': 'motor', 'name': products['MOTOR']['name'], 'category': 'material', 'product_id': product_id('MOTOR'), 'qty': '10'},
            {'key': 'wire', 'name': products['WIRE']['name'], 'category': 'material', 'product_id': product_id('WIRE'), 'qty': '30'},
            {'key': 'pack', 'name': products['PACK']['name'], 'category': 'material', 'product_id': product_id('PACK'), 'qty': '10'},
            {'key': 'labor', 'name': title('Assembly minutes', 'เวลาประกอบเป็นนาที'), 'category': 'labor', 'qty': '30'}]})
        budget = post('cost-budget', f"/cost/objects/{cost['id']}/snapshots", {'version': cost['version'], 'kind': 'budget', 'reason': reason,
            'lines': [{'key': line['key'], 'unit_price': '0.2' if line['key'] == 'labor' else products[line['key'].upper()]['standard_cost'],
                'currency_code': cost['base_currency'], 'tax_recoverable': True} for line in cost['lines']]})
        action('cost-budget-submit', '/cost/snapshots', budget, 'submit')
        cost = get('cost-after-budget', f"/cost/objects/{cost['id']}")
        mapping = {product_id(code): code.lower() for code in ('FRAME', 'MOTOR', 'WIRE', 'PACK')}
        cost = post('cost-materials', f"/cost/objects/{cost['id']}/import-manufacturing", {'version': cost['version'], 'order_id': completed_panel['id'], 'reason': reason,
            'mappings': [{'material_id': material['id'], 'key': mapping[material['product_id']]} for material in completed_panel['materials']]})
        cost = post('cost-labor', f"/cost/objects/{cost['id']}/import-labor", {'version': cost['version'], 'order_id': completed_panel['id'], 'key': 'labor', 'reason': reason})
        post('cost-forecast', f"/cost/objects/{cost['id']}/forecasts", {'version': cost['version'], 'reason': reason, 'remaining': []})
        post('cost-estimate', '/cost/from-bom', {'code': prefix + '-COST-ESTIMATE', 'title': title('Frozen BOM and routing estimate', 'ประมาณการจาก BOM และกระบวนการที่ล็อก'),
            'revision_id': panel['id'], 'route_revision_id': routing['id'], 'qty': '10', 'batches': 1, 'reason': reason})
        post('cost-draft', '/cost/objects', {'code': prefix + '-COST-DRAFT', 'title': title('Next batch budget draft', 'ร่างงบประมาณรอบถัดไป'),
            'lines': [{'key': 'material', 'name': products['PLATE']['name'], 'category': 'material', 'qty': '20', 'product_id': product_id('PLATE')}]})
        paid_debt = None
        for label, source_type, source_id, partner, side, fraction in [('ap', 'purchase.receipt', received['id'], partners[0], 'AP', 1),
                ('ar', 'trade.delivery', delivered['id'], partners[3], 'AR', 1), ('subcon-ap', 'purchase.receipt', subcontract['receipts'][0]['purchase_receipt_id'], partners[2], 'AP', 2)]:
            source = get('settle-source-' + label, '/settle/sources', {'source_type': source_type, 'source_id': source_id})['items'][0]
            settlement = post('settlement-' + label, '/settle/documents', {'source_line_ids': [line['id'] for line in source['lines']], 'due_date': due, 'note': note})
            settlement = action('settlement-' + label + '-submit', '/settle/documents', settlement, 'submit')
            debt = settlement['debt']
            from decimal import Decimal
            amount = str(Decimal(debt['amount']) / fraction)
            funds = post('payment-' + label, '/settle/payments', {'side': side, 'kind': 'payment', 'partner_id': partner['id'], 'currency_code': 'THB',
                'amount': amount, 'reference': prefix + '-PAY-' + label, 'paid_date': day, 'reason': reason})
            post('allocation-' + label, '/settle/allocations', {'debt_id': debt['id'], 'payment_id': funds['id'], 'amount': amount, 'allocated_date': day, 'reason': reason})
            if label == 'ap':
                paid_debt = debt['id']
        for code, revision in [('PANEL', panel), ('FRAME', frame)]:
            post('policy-' + code, '/plan/policies', {'product_id': product_id(code), 'location_id': location, 'supply_kind': 'manufacture', 'bom_revision_id': revision['id'], 'lead_days': 1})
        for index, (code, kind, qty) in enumerate([('PANEL', 'firm', '200'), ('KIT', 'forecast', '30'), ('MOTOR', 'schedule', '50')]):
            post('demand-' + str(index), '/plan/demands', {'source_key': prefix + '-DEMAND-' + str(index + 1), 'kind': kind,
                'product_id': product_id(code), 'location_id': location, 'qty': qty, 'due_date': day, 'customer_key': prefix + '-CUSTOMER', 'forecast_group': prefix + '-TRAINING'})
        gateway = post('gateway', '/connect/sources', {'code': prefix + '-GATEWAY', 'name': title('Internal training gateway', 'ช่องทางรับข้อมูลตัวอย่างภายใน'),
            'source_system': prefix + '-INTERNAL', 'source_org_id': prefix + '-ORG', 'reason': reason})
        for index in (1, 2):
            post('inbox-' + str(index), f"/connect/sources/{gateway['id']}/receive", {'source_system': gateway['source_system'], 'source_org_id': gateway['source_org_id'],
                'source_document_id': prefix + '-SOURCE-BOM-' + str(index), 'source_revision': 'A', 'document_sequence': 1, 'document_type': 'bom', 'event_type': 'create',
                'schema_version': '1.0', 'changed_at': day + 'T09:00:00+07:00', 'event_id': prefix + '-EVENT-' + str(index), 'trace_id': prefix + '-TRACE-' + str(index),
                'header': {'name': title('Imported technical evidence example', 'ตัวอย่างหลักฐานเทคนิครับเข้า'), 'qty': '1'},
                'lines': [{'id': 'line-1', 'product_code': products['PLATE']['code'], 'qty': '2'}], 'attachment_refs': []})
        return {'prefix': prefix, 'language': language, 'location': location, 'products': [row['id'] for row in products.values()], 'purchase_orders': purchase_orders,
            'sales': sales, 'manufacturing': manufacturing, 'subcontract': subcontract['id'], 'inspection': inspection['id'], 'project': project['id'],
            'measurement': measurement['id'], 'cost': cost['id'], 'paid_debt': paid_debt, 'inventory_count': count['id'],
            'dashboard': {'q': prefix + '-BOM', 'bom_id': panel['bom_id'], 'revision_id': panel['id'], 'other_id': original['id'], 'location_id': location,
                'start_date': start, 'end_date': day, 'qty': '200', 'batches': 1}}

    def put_checkpoint(self, label, path, body):
        signature = {'method': 'PUT', 'path': path, 'body': body, 'params': None}
        previous = self.state['requests'].get(label)
        if previous:
            if any(previous[key] != value for key, value in signature.items()):
                raise RuntimeError('Demo checkpoint content differs from the original request: ' + label)
            return deepcopy(previous['result'])
        result = self.api.put(path, json=body)
        self.state['requests'][label] = {**deepcopy(signature), 'result': deepcopy(result)}
        self.save()
        return result


class InProcessApi:
    def __init__(self, app):
        self.app = app

    async def call(self, method, path, body, params, key):
        payload = json.dumps(body).encode() if body is not None else b''
        headers = [(b'host', b'localhost'), (b'x-erp-client', b'web'), (b'content-type', b'application/json')]
        if key:
            headers.append((b'idempotency-key', key.encode()))
        scope = {'type': 'http', 'asgi': {'version': '3.0'}, 'http_version': '1.1', 'method': method, 'scheme': 'http',
            'path': '/api/v1' + path, 'raw_path': ('/api/v1' + path).encode(), 'query_string': urlencode(params or {}).encode(),
            'root_path': '', 'headers': headers, 'client': ('127.0.0.1', 0), 'server': ('localhost', 80)}
        messages = []
        delivered = False
        async def receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {'type': 'http.request', 'body': payload, 'more_body': False}
            await asyncio.Event().wait()
        async def send(message):
            messages.append(message)
        await self.app(scope, receive, send)
        status = next(message['status'] for message in messages if message['type'] == 'http.response.start')
        result = json.loads(b''.join(message.get('body', b'') for message in messages if message['type'] == 'http.response.body'))
        if status != 200:
            error = result.get('error', {})
            raise RuntimeError(f"{method} {path}: {status} {error.get('code')} {error.get('message')} {error.get('field')}")
        return result

    def get(self, path, params=None):
        return asyncio.run(self.call('GET', path, None, params, None))

    def post(self, path, json, key=None):
        return asyncio.run(self.call('POST', path, json, None, key))

    def put(self, path, json):
        return asyncio.run(self.call('PUT', path, json, None, None))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true', required=True)
    parser.add_argument('--test-server-120', action='store_true')
    parser.add_argument('--state', type=Path, required=True)
    args = parser.parse_args()
    root = str(Path(__file__).resolve().parents[1])
    if (Path(root) / 'app').is_dir() and root not in sys.path:
        sys.path.insert(0, root)
    from fastapi import Request
    from sqlalchemy import text
    from app.kernel import events
    from app.kernel.context import Ctx
    from app.kernel.db import engine, new_session
    from app.kernel.config import get_settings
    from app.kernel.http import get_ctx, load_principal, user_usable
    from app.kernel.models import User
    from app.kernel.plugin import registry
    with new_session() as db:
        guard_database(engine().url.database, db.execute(text('SELECT current_database()')).scalar_one(), args.test_server_120)
        user = db.get(User, 1)
        if user is None or not user_usable(user) or 'sysadmin' not in load_principal(db, user).roles:
            raise RuntimeError('An active authorized system administrator is required')
    registry.load(get_settings().module_ids)
    from app.main import create_app
    app = create_app()
    def maintenance_ctx(request: Request):
        with new_session() as db:
            user = db.get(User, 1)
            if user is None or not user_usable(user):
                raise RuntimeError('Maintenance principal is no longer active')
            principal = load_principal(db, user)
            if 'sysadmin' not in principal.roles:
                raise RuntimeError('Maintenance requires the existing system administrator role')
            ctx = Ctx(db, principal, request)
            try:
                yield ctx
                db.commit()
            except BaseException:
                db.rollback()
                raise
        if ctx.emitted:
            events.process_events(ctx.emitted)
    app.dependency_overrides[get_ctx] = maintenance_ctx
    if not args.state.parent.is_dir() or args.state.is_symlink():
        raise RuntimeError('A valid existing checkpoint directory is required')
    state = json.loads(args.state.read_text(encoding='utf-8')) if args.state.exists() else {}
    def save():
        temporary = args.state.with_suffix('.writing')
        with temporary.open('w', encoding='utf-8') as stream:
            json.dump(state, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, args.state)
    try:
        result = Demo(InProcessApi(app), state, save).seed()
        state['result'] = result
        save()
        print(json.dumps(result, ensure_ascii=True))
    except Exception as error:
        print('Demo stopped; committed steps remain checkpointed. ' + str(error))
        raise SystemExit(1) from None


if __name__ == '__main__':
    main()
