from decimal import Decimal

from tests.test_master import owner, product, uoms
from tests.test_stock import balance, locations, transfer
from tests.test_bom import create, publish
from tests.test_mfg import action, order, setup
from tests.test_plan import demand, run, suggestions


def test_mfg_cancel_after_full_material_return_preserves_history(admin, uoms, locations):
    finished, raw, bom, doc = setup(admin, uoms, locations['MAIN'])
    transfer(admin, locations, raw, 20, 2)
    doc = action(admin, doc, 'submit')
    doc = action(admin, doc, 'issue', material_id=doc['materials'][0]['id'], qty='20')
    doc = action(admin, doc, 'return', issue_id=doc['movements'][0]['id'], qty='20', reason='Production cancelled before completion')
    doc = action(admin, doc, 'cancel', reason='All material returned')
    assert doc['status'] == 'cancelled' and len(doc['movements']) == 2
    assert Decimal(balance(admin, raw, locations['MAIN'])[0]['on_hand']) == 20


def test_mfg_partial_close_requires_returning_surplus(admin, uoms, locations):
    finished, raw, bom, doc = setup(admin, uoms, locations['MAIN'])
    transfer(admin, locations, raw, 20, 2)
    doc = action(admin, doc, 'submit')
    doc = action(admin, doc, 'issue', material_id=doc['materials'][0]['id'], qty='20')
    doc = action(admin, doc, 'finish', qty='4')
    admin.post(f"/mfg/orders/{doc['id']}/close", json={'version': doc['version'], 'reason': 'Stop early'}, expect=409)
    doc = action(admin, doc, 'return', issue_id=doc['movements'][0]['id'], qty='12', reason='Unallocated materials')
    doc = action(admin, doc, 'close', reason='Partial delivery accepted')
    assert doc['status'] == 'closed' and Decimal(doc['completed_qty']) == 4
    assert Decimal(doc['unallocated_material_value']) == 0
    admin.post(f"/mfg/orders/{doc['id']}/finish", json={'version': doc['version'], 'qty': '6'}, expect=409)


def test_mfg_fractional_receipts_carry_exact_value_without_rounding_residue(admin, uoms, locations):
    finished = product(admin, uoms, kind='finished', uom_id=uoms['kg'])
    raw = product(admin, uoms, uom_id=uoms['kg'])
    bom = publish(admin, create(admin, finished, raw, base_qty='1', lines=[{'key': 'raw', 'product_id': raw['id'], 'qty': '0.333333'}]))
    transfer(admin, locations, raw, '0.333', '1.234567')
    doc = action(admin, order(admin, bom, locations['MAIN'], qty='0.999'), 'submit')
    assert Decimal(doc['materials'][0]['planned_qty']) == Decimal('0.333')
    doc = action(admin, doc, 'issue', material_id=doc['materials'][0]['id'], qty='0.333')
    for qty in ('0.111', '0.222', '0.666'):
        doc = action(admin, doc, 'finish', qty=qty)
    assert sum(Decimal(r['material_value']) for r in doc['receipts']) == Decimal(doc['movements'][0]['value'])
    assert all(Decimal(r['material_value']) == Decimal(r['stock_value']) for r in doc['receipts'])
    assert Decimal(doc['unallocated_material_value']) == 0


def test_plan_partial_production_is_remaining_supply_not_original_quantity(admin, uoms, locations):
    finished, raw, bom, doc = setup(admin, uoms, locations['MAIN'])
    admin.post('/plan/policies', json={'product_id': finished['id'], 'location_id': locations['MAIN'], 'supply_kind': 'manufacture', 'bom_revision_id': bom['id']})
    demand(admin, finished, locations['MAIN'], qty='12')
    transfer(admin, locations, raw, 20, 2)
    doc = action(admin, doc, 'submit')
    doc = action(admin, doc, 'issue', material_id=doc['materials'][0]['id'], qty='20')
    doc = action(admin, doc, 'finish', qty='4')
    result = run(admin, locations['MAIN'])
    assert Decimal(suggestions(result, finished)[0]['qty']) == 2
    assert Decimal(suggestions(result, raw)[0]['qty']) == 4


def test_mfg_requires_finite_quantities_and_current_version(admin, uoms, locations):
    finished, raw, bom, doc = setup(admin, uoms, locations['MAIN'])
    admin.post('/mfg/orders', json={'bom_revision_id': bom['id'], 'qty': 'NaN', 'location_id': locations['MAIN'],
        'start_date': '2027-01-10', 'due_date': '2027-01-15'}, expect=422)
    released = action(admin, doc, 'submit')
    admin.post(f"/mfg/orders/{doc['id']}/reserve", json={'version': doc['version']}, expect=409)
    admin.post(f"/mfg/orders/{doc['id']}/finish", json={'version': released['version'], 'qty': '11'}, expect=409)
    assert admin.get(f"/mfg/orders/{doc['id']}")['version'] == released['version']
