from decimal import Decimal

import pytest

from app.kernel.errors import DomainError


def test_estimate_freezes_quantity_tiers_losses_fixed_fees_and_tax_basis():
    from app.modules.cost.engine import estimate
    result = estimate([{'key': 'steel', 'category': 'material', 'qty': '10', 'unit_price': '5', 'loss_percent': '10',
        'tiers': [{'min_qty': '10', 'unit_price': '4'}], 'fixed_fee': '3', 'exchange_rate': '2', 'tax_rate': '7', 'tax_recoverable': False}])
    assert result['total_amount'] == Decimal('100.58')
    assert result['lines'][0]['required_qty'] == Decimal('11')
    assert result['lines'][0]['selected_unit_price'] == Decimal('4')


def test_missing_estimate_price_or_tax_never_becomes_zero():
    from app.modules.cost.engine import estimate
    result = estimate([{'key': 'missing', 'category': 'labor', 'qty': '2', 'unit_price': None},
        {'key': 'zero', 'category': 'material', 'qty': '1', 'unit_price': '0', 'tax_recoverable': True, 'exchange_rate': '1'}])
    assert result['total_amount'] is None and result['completeness'] == 'partial'
    assert result['lines'][1]['amount'] == 0


def test_forecast_partitions_actual_commitment_acquired_and_uncommitted():
    from app.modules.cost.engine import forecast
    result = forecast([{'key': 'steel', 'qty': '10'}], [{'key': 'steel', 'qty': '2', 'amount': '20', 'category': 'material'}], [
        {'key': 'steel', 'source_key': 'po:1', 'kind': 'committed', 'qty': '3', 'amount': '36'},
        {'key': 'steel', 'source_key': 'stock:1', 'kind': 'acquired', 'qty': '1', 'amount': '11'},
        {'key': 'steel', 'source_key': 'estimate:1', 'kind': 'uncommitted', 'qty': '4', 'amount': '48'}])
    assert result['actual_amount'] == 20 and result['eac'] == 115
    assert result['remaining_amount'] == 95 and result['completeness'] == 'complete'


def test_forecast_rejects_double_coverage_and_duplicate_source_buckets():
    from app.modules.cost.engine import forecast
    lines = [{'key': 'x', 'qty': '10'}]
    with pytest.raises(DomainError):
        forecast(lines, [], [{'key': 'x', 'source_key': 'po:1', 'kind': 'committed', 'qty': '10', 'amount': '20'},
            {'key': 'x', 'source_key': 'po:1', 'kind': 'acquired', 'qty': '10', 'amount': '20'}])
    with pytest.raises(DomainError):
        forecast(lines, [{'key': 'x', 'qty': '3', 'amount': '6'}], [{'key': 'x', 'source_key': 'po:1', 'kind': 'committed', 'qty': '10', 'amount': '20'}])


def test_forecast_missing_scope_or_rate_is_partial_not_final():
    from app.modules.cost.engine import forecast
    result = forecast([{'key': 'x', 'qty': '10'}, {'key': 'y', 'qty': '2'}], [], [
        {'key': 'x', 'source_key': 'e:1', 'kind': 'uncommitted', 'qty': '10', 'amount': None}])
    assert result['eac'] is None and result['completeness'] == 'partial'
    assert result['missing_scope'] == ['y']


def test_forecast_preserves_signed_returns_and_price_adjustments_without_recounting_quantity():
    from app.modules.cost.engine import forecast
    result = forecast([{'key': 'x', 'qty': '4'}], [
        {'key': 'x', 'qty': '4', 'amount': '40'}, {'key': 'x', 'qty': '-1', 'amount': '-10'},
        {'key': 'x', 'qty': '0', 'amount': '2'}], [{'key': 'x', 'source_key': 'e:1', 'kind': 'uncommitted', 'qty': '1', 'amount': '12'}])
    assert result['actual_amount'] == 32 and result['eac'] == 44


def test_estimate_rejects_amounts_beyond_supported_precision():
    from app.modules.cost.engine import estimate
    with pytest.raises(DomainError):
        estimate([{'key': 'large', 'category': 'material', 'qty': '99999999999999', 'unit_price': '99999999999999',
            'exchange_rate': '1', 'tax_recoverable': True}])


def test_forecast_without_execution_is_only_an_estimate():
    from app.modules.cost.engine import forecast
    result = forecast([{'key': 'x', 'qty': '1'}], [], [{'key': 'x', 'source_key': 'e:1', 'kind': 'uncommitted', 'qty': '1', 'amount': '5'}])
    assert result['eac'] == 5 and result['completeness'] == 'estimate'
