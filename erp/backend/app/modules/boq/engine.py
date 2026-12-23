from copy import deepcopy
from decimal import Decimal

from ...kernel.errors import DomainError

ZERO = Decimal(0)
Q6 = Decimal('0.000001')
PRICE_KINDS = ('budget', 'contract', 'estimate')


def validate(lines):
    scope = {line['key']: line for line in lines}
    if len(scope) != len(lines):
        raise DomainError('boq_identity', 'BOQ line identities must be unique', field='lines')
    for line in lines:
        visited = {line['key']}
        parent = line.get('parent_key')
        while parent:
            if parent in visited:
                raise DomainError('boq_cycle', 'BOQ groups cannot form a cycle', field='parent_key')
            if parent not in scope or scope[parent]['kind'] != 'group':
                raise DomainError('boq_parent', 'BOQ parent must refer to a group', field='parent_key')
            visited.add(parent)
            parent = scope[parent].get('parent_key')
    return scope


def amounts(lines):
    result = {}
    for kind in PRICE_KINDS:
        values = [Decimal(line['qty']) * Decimal(line[f'{kind}_unit_price'])
            if line.get(f'{kind}_unit_price') is not None else None for line in lines]
        if any(value is not None and abs(value) >= Decimal('1e14') for value in values):
            raise DomainError('boq_overflow', 'BOQ amount exceeds supported precision')
        known = sum((value.quantize(Q6) for value in values if value is not None), ZERO)
        result[f'{kind}_amount'] = known if all(value is not None for value in values) else None
        result[f'known_{kind}_amount'] = known
    return result


def summarize(lines):
    scope = validate(lines)
    items = [line for line in lines if line['kind'] == 'item']
    quantities, groups = {}, {key: [] for key, line in scope.items() if line['kind'] == 'group'}
    for line in items:
        unit = line['uom_id']
        quantities[unit] = quantities.get(unit, ZERO) + Decimal(line['qty'])
        parent = line.get('parent_key')
        while parent:
            groups[parent].append(line)
            parent = scope[parent].get('parent_key')
    return {**amounts(items), 'quantities_by_uom': quantities,
        'groups': {key: amounts(children) for key, children in groups.items()}}


def compare(before, after):
    original, current = validate(before), validate(after)
    return [{'key': key, 'change': 'added' if key not in original else 'removed' if key not in current
        else 'unchanged' if original[key] == current[key] else 'changed',
        'before': deepcopy(original.get(key)), 'after': deepcopy(current.get(key))}
        for key in dict.fromkeys([*original, *current])]


def check_reduction(before, after, obligations):
    original, current = validate(before), validate(after)
    for key, stages in obligations.items():
        floor = max((Decimal(qty) for qty in stages.values()), default=ZERO)
        if floor <= 0:
            continue
        old, new = original.get(key), current.get(key)
        if old is None or old['kind'] != 'item' or new is None or new['kind'] != 'item' or old['uom_id'] != new['uom_id'] or Decimal(new['qty']) < floor:
            raise DomainError('boq_committed_scope', 'BOQ changes cannot discard contracted, executed or settled quantities', field='lines')
