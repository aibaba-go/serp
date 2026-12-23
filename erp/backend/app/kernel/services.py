import datetime as dt
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from . import clock
from .context import Ctx
from .models import Audit, Event, Sequence, Setting


def audit(ctx: Ctx, module: str, action: str, summary: str, *, entity: str | None = None, entity_id: Any = None, detail: dict | None = None, category: str = 'operation') -> None:
    user = ctx.principal
    ctx.db.add(Audit(user_id=user.user_id if user else None, login=user.login if user else None, module=module, action=action, category=category,
                     entity=entity, entity_id=str(entity_id) if entity_id is not None else None, summary=summary, detail=detail))


def next_number(ctx: Ctx, code: str, prefix: str, on: dt.date | None = None) -> str:
    year = (on or clock.today()).year
    ctx.db.execute(insert(Sequence).values(code=code, year=year, prefix=prefix, next_value=1).on_conflict_do_nothing())
    seq = ctx.db.execute(select(Sequence).where(Sequence.code == code, Sequence.year == year).with_for_update()).scalar_one()
    value = seq.next_value
    seq.next_value = value + 1
    return f'{seq.prefix}-{year}-{value:05d}'


def emit(ctx: Ctx, module: str, type: str, payload: dict, *, dedupe_key: str | None = None) -> None:
    event = Event(type=type, module=module, payload=payload, dedupe_key=dedupe_key)
    ctx.db.add(event)
    ctx.db.flush()
    ctx.emitted.append(event.id)


DEFAULT_SETTINGS: dict[str, Any] = {
    'company.name': 'AIBABA Co., Ltd.',
    'company.tax_id': '',
    'company.address': '',
    'company.base_currency': 'CNY',
    'company.timezone': 'Asia/Bangkok',
    'company.default_language': 'zh',
    'settle.price_tolerance_pct': '0',
    'notify.approval': True,
    'notify.overdue': True,
}


def get_setting(ctx: Ctx, key: str) -> Any:
    row = ctx.db.get(Setting, key)
    return row.value if row else DEFAULT_SETTINGS.get(key)


def all_settings(ctx: Ctx) -> dict[str, Any]:
    values = dict(DEFAULT_SETTINGS)
    values.update({r.key: r.value for r in ctx.db.execute(select(Setting)).scalars()})
    return values
