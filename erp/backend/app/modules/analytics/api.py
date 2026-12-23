from dataclasses import asdict

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text

from ...kernel.context import Ctx
from ...kernel.csvio import csv_response
from ...kernel.db import new_session
from ...kernel.errors import NotFound
from ...kernel.http import need
from ...kernel.plugin import registry
from ...kernel.services import audit

router = APIRouter(prefix='/analytics', tags=['analytics'])


def providers(ctx):
    return [p for p in registry.providers if ctx.user.has(p.permission)]


def collect(ctx, theme=None):
    enabled = providers(ctx)
    if theme is not None and theme not in {p.theme for p in enabled}:
        raise NotFound('analytics_theme', theme)
    metrics = []
    with new_session() as db:
        db.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
        cutoff = db.execute(select(func.now())).scalar_one().isoformat()
        snapshot = Ctx(db, ctx.user)
        for provider in enabled:
            if theme is not None and provider.theme != theme:
                continue
            for metric in provider.collect(snapshot):
                item = asdict(metric)
                item.update(module=provider.module, theme=provider.theme, cutoff=cutoff, scope=ctx.user.scope(provider.permission))
                metrics.append(item)
    return {'cutoff': cutoff, 'consistency': 'repeatable_read', 'metrics': metrics}


@router.get('/themes')
def themes(ctx: Ctx = Depends(need('analytics.read'))):
    groups = {}
    for provider in providers(ctx):
        groups.setdefault(provider.theme, []).append(provider.module)
    return {'items': [{'id': theme, 'modules': sorted(set(modules))} for theme, modules in groups.items()]}


@router.get('/overview')
def overview(theme: str | None = None, ctx: Ctx = Depends(need('analytics.read'))):
    return collect(ctx, theme)


@router.get('/export')
def export(theme: str | None = None, ctx: Ctx = Depends(need('analytics.read', 'data.export'))):
    data = collect(ctx, theme)
    columns = ('key', 'module', 'theme', 'value', 'unit', 'source', 'cutoff', 'completeness', 'scope', 'drilldown')
    audit(ctx, 'ANALYTICS', 'dashboard.export', f"Exported {len(data['metrics'])} authorized metrics", category='export')
    return csv_response('dashboard.csv', columns, ([r.get(c) for c in columns] for r in data['metrics']))
