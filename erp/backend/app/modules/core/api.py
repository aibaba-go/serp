import datetime as dt
import hashlib
import os
import secrets
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from ...kernel import approvals, clock
from ...kernel.config import get_settings
from ...kernel.context import Ctx, Principal, check_version, mask
from ...kernel.errors import Conflict, DomainError, Forbidden, NotFound, Unauthenticated
from ...kernel.http import COOKIE, authed, get_ctx, need, user_usable
from ...kernel.models import (ApprovalPolicy, ApprovalRequest, ApprovalStep, Attachment, Audit, AuthSession, Department, Event, Module, Role, Setting, User,
                              UserRole)
from ...kernel.plugin import registry
from ...kernel.security import check_password_policy, hash_password, new_token, token_hash, verify_password
from ...kernel.services import DEFAULT_SETTINGS, all_settings, audit

router = APIRouter()
SCOPES = ('own', 'department', 'all')
PUBLIC_SETTINGS = ('company.name', 'company.base_currency', 'company.timezone', 'company.default_language')
ALLOWED_TYPES = {
    '.pdf': 'application/pdf', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp',
    '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    '.csv': 'text/csv', '.txt': 'text/plain', '.dwg': 'application/acad', '.dxf': 'application/dxf', '.zip': 'application/zip',
}


# ---------- serialisation ----------

def user_out(db, user: User) -> dict:
    roles = db.execute(select(Role.id, Role.code).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user.id)).all()
    return {'id': user.id, 'login': user.login, 'name': user.name, 'email': user.email, 'department_id': user.department_id, 'active': user.active,
            'is_external': user.is_external, 'expires_on': user.expires_on, 'locked': bool(user.locked_until and user.locked_until > clock.now()),
            'role_ids': [r.id for r in roles], 'roles': [r.code for r in roles], 'version': user.version, 'must_change_password': user.must_change_password}


def role_out(role: Role) -> dict:
    return {'id': role.id, 'code': role.code, 'name': role.name, 'scope': role.scope, 'permissions': sorted(role.permissions), 'is_system': role.is_system,
            'active': role.active, 'version': role.version}


def me_out(ctx: Ctx) -> dict:
    user = ctx.user
    settings = all_settings(ctx)
    apps = [{'id': a.id, 'module': m.id, 'group': a.group, 'icon': a.icon, 'route': a.route, 'name': a.name, 'description': a.description}
            for m in registry.modules for a in m.apps if not a.permission or user.has(a.permission)]
    return {'user': {'id': user.user_id, 'login': user.login, 'name': user.name, 'department_id': user.department_id, 'roles': user.roles,
                     'language': user.language, 'theme': user.theme, 'must_change_password': user.must_change_password},
            'permissions': sorted(user.perms), 'scopes': user.perms, 'modules': [{'id': m.id, 'version': m.version, 'name': m.name} for m in registry.modules],
            'apps': apps, 'settings': {k: settings.get(k) for k in PUBLIC_SETTINGS}}


# ---------- auth ----------

class LoginIn(BaseModel):
    login: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=200)


@router.post('/auth/login')
def login(body: LoginIn, response: Response, ctx: Ctx = Depends(get_ctx)):
    settings = get_settings()
    db = ctx.db
    user = db.execute(select(User).where(func.lower(User.login) == body.login.strip().lower()).with_for_update()).scalar_one_or_none()
    if user and user.locked_until and user.locked_until > clock.now():
        raise DomainError('account_locked', 'Too many failed attempts; try again later', status=423)
    if not user or not verify_password(body.password, user.password_hash) or not user_usable(user):
        if user:
            user.failed_logins += 1
            if user.failed_logins >= settings.login_max_failures:
                user.locked_until = clock.now() + dt.timedelta(minutes=settings.login_lock_minutes)
                user.failed_logins = 0
            db.add(Audit(user_id=user.id, login=user.login, module='CORE', action='auth.login_failed', category='security', summary='Failed login'))
            db.commit()
        raise Unauthenticated('Invalid login or password')
    user.failed_logins = 0
    user.locked_until = None
    token, digest = new_token()
    ip = ctx.request.client.host if ctx.request and ctx.request.client else None
    db.add(AuthSession(token_hash=digest, user_id=user.id, expires_at=clock.now() + dt.timedelta(hours=settings.session_hours), ip=ip,
                       user_agent=(ctx.request.headers.get('user-agent') or '')[:300]))
    from ...kernel.http import load_principal
    ctx.principal = load_principal(db, user)
    audit(ctx, 'CORE', 'auth.login', 'Signed in', category='security', entity='core.user', entity_id=user.id)
    response.set_cookie(COOKIE, token, max_age=settings.session_hours * 3600, httponly=True, secure=settings.cookie_secure, samesite='strict', path='/')
    return me_out(ctx)


@router.post('/auth/logout')
def logout(response: Response, ctx: Ctx = Depends(get_ctx)):
    token = ctx.request.cookies.get(COOKIE)
    if token:
        row = ctx.db.execute(select(AuthSession).where(AuthSession.token_hash == token_hash(token))).scalar_one_or_none()
        if row and row.revoked_at is None:
            row.revoked_at = clock.now()
    response.delete_cookie(COOKIE, path='/')
    return {'ok': True}


@router.get('/auth/me')
def me(ctx: Ctx = Depends(authed)):
    return me_out(ctx)


class PasswordIn(BaseModel):
    current_password: str
    new_password: str = Field(max_length=200)


@router.post('/auth/password')
def change_password(body: PasswordIn, ctx: Ctx = Depends(authed)):
    user = ctx.get(User, ctx.user.user_id, lock=True)
    if not verify_password(body.current_password, user.password_hash):
        raise DomainError('invalid_password', 'Current password is incorrect', field='current_password')
    check_password_policy(body.new_password)
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    audit(ctx, 'CORE', 'auth.password_changed', 'Password changed', category='security', entity='core.user', entity_id=user.id)
    return {'ok': True}


class PreferencesIn(BaseModel):
    language: str | None = Field(default=None, pattern='^(zh|en|th)$')
    theme: str | None = Field(default=None, pattern='^(light|dark)$')


@router.patch('/auth/preferences')
def preferences(body: PreferencesIn, ctx: Ctx = Depends(authed)):
    user = ctx.get(User, ctx.user.user_id, lock=True)
    if body.language:
        user.language = ctx.user.language = body.language
    if body.theme:
        user.theme = ctx.user.theme = body.theme
    return me_out(ctx)


# ---------- people ----------

class UserIn(BaseModel):
    login: str = Field(pattern=r'^[A-Za-z0-9._-]{3,40}$')
    name: str = Field(min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=160)
    department_id: int | None = None
    role_ids: list[int] = Field(min_length=1)
    is_external: bool = False
    expires_on: dt.date | None = None
    password: str | None = None
    reason: str = Field(min_length=1, max_length=500)


class UserPatch(BaseModel):
    version: int
    name: str | None = Field(default=None, min_length=1, max_length=120)
    email: str | None = None
    department_id: int | None = None
    role_ids: list[int] | None = None
    is_external: bool | None = None
    expires_on: dt.date | None = None
    active: bool | None = None
    unlock: bool = False
    reason: str = Field(min_length=1, max_length=500)


def _set_roles(ctx: Ctx, user: User, role_ids: list[int]) -> list[str]:
    roles = ctx.db.execute(select(Role).where(Role.id.in_(role_ids), Role.active.is_(True))).scalars().all()
    if len(roles) != len(set(role_ids)) or not roles:
        raise DomainError('invalid_role', 'At least one active role is required', field='role_ids')
    ctx.db.query(UserRole).filter(UserRole.user_id == user.id).delete()
    for role in roles:
        ctx.db.add(UserRole(user_id=user.id, role_id=role.id))
    return sorted(r.code for r in roles)


def _check_external(is_external: bool, expires_on: dt.date | None) -> None:
    if is_external and (expires_on is None or expires_on <= clock.today()):
        raise DomainError('expiry_required', 'External accounts need an expiry date after today', field='expires_on')


def _temp_password() -> str:
    return secrets.token_urlsafe(9) + str(secrets.randbelow(90) + 10)


@router.get('/core/users')
def list_users(q: str = '', department_id: int | None = None, active: bool | None = None, ctx: Ctx = Depends(need('system.admin'))):
    stmt = select(User).order_by(User.name)
    if q:
        stmt = stmt.where(or_(User.name.ilike(f'%{q}%'), User.login.ilike(f'%{q}%')))
    if department_id:
        stmt = stmt.where(User.department_id == department_id)
    if active is not None:
        stmt = stmt.where(User.active.is_(active))
    return {'items': [user_out(ctx.db, u) for u in ctx.db.execute(stmt).scalars()]}


@router.post('/core/users')
def create_user(body: UserIn, ctx: Ctx = Depends(need('system.admin'))):
    def run():
        if ctx.db.execute(select(User.id).where(func.lower(User.login) == body.login.lower())).first():
            raise Conflict('duplicate_login', 'Login already exists', field='login')
        _check_external(body.is_external, body.expires_on)
        password = body.password or _temp_password()
        check_password_policy(password)
        user = User(login=body.login, name=body.name.strip(), email=body.email, department_id=body.department_id, is_external=body.is_external,
                    expires_on=body.expires_on if body.is_external else None, password_hash=hash_password(password), must_change_password=True)
        ctx.db.add(user)
        ctx.db.flush()
        roles = _set_roles(ctx, user, body.role_ids)
        audit(ctx, 'CORE', 'user.create', f'Created account {user.login} with roles {", ".join(roles)}', category='authorization', entity='core.user', entity_id=user.id,
              detail={'roles': roles, 'reason': body.reason})
        out = user_out(ctx.db, user)
        if not body.password:
            out['temporary_password'] = password
        return out
    return ctx.idempotent(body.model_dump(exclude={'password'}), run)


@router.patch('/core/users/{user_id}')
def update_user(user_id: int, body: UserPatch, ctx: Ctx = Depends(need('system.admin'))):
    user = ctx.get(User, user_id, lock=True, entity='user')
    check_version(user, body.version)
    changes = body.model_dump(exclude_unset=True, exclude={'version', 'reason', 'role_ids', 'unlock'})
    for key, value in changes.items():
        setattr(user, key, value)
    _check_external(user.is_external, user.expires_on)
    if not user.is_external:
        user.expires_on = None
    detail = {'changes': {k: str(v) for k, v in changes.items()}, 'reason': body.reason}
    if body.role_ids is not None:
        if user.id == ctx.user.user_id and 'sysadmin' in ctx.user.roles:
            keep = ctx.db.execute(select(Role.id).where(Role.code == 'sysadmin')).scalar()
            if keep not in body.role_ids:
                raise DomainError('self_lockout', 'You cannot remove your own administrator role', field='role_ids')
        detail['roles'] = _set_roles(ctx, user, body.role_ids)
    if body.unlock:
        user.locked_until = None
        user.failed_logins = 0
    if body.active is False:
        ctx.db.query(AuthSession).filter(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)).update({'revoked_at': clock.now()})
    audit(ctx, 'CORE', 'user.update', f'Updated account {user.login}', category='authorization', entity='core.user', entity_id=user.id, detail=detail)
    return user_out(ctx.db, user)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@router.post('/core/users/{user_id}/reset-password')
def reset_password(user_id: int, body: ReasonIn, ctx: Ctx = Depends(need('system.admin'))):
    user = ctx.get(User, user_id, lock=True, entity='user')
    password = _temp_password()
    user.password_hash = hash_password(password)
    user.must_change_password = True
    user.version += 1
    ctx.db.query(AuthSession).filter(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)).update({'revoked_at': clock.now()})
    audit(ctx, 'CORE', 'user.reset_password', f'Reset password for {user.login}', category='security', entity='core.user', entity_id=user.id, detail={'reason': body.reason})
    return {'temporary_password': password}


# ---------- departments ----------

class DepartmentIn(BaseModel):
    code: str = Field(pattern=r'^[A-Za-z0-9._-]{2,40}$')
    name: str = Field(min_length=1, max_length=120)
    parent_id: int | None = None
    manager_user_id: int | None = None
    active: bool = True
    version: int | None = None


def dept_out(d: Department, counts: dict[int, int]) -> dict:
    return {'id': d.id, 'code': d.code, 'name': d.name, 'parent_id': d.parent_id, 'manager_user_id': d.manager_user_id, 'active': d.active, 'version': d.version,
            'members': counts.get(d.id, 0)}


@router.get('/core/departments')
def list_departments(ctx: Ctx = Depends(authed)):
    counts = dict(ctx.db.execute(select(User.department_id, func.count()).where(User.active.is_(True)).group_by(User.department_id)).all())
    return {'items': [dept_out(d, counts) for d in ctx.db.execute(select(Department).order_by(Department.code)).scalars()]}


@router.post('/core/departments')
def create_department(body: DepartmentIn, ctx: Ctx = Depends(need('system.admin'))):
    dept = Department(**body.model_dump(exclude={'version'}))
    ctx.db.add(dept)
    ctx.db.flush()
    audit(ctx, 'CORE', 'department.create', f'Created department {dept.code}', category='authorization', entity='core.department', entity_id=dept.id)
    return dept_out(dept, {})


@router.put('/core/departments/{dept_id}')
def update_department(dept_id: int, body: DepartmentIn, ctx: Ctx = Depends(need('system.admin'))):
    dept = ctx.get(Department, dept_id, lock=True, entity='department')
    check_version(dept, body.version)
    parent = body.parent_id
    while parent:
        if parent == dept.id:
            raise DomainError('department_cycle', 'A department cannot be placed under itself', field='parent_id')
        parent = ctx.db.get(Department, parent).parent_id if ctx.db.get(Department, parent) else None
    for key, value in body.model_dump(exclude={'version'}).items():
        setattr(dept, key, value)
    audit(ctx, 'CORE', 'department.update', f'Updated department {dept.code}', category='authorization', entity='core.department', entity_id=dept.id)
    return dept_out(dept, {})


# ---------- roles and permissions ----------

@router.get('/core/permissions')
def permissions(ctx: Ctx = Depends(need('system.admin'))):
    return {'items': [{'code': p.code, 'name': p.name, 'sensitive': p.sensitive, 'module': p.code.split('.')[0]} for p in registry.permissions.values()],
            'scopes': list(SCOPES)}


@router.get('/core/roles')
def list_roles(ctx: Ctx = Depends(need('system.admin'))):
    counts = dict(ctx.db.execute(select(UserRole.role_id, func.count()).group_by(UserRole.role_id)).all())
    return {'items': [role_out(r) | {'members': counts.get(r.id, 0)} for r in ctx.db.execute(select(Role).order_by(Role.id)).scalars()]}


class RoleIn(BaseModel):
    code: str | None = Field(default=None, pattern=r'^[a-z0-9_]{2,60}$')
    name: dict[str, str]
    scope: str = Field(pattern='^(own|department|all)$')
    permissions: list[str]
    active: bool = True
    version: int | None = None
    reason: str = Field(min_length=1, max_length=500)


def _validate_permissions(perms: list[str]) -> list[str]:
    unknown = [p for p in perms if p not in registry.permissions]
    if unknown:
        raise DomainError('unknown_permission', f'Unknown permissions: {", ".join(unknown)}', field='permissions')
    held = set(perms)
    for perm in held:
        module, _, action = perm.partition('.')
        if module not in ('field', 'data', 'attachment', 'system') and action != 'read' and f'{module}.read' not in held:
            raise DomainError('read_required', f'{perm} requires {module}.read', field='permissions')
    if held & {'field.cost', 'field.margin', 'field.quote', 'field.sales_price', 'field.payment', 'data.export'} and not any(p.endswith('.read') for p in held):
        raise DomainError('read_required', 'Sensitive field or export access requires at least one business read permission', field='permissions')
    return sorted(held)


@router.post('/core/roles')
def create_role(body: RoleIn, ctx: Ctx = Depends(need('system.admin'))):
    if not body.code:
        raise DomainError('code_required', 'Role code is required', field='code')
    role = Role(code=body.code, name=body.name, scope=body.scope, permissions=_validate_permissions(body.permissions), active=body.active)
    ctx.db.add(role)
    ctx.db.flush()
    audit(ctx, 'CORE', 'role.create', f'Created role {role.code}', category='authorization', entity='core.role', entity_id=role.id,
          detail={'permissions': role.permissions, 'scope': role.scope, 'reason': body.reason})
    return role_out(role)


@router.put('/core/roles/{role_id}')
def update_role(role_id: int, body: RoleIn, ctx: Ctx = Depends(need('system.admin'))):
    role = ctx.get(Role, role_id, lock=True, entity='role')
    check_version(role, body.version)
    perms = _validate_permissions(body.permissions)
    if role.code == 'sysadmin' and 'system.admin' not in perms:
        raise DomainError('self_lockout', 'The administrator role must keep system.admin', field='permissions')
    if role.code == 'sysadmin' and (set(perms) != set(registry.permissions) or body.scope != 'all'):
        raise DomainError('sysadmin_full_access', 'The system administrator must retain every enabled permission and full data scope', field='permissions')
    before = {'permissions': role.permissions, 'scope': role.scope}
    role.name, role.scope, role.permissions, role.active = body.name, body.scope, perms, body.active
    audit(ctx, 'CORE', 'role.update', f'Changed role {role.code}', category='authorization', entity='core.role', entity_id=role.id,
          detail={'before': before, 'after': {'permissions': perms, 'scope': role.scope}, 'reason': body.reason})
    return role_out(role)


# ---------- approvals ----------

def request_out(db, r: ApprovalRequest, user: Principal) -> dict:
    steps = db.execute(select(ApprovalStep, User.name).join(User, User.id == ApprovalStep.user_id).where(ApprovalStep.request_id == r.id).order_by(ApprovalStep.id)).all()
    handler = registry.approval_handlers.get(r.doc_type)
    requester = db.get(User, r.requester_id)
    levels = r.levels
    hidden_amount = bool(handler and handler.amount_permission and not user.has(handler.amount_permission))
    if hidden_amount:
        levels = [{k: v for k, v in level.items() if k != 'min_amount'} for level in levels]
    data = {'id': r.id, 'doc_type': r.doc_type, 'doc_type_name': handler.name if handler else None, 'route': handler.route.format(id=r.doc_id) if handler else None,
            'module': r.module, 'doc_id': r.doc_id, 'doc_number': r.doc_number, 'title': r.title, 'amount': r.amount, 'currency': r.currency,
            'requester': requester.name if requester else None, 'is_mine': r.requester_id == user.user_id, 'status': r.status, 'current_level': r.current_level,
            'levels': levels, 'allow_self_approve': r.allow_self_approve, 'created_at': r.created_at, 'decided_at': r.decided_at, 'version': r.version,
            'steps': [{'level': s.level, 'role_code': s.role_code, 'decision': s.decision, 'user': name, 'reason': s.reason, 'self_approved': s.self_approved, 'at': s.at}
                      for s, name in steps]}
    return mask(data, user, {'amount': handler.amount_permission}) if hidden_amount else data


@router.get('/core/approvals')
def list_approvals(box: str = Query('todo', pattern='^(todo|mine|done)$'), ctx: Ctx = Depends(authed)):
    user = ctx.user
    stmt = select(ApprovalRequest).order_by(ApprovalRequest.id.desc()).limit(200)
    if box == 'mine':
        stmt = stmt.where(ApprovalRequest.requester_id == user.user_id)
        rows = ctx.db.execute(stmt).scalars().all()
    elif box == 'done':
        decided = select(ApprovalStep.request_id).where(ApprovalStep.user_id == user.user_id)
        rows = ctx.db.execute(stmt.where(ApprovalRequest.id.in_(decided))).scalars().all()
    else:
        pending = ctx.db.execute(stmt.where(ApprovalRequest.status == 'pending')).scalars().all()
        rows = [r for r in pending if r.levels[r.current_level]['role_code'] in user.roles]
    return {'items': [request_out(ctx.db, r, user) for r in rows]}


@router.get('/core/approvals/{request_id}')
def get_approval(request_id: int, ctx: Ctx = Depends(authed)):
    r = ctx.get(ApprovalRequest, request_id, entity='approval_request')
    user = ctx.user
    involved = r.requester_id == user.user_id or any(lvl['role_code'] in user.roles for lvl in r.levels)
    if not involved:
        raise NotFound('approval_request', request_id)
    return request_out(ctx.db, r, user)


class DecisionIn(BaseModel):
    decision: str = Field(pattern='^(approved|rejected)$')
    reason: str | None = Field(default=None, max_length=1000)
    version: int


@router.post('/core/approvals/{request_id}/decide')
def decide(request_id: int, body: DecisionIn, ctx: Ctx = Depends(authed)):
    return ctx.idempotent(body.model_dump(), lambda: request_out(ctx.db, approvals.decide(ctx, request_id, body.decision, body.reason, body.version), ctx.user))


@router.get('/core/approval-policies')
def list_policies(ctx: Ctx = Depends(need('system.admin'))):
    policies = {p.doc_type: p for p in ctx.db.execute(select(ApprovalPolicy)).scalars()}
    items = []
    for doc_type, handler in registry.approval_handlers.items():
        p = policies.get(doc_type)
        items.append({'doc_type': doc_type, 'module': handler.module, 'name': handler.name, 'configured': p is not None, 'levels': p.levels if p else [],
                      'allow_self_approve': p.allow_self_approve if p else False, 'active': p.active if p else False, 'version': p.version if p else None})
    return {'items': items}


class LevelIn(BaseModel):
    min_amount: str = Field(pattern=r'^\d+(\.\d+)?$')
    role_code: str


class PolicyIn(BaseModel):
    levels: list[LevelIn]
    allow_self_approve: bool = False
    active: bool = True
    version: int | None = None
    reason: str = Field(min_length=1, max_length=500)


@router.put('/core/approval-policies/{doc_type}')
def save_policy(doc_type: str, body: PolicyIn, ctx: Ctx = Depends(need('system.admin'))):
    handler = registry.approval_handlers.get(doc_type)
    if handler is None:
        raise NotFound('approval_doc_type', doc_type)
    codes = set(ctx.db.execute(select(Role.code).where(Role.active.is_(True))).scalars())
    for i, level in enumerate(body.levels):
        if level.role_code not in codes:
            raise DomainError('invalid_role', f'Unknown role {level.role_code}', field=f'levels.{i}.role_code')
    policy = ctx.db.execute(select(ApprovalPolicy).where(ApprovalPolicy.doc_type == doc_type).with_for_update()).scalar_one_or_none()
    levels = [lvl.model_dump() for lvl in body.levels]
    if policy is None:
        policy = ApprovalPolicy(doc_type=doc_type, name=handler.name, levels=levels, allow_self_approve=body.allow_self_approve, active=body.active)
        ctx.db.add(policy)
    else:
        check_version(policy, body.version)
        policy.levels, policy.allow_self_approve, policy.active = levels, body.allow_self_approve, body.active
    audit(ctx, 'CORE', 'approval_policy.update', f'Approval policy {doc_type} saved', category='authorization', entity='core.approval_policy', entity_id=doc_type,
          detail={'levels': levels, 'allow_self_approve': body.allow_self_approve, 'active': body.active, 'reason': body.reason})
    ctx.db.flush()
    return {'doc_type': doc_type, 'levels': policy.levels, 'allow_self_approve': policy.allow_self_approve, 'active': policy.active, 'version': policy.version}


# ---------- audit ----------

@router.get('/core/audit')
def list_audit(category: str | None = None, module: str | None = None, q: str = '', limit: int = Query(100, le=500), offset: int = 0, ctx: Ctx = Depends(need('system.audit'))):
    stmt = select(Audit)
    if category:
        stmt = stmt.where(Audit.category == category)
    if module:
        stmt = stmt.where(Audit.module == module)
    if q:
        stmt = stmt.where(or_(Audit.summary.ilike(f'%{q}%'), Audit.login.ilike(f'%{q}%'), Audit.entity_id == q))
    total = ctx.db.execute(select(func.count()).select_from(stmt.subquery())).scalar()
    rows = ctx.db.execute(stmt.order_by(Audit.id.desc()).limit(limit).offset(offset)).scalars()
    return {'total': total, 'items': [{'id': a.id, 'at': a.at, 'login': a.login, 'module': a.module, 'action': a.action, 'category': a.category, 'entity': a.entity,
                                       'entity_id': a.entity_id, 'summary': a.summary, 'detail': a.detail} for a in rows]}


# ---------- attachments ----------

def _owner_check(ctx: Ctx, owner_type: str, owner_id: int, write: bool) -> str:
    check = registry.attachment_owners.get(owner_type)
    if check is None:
        raise DomainError('attachment_owner_unknown', f'Attachments are not supported for {owner_type}', field='owner_type')
    check(ctx, owner_id, write)
    return owner_type.split('.')[0].upper()


def attachment_out(a: Attachment) -> dict:
    return {'id': a.id, 'owner_type': a.owner_type, 'owner_id': a.owner_id, 'filename': a.filename, 'content_type': a.content_type, 'size': a.size,
            'sha256': a.sha256, 'created_at': a.created_at}


def _storage() -> Path:
    path = get_settings().data_dir / 'attachments'
    path.mkdir(parents=True, exist_ok=True)
    return path


@router.get('/core/attachments')
def list_attachments(owner_type: str, owner_id: int, ctx: Ctx = Depends(authed)):
    _owner_check(ctx, owner_type, owner_id, False)
    rows = ctx.db.execute(select(Attachment).where(Attachment.owner_type == owner_type, Attachment.owner_id == owner_id, Attachment.deleted_at.is_(None))
                          .order_by(Attachment.id)).scalars()
    return {'items': [attachment_out(a) for a in rows], 'can_download': ctx.user.has('attachment.download')}


@router.post('/core/attachments')
def upload_attachment(owner_type: str = Form(...), owner_id: int = Form(...), file: UploadFile = File(...), ctx: Ctx = Depends(authed)):
    module = _owner_check(ctx, owner_type, owner_id, True)
    name = os.path.basename(file.filename or 'file').strip()[:200] or 'file'
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_TYPES:
        raise DomainError('file_type', f'File type {ext or "(none)"} is not allowed', field='file')
    limit = get_settings().max_upload_mb * 1024 * 1024
    key = uuid.uuid4().hex
    target = _storage() / key
    digest, size = hashlib.sha256(), 0
    with target.open('wb') as out:
        while chunk := file.file.read(1024 * 1024):
            size += len(chunk)
            if size > limit:
                out.close()
                target.unlink(missing_ok=True)
                raise DomainError('file_too_large', f'File exceeds {get_settings().max_upload_mb} MB', field='file', status=413)
            digest.update(chunk)
            out.write(chunk)
    row = Attachment(owner_module=module, owner_type=owner_type, owner_id=owner_id, filename=name, content_type=ALLOWED_TYPES[ext], size=size,
                     sha256=digest.hexdigest(), storage_key=key, uploaded_by=ctx.user.user_id)
    ctx.db.add(row)
    ctx.db.flush()
    audit(ctx, module, 'attachment.upload', f'Uploaded {name}', entity=owner_type, entity_id=owner_id, detail={'attachment_id': row.id, 'size': size})
    return attachment_out(row)


@router.get('/core/attachments/{attachment_id}/download')
def download_attachment(attachment_id: int, ctx: Ctx = Depends(need('attachment.download'))):
    row = ctx.get(Attachment, attachment_id, entity='attachment')
    if row.deleted_at:
        raise NotFound('attachment', attachment_id)
    _owner_check(ctx, row.owner_type, row.owner_id, False)
    audit(ctx, row.owner_module, 'attachment.download', f'Downloaded {row.filename}', category='export', entity=row.owner_type, entity_id=row.owner_id)
    ctx.db.commit()
    return FileResponse(_storage() / row.storage_key, media_type=row.content_type, filename=row.filename, headers={'X-Content-Type-Options': 'nosniff'})


@router.delete('/core/attachments/{attachment_id}')
def delete_attachment(attachment_id: int, ctx: Ctx = Depends(authed)):
    row = ctx.get(Attachment, attachment_id, lock=True, entity='attachment')
    _owner_check(ctx, row.owner_type, row.owner_id, True)
    row.deleted_at = clock.now()
    audit(ctx, row.owner_module, 'attachment.delete', f'Removed {row.filename} from the document (file retained)', entity=row.owner_type, entity_id=row.owner_id)
    return {'ok': True}


# ---------- settings, modules, operations ----------

@router.get('/core/settings')
def get_settings_api(ctx: Ctx = Depends(need('system.admin'))):
    return {'values': all_settings(ctx), 'keys': list(DEFAULT_SETTINGS)}


class SettingsIn(BaseModel):
    values: dict[str, str | int | float | bool | None]
    reason: str = Field(min_length=1, max_length=500)


@router.put('/core/settings')
def save_settings(body: SettingsIn, ctx: Ctx = Depends(need('system.admin'))):
    unknown = [k for k in body.values if k not in DEFAULT_SETTINGS]
    if unknown:
        raise DomainError('unknown_setting', f'Unknown settings: {", ".join(unknown)}', field='values')
    if 'company.default_language' in body.values and body.values['company.default_language'] not in ('zh', 'en', 'th'):
        raise DomainError('invalid_setting', 'Language must be zh, en or th', field='company.default_language')
    if 'company.base_currency' in body.values:
        posted = ctx.db.execute(select(func.count()).select_from(Event)).scalar()
        if posted and body.values['company.base_currency'] != all_settings(ctx)['company.base_currency']:
            raise DomainError('currency_locked', 'Base currency cannot change after business documents exist', field='company.base_currency')
    if 'settle.price_tolerance_pct' in body.values:
        try:
            tolerance = Decimal(str(body.values['settle.price_tolerance_pct']))
        except InvalidOperation:
            raise DomainError('invalid_setting', 'Price tolerance must be a finite percentage from 0 to 100', field='settle.price_tolerance_pct')
        if not tolerance.is_finite() or not 0 <= tolerance <= 100:
            raise DomainError('invalid_setting', 'Price tolerance must be a finite percentage from 0 to 100', field='settle.price_tolerance_pct')
        body.values['settle.price_tolerance_pct'] = str(tolerance)
    for key, value in body.values.items():
        row = ctx.db.get(Setting, key)
        if row:
            row.value, row.updated_at, row.updated_by = value, clock.now(), ctx.user.user_id
        else:
            ctx.db.add(Setting(key=key, value=value, updated_by=ctx.user.user_id))
    audit(ctx, 'CORE', 'settings.update', 'Company settings changed', category='configuration', detail={'values': body.values, 'reason': body.reason})
    return {'values': {**all_settings(ctx), **body.values}}


@router.get('/core/modules')
def list_modules(ctx: Ctx = Depends(need('system.admin'))):
    installed = {m.id: m for m in ctx.db.execute(select(Module)).scalars()}
    return {'items': [{'id': m.id, 'version': m.version, 'name': m.name, 'description': m.description, 'requires': m.requires, 'required': m.required,
                       'contract_version': m.contract_version, 'state': installed[m.id].state if m.id in installed else 'missing',
                       'installed_at': installed[m.id].installed_at if m.id in installed else None, 'permissions': [p.code for p in m.permissions],
                       'apps': [a.id for a in m.apps], 'dependents': [o.id for o in registry.modules if m.id in o.requires]} for m in registry.modules]}


@router.get('/core/ops/health')
def ops_health(ctx: Ctx = Depends(need('system.ops'))):
    counts = dict(ctx.db.execute(select(Event.status, func.count()).group_by(Event.status)).all())
    failed = ctx.db.execute(select(Event).where(Event.status.in_(('failed', 'pending')), Event.attempts > 0).order_by(Event.id.desc()).limit(50)).scalars()
    backup_file = get_settings().data_dir / 'backup-status.json'
    import json
    backup = json.loads(backup_file.read_text()) if backup_file.exists() else {'status': 'not_configured'}
    db_version = ctx.db.execute(select(func.version())).scalar()
    return {'database': {'ok': True, 'version': db_version.split(',')[0]}, 'events': counts, 'backup': backup, 'time': clock.now(),
            'problems': [{'id': e.id, 'type': e.type, 'status': e.status, 'attempts': e.attempts, 'last_error': e.last_error, 'created_at': e.created_at} for e in failed],
            'modules': [{'id': m.id, 'version': m.version} for m in registry.modules]}


@router.post('/core/ops/events/{event_id}/replay')
def replay_event(event_id: int, body: ReasonIn, ctx: Ctx = Depends(need('system.ops'))):
    event = ctx.get(Event, event_id, lock=True, entity='event')
    if event.status == 'done':
        raise DomainError('event_done', 'Event already processed')
    event.status, event.attempts, event.next_attempt_at = 'pending', 0, clock.now()
    ctx.emitted.append(event.id)
    audit(ctx, 'CORE', 'event.replay', f'Replayed event {event.id}', category='operation', entity='core.event', entity_id=event.id, detail={'reason': body.reason})
    return {'ok': True}


@router.get('/health')
def health():
    return {'status': 'ok'}
