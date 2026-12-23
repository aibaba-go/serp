from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select

from ...kernel.context import Ctx, scoped
from ...kernel.errors import DomainError, NotFound
from ...kernel.http import need
from ...kernel.query import like, paginate
from . import service
from .engine import payload_hash
from .models import ContentConflict, Head, Inbox, Source

router = APIRouter(prefix='/connect', tags=['connect'])


class StrictIn(BaseModel):
    model_config = ConfigDict(extra='forbid')


class SourceIn(StrictIn):
    code: str = Field(min_length=1, max_length=60, pattern=r'\S')
    name: str = Field(min_length=1, max_length=200, pattern=r'\S')
    source_system: str = Field(min_length=1, max_length=100, pattern=r'\S')
    source_org_id: str = Field(min_length=1, max_length=100, pattern=r'\S')
    reason: str = Field(min_length=1, max_length=2000, pattern=r'\S')


class ReviewIn(StrictIn):
    version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=2000, pattern=r'\S')


class MessageIn(StrictIn):
    source_system: str = Field(min_length=1, max_length=100, pattern=r'\S')
    source_org_id: str = Field(min_length=1, max_length=100, pattern=r'\S')
    source_document_id: str = Field(min_length=1, max_length=200, pattern=r'\S')
    source_revision: str = Field(min_length=1, max_length=100, pattern=r'\S')
    document_sequence: int = Field(gt=0, le=2147483647, strict=True)
    document_type: str = Field(min_length=1, max_length=60, pattern=r'\S')
    event_type: Literal['create', 'update', 'withdraw', 'delete']
    schema_version: Literal['1.0']
    changed_at: str = Field(min_length=1, max_length=60)
    event_id: str = Field(min_length=1, max_length=200, pattern=r'\S')
    trace_id: str = Field(min_length=1, max_length=200, pattern=r'\S')
    header: dict
    lines: list[dict] = Field(max_length=1000)
    attachment_refs: list[dict] = Field(default_factory=list, max_length=200)

    @model_validator(mode='after')
    def validate_document(self):
        changed = datetime.fromisoformat(self.changed_at)
        if changed.tzinfo is None or changed.utcoffset() is None:
            raise ValueError('Source time must include a timezone')
        ids = [line.get('id') for line in self.lines]
        if any(not isinstance(ident, str) or not ident.strip() or len(ident) > 200 for ident in ids) or len(set(ids)) != len(ids):
            raise DomainError('connect_source_lines', 'Source lines require unique non-empty identities')
        if self.event_type in ('create', 'update') and not self.lines:
            raise DomainError('connect_source_lines', 'Content events require complete source lines')
        payload_hash(self.model_dump(mode='json'))
        return self


class MappingLineIn(StrictIn):
    source_line_id: str = Field(min_length=1, max_length=200)
    fields: dict


class MappingIn(ReviewIn):
    target: Literal['bom', 'boq']
    header: dict
    lines: list[MappingLineIn] = Field(min_length=1, max_length=1000)

    @model_validator(mode='after')
    def exact_values(self):
        payload_hash(self.model_dump(mode='json'))
        return self


class VersionIn(StrictIn):
    version: int = Field(ge=1)


@router.post('/inbox/{ident}/mapping')
def mapping(ident: int, body: MappingIn, ctx: Ctx = Depends(need('connect.read', 'connect.payload', 'connect.transform'))):
    service.transform_preflight(ctx, ident)
    return ctx.idempotent(body.model_dump(), lambda: service.save_mapping(ctx, ident, body))


@router.post('/inbox/{ident}/validate')
def validate(ident: int, body: VersionIn, ctx: Ctx = Depends(need('connect.read', 'connect.payload', 'connect.transform'))):
    service.target_preflight(ctx, ident)
    return ctx.idempotent(body.model_dump(), lambda: service.validate_mapping(ctx, ident, body))


@router.post('/inbox/{ident}/import')
def import_document(ident: int, body: VersionIn, ctx: Ctx = Depends(need('connect.read', 'connect.payload', 'connect.transform'))):
    service.target_preflight(ctx, ident)
    return ctx.idempotent(body.model_dump(), lambda: service.import_document(ctx, ident, body))


@router.get('/sources')
def sources(q: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('connect.read'))):
    stmt = scoped(select(Source), Source, ctx.user, 'connect.read')
    if q:
        stmt = stmt.where(Source.code.ilike(like(q)) | Source.name.ilike(like(q)))
    rows, total = paginate(ctx.db, stmt.order_by(Source.id.desc()), limit, offset)
    return {'items': [service.source_out(row) for row in rows], 'total': total}


@router.post('/sources')
def create_source(body: SourceIn, ctx: Ctx = Depends(need('connect.read', 'connect.manage'))):
    return ctx.idempotent(body.model_dump(), lambda: service.create_source(ctx, body))


@router.post('/sources/{ident}/pause')
def pause_source(ident: int, body: ReviewIn, ctx: Ctx = Depends(need('connect.read', 'connect.manage'))):
    service.source_doc(ctx, ident, 'connect.manage')
    return ctx.idempotent(body.model_dump(), lambda: service.pause_source(ctx, ident, body, True))


@router.post('/sources/{ident}/resume')
def resume_source(ident: int, body: ReviewIn, ctx: Ctx = Depends(need('connect.read', 'connect.manage'))):
    service.source_doc(ctx, ident, 'connect.manage')
    return ctx.idempotent(body.model_dump(), lambda: service.pause_source(ctx, ident, body, False))


@router.post('/sources/{ident}/receive')
def receive(ident: int, body: MessageIn, ctx: Ctx = Depends(need('connect.read', 'connect.receive'))):
    service.source_doc(ctx, ident)
    return service.receive(ctx, ident, body)


@router.get('/inbox')
def inbox(q: str | None = None, source_id: int | None = Query(None, gt=0), status: str | None = None,
          limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('connect.read'))):
    stmt = scoped(select(Inbox), Inbox, ctx.user, 'connect.read')
    if source_id:
        stmt = stmt.where(Inbox.source_id == source_id)
    if status:
        stmt = stmt.where(Inbox.status == status)
    if q:
        stmt = stmt.where(Inbox.source_document_id.ilike(like(q)) | Inbox.source_revision.ilike(like(q)))
    rows, total = paginate(ctx.db, stmt.order_by(Inbox.id.desc()), limit, offset)
    return {'items': [service.inbox_out(ctx, row) for row in rows], 'total': total}


@router.get('/stats')
def statistics(source_id: int | None = Query(None, gt=0), ctx: Ctx = Depends(need('connect.read'))):
    stmt = scoped(select(Inbox), Inbox, ctx.user, 'connect.read')
    if source_id:
        service.source_doc(ctx, source_id)
        stmt = stmt.where(Inbox.source_id == source_id)
    scope = stmt.subquery()
    statuses = dict(ctx.db.execute(select(scope.c.status, func.count()).group_by(scope.c.status)).all())
    superseded = ctx.db.execute(select(func.count()).select_from(scope).join(Head, Head.id == scope.c.head_id)
        .where(scope.c.document_sequence < Head.latest_sequence)).scalar_one()
    conflicting = ctx.db.execute(select(func.count(func.distinct(scope.c.id))).select_from(scope)
        .join(ContentConflict, ContentConflict.inbox_id == scope.c.id)).scalar_one()
    return {'total': sum(statuses.values()), 'statuses': statuses, 'superseded': superseded, 'conflicting': conflicting}


@router.get('/inbox/{ident}/versions')
def versions(ident: int, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('connect.read'))):
    doc = service.inbox_doc(ctx, ident)
    stmt = scoped(select(Inbox), Inbox, ctx.user, 'connect.read').where(Inbox.head_id == doc.head_id)
    rows, total = paginate(ctx.db, stmt.order_by(Inbox.document_sequence.desc()), limit, offset)
    return {'items': [service.inbox_out(ctx, row) for row in rows], 'total': total}


@router.get('/inbox/{ident}/conflicts')
def conflicts(ident: int, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), ctx: Ctx = Depends(need('connect.read'))):
    service.inbox_doc(ctx, ident)
    stmt = select(ContentConflict).where(ContentConflict.inbox_id == ident)
    rows, total = paginate(ctx.db, stmt.order_by(ContentConflict.id.desc()), limit, offset)
    return {'items': [{key: getattr(row, key) for key in ('id', 'inbox_id', 'kind', 'payload_hash', 'created_at')}
        for row in rows], 'total': total}


@router.get('/inbox/{ident}/conflicts/{conflict_id}/payload')
def conflict_payload(ident: int, conflict_id: int, ctx: Ctx = Depends(need('connect.read', 'connect.payload'))):
    service.inbox_doc(ctx, ident)
    service.inbox_doc(ctx, ident, 'connect.payload')
    row = ctx.get(ContentConflict, conflict_id)
    if row.inbox_id != ident:
        raise NotFound('connect_conflict', conflict_id)
    return {'id': row.id, 'payload': row.payload}


@router.get('/inbox/{ident}')
def document(ident: int, ctx: Ctx = Depends(need('connect.read'))):
    return service.inbox_out(ctx, service.inbox_doc(ctx, ident))


@router.get('/inbox/{ident}/payload')
def payload(ident: int, ctx: Ctx = Depends(need('connect.read', 'connect.payload'))):
    service.inbox_doc(ctx, ident)
    return service.payload_out(service.inbox_doc(ctx, ident, 'connect.payload'))
