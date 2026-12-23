from sqlalchemy import CheckConstraint, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...kernel.db import Base, Timestamps, Versioned
from ...kernel.models import Json


class Source(Base, Timestamps, Versioned):
    __tablename__ = 'con_source'
    __table_args__ = (UniqueConstraint('source_system', 'source_org_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    source_system: Mapped[str] = mapped_column(String(100))
    source_org_id: Mapped[str] = mapped_column(String(100))
    paused: Mapped[bool] = mapped_column(default=False)
    reason: Mapped[str] = mapped_column(Text)
    owner_id: Mapped[int] = mapped_column()
    department_id: Mapped[int | None] = mapped_column()


class Head(Base, Timestamps):
    __tablename__ = 'con_head'
    __table_args__ = (UniqueConstraint('source_id', 'source_document_id'),
        CheckConstraint('latest_sequence >= 0', name='sequence_valid'))
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey('con_source.id'))
    source_document_id: Mapped[str] = mapped_column(String(200))
    latest_sequence: Mapped[int] = mapped_column(default=0)


class Inbox(Base, Timestamps, Versioned):
    __tablename__ = 'con_inbox'
    __table_args__ = (UniqueConstraint('head_id', 'source_revision'), UniqueConstraint('head_id', 'document_sequence'),
        CheckConstraint('document_sequence > 0', name='sequence_valid'))
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey('con_source.id'), index=True)
    head_id: Mapped[int] = mapped_column(ForeignKey('con_head.id'))
    source_system: Mapped[str] = mapped_column(String(100))
    source_org_id: Mapped[str] = mapped_column(String(100))
    source_document_id: Mapped[str] = mapped_column(String(200))
    source_revision: Mapped[str] = mapped_column(String(100))
    document_sequence: Mapped[int] = mapped_column()
    document_type: Mapped[str] = mapped_column(String(60))
    event_type: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict] = mapped_column(Json)
    payload_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20))
    mapping: Mapped[dict | None] = mapped_column(Json)
    mapped_document: Mapped[dict | None] = mapped_column(Json)
    validation_errors: Mapped[list] = mapped_column(Json, default=list)
    target: Mapped[str | None] = mapped_column(String(20))
    target_id: Mapped[int | None] = mapped_column()
    target_route: Mapped[str | None] = mapped_column(String(200))
    reason: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[int] = mapped_column()
    department_id: Mapped[int | None] = mapped_column()


class ContentConflict(Base, Timestamps):
    __tablename__ = 'con_conflict'
    __table_args__ = (UniqueConstraint('inbox_id', 'payload_hash', 'kind'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    inbox_id: Mapped[int] = mapped_column(ForeignKey('con_inbox.id'), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    payload_hash: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(Json)
    user_id: Mapped[int] = mapped_column()
