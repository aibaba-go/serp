import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Callable

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .errors import Conflict, DomainError, Forbidden, NotFound, Unauthenticated

SCOPE_RANK = {'own': 1, 'department': 2, 'all': 3}


@dataclass
class Principal:
    user_id: int
    login: str
    name: str
    department_id: int | None
    roles: list[str]
    perms: dict[str, str]
    language: str = 'zh'
    theme: str = 'light'
    must_change_password: bool = False

    def has(self, perm: str) -> bool:
        return perm in self.perms

    def scope(self, perm: str) -> str | None:
        return self.perms.get(perm)


@dataclass
class Ctx:
    db: Session
    principal: Principal | None = None
    request: Request | None = None
    emitted: list[int] = field(default_factory=list)
    replayed: bool = False

    @property
    def user(self) -> Principal:
        if self.principal is None:
            raise Unauthenticated()
        return self.principal

    def require(self, *perms: str) -> Principal:
        user = self.user
        for perm in perms:
            if not user.has(perm):
                raise Forbidden(perm)
        return user

    def get(self, model, ident, *, lock: bool = False, entity: str | None = None):
        obj = self.db.get(model, ident, with_for_update=lock or None)
        if obj is None:
            raise NotFound(entity or model.__tablename__, ident)
        return obj

    def idempotent(self, payload: Any, fn: Callable[[], Any]) -> Any:
        key = self.request.headers.get('Idempotency-Key') if self.request else None
        if not key:
            return fn()
        if len(key) > 100:
            raise DomainError('invalid_idempotency_key', 'Idempotency-Key too long')
        body = json.dumps({'m': self.request.method, 'p': self.request.url.path, 'b': jsonable_encoder(payload)}, sort_keys=True, default=str)
        digest = hashlib.sha256(body.encode()).hexdigest()
        from .models import Idempotency
        stmt = insert(Idempotency).values(user_id=self.user.user_id, key=key, request_hash=digest).on_conflict_do_nothing().returning(Idempotency.id)
        new_id = self.db.execute(stmt).scalar()
        if new_id is None:
            row = self.db.execute(select(Idempotency).where(Idempotency.user_id == self.user.user_id, Idempotency.key == key)).scalar_one()
            if row.request_hash != digest:
                raise Conflict('idempotency_conflict', 'The same Idempotency-Key was used with different content')
            if row.response is None:
                raise Conflict('idempotency_in_progress', 'The original request is still in progress')
            self.replayed = True
            return row.response
        data = jsonable_encoder(fn())
        self.db.execute(update(Idempotency).where(Idempotency.id == new_id).values(response=data))
        return data


def check_version(obj, expected: int | None) -> None:
    if expected is not None and obj.version != expected:
        raise Conflict('version_conflict', 'The record was changed by someone else; reload and retry', details={'current_version': obj.version})
    obj.version += 1


def scoped(stmt, model, user: Principal, perm: str):
    scope = user.scope(perm)
    if scope is None:
        raise Forbidden(perm)
    if scope == 'all':
        return stmt
    if scope == 'department':
        return stmt.where(model.department_id == user.department_id) if user.department_id else stmt.where(model.owner_id == user.user_id)
    return stmt.where(model.owner_id == user.user_id)


def check_scope(obj, user: Principal, perm: str) -> None:
    scope = user.scope(perm)
    if scope is None:
        raise Forbidden(perm)
    if scope == 'all':
        return
    if scope == 'department' and user.department_id and obj.department_id == user.department_id:
        return
    if obj.owner_id == user.user_id:
        return
    raise NotFound(obj.__tablename__, obj.id)


def mask(data: dict, user: Principal, rules: dict[str, str]) -> dict:
    hidden = [name for name, perm in rules.items() if name in data and not user.has(perm)]
    for name in hidden:
        data[name] = None
    if hidden:
        data['masked'] = sorted(set(data.get('masked', []) + hidden))
    return data
