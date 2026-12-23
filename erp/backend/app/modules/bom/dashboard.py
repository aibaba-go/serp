import datetime as dt
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import String, cast, func, or_, select, text

from ...kernel.config import get_settings
from ...kernel.context import Ctx, scoped
from ...kernel.db import new_session
from ...kernel.errors import DomainError, NotFound
from ...kernel.i18n import L
from ...kernel.models import Audit
from ...kernel.plugin import Metric, registry
from ...kernel.query import like, paginate
from ...kernel.services import get_setting
from . import service
from .models import Bom, Revision

BOM_ACTIONS = ('revision.save', 'revision.publish', 'revision.derive', 'revision.retire', 'approval.submit', 'approval.approved', 'approval.rejected')
MFG_ACTIONS = ('order.create', 'order.release', 'order.reserve', 'material.issue', 'material.return', 'receipt.post', 'order.cancel', 'order.close')


def metrics(ctx):
    rows = scoped(select(Revision.status, func.count()).group_by(Revision.status), Revision, ctx.user, 'bom.read')
    counts = dict(ctx.db.execute(rows).all())
    return [Metric('bom.' + status, label, counts.get(status, 0), 'count',
        'BOM: current authorized technical revisions, not distinct products', '',
        drilldown='/analytics?theme=bom&status=' + status) for status, label in (
        ('published', L('已发布 BOM 版本', 'Published BOM revisions', 'รุ่น BOM ที่เผยแพร่')),
        ('pending', L('待审批 BOM 版本', 'BOM revisions awaiting approval', 'รุ่น BOM รออนุมัติ')),
        ('draft', L('BOM 草稿版本', 'Draft BOM revisions', 'รุ่นร่าง BOM')))]


def revision_row(row, code):
    return {'id': row.id, 'bom_id': row.bom_id, 'code': code, 'product_id': row.product_snapshot['id'],
        'product_name': row.product_snapshot['name'], 'revision': row.revision, 'status': row.status,
        'published_at': row.published_at, 'created_at': row.created_at, 'source_revision_id': row.source_revision_id}


def simulate(ctx, row, params):
    result = service.expansion(ctx, row.id, params.qty, params.batches)
    materials = {}
    for leaf in result['leaves']:
        item = materials.setdefault(leaf['product_id'], {**leaf, 'qty': Decimal(0), 'cost': Decimal(0)})
        item['qty'] += Decimal(leaf['qty'])
        item['cost'] = item['cost'] + Decimal(leaf['cost']) if item['cost'] is not None and leaf['cost'] is not None else None
    inventory = 'not_selected'
    if registry.get('STOCK') and ctx.user.has('stock.read') and params.location_id:
        from ..stock.contracts import availability, location_snapshot
        location = location_snapshot(ctx.db, params.location_id)
        if location['active'] and location['usable'] and location['kind'] == 'internal':
            inventory = 'available'
            for item in materials.values():
                stock = availability(ctx.db, item['product_id'], params.location_id)
                item.update(stock)
                item['reference_gap'] = max(item['qty'] - stock['available'], Decimal(0))
        else:
            inventory = 'unusable'
    elif not registry.get('STOCK'):
        inventory = 'not_installed'
    elif not ctx.user.has('stock.read'):
        inventory = 'restricted'
    result.update(materials=list(materials.values()), inventory_state=inventory,
        currency=get_setting(ctx, 'company.base_currency') if ctx.user.has('field.cost') else None)
    return result


def mrp(ctx, params, simulation, exporting):
    result = {'state': 'not_calculated', 'risk_materials': None, 'items': [], 'total': 0, 'run_id': None, 'cutoff': None}
    if not registry.get('PLAN'):
        return {**result, 'state': 'not_installed'}
    if not ctx.user.has('plan.read'):
        return {**result, 'state': 'restricted'}
    if not params.location_id:
        return {**result, 'state': 'not_selected'}
    from ..plan.contracts import bom_activity_risks
    return bom_activity_risks(ctx, params, simulation, exporting)


def collect(ctx, params, exporting=False):
    ctx.require('analytics.read', 'bom.read')
    with new_session() as db:
        db.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
        snapshot = Ctx(db, ctx.user)
        cutoff = db.execute(select(func.now())).scalar_one().isoformat()
        stmt = scoped(select(Revision).join(Bom, Bom.id == Revision.bom_id), Revision, ctx.user, 'bom.read')
        if params.q:
            stmt = stmt.where(Bom.code.ilike(like(params.q)))
        if params.bom_id:
            stmt = stmt.where(Revision.bom_id == params.bom_id)
        if params.status:
            stmt = stmt.where(Revision.status == params.status)
        ids = stmt.with_only_columns(Revision.id)
        selected = None
        if params.revision_id:
            selected = db.execute(stmt.where(Revision.id == params.revision_id)).scalar_one_or_none()
            if selected is None:
                raise NotFound('bom.revision', params.revision_id)
        else:
            selected = db.execute(stmt.where(Revision.status == 'published').order_by(Revision.id.desc()).limit(1)).scalar_one_or_none()
        zone = ZoneInfo(get_settings().business_timezone)
        start = dt.datetime.combine(params.start_date, dt.time.min, zone)
        end = dt.datetime.combine(params.end_date + dt.timedelta(days=1), dt.time.min, zone)
        counts = dict(db.execute(select(Revision.status, func.count()).where(Revision.id.in_(ids)).group_by(Revision.status)).all())
        summary = {key: counts.get(key, 0) for key in ('published', 'pending', 'draft', 'inactive', 'rejected')}
        summary.update(revisions=sum(counts.values()), products=db.execute(select(func.count(func.distinct(Bom.product_id))).where(
            Bom.id.in_(stmt.with_only_columns(Revision.bom_id)))).scalar_one(), published_in_period=db.execute(
            select(func.count()).select_from(Revision).where(Revision.id.in_(ids), Revision.published_at >= start, Revision.published_at < end)).scalar_one())
        rows, total = paginate(db, stmt.order_by(Revision.id.desc()), 5000 if exporting else 50, 0 if exporting else params.offset)
        codes = dict(db.execute(select(Bom.id, Bom.code).where(Bom.id.in_({row.bom_id for row in rows} | ({selected.bom_id} if selected else set())))).all())
        revisions = {'items': [revision_row(row, codes[row.bom_id]) for row in rows], 'total': total}
        simulation = simulate(snapshot, selected, params) if selected and selected.snapshot else None
        comparison = None
        if params.other_id and selected:
            comparison = service.comparison(snapshot, selected.id, params.other_id)
            comparison.update(from_id=params.other_id, to_id=selected.id)
            other = service.revision_doc(snapshot, params.other_id)
            previous = service.expansion(snapshot, other.id, params.qty, params.batches) if other.snapshot else None
            comparison.update(previous_cost=previous['cost_total'] if previous else None,
                current_cost=simulation['cost_total'] if simulation else None, cost_delta=None,
                completeness='restricted' if not ctx.user.has('field.cost') else 'missing')
            if previous and simulation and previous['cost_total'] is not None and simulation['cost_total'] is not None:
                comparison.update(cost_delta=Decimal(simulation['cost_total']) - Decimal(previous['cost_total']), completeness='complete')
        activity_ids = ids.where(Revision.id == selected.id) if params.revision_id and selected else ids
        activity_filter = (Audit.module == 'BOM') & (Audit.entity == 'bom.revision') & Audit.category.in_(('operation', 'approval')) & Audit.action.in_(BOM_ACTIONS) & Audit.entity_id.in_(
            select(cast(Revision.id, String)).where(Revision.id.in_(activity_ids)))
        production = {'state': 'not_installed', 'items': [], 'total': 0, 'open_count': None}
        if registry.get('MFG') and ctx.user.has('mfg.read'):
            from ..mfg.contracts import bom_activity_orders
            production, order_ids = bom_activity_orders(snapshot, activity_ids, params, exporting)
            for row in production['items']:
                row['bom_access'] = db.execute(ids.where(Revision.id == row['bom_revision_id'])).first() is not None
            activity_filter = or_(activity_filter, (Audit.module == 'MFG') & (Audit.entity == 'mfg.order') & (Audit.category == 'operation') & Audit.action.in_(MFG_ACTIONS) &
                Audit.entity_id.in_(order_ids))
        elif registry.get('MFG'):
            production['state'] = 'restricted'
        events, event_total = paginate(db, select(Audit).where(activity_filter, Audit.at >= start, Audit.at < end).order_by(
            Audit.at.desc(), Audit.id.desc()), 5000 if exporting else 50, 0 if exporting else params.activity_offset)
        activities = {'items': [{'id': row.id, 'at': row.at, 'module': row.module, 'action': row.action, 'entity_id': row.entity_id,
            'route': ('/bom/revisions/' if row.module == 'BOM' else '/mfg/orders/') + row.entity_id} for row in events], 'total': event_total}
        result = {'cutoff': cutoff, 'consistency': 'repeatable_read', 'scope': ctx.user.scope('bom.read'), 'summary': summary,
            'period': {'start_date': params.start_date, 'end_date': params.end_date, 'timezone': str(zone)},
            'revisions': revisions, 'selected': revision_row(selected, codes[selected.bom_id]) if selected else None,
            'simulation': simulation, 'comparison': comparison, 'production': production, 'activities': activities,
            'mrp': mrp(snapshot, params, simulation, exporting)}
        if exporting and any(result[key]['total'] > 5000 for key in ('revisions', 'production', 'activities', 'mrp')):
            raise DomainError('bom_export_limit', 'Narrow the filters to export at most 5,000 rows per section')
        return result


def export_rows(data):
    cutoff = data['cutoff']
    for key, value in data['summary'].items():
        yield ['summary', key, '', '', '', value, 'count', '', '', '', '', 'BOM current state / published_in_period', cutoff, 'complete']
    for row in data['revisions']['items']:
        yield ['revision', row['id'], row['code'], row['revision'], row['status'], '', '', '', '', '', '', 'BOM technical revision', cutoff, 'complete']
    simulation = data['simulation']
    if simulation:
        for row in simulation['materials']:
            yield ['material', row['product_id'], row['code'], data['selected']['revision'], '', row['qty'], row['uom_code'], row['unit_cost'], row['cost'],
                row.get('available'), row.get('reference_gap'), simulation['cost_basis'], cutoff, simulation['completeness']]
    if data['comparison']:
        for row in data['comparison']['lines']:
            yield ['comparison', row['key'], '', data['comparison']['to_revision'], row['change'], '', '', '', '', '', '',
                f"R{data['comparison']['from_revision']} -> R{data['comparison']['to_revision']}: {row['before']} -> {row['after']}", cutoff, data['comparison']['completeness']]
    for row in data['production']['items']:
        yield ['production', row['id'], row['number'], row['revision'], row['status'], row['qty'], row['uom_code'], '', '', '', '', 'MFG frozen BOM reference', cutoff, 'complete']
    yield ['mrp_state', data['mrp']['run_id'], '', '', data['mrp']['state'], data['mrp']['risk_materials'], 'count', '', '', '', '', 'PLAN matching period/location input fingerprint', data['mrp']['cutoff'], data['mrp']['state']]
    for row in data['mrp']['items']:
        yield ['mrp', row['id'], row['code'], '', row['status'], row['net_qty'], row['uom_code'], '', '', '', '', 'PLAN shared batch net requirement', data['mrp']['cutoff'], 'complete']
    for row in data['activities']['items']:
        yield ['activity', row['entity_id'], '', '', row['action'], '', '', '', '', '', '', row['module'], row['at'], 'complete']
