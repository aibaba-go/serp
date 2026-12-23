import importlib.util
import json
from pathlib import Path
import re

import pytest


def load_demo():
    path = Path(__file__).resolve().parents[1] / 'scripts/seed_demo.py'
    assert path.is_file(), 'The opt-in bilingual business demo runner is missing'
    spec = importlib.util.spec_from_file_location('seed_demo', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_demo_database_guard():
    demo = load_demo()
    demo.guard_database('aibaba_erp_test', 'aibaba_erp_test', False)
    demo.guard_database('aibaba_erp', 'aibaba_erp', True)
    for configured, actual, live in [('odoo', 'odoo', True), ('aibaba_erp', 'aibaba_erp', False),
                                     ('aibaba_erp_test', 'odoo', False)]:
        with pytest.raises(RuntimeError):
            demo.guard_database(configured, actual, live)


def test_demo_complete_bilingual_flows_and_replay(admin):
    demo = load_demo()
    state = {}
    runner = demo.Demo(admin, state)
    result = runner.seed()
    assert len(result['scenarios']) == 2
    assert result['counts']['products'] == 24
    assert result['counts']['partners'] == 12
    assert result['counts']['manufacturing'] == 8
    bodies = json.dumps([item['body'] for item in state['requests'].values()], ensure_ascii=False)
    assert not re.search(r'[\u3400-\u9fff]', bodies)
    assert re.search(r'[\u0e00-\u0e7f]', bodies)
    for scenario in result['scenarios']:
        orders = [admin.get(f'/mfg/orders/{ident}') for ident in scenario['manufacturing']]
        assert [row['status'] for row in orders] == ['done', 'done', 'partial', 'draft']
        assert admin.get(f"/subcon/tasks/{scenario['subcontract']}")['status'] == 'done'
        assert admin.get(f"/quality/inspections/{scenario['inspection']}")['result'] == 'pass'
        assert admin.get(f"/project/measurements/{scenario['measurement']}")['status'] == 'approved'
        assert admin.get(f"/settle/debts/{scenario['paid_debt']}")['balance'] == '0.0000'
        data = admin.get('/bom/activity', params=scenario['dashboard'])
        assert data['simulation'] and data['comparison'] and data['production']['total'] >= 3
        assert data['mrp']['state'] == 'current' and data['mrp']['risk_materials'] > 0
    before = {path: admin.get(path)['total'] for path in ['/master/products', '/master/partners', '/stock/moves',
              '/purchase/orders', '/trade/sales', '/mfg/orders', '/settle/payments', '/plan/runs']}
    assert demo.Demo(admin, state).seed() == result
    assert before == {path: admin.get(path)['total'] for path in before}
    with pytest.raises(RuntimeError, match='DEMO identity already exists'):
        demo.Demo(admin, {}).seed()
    assert before == {path: admin.get(path)['total'] for path in before}


def test_demo_changed_checkpoint_payload_is_rejected(admin):
    demo = load_demo()
    state = {}
    runner = demo.Demo(admin, state)
    runner.post('guard', '/master/partners', {'code': 'DEMO-CHECKPOINT-GUARD', 'name': 'DEMO checkpoint supplier', 'is_supplier': True})
    with pytest.raises(RuntimeError, match='checkpoint content'):
        runner.post('guard', '/master/partners', {'code': 'DEMO-CHECKPOINT-GUARD', 'name': 'Changed supplier', 'is_supplier': True})
