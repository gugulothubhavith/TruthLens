from __future__ import annotations

import time
import uuid
from contextlib import contextmanager

from sqlalchemy import (
    JSON, Boolean, Float, ForeignKey, Index, Integer, LargeBinary, String,
    Text, UniqueConstraint, create_engine, event, text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def uid() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "tl_users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class PasswordCredential(Base):
    __tablename__ = "tl_password_credentials"
    user_id: Mapped[str] = mapped_column(ForeignKey("tl_users.id", ondelete="CASCADE"), primary_key=True)
    encoded: Mapped[str] = mapped_column(String(255))


class Challenge(Base):
    __tablename__ = "tl_challenges"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("tl_users.id"), index=True)
    expires_at: Mapped[float] = mapped_column(Float, index=True)
    consumed_at: Mapped[float | None] = mapped_column(Float, nullable=True)


class SessionToken(Base):
    __tablename__ = "tl_sessions"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("tl_users.id"), index=True)
    expires_at: Mapped[float] = mapped_column(Float, index=True)


class SessionDetails(Base):
    __tablename__ = "tl_session_details"
    token_digest: Mapped[str] = mapped_column(ForeignKey("tl_sessions.digest", ondelete="CASCADE"), primary_key=True)
    id: Mapped[str] = mapped_column(String(32), unique=True, default=uid)
    browser: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class PasswordAuthorization(Base):
    __tablename__ = "tl_password_authorizations"
    session_digest: Mapped[str] = mapped_column(ForeignKey("tl_sessions.digest", ondelete="CASCADE"), primary_key=True)
    expires_at: Mapped[float] = mapped_column(Float)


class LegalAcceptance(Base):
    __tablename__ = "tl_legal_acceptance"
    user_id: Mapped[str] = mapped_column(ForeignKey("tl_users.id"), primary_key=True)
    terms_version: Mapped[str] = mapped_column(String(20), primary_key=True)
    privacy_version: Mapped[str] = mapped_column(String(20), primary_key=True)
    accepted_at: Mapped[float] = mapped_column(Float, default=time.time)


class AccessRequest(Base):
    __tablename__ = "tl_access_requests"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    state: Mapped[str] = mapped_column(String(18), default="pending", index=True)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    decided_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(ForeignKey("tl_users.id"), nullable=True)


class WorkspacePolicy(Base):
    __tablename__ = "tl_workspace_policy"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nvidia: Mapped[bool] = mapped_column(Boolean, default=False)
    cloud_media: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[float] = mapped_column(Float, default=time.time)


class Case(Base):
    __tablename__ = "tl_cases"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("tl_users.id"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    notes: Mapped[str] = mapped_column(Text, default="")
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    updated_at: Mapped[float] = mapped_column(Float, default=time.time)


class CaseMember(Base):
    __tablename__ = "tl_case_members"
    case_id: Mapped[str] = mapped_column(ForeignKey("tl_cases.id"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("tl_users.id"), primary_key=True, index=True)
    added_at: Mapped[float] = mapped_column(Float, default=time.time)


class CaseActivity(Base):
    __tablename__ = "tl_case_activity"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    case_id: Mapped[str] = mapped_column(ForeignKey("tl_cases.id"), index=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("tl_users.id"))
    action: Mapped[str] = mapped_column(String(48))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class Attachment(Base):
    __tablename__ = "tl_attachments"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    case_id: Mapped[str] = mapped_column(ForeignKey("tl_cases.id"), index=True)
    name: Mapped[str] = mapped_column(String(180))
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class Run(Base):
    __tablename__ = "tl_runs"
    __table_args__ = (
        UniqueConstraint("case_id", "request_key"),
        Index("tl_run_queue", "state", "lease_until", "created_at"),
    )
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    case_id: Mapped[str] = mapped_column(ForeignKey("tl_cases.id"), index=True)
    author_id: Mapped[str] = mapped_column(ForeignKey("tl_users.id"))
    kind: Mapped[str] = mapped_column(String(24))
    request_key: Mapped[str] = mapped_column(String(80))
    payload: Mapped[dict] = mapped_column(JSON)
    state: Mapped[str] = mapped_column(String(24), default="queued")
    stage: Mapped[str] = mapped_column(String(32), default="queue")
    cursor: Mapped[int] = mapped_column(Integer, default=0)
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    lease_owner: Mapped[str | None] = mapped_column(String(32), nullable=True)
    lease_until: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)
    started_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    finished_at: Mapped[float | None] = mapped_column(Float, nullable=True)


class RunEvent(Base):
    __tablename__ = "tl_run_events"
    run_id: Mapped[str] = mapped_column(ForeignKey("tl_runs.id"), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[float] = mapped_column(Float, default=time.time)
    kind: Mapped[str] = mapped_column(String(40))
    stage: Mapped[str] = mapped_column(String(32))
    message: Mapped[str] = mapped_column(String(360))
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class Report(Base):
    __tablename__ = "tl_reports"
    run_id: Mapped[str] = mapped_column(ForeignKey("tl_runs.id"), primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("tl_cases.id"), index=True)
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    data: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[float] = mapped_column(Float, default=time.time)


class RunMaterial(Base):
    __tablename__ = "tl_run_materials"
    run_id: Mapped[str] = mapped_column(ForeignKey("tl_runs.id"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)


class WorkerHeartbeat(Base):
    __tablename__ = "tl_workers"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    checked_at: Mapped[float] = mapped_column(Float)


class Database:
    def __init__(self, url: str):
        self.sqlite = url.startswith("sqlite")
        self.engine = create_engine(
            url, pool_pre_ping=True, hide_parameters=True,
            connect_args={"check_same_thread": False, "timeout": 12} if self.sqlite else {},
        )
        if self.sqlite:
            event.listen(self.engine, "connect", self.configure_sqlite)
        self.factory = sessionmaker(self.engine, expire_on_commit=False, autoflush=True)

    @staticmethod
    def configure_sqlite(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.close()

    def initialize(self):
        if self.sqlite:
            with self.engine.connect() as connection:
                connection.exec_driver_sql("PRAGMA journal_mode=WAL")
        with self.engine.begin() as connection:
            if not self.sqlite:
                connection.execute(text("SELECT pg_advisory_xact_lock(:schema_lock)"), {"schema_lock": 824130181})
            Base.metadata.create_all(connection)

    @contextmanager
    def session(self):
        with self.factory.begin() as session:
            yield session
