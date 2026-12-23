import logging
import threading
from contextlib import asynccontextmanager
from decimal import Decimal

from fastapi import FastAPI, Request
from fastapi.encoders import ENCODERS_BY_TYPE, jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from .kernel import events
from .kernel.config import get_settings
from .kernel.errors import DomainError
from .kernel.plugin import registry

# Decimal values must reach the client as exact strings, not floats.
ENCODERS_BY_TYPE[Decimal] = str

log = logging.getLogger('erp')


def create_app() -> FastAPI:
    settings = get_settings()
    if not registry.modules:
        registry.load(settings.module_ids)
        registry.install()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop = threading.Event()
        worker = None
        if settings.run_dispatcher:
            worker = threading.Thread(target=events.run_dispatcher, args=(stop, settings.dispatch_interval), name='erp-events', daemon=True)
            worker.start()
        yield
        stop.set()
        events.wake()
        if worker:
            worker.join(timeout=5)

    app = FastAPI(title='AIBABA ERP API', version='1.0.0', lifespan=lifespan, docs_url='/api/docs', openapi_url='/api/openapi.json', redoc_url=None)

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, exc: DomainError):
        return JSONResponse(jsonable_encoder(exc.body()), status_code=exc.status)

    @app.exception_handler(IntegrityError)
    async def integrity_error(_: Request, exc: IntegrityError):
        log.info('Integrity error: %s', exc.orig)
        return JSONResponse({'error': {'code': 'conflict', 'message': 'The change conflicts with existing data (duplicate or referenced record)'}}, status_code=409)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        loc = [str(p) for p in first.get('loc', []) if p != 'body']
        return JSONResponse({'error': {'code': 'validation', 'message': first.get('msg', 'Invalid request'), 'field': '.'.join(loc) or None,
                                       'details': [{'field': '.'.join(str(p) for p in e.get('loc', []) if p != 'body'), 'message': e.get('msg')} for e in exc.errors()]}}, status_code=422)

    for manifest in registry.modules:
        for router in manifest.routers:
            app.include_router(router, prefix='/api/v1')
    return app
