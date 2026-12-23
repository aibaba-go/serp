from copy import deepcopy
import uuid

from pydantic import ValidationError

from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import func, select

from ...kernel.context import check_scope, check_version
from ...kernel.errors import Conflict, DomainError, InvalidState
from ...kernel.plugin import registry
from ...kernel.services import audit
from .engine import map_document, payload_hash
from .models import ContentConflict, Head, Inbox, Source


def source_doc(ctx, ident, perm='connect.read', *, lock=False):
    row = ctx.get(Source, ident)
    check_scope(row, ctx.user, perm)
    if lock:
        row = ctx.db.execute(select(Source).where(Source.id == ident).with_for_update()
            .execution_options(populate_existing=True)).scalar_one()
        check_scope(row, ctx.user, perm)
    return row


def source_out(row):
    return {key: getattr(row, key) for key in ('id', 'code', 'name', 'source_system', 'source_org_id', 'paused', 'version', 'reason')}


def create_source(ctx, body):
    row = Source(**body.model_dump(), owner_id=ctx.user.user_id, department_id=ctx.user.department_id)
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'CONNECT', 'source.create', row.code, entity='connect.source', entity_id=row.id)
    return source_out(row)


def pause_source(ctx, ident, body, paused):
    row = source_doc(ctx, ident, 'connect.manage', lock=True)
    check_version(row, body.version)
    row.paused, row.reason = paused, body.reason
    ctx.db.flush()
    audit(ctx, 'CONNECT', 'source.pause' if paused else 'source.resume', row.code, entity='connect.source', entity_id=row.id)
    return source_out(row)


def inbox_doc(ctx, ident, perm='connect.read'):
    row = ctx.get(Inbox, ident)
    check_scope(row, ctx.user, perm)
    source_doc(ctx, row.source_id, perm)
    return row


def inbox_out(ctx, row):
    result = {key: getattr(row, key) for key in ('id', 'source_id', 'source_system', 'source_org_id', 'source_document_id',
        'source_revision', 'document_sequence', 'document_type', 'event_type', 'payload_hash', 'status', 'version', 'created_at', 'target', 'target_id', 'target_route', 'validation_errors')}
    head = ctx.get(Head, row.head_id)
    count = ctx.db.execute(select(func.count()).select_from(ContentConflict).where(ContentConflict.inbox_id == row.id)).scalar_one()
    return {**result, 'latest_sequence': head.latest_sequence, 'superseded': row.document_sequence < head.latest_sequence,
        'has_conflict': count > 0, 'conflict_count': count}


def payload_out(row):
    return {'id': row.id, 'payload': deepcopy(row.payload), 'mapping': deepcopy(row.mapping),
        'mapped_document': deepcopy(row.mapped_document), 'attachments': [
        {**deepcopy(item), 'original_available': False} for item in row.payload.get('attachment_refs', [])]}


def acknowledge(ctx, data, status=200):
    response = JSONResponse(jsonable_encoder(data), status_code=status)
    ctx.db.commit()
    return response


def record_conflict(ctx, row, payload, digest, kind):
    existing = ctx.db.execute(select(ContentConflict.id).where(ContentConflict.inbox_id == row.id,
        ContentConflict.payload_hash == digest, ContentConflict.kind == kind)).scalar()
    if existing is None:
        ctx.db.add(ContentConflict(inbox_id=row.id, kind=kind, payload_hash=digest, payload=payload, user_id=ctx.user.user_id))
        audit(ctx, 'CONNECT', kind, 'Conflicting source version retained', entity='connect.inbox', entity_id=row.id)
        ctx.db.flush()
    error = Conflict(kind, 'Source identity conflicts with received evidence; original content was not changed', details={'inbox_id': row.id})
    return acknowledge(ctx, error.body(), 409)


def transform_preflight(ctx, ident):
    inbox_doc(ctx, ident)
    inbox_doc(ctx, ident, 'connect.payload')
    return inbox_doc(ctx, ident, 'connect.transform')


def transform_doc(ctx, ident):
    before = transform_preflight(ctx, ident)
    source = source_doc(ctx, before.source_id, 'connect.transform', lock=True)
    row = ctx.db.execute(select(Inbox).where(Inbox.id == ident).with_for_update()
        .execution_options(populate_existing=True)).scalar_one()
    check_scope(row, ctx.user, 'connect.transform')
    if source.paused or row.status == 'withdrawn' or row.document_sequence < ctx.get(Head, row.head_id).latest_sequence:
        raise InvalidState('Paused, withdrawn or superseded evidence cannot generate a business draft')
    if ctx.db.execute(select(ContentConflict.id).where(ContentConflict.inbox_id == ident)).first():
        raise InvalidState('Resolve the source content conflict before generating a business draft')
    return row


def save_mapping(ctx, ident, body):
    row = transform_doc(ctx, ident)
    if row.status == 'imported':
        raise InvalidState('Imported source mappings cannot be overwritten')
    check_version(row, body.version)
    rules = body.model_dump(mode='json')
    document = map_document(row.payload, rules)
    keys = {line['source_line_id']: uuid.uuid4().hex for line in rules['lines']}
    for source, line in zip(rules['lines'], document['lines']):
        line['key'] = keys[source['source_line_id']]
        if body.target == 'boq' and line.get('parent_key') is not None:
            if not isinstance(line['parent_key'], str) or line['parent_key'] not in keys:
                raise DomainError('connect_mapping_parent', 'Parent must reference a mapped source line', field='mapping.lines.parent_key')
            line['parent_key'] = keys[line['parent_key']]
    row.mapping, row.mapped_document, row.target = rules, document, body.target
    row.reason, row.status, row.validation_errors = body.reason, 'mapped', []
    ctx.db.flush()
    audit(ctx, 'CONNECT', 'document.map', 'Reviewed source mapping saved', entity='connect.inbox', entity_id=row.id)
    return inbox_out(ctx, row)


def require_target(ctx, row):
    if row.target not in ('bom', 'boq') or registry.get(row.target.upper()) is None:
        raise DomainError('connect_target_unavailable', 'This target draft adapter is not installed')
    ctx.require(row.target + '.read', row.target + '.write')
    if row.target == 'boq':
        ctx.require('field.cost')


def target_preflight(ctx, ident):
    row = transform_doc(ctx, ident)
    if row.target:
        require_target(ctx, row)
    if row.status == 'imported':
        if row.target == 'bom':
            from ..bom.contracts import imported_draft
        else:
            from ..boq.contracts import imported_draft
        imported_draft(ctx, row.target_id)
    return row


def validate_mapping(ctx, ident, body):
    row = transform_doc(ctx, ident)
    if row.status not in ('mapped', 'failed', 'validated'):
        raise InvalidState('Save a complete mapping before validating it')
    require_target(ctx, row)
    check_version(row, body.version)
    ctx.db.flush()
    if row.target == 'bom':
        from ..bom.contracts import validate_import_draft
    else:
        from ..boq.contracts import validate_import_draft
    errors = []
    try:
        validate_import_draft(ctx, row.mapped_document)
    except ValidationError as error:
        for item in error.errors():
            location = item['loc']
            field = '.'.join(str(part) for part in location)
            errors.append({'field': field if location[0] == 'lines' else 'header.' + field, 'message': item['msg']})
    except DomainError as error:
        errors.append({'field': error.field or 'document', 'code': error.code, 'message': error.message})
    row.status, row.validation_errors = ('failed' if errors else 'validated'), errors
    ctx.db.flush()
    audit(ctx, 'CONNECT', 'document.validate', 'Mapped document validation completed', entity='connect.inbox', entity_id=row.id,
        detail={'error_count': len(errors)})
    return inbox_out(ctx, row)


def import_document(ctx, ident, body):
    row = transform_doc(ctx, ident)
    require_target(ctx, row)
    if row.target == 'bom':
        from ..bom.contracts import create_import_draft, imported_draft
    else:
        from ..boq.contracts import create_import_draft, imported_draft
    if row.status == 'imported':
        imported_draft(ctx, row.target_id)
        return inbox_out(ctx, row)
    if row.status != 'validated':
        raise InvalidState('Validate the mapped document before creating a business draft')
    check_version(row, body.version)
    doc = create_import_draft(ctx, row.mapped_document)
    row.target_id, row.target_route, row.status = doc['id'], f"/{row.target}/revisions/{doc['id']}", 'imported'
    ctx.db.flush()
    audit(ctx, 'CONNECT', 'document.import', 'One business draft created', entity='connect.inbox', entity_id=row.id,
        detail={'target': row.target, 'target_id': row.target_id})
    return inbox_out(ctx, row)


def receive(ctx, ident, body):
    source = source_doc(ctx, ident, 'connect.receive', lock=True)
    if body.source_system != source.source_system or body.source_org_id != source.source_org_id:
        raise DomainError('connect_source_binding', 'Document source must match the authorized source organization')
    if source.paused:
        raise Conflict('connect_source_paused', 'This document source is paused')
    payload = body.model_dump(mode='json')
    digest = payload_hash(payload)
    head = ctx.db.execute(select(Head).where(Head.source_id == source.id, Head.source_document_id == body.source_document_id)).scalar_one_or_none()
    if head is None:
        head = Head(source_id=source.id, source_document_id=body.source_document_id, latest_sequence=0)
        ctx.db.add(head)
        ctx.db.flush()
    original = ctx.db.execute(select(Inbox).where(Inbox.head_id == head.id, Inbox.source_revision == body.source_revision)).scalar_one_or_none()
    if original is not None:
        if original.payload_hash != digest:
            return record_conflict(ctx, original, payload, digest, 'connect_content_conflict')
        return acknowledge(ctx, inbox_out(ctx, original))
    collision = ctx.db.execute(select(Inbox).where(Inbox.head_id == head.id, Inbox.document_sequence == body.document_sequence)).scalar_one_or_none()
    if collision is not None:
        return record_conflict(ctx, collision, payload, digest, 'connect_sequence_conflict')
    row = Inbox(source_id=source.id, head_id=head.id, source_system=source.source_system, source_org_id=source.source_org_id,
        source_document_id=body.source_document_id, source_revision=body.source_revision, document_sequence=body.document_sequence,
        document_type=body.document_type, event_type=body.event_type, payload=payload, payload_hash=digest,
        status='withdrawn' if body.event_type in ('withdraw', 'delete') else 'received',
        owner_id=source.owner_id, department_id=source.department_id)
    head.latest_sequence = max(head.latest_sequence, body.document_sequence)
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, 'CONNECT', 'document.receive', 'Source document persisted', entity='connect.inbox', entity_id=row.id,
        detail={'source_id': source.id, 'document_sequence': row.document_sequence, 'payload_hash': digest})
    return acknowledge(ctx, inbox_out(ctx, row))
