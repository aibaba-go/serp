from decimal import Decimal

from ...kernel.errors import DomainError

ZERO = Decimal(0)
Q6 = Decimal('0.000001')


def estimate(lines):
    result = []
    for line in lines:
        qty = Decimal(line['qty']) * (1 + Decimal(line.get('loss_percent', '0')) / 100)
        price = line.get('unit_price')
        tiers = sorted(line.get('tiers', []), key=lambda row: Decimal(row['min_qty']))
        for tier in tiers:
            if qty >= Decimal(tier['min_qty']):
                price = tier['unit_price']
        rate, recovery = line.get('exchange_rate'), line.get('tax_recoverable')
        complete = price is not None and rate is not None and recovery is not None
        amount = ((qty * Decimal(price) + Decimal(line.get('fixed_fee', '0'))) * Decimal(rate) *
            (1 + (ZERO if recovery else Decimal(line.get('tax_rate', '0'))) / 100)) if complete else None
        if amount is not None:
            if abs(amount) >= Decimal('1e14'):
                raise DomainError('cost_overflow', 'Cost amount exceeds supported precision')
            amount = amount.quantize(Q6)
        result.append({**line, 'required_qty': qty, 'selected_unit_price': Decimal(price) if price is not None else None, 'amount': amount})
    complete = all(line['amount'] is not None for line in result)
    return {'lines': result, 'total_amount': sum((line['amount'] for line in result), ZERO) if complete else None,
        'known_amount': sum((line['amount'] for line in result if line['amount'] is not None), ZERO), 'completeness': 'complete' if complete else 'partial'}


def forecast(lines, facts, remaining):
    scope = {line['key']: Decimal(line['qty']) for line in lines}
    actual_qty, remaining_qty = dict.fromkeys(scope, ZERO), dict.fromkeys(scope, ZERO)
    known_actual, known_remaining, complete = ZERO, ZERO, True
    for row in facts:
        if row['key'] not in scope:
            raise DomainError('cost_scope', 'Cost fact refers to an unknown scope line')
        actual_qty[row['key']] += Decimal(row['qty'])
        if row['amount'] is None:
            complete = False
        else:
            known_actual += Decimal(row['amount'])
    seen, buckets = set(), dict.fromkeys(('committed', 'acquired', 'uncommitted'), ZERO)
    for row in remaining:
        if row['key'] not in scope or row['kind'] not in buckets:
            raise DomainError('cost_scope', 'Remaining cost refers to an unknown scope or category')
        identity = (row['key'], row['source_key'])
        if identity in seen:
            raise DomainError('cost_overlap', 'The same source cannot occur in multiple remaining categories')
        seen.add(identity)
        remaining_qty[row['key']] += Decimal(row['qty'])
        if row['amount'] is None:
            complete = False
        else:
            amount = Decimal(row['amount'])
            buckets[row['kind']] += amount
            known_remaining += amount
    missing = []
    for key, qty in scope.items():
        used = actual_qty[key] + remaining_qty[key]
        if actual_qty[key] < 0 or used > max(qty, actual_qty[key]) or actual_qty[key] > qty and remaining_qty[key] > 0:
            raise DomainError('cost_overlap', 'Remaining quantities overlap consumed or overrun scope')
        if used < qty:
            missing.append(key)
    actual_complete = all(row['amount'] is not None for row in facts)
    complete = complete and not missing
    return {'actual_amount': known_actual if actual_complete else None, 'known_actual_amount': known_actual,
        'remaining_amount': known_remaining if all(row['amount'] is not None for row in remaining) else None,
        'remaining_categories': buckets, 'eac': known_actual + known_remaining if complete else None,
        'completeness': ('complete' if facts else 'estimate') if complete else 'partial', 'missing_scope': missing,
        'quantity_variances': {key: actual_qty[key] - qty for key, qty in scope.items() if actual_qty[key] > qty}}
