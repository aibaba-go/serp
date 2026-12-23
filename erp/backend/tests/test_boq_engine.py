from decimal import Decimal

import pytest

from app.kernel.errors import DomainError


def line(key='work', **values):
    return {'key': key, 'parent_key': None, 'kind': 'item', 'name': 'Work', 'spec': None,
        'uom_id': 1, 'qty': '10', 'budget_unit_price': '2', 'contract_unit_price': None,
        'estimate_unit_price': '1.5', **values}


def test_boq_separates_budget_contract_estimate_and_mixed_unit_quantities():
    from app.modules.boq import engine
    seen = engine.summarize([line(), line('area', uom_id=2, qty='3', budget_unit_price='4')])
    assert seen['budget_amount'] == Decimal('32')
    assert seen['contract_amount'] is None
    assert seen['estimate_amount'] == Decimal('19.5')
    assert seen['quantities_by_uom'] == {1: Decimal('10'), 2: Decimal('3')}
    assert 'total_qty' not in seen


def test_boq_group_amounts_roll_up_without_counting_groups_as_work():
    from app.modules.boq import engine
    group = {'key': 'group', 'parent_key': None, 'kind': 'group', 'name': 'Building'}
    nested = {'key': 'nested', 'parent_key': 'group', 'kind': 'group', 'name': 'Floor'}
    seen = engine.summarize([group, nested, line(parent_key='nested'), line('extra', parent_key='group', qty='3')])
    assert seen['groups']['group']['budget_amount'] == Decimal('26')
    assert seen['groups']['nested']['budget_amount'] == Decimal('20')
    assert seen['budget_amount'] == Decimal('26')


@pytest.mark.parametrize('lines', [
    [line(), line()],
    [line(parent_key='missing')],
    [line(), line('child', parent_key='work')],
    [{'key': 'a', 'kind': 'group', 'parent_key': 'b'}, {'key': 'b', 'kind': 'group', 'parent_key': 'a'}],
])
def test_boq_rejects_ambiguous_or_cyclic_scope(lines):
    from app.modules.boq import engine
    with pytest.raises(DomainError):
        engine.summarize(lines)


def test_boq_revision_comparison_preserves_identity_and_distinguishes_replacements():
    from app.modules.boq import engine
    seen = engine.compare([line(), line('removed')], [line(qty='12', spec='New grade'), line('added')])
    changes = {row['key']: row for row in seen}
    assert changes['work']['change'] == 'changed'
    assert changes['work']['before']['qty'] == '10'
    assert changes['work']['after']['qty'] == '12'
    assert changes['removed']['change'] == 'removed'
    assert changes['added']['change'] == 'added'


def test_boq_reduction_cannot_discard_signed_or_recognized_scope():
    from app.modules.boq import engine
    obligations = {'work': {'contracted': '8', 'recognized': '5', 'settled': '3'}}
    with pytest.raises(DomainError):
        engine.check_reduction([line()], [line(qty='7')], obligations)
    with pytest.raises(DomainError):
        engine.check_reduction([line()], [], obligations)
    with pytest.raises(DomainError):
        engine.check_reduction([line()], [line(uom_id=2)], obligations)
    engine.check_reduction([line()], [line(qty='8')], obligations)


def test_boq_zero_price_is_known_and_missing_price_is_not_zero():
    from app.modules.boq import engine
    known = engine.summarize([line(budget_unit_price='0', contract_unit_price='0')])
    missing = engine.summarize([line(budget_unit_price=None)])
    assert known['budget_amount'] == 0 and known['contract_amount'] == 0
    assert missing['budget_amount'] is None
    assert missing['known_budget_amount'] == 0
