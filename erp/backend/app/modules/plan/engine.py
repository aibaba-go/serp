from collections import defaultdict
from copy import deepcopy
import datetime as dt
from decimal import Decimal, ROUND_CEILING, localcontext

from ...kernel.errors import DomainError
from ..master.contracts import round_qty

ZERO = Decimal(0)


def working_date(day, lead_days, weekdays):
    day = dt.date.fromisoformat(str(day))
    while day.weekday() not in weekdays:
        day -= dt.timedelta(days=1)
    for _ in range(lead_days):
        day -= dt.timedelta(days=1)
        while day.weekday() not in weekdays:
            day -= dt.timedelta(days=1)
    return day


def effective_demands(rows):
    chosen, forecast = {}, []
    priority = {'project': 1, 'schedule': 2, 'firm': 3, 'component': 4}
    for row in rows:
        row = deepcopy(row)
        if row['kind'] == 'forecast':
            if row.get('active', True):
                forecast.append(row)
            continue
        key = row.get('business_key') or row['source_key']
        previous = chosen.get(key)
        if previous and any(previous.get(k) != row.get(k) for k in ('product_id', 'location_id', 'customer_key', 'forecast_group')):
            raise DomainError('plan_source_conflict', 'One business identity maps to different planning scopes')
        if previous is None or priority[row['kind']] > priority[previous['kind']]:
            chosen[key] = row
    firm, capacity = [], defaultdict(lambda: ZERO)
    for row in chosen.values():
        qty, delivered = Decimal(row['qty']), Decimal(row.get('delivered_qty', 0))
        basis = qty if row.get('active', True) else delivered
        row['qty'] = max(basis - delivered, ZERO)
        firm.append(row)
        if row.get('customer_key') and row.get('forecast_group'):
            key = (row['product_id'], row['customer_key'], row['forecast_group'], str(row['due_date'])[:7])
            capacity[key] += basis
    consumption = []
    for row in sorted(forecast, key=lambda r: (str(r['due_date']), r['source_key'])):
        key = (row['product_id'], row.get('customer_key', ''), row.get('forecast_group', ''), str(row['due_date'])[:7])
        qty = Decimal(row['qty'])
        take = min(qty, capacity[key]) if key[1] and key[2] else ZERO
        capacity[key] -= take
        consumption.append({'source_key': row['source_key'], 'consumed_qty': take, 'remaining_qty': qty - take})
        row['qty'] = qty - take
        firm.append(row)
    return [row for row in firm if row['qty'] > 0], consumption


def calculate(inputs):
    with localcontext() as context:
        context.prec = 40
        return _calculate(inputs)


def _calculate(inputs):
    start, end = inputs['start_date'], inputs['end_date']
    policies = {int(p['product_id']): p for p in inputs['policies']}
    products = {int(p['id']): p for p in inputs['products']}
    nodes, edges = {}, defaultdict(set)

    def collect(node, ancestors=()):
        pid = node['product']['id']
        if pid in ancestors or len(ancestors) >= 20:
            raise DomainError('plan_bom_cycle', 'Planning BOM graph contains a cycle or exceeds 20 levels')
        if pid in nodes and nodes[pid]['revision_id'] != node['revision_id']:
            raise DomainError('plan_bom_conflict', 'One run cannot mix different BOM revisions for the same product')
        nodes[pid] = node
        for line in node['lines']:
            edges[pid].add(line['product']['id'])
            if line['child']:
                collect(line['child'], (*ancestors, pid))
    for tree in inputs['boms']:
        collect(tree)
    ids = set(products)
    indegree = {pid: 0 for pid in ids}
    for children in edges.values():
        for pid in children:
            indegree[pid] += 1
    order, ready = [], sorted(pid for pid in ids if indegree[pid] == 0)
    while ready:
        pid = ready.pop(0)
        order.append(pid)
        for child in sorted(edges[pid]):
            indegree[child] -= 1
            if indegree[child] == 0:
                ready.append(child)
    if len(order) != len(ids):
        raise DomainError('plan_bom_cycle', 'Planning policies contain a product cycle')
    demands = defaultdict(list)
    for row in inputs['demands']:
        demands[int(row['product_id'])].append(row)
    supplies = defaultdict(list)
    for row in inputs['supplies']:
        supplies[int(row['product_id'])].append(row)
    suggestions, buckets, consumption, warnings = [], [], [], []
    for pid in order:
        product = products[pid]
        policy = policies.get(pid, {})
        node = nodes.get(pid)
        kind = policy.get('supply_kind', 'manufacture' if node else 'purchase')
        minimum, maximum = Decimal(policy.get('min_qty', 0)), Decimal(policy.get('max_qty', 0))
        rows, used = effective_demands(demands[pid])
        consumption.extend(used)
        stock = inputs['stock'].get(str(pid), {})
        balance = Decimal(stock.get('available', 0))
        dedicated = {key: Decimal(value) for key, value in stock.get('dedicated', {}).items()}
        events = defaultdict(lambda: {'demands': [], 'supply': ZERO, 'pending': ZERO})
        events[start]
        for row in rows:
            due = min(max(str(row['due_date']), start), end)
            events[due]['demands'].append(row)
        for row in supplies[pid]:
            due = max(str(row['due_date']), start)
            if due <= end:
                events[due]['pending' if row.get('pending') else 'supply'] += Decimal(row['qty'])
        for due in sorted(events):
            event = events[due]
            opening = balance
            balance += event['supply'] + event['pending']
            gross, paired = ZERO, ZERO
            sources = []
            for row in event['demands']:
                qty = Decimal(row['qty'])
                take = min(qty, dedicated.get(row['source_key'], ZERO))
                dedicated[row['source_key']] = dedicated.get(row['source_key'], ZERO) - take
                gross += qty
                paired += take
                sources.append({'source_key': row['source_key'], 'qty': str(qty), 'due_date': str(row['due_date']),
                                'customer_key': row.get('customer_key', ''), 'forecast_group': row.get('forecast_group', ''),
                                **({'parent_sources': row['parent_sources']} if row.get('parent_sources') else {})})
            balance -= gross - paired
            net = max(maximum - balance, ZERO) if minimum > 0 and balance < minimum else max(-balance, ZERO)
            proposed = ZERO
            if net:
                proposed = max(net, Decimal(policy.get('min_lot_qty', 0)))
                multiple = Decimal(policy.get('multiple_qty', 0))
                if multiple:
                    proposed = (proposed / multiple).to_integral_value(rounding=ROUND_CEILING) * multiple
                proposed = round_qty(proposed, product['uom_decimals'])
                if proposed < net:
                    proposed += Decimal(1).scaleb(-product['uom_decimals'])
                if proposed >= Decimal('100000000000000'):
                    raise DomainError('plan_quantity_overflow', 'Planning quantity exceeds supported precision')
                release = working_date(due, int(policy.get('lead_days', 0)), policy.get('weekdays', [0, 1, 2, 3, 4])).isoformat()
                index = len(suggestions)
                suggestions.append({'product_id': pid, 'supply_kind': kind, 'due_date': due, 'release_date': release,
                    'qty': proposed, 'net_qty': net, 'excess_qty': proposed - net,
                    'bom_revision_id': node['revision_id'] if kind == 'manufacture' and node else None, 'sources': sources})
                if release < start or any(source['due_date'] < start for source in sources):
                    warnings.append({'product_id': pid, 'code': 'expedite', 'due_date': due, 'release_date': release})
                balance += proposed
                if kind == 'manufacture':
                    if node is None:
                        raise DomainError('plan_bom_required', 'Manufacturing requires an explicit published BOM')
                    batch_qty = Decimal(policy.get('batch_qty', 0))
                    batches = int((proposed / batch_qty).to_integral_value(rounding=ROUND_CEILING)) if batch_qty else 1
                    for line in node['lines']:
                        qty = proposed * Decimal(line['qty']) / Decimal(node['base_qty'])
                        rate = Decimal(line['loss_rate'])
                        qty = qty * (1 + rate) if line['loss_type'] == 'addition' else qty / rate if line['loss_type'] == 'yield' else qty
                        qty = round_qty(qty + Decimal(line['fixed_qty']) * batches, 6)
                        demands[line['product']['id']].append({'source_key': f'component:{index}:{line["key"]}', 'kind': 'component',
                            'product_id': line['product']['id'], 'location_id': inputs['location_id'], 'due_date': release,
                            'qty': str(qty), 'delivered_qty': '0', 'customer_key': '', 'forecast_group': '', 'parent_sources': sources})
            if gross or event['supply'] or event['pending'] or proposed:
                buckets.append({'product_id': pid, 'date': due, 'opening_qty': opening, 'supply_qty': event['supply'],
                    'pending_qty': event['pending'], 'demand_qty': gross, 'paired_qty': paired, 'suggested_qty': proposed, 'closing_qty': balance})
        if len(suggestions) > 5000 or len(buckets) > 10000:
            raise DomainError('plan_size_limit', 'Planning result exceeds 5,000 suggestions or 10,000 buckets')
    return {'suggestions': suggestions, 'buckets': buckets, 'consumption': consumption, 'warnings': warnings}
