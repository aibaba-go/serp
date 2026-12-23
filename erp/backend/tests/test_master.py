import uuid
from decimal import Decimal

import pytest


def code(prefix='T'):
    return f'{prefix}-{uuid.uuid4().hex[:8]}'


@pytest.fixture(scope='session')
def owner(make_user):
    return make_user('owner', 'engineering', 'purchasing', 'sales', 'warehouse', 'finance', 'planning')


@pytest.fixture(scope='session')
def uoms(owner):
    return {u['code']: u['id'] for u in owner.get('/master/uoms')['uoms']}


def product(api, uoms, **kw):
    body = {'code': code('P'), 'name': 'Test item', 'kind': 'raw', 'uom_id': uoms['pcs'], **kw}
    return api.post('/master/products', json=body)


def test_reference_seeded(owner):
    assert {'CNY', 'THB', 'USD'} <= {c['code'] for c in owner.get('/master/currencies')}
    assert {'VAT7', 'ZERO'} <= {t['code'] for t in owner.get('/master/taxes')}


def test_sensitive_fields_masked_and_guarded(owner, make_user, uoms):
    p = product(owner, uoms, standard_cost='12.5', sales_price='20')
    assert Decimal(p['standard_cost']) == Decimal('12.5')
    warehouse = make_user('warehouse')
    seen = warehouse.get(f"/master/products/{p['id']}")
    assert seen['standard_cost'] is None and seen['sales_price'] is None
    assert set(seen['masked']) == {'standard_cost', 'sales_price'}
    eng = make_user('engineering')
    r = eng.put(f"/master/products/{p['id']}", expect=403, json={'code': p['code'], 'name': 'x', 'kind': 'raw', 'uom_id': uoms['pcs'], 'standard_cost': '1', 'version': p['version']})
    assert r['error']['code'] == 'forbidden'
    updated = eng.put(f"/master/products/{p['id']}", json={'code': p['code'], 'name': 'Renamed', 'kind': 'raw', 'uom_id': uoms['pcs'], 'version': p['version']})
    assert updated['name'] == 'Renamed'
    assert Decimal(owner.get(f"/master/products/{p['id']}")['standard_cost']) == Decimal('12.5'), 'unprivileged save must not wipe hidden cost'


def test_version_conflict_and_idempotency(owner, uoms):
    body = {'code': code('P'), 'name': 'Idem', 'kind': 'part', 'uom_id': uoms['pcs']}
    key = uuid.uuid4().hex
    first = owner.post('/master/products', json=body, key=key)
    again = owner.post('/master/products', json=body, key=key)
    assert first['id'] == again['id']
    assert owner.post('/master/products', json={**body, 'name': 'Other'}, key=key, expect=409)['error']['code'] == 'idempotency_conflict'
    owner.put(f"/master/products/{first['id']}", json={**body, 'name': 'v2', 'version': first['version']})
    stale = owner.put(f"/master/products/{first['id']}", json={**body, 'name': 'v3', 'version': first['version']}, expect=409)
    assert stale['error']['code'] == 'version_conflict'


def test_partner_requires_role_and_masks_bank(owner, make_user):
    assert owner.post('/master/partners', json={'name': 'Nobody'}, expect=422)['error']['code'] == 'partner_role_required'
    p = owner.post('/master/partners', json={'name': 'บริษัท ทดสอบ จำกัด', 'is_supplier': True, 'bank_account': '123-4-56789-0', 'contacts': [{'name': 'คุณสมชาย'}]})
    assert p['code'].startswith('BP-') and p['contacts'][0]['name'] == 'คุณสมชาย'
    seen = make_user('engineering').get(f"/master/partners/{p['id']}")
    assert seen['bank_account'] is None and 'bank_account' in seen['masked']


def test_import_is_all_or_nothing(owner):
    good, dup = code('IMP'), code('IMP')
    csv_text = f'code,name,kind,uom,standard_cost\n{good},Bolt M8,part,pcs,1.20\n{dup},Nut,part,pcs,0.3\n{dup},Nut again,part,pcs,0.3\n'
    preview = owner.post('/master/import/products/preview', json={'csv': csv_text})
    assert preview['total'] == 3 and preview['invalid'] == 1
    owner.post('/master/import/products/commit', json={'csv': csv_text}, expect=422)
    assert owner.get('/master/products', params={'q': good})['total'] == 0
    fixed = '\n'.join(csv_text.strip().split('\n')[:3]) + '\n'
    assert owner.post('/master/import/products/commit', json={'csv': fixed})['imported'] == 2
    assert owner.get('/master/products', params={'q': good})['total'] == 1


@pytest.mark.parametrize('csv_text', [
    'code,name,uom\nA,Item,pcs,unexpected\n',
    'code,name,uom\nA,Item\n',
    'code,name,name,uom\nA,Item,Other,pcs\n',
    'code,name,uom\nA,"Unclosed item,pcs\n',
])
def test_import_rejects_malformed_csv(owner, csv_text):
    for action in ('preview', 'commit'):
        result = owner.post(f'/master/import/products/{action}', json={'csv': csv_text}, expect=422)
        assert result['error']['code'].startswith('csv_')


def test_csv_row_limit_never_silently_truncates():
    from app.kernel.csvio import read_csv
    from app.kernel.errors import DomainError
    with pytest.raises(DomainError) as error:
        read_csv('code,name\nA,One\nB,Two\nC,Three\n', max_rows=2)
    assert error.value.code == 'csv_row_limit'
    assert len(read_csv('code,name\nA,One\nB,Two\n', max_rows=2)) == 2


@pytest.mark.parametrize('columns,values', [
    ('kind,tracking', 'service,lot'),
    ('min_qty,max_qty', '10,2'),
    ('lead_time_days', '3651'),
    ('sales_price', '1.1234567'),
])
def test_import_products_enforces_creation_rules(owner, columns, values):
    item_code = code('INVALID')
    csv_text = f'code,name,uom,{columns}\n{item_code},Item,pcs,{values}\n'
    preview = owner.post('/master/import/products/preview', json={'csv': csv_text})
    assert preview['invalid'] == 1
    owner.post('/master/import/products/commit', json={'csv': csv_text}, expect=422)
    assert owner.get('/master/products', params={'q': item_code})['total'] == 0


def test_import_partners_enforces_payment_term_limit(owner):
    partner_code = code('INVALID')
    csv_text = f'code,name,is_customer,payment_terms_days\n{partner_code},Customer,yes,366\n'
    assert owner.post('/master/import/partners/preview', json={'csv': csv_text})['invalid'] == 1
    owner.post('/master/import/partners/commit', json={'csv': csv_text}, expect=422)
    assert owner.get('/master/partners', params={'q': partner_code})['total'] == 0


def test_export_escapes_formulas(owner, uoms):
    product(owner, uoms, name='=HYPERLINK("x")')
    r = owner.get('/master/products/export')
    assert "'=HYPERLINK" in r.text


def test_uom_conversion_contract(app, uoms):
    from app.kernel.db import new_session
    from app.kernel.errors import DomainError
    from app.modules.master.contracts import convert_qty
    with new_session() as db:
        assert convert_qty(db, Decimal('2'), uoms['dozen'], uoms['pcs']) == Decimal('24')
        assert convert_qty(db, Decimal('1500'), uoms['g'], uoms['kg']) == Decimal('1.5')
        with pytest.raises(DomainError):
            convert_qty(db, Decimal('1'), uoms['kg'], uoms['pcs'])
