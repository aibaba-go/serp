from decimal import Decimal, localcontext

import pytest

from app.kernel.errors import DomainError
from app.modules.bom.engine import explode, validate_tree


def node(ident, child=None, qty='1', cost='0'):
    product = {'id': ident + 1, 'code': str(ident + 1), 'name': 'Material', 'spec': None, 'uom_code': 'pcs', 'standard_cost': cost}
    return {'revision_id': ident, 'product': {'id': ident}, 'base_qty': '1', 'lines': [
        {'key': str(ident), 'product': product, 'qty': qty, 'loss_type': 'none', 'loss_rate': '0', 'fixed_qty': '0', 'child': child}]}


def test_bom_depth_limit_includes_leaf_materials():
    tree = node(20)
    for ident in range(19, 0, -1):
        tree = node(ident, tree)
    with pytest.raises(DomainError, match='levels'):
        validate_tree(tree)
    validate_tree(tree['lines'][0]['child'])


def test_bom_cost_total_retains_all_six_decimal_places():
    tree = node(1, qty='123456789012.123456', cost='234567890123.654322')
    tree['lines'].append({**tree['lines'][0], 'key': 'second'})
    result = explode(tree, Decimal(1))
    with localcontext() as context:
        context.prec = 40
        expected = sum((row['cost'] for row in result['leaves']), Decimal(0))
    assert result['cost_total'] == expected


def test_bom_node_limit_counts_reused_and_leaf_nodes():
    tree = node(1)
    tree['lines'] = [{**tree['lines'][0], 'key': str(i)} for i in range(5000)]
    with pytest.raises(DomainError, match='nodes'):
        validate_tree(tree)
    tree['lines'].pop()
    validate_tree(tree)
