from decimal import Decimal, localcontext

from ...kernel.errors import DomainError
from ..master.contracts import round_qty

MAX_DEPTH = 20
MAX_NODES = 5000


def validate_tree(node: dict, ancestors: tuple[int, ...] = (), counter: list[int] | None = None) -> None:
    counter = counter if counter is not None else [0]
    counter[0] += 1
    product_id = node['product']['id']
    if product_id in ancestors:
        raise DomainError('bom_cycle', 'BOM contains a self-reference or product cycle', field='lines')
    if len(ancestors) >= MAX_DEPTH or counter[0] > MAX_NODES:
        raise DomainError('bom_size_limit', 'BOM exceeds 20 levels or 5,000 nodes', field='lines')
    for line in node['lines']:
        if line['product']['id'] in (*ancestors, product_id):
            raise DomainError('bom_cycle', 'BOM contains a self-reference or product cycle', field='lines')
        if line['child']:
            validate_tree(line['child'], (*ancestors, product_id), counter)
        else:
            if len(ancestors) + 1 >= MAX_DEPTH:
                raise DomainError('bom_size_limit', 'BOM exceeds 20 levels', field='lines')
            counter[0] += 1
            if counter[0] > MAX_NODES:
                raise DomainError('bom_size_limit', 'BOM exceeds 5,000 nodes', field='lines')


def explode(snapshot: dict, qty: Decimal, batches: int = 1) -> dict:
    validate_tree(snapshot)
    leaves, structure = [], []

    def walk(node, required, path, depth):
        for line in node['lines']:
            net = required * Decimal(line['qty']) / Decimal(node['base_qty'])
            rate = Decimal(line['loss_rate'])
            gross = net * (1 + rate) if line['loss_type'] == 'addition' else net / rate if line['loss_type'] == 'yield' else net
            gross += Decimal(line['fixed_qty']) * batches if required else 0
            gross = round_qty(gross, 6)
            if gross >= Decimal('100000000000000'):
                raise DomainError('bom_quantity_overflow', 'Expanded quantity exceeds supported precision')
            current = {'key': line['key'], 'path': [*path, line['key']], 'depth': depth, 'product_id': line['product']['id'],
                **{k: line['product'][k] for k in ('code', 'name', 'spec', 'uom_code')}, 'qty': gross,
                'child_revision_id': line['child']['revision_id'] if line['child'] else None,
                'unit_cost': line['product']['standard_cost'], 'cost': None}
            structure.append(current)
            if line['child']:
                walk(line['child'], gross, current['path'], depth + 1)
            else:
                cost = line['product']['standard_cost']
                current['cost'] = round_qty(gross * Decimal(cost), 6) if cost is not None else None
                leaves.append(current)

    with localcontext() as context:
        context.prec = 40
        walk(snapshot, Decimal(qty), [], 0)
        complete = all(row['cost'] is not None for row in leaves)
        cost_total = sum((r['cost'] for r in leaves), Decimal(0)) if complete else None
    return {'revision_id': snapshot['revision_id'], 'qty': qty, 'batches': batches, 'structure': structure, 'leaves': leaves,
        'cost_total': cost_total,
        'completeness': 'complete' if complete else 'missing', 'cost_basis': 'published_standard_cost_snapshot'}
