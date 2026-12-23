from sqlalchemy import select

from ...kernel.context import scoped
from ...kernel.errors import DomainError, NotFound
from .models import Project


def check_planning_access(ctx, project_ids: set[int]) -> None:
    ctx.require('project.read')
    visible = set(ctx.db.execute(scoped(select(Project.id), Project, ctx.user, 'project.read').where(
        Project.id.in_(project_ids))).scalars())
    missing = project_ids - visible
    if missing:
        raise NotFound(Project.__tablename__, min(missing))


def planning_demands(ctx, location_id: int, end_date) -> list[dict]:
    ctx.require('project.read')
    projects = ctx.db.execute(scoped(select(Project), Project, ctx.user, 'project.read').where(
        Project.status == 'active').order_by(Project.id).limit(1001)).scalars().all()
    if len(projects) > 1000:
        raise DomainError('plan_size_limit', 'More than 1,000 active projects require a narrower planning scope')
    result = []
    for project in projects:
        index = 0
        for task in project.tasks:
            for material in task.get('materials', []):
                index += 1
                if material['location_id'] != location_id or material['due_date'] > end_date.isoformat():
                    continue
                result.append({'source_key': f"project:{project.id}:{material['key']}",
                    'business_key': material['business_key'], 'kind': 'project', 'product_id': material['product_id'],
                    'location_id': location_id, 'due_date': material['due_date'], 'qty': material['qty'],
                    'delivered_qty': '0', 'customer_key': str(project.contract['partner_id']), 'forecast_group': 'sales',
                    'source_version': project.version, 'active': True, 'project_id': project.id, 'project_code': project.code,
                    'task_key': task['key'], 'material_key': material['key'],
                    'origin': ('PROJECT', 'project.agreement', project.id, index)})
                if len(result) > 1000:
                    raise DomainError('plan_size_limit', 'More than 1,000 project material lines match the planning window')
    return result
