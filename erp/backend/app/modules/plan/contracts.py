from sqlalchemy import func, select

from ...kernel.context import scoped
from ...kernel.errors import DomainError
from ...kernel.query import paginate
from .api import RunIn
from .models import Run, Suggestion
from .service import check_project_sources, digest, inputs


def bom_activity_risks(ctx, params, simulation, exporting=False):
    ctx.require('plan.read')
    result = {'state': 'not_calculated', 'risk_materials': None, 'items': [], 'total': 0, 'run_id': None, 'cutoff': None}
    statement = scoped(select(Run), Run, ctx.user, 'plan.read').where(Run.location_id == params.location_id,
        Run.start_date == params.start_date, Run.end_date == params.end_date).order_by(Run.id.desc())
    run = ctx.db.execute(statement.limit(1)).scalar_one_or_none()
    if run is None:
        return result
    try:
        check_project_sources(ctx, run.snapshot)
        current = inputs(ctx, RunIn(**{key: getattr(run, key) for key in
            ('location_id', 'start_date', 'end_date', 'include_sales', 'include_purchase', 'include_project')}))
    except DomainError:
        return {**result, 'state': 'unverified'}
    result.update(run_id=run.id, cutoff=run.created_at, include_sales=run.include_sales,
        include_purchase=run.include_purchase, include_project=run.include_project)
    if run.status != 'success' or digest(current) != run.input_hash:
        return {**result, 'state': 'stale'}
    if simulation is None:
        return {**result, 'state': 'select_revision'}
    products = {item['product_id']: item for item in simulation['structure']}
    stmt = scoped(select(Suggestion), Suggestion, ctx.user, 'plan.read').where(Suggestion.run_id == run.id,
        Suggestion.product_id.in_(products), Suggestion.net_qty > 0, Suggestion.status == 'proposed')
    count = ctx.db.execute(select(func.count(func.distinct(Suggestion.product_id))).where(
        Suggestion.id.in_(stmt.with_only_columns(Suggestion.id)))).scalar_one()
    rows, total = paginate(ctx.db, stmt.order_by(Suggestion.due_date, Suggestion.id), 5000 if exporting else 50,
        0 if exporting else params.risk_offset)
    result.update(state='current', risk_materials=count, total=total, items=[{
        **{key: getattr(item, key) for key in ('id', 'product_id', 'qty', 'net_qty', 'excess_qty', 'supply_kind', 'due_date', 'release_date', 'status')},
        **{key: products[item.product_id][key] for key in ('code', 'name', 'uom_code')}} for item in rows])
    return result
