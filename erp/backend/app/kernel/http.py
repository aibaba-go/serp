import logging

from fastapi import Depends, Request
from sqlalchemy import select

from . import clock, events
from .context import SCOPE_RANK, Ctx, Principal
from .db import new_session
from .errors import DomainError
from .models import AuthSession, Role, User, UserRole
from .security import token_hash

log = logging.getLogger('erp.http')
COOKIE = 'erp_session'
SAFE_METHODS = {'GET', 'HEAD', 'OPTIONS'}


def load_principal(db, user: User) -> Principal:
    roles = db.execute(select(Role).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user.id, Role.active.is_(True))).scalars().all()
    perms: dict[str, str] = {}
    for role in roles:
        for perm in role.permissions:
            if SCOPE_RANK[role.scope] > SCOPE_RANK.get(perms.get(perm, ''), 0):
                perms[perm] = role.scope
    return Principal(user_id=user.id, login=user.login, name=user.name, department_id=user.department_id, roles=sorted(r.code for r in roles),
                     perms=perms, language=user.language, theme=user.theme, must_change_password=user.must_change_password)


def user_usable(user: User) -> bool:
    return user.active and (user.expires_on is None or user.expires_on >= clock.today())


def _principal(db, request: Request) -> Principal | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    row = db.execute(select(AuthSession, User).join(User, User.id == AuthSession.user_id)
                     .where(AuthSession.token_hash == token_hash(token), AuthSession.revoked_at.is_(None), AuthSession.expires_at > clock.now())).first()
    if row is None or not user_usable(row.User):
        return None
    return load_principal(db, row.User)


def get_ctx(request: Request):
    if request.method not in SAFE_METHODS and request.headers.get('X-ERP-Client') != 'web':
        raise DomainError('csrf', 'Missing client header', status=403)
    db = new_session()
    ctx = Ctx(db=db, request=request)
    try:
        ctx.principal = _principal(db, request)
        yield ctx
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()
    if ctx.emitted:
        try:
            events.process_events(ctx.emitted)
        except Exception:
            log.exception('Inline event processing failed; dispatcher will retry')
            events.wake()


def need(*perms: str):
    def dep(ctx: Ctx = Depends(get_ctx)) -> Ctx:
        ctx.require(*perms)
        return ctx
    return dep


def authed(ctx: Ctx = Depends(get_ctx)) -> Ctx:
    ctx.user
    return ctx
