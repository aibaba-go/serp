import datetime as dt
from decimal import Decimal

from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, Timestamps, Versioned

Json = JSON().with_variant(JSONB(), 'postgresql')


def now_col():
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Module(Base):
    __tablename__ = 'core_module'
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    version: Mapped[str] = mapped_column(String(20))
    state: Mapped[str] = mapped_column(String(20), default='installed')
    installed_at: Mapped[dt.datetime] = now_col()
    updated_at: Mapped[dt.datetime] = now_col()


class Migration(Base):
    __tablename__ = 'core_migration'
    __table_args__ = (UniqueConstraint('module', 'name'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    module: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(120))
    applied_at: Mapped[dt.datetime] = now_col()


class Department(Base, Timestamps, Versioned):
    __tablename__ = 'core_department'
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey('core_department.id'))
    manager_user_id: Mapped[int | None] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class User(Base, Timestamps, Versioned):
    __tablename__ = 'core_user'
    id: Mapped[int] = mapped_column(primary_key=True)
    login: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(160))
    password_hash: Mapped[str] = mapped_column(String(300))
    department_id: Mapped[int | None] = mapped_column(ForeignKey('core_department.id'))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_external: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_on: Mapped[dt.date | None] = mapped_column(Date)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    language: Mapped[str] = mapped_column(String(5), default='zh')
    theme: Mapped[str] = mapped_column(String(10), default='light')


class Role(Base, Timestamps, Versioned):
    __tablename__ = 'core_role'
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[dict] = mapped_column(Json)
    scope: Mapped[str] = mapped_column(String(20), default='own')
    permissions: Mapped[list] = mapped_column(Json, default=list)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class UserRole(Base):
    __tablename__ = 'core_user_role'
    user_id: Mapped[int] = mapped_column(ForeignKey('core_user.id', ondelete='CASCADE'), primary_key=True)
    role_id: Mapped[int] = mapped_column(ForeignKey('core_role.id'), primary_key=True)


class AuthSession(Base):
    __tablename__ = 'core_session'
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('core_user.id', ondelete='CASCADE'), index=True)
    created_at: Mapped[dt.datetime] = now_col()
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))


class Idempotency(Base):
    __tablename__ = 'core_idempotency'
    __table_args__ = (UniqueConstraint('user_id', 'key'),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer)
    key: Mapped[str] = mapped_column(String(100))
    request_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict | None] = mapped_column(Json)
    created_at: Mapped[dt.datetime] = now_col()


class Sequence(Base):
    __tablename__ = 'core_sequence'
    code: Mapped[str] = mapped_column(String(60), primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    prefix: Mapped[str] = mapped_column(String(20))
    next_value: Mapped[int] = mapped_column(Integer, default=1)


class Audit(Base):
    __tablename__ = 'core_audit'
    __table_args__ = (Index('ix_core_audit_entity', 'entity', 'entity_id'),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    at: Mapped[dt.datetime] = now_col()
    user_id: Mapped[int | None] = mapped_column(Integer, index=True)
    login: Mapped[str | None] = mapped_column(String(60))
    module: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(20), default='operation')
    entity: Mapped[str | None] = mapped_column(String(80))
    entity_id: Mapped[str | None] = mapped_column(String(60))
    summary: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict | None] = mapped_column(Json)


class Event(Base):
    __tablename__ = 'core_event'
    __table_args__ = (Index('ix_core_event_pending', 'status', 'next_attempt_at'),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    type: Mapped[str] = mapped_column(String(80))
    module: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(Json)
    dedupe_key: Mapped[str | None] = mapped_column(String(160), unique=True)
    status: Mapped[str] = mapped_column(String(20), default='pending')
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[dt.datetime] = now_col()
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = now_col()
    processed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class EventConsumption(Base):
    __tablename__ = 'core_event_consumption'
    consumer: Mapped[str] = mapped_column(String(120), primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey('core_event.id'), primary_key=True)
    at: Mapped[dt.datetime] = now_col()


class ApprovalPolicy(Base, Timestamps, Versioned):
    __tablename__ = 'core_approval_policy'
    id: Mapped[int] = mapped_column(primary_key=True)
    doc_type: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[dict] = mapped_column(Json)
    levels: Mapped[list] = mapped_column(Json, default=list)
    allow_self_approve: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class ApprovalRequest(Base, Versioned):
    __tablename__ = 'core_approval_request'
    __table_args__ = (Index('uq_core_approval_pending', 'doc_type', 'doc_id', unique=True, postgresql_where=text("status = 'pending'")),)
    id: Mapped[int] = mapped_column(primary_key=True)
    doc_type: Mapped[str] = mapped_column(String(80))
    module: Mapped[str] = mapped_column(String(40))
    doc_id: Mapped[int] = mapped_column(Integer)
    doc_number: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(240))
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 2), default=0)
    currency: Mapped[str | None] = mapped_column(String(3))
    requester_id: Mapped[int] = mapped_column(Integer)
    department_id: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default='pending')
    current_level: Mapped[int] = mapped_column(Integer, default=0)
    levels: Mapped[list] = mapped_column(Json, default=list)
    allow_self_approve: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = now_col()
    decided_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class ApprovalStep(Base):
    __tablename__ = 'core_approval_step'
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey('core_approval_request.id'), index=True)
    level: Mapped[int] = mapped_column(Integer)
    role_code: Mapped[str] = mapped_column(String(60))
    decision: Mapped[str] = mapped_column(String(20))
    user_id: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(Text)
    self_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    at: Mapped[dt.datetime] = now_col()


class Attachment(Base):
    __tablename__ = 'core_attachment'
    __table_args__ = (Index('ix_core_attachment_owner', 'owner_type', 'owner_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_module: Mapped[str] = mapped_column(String(40))
    owner_type: Mapped[str] = mapped_column(String(80))
    owner_id: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(120))
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(200))
    uploaded_by: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[dt.datetime] = now_col()
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class Setting(Base):
    __tablename__ = 'core_setting'
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(Json)
    updated_at: Mapped[dt.datetime] = now_col()
    updated_by: Mapped[int | None] = mapped_column(Integer)
