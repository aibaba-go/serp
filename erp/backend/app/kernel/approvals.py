from decimal import Decimal

from sqlalchemy import select

from . import clock
from .context import Ctx, check_version
from .errors import DomainError, Forbidden, InvalidState, NotFound
from .models import ApprovalPolicy, ApprovalRequest, ApprovalStep
from .plugin import registry
from .services import audit


def _handler(doc_type: str):
    handler = registry.approval_handlers.get(doc_type)
    if handler is None:
        raise DomainError('approval_type_unknown', f'No approval handler for {doc_type}')
    return handler


def submit(ctx: Ctx, doc_type: str, doc_id: int, doc_number: str, title: str, amount: Decimal, currency: str | None, department_id: int | None) -> ApprovalRequest | None:
    handler = _handler(doc_type)
    policy = ctx.db.execute(select(ApprovalPolicy).where(ApprovalPolicy.doc_type == doc_type, ApprovalPolicy.active.is_(True))).scalar_one_or_none()
    levels = [lvl for lvl in (policy.levels if policy else []) if Decimal(str(amount)) >= Decimal(str(lvl.get('min_amount', '0')))]
    if not levels:
        audit(ctx, handler.module, 'approval.auto', f'{doc_number} approved without approval levels', entity=doc_type, entity_id=doc_id, category='approval')
        handler.on_approved(ctx, doc_id)
        return None
    request = ApprovalRequest(doc_type=doc_type, module=handler.module, doc_id=doc_id, doc_number=doc_number, title=title, amount=amount, currency=currency,
                              requester_id=ctx.user.user_id, department_id=department_id, levels=levels, allow_self_approve=policy.allow_self_approve)
    ctx.db.add(request)
    ctx.db.flush()
    audit(ctx, handler.module, 'approval.submit', f'{doc_number} submitted for approval', entity=doc_type, entity_id=doc_id, category='approval', detail={'request_id': request.id, 'levels': levels})
    return request


def cancel_pending(ctx: Ctx, doc_type: str, doc_id: int, note: str) -> None:
    request = ctx.db.execute(select(ApprovalRequest).where(ApprovalRequest.doc_type == doc_type, ApprovalRequest.doc_id == doc_id, ApprovalRequest.status == 'pending').with_for_update()).scalar_one_or_none()
    if request:
        request.status = 'cancelled'
        request.note = note
        request.decided_at = clock.now()
        request.version += 1


def decide(ctx: Ctx, request_id: int, decision: str, reason: str | None, version: int | None) -> ApprovalRequest:
    user = ctx.user
    request = ctx.db.get(ApprovalRequest, request_id, with_for_update=True)
    if request is None:
        raise NotFound('approval_request', request_id)
    if request.status != 'pending':
        raise InvalidState('Approval request is already decided')
    if decision not in ('approved', 'rejected'):
        raise DomainError('invalid_decision', 'Decision must be approved or rejected', field='decision')
    level = request.levels[request.current_level]
    if level['role_code'] not in user.roles:
        raise Forbidden('approval.' + level['role_code'], 'You are not an approver for this level')
    own = request.requester_id == user.user_id
    if own and not request.allow_self_approve:
        raise Forbidden('approval.self', 'Requester cannot approve their own document under this policy')
    if decision == 'rejected' and not (reason or '').strip():
        raise DomainError('reason_required', 'A reason is required when rejecting', field='reason')
    check_version(request, version)
    ctx.db.add(ApprovalStep(request_id=request.id, level=request.current_level, role_code=level['role_code'], decision=decision, user_id=user.user_id, reason=reason, self_approved=own))
    handler = _handler(request.doc_type)
    audit(ctx, request.module, f'approval.{decision}', f'{request.doc_number} {decision} at level {request.current_level + 1}' + (' (self-approval)' if own else ''),
          entity=request.doc_type, entity_id=request.doc_id, category='approval', detail={'request_id': request.id, 'reason': reason, 'self_approved': own})
    if decision == 'rejected':
        request.status = 'rejected'
        request.decided_at = clock.now()
        handler.on_rejected(ctx, request.doc_id, reason or '')
    elif request.current_level + 1 < len(request.levels):
        request.current_level += 1
    else:
        request.status = 'approved'
        request.decided_at = clock.now()
        handler.on_approved(ctx, request.doc_id)
    return request
