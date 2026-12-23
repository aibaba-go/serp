import datetime as dt
import logging
import threading

from sqlalchemy import select

from . import clock
from .db import new_session
from .models import Event, EventConsumption
from .plugin import registry

log = logging.getLogger('erp.events')
MAX_ATTEMPTS = 8
_wake = threading.Event()


def process_events(ids: list[int] | None = None, limit: int = 100) -> int:
    with new_session() as db:
        stmt = select(Event.id).where(Event.status == 'pending')
        stmt = stmt.where(Event.id.in_(ids)) if ids else stmt.where(Event.next_attempt_at <= clock.now())
        candidates = list(db.execute(stmt.order_by(Event.id).limit(limit)).scalars())
    handled = 0
    for event_id in candidates:
        with new_session() as db:
            event = db.execute(select(Event).where(Event.id == event_id, Event.status == 'pending').with_for_update(skip_locked=True)).scalar_one_or_none()
            if event is None:
                continue
            error = None
            for name, fn in registry.consumers.get(event.type, []):
                if db.get(EventConsumption, (name, event.id)):
                    continue
                savepoint = db.begin_nested()
                try:
                    fn(db, event)
                    db.add(EventConsumption(consumer=name, event_id=event.id))
                    savepoint.commit()
                except Exception as exc:
                    savepoint.rollback()
                    error = f'{name}: {type(exc).__name__}: {exc}'[:2000]
                    log.warning('Event %s consumer failed: %s', event.id, error)
            if error:
                event.attempts += 1
                event.last_error = error
                event.next_attempt_at = clock.now() + dt.timedelta(seconds=min(2 ** event.attempts * 5, 3600))
                event.status = 'failed' if event.attempts >= MAX_ATTEMPTS else 'pending'
            else:
                event.status = 'done'
                event.processed_at = clock.now()
                event.last_error = None
                handled += 1
            db.commit()
    return handled


def wake() -> None:
    _wake.set()


def run_dispatcher(stop: threading.Event, interval: float) -> None:
    while not stop.is_set():
        _wake.wait(interval)
        _wake.clear()
        if stop.is_set():
            break
        try:
            process_events()
        except Exception:
            log.exception('Event dispatcher iteration failed')
