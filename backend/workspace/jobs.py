from __future__ import annotations

import time
from typing import Any

from sqlalchemy import and_, or_, select, update

from .store import Attachment, Case, Database, Report, Run, RunEvent, WorkerHeartbeat, uid

TERMINAL = {"completed", "failed", "canceled"}
LEASE_SECONDS = 45
MAX_ATTEMPTS = 3


class RunStopped(Exception):
    """The run was canceled or now belongs to another worker."""


class InvestigationError(Exception):
    """A failure with a message suitable for the case timeline."""


def describe_event(event: RunEvent) -> dict:
    return {
        "seq": event.seq, "at": event.at, "type": event.kind, "stage": event.stage,
        "message": event.message, "details": event.details,
    }


def describe_run(run: Run) -> dict:
    return {
        "id": run.id, "case_id": run.case_id, "author_id": run.author_id, "kind": run.kind, "state": run.state,
        "stage": run.stage, "cursor": run.cursor, "attempt": run.attempt,
        "created_at": run.created_at, "started_at": run.started_at, "finished_at": run.finished_at,
        "label": run.payload.get("label", ""),
    }


def append_event(session, run: Run, kind: str, stage: str, message: str, details: dict | None = None):
    run.cursor += 1
    run.stage = stage
    session.add(RunEvent(
        run_id=run.id, seq=run.cursor, kind=kind, stage=stage,
        message=message[:360], details=details or {},
    ))


def lock_run(session, run_id: str) -> Run | None:
    return session.scalar(
        update(Run).where(Run.id == run_id).values(cursor=Run.cursor)
        .returning(Run).execution_options(populate_existing=True)
    )


def finish(session, run: Run, state: str, message: str, report: dict | None = None):
    if run.state in TERMINAL:
        return
    if run.state == "cancelling":
        state, message, report = "canceled", "Investigation canceled.", None
    if report is not None:
        session.add(Report(run_id=run.id, case_id=run.case_id, data=report))
    run.state = state
    run.finished_at = time.time()
    run.lease_owner = None
    run.lease_until = None
    append_event(session, run, state, "report" if report is not None else run.stage, message, {"state": state})
    session.execute(update(Case).where(Case.id == run.case_id).values(updated_at=run.finished_at))


def claim_next(db: Database, worker_id: str) -> Run | None:
    now = time.time()
    eligible = or_(Run.state == "queued", and_(Run.state.in_(("running", "cancelling")), Run.lease_until < now))
    with db.session() as session:
        candidate = select(Run.id).where(eligible).order_by(Run.created_at, Run.id).limit(1)
        if not db.sqlite:
            candidate = candidate.with_for_update(skip_locked=True)
        run = session.scalar(
            update(Run).where(Run.id == candidate.scalar_subquery(), eligible)
            .values(lease_owner=worker_id, lease_until=now + LEASE_SECONDS).returning(Run)
        )
        if not run:
            return None
        if run.state == "cancelling":
            finish(session, run, "canceled", "Investigation canceled.")
            return None
        if run.attempt >= MAX_ATTEMPTS:
            finish(session, run, "failed", "The worker could not recover this investigation. Start a new run to retry.")
            return None
        run.attempt += 1
        run.state = "running"
        run.started_at = run.started_at or now
        recovered = run.attempt > 1
        append_event(
            session, run, "worker_recovered" if recovered else "started", "input",
            "Recovered the run after a worker restart." if recovered else "Investigation started.",
            {"attempt": run.attempt},
        )
        return run


def renew_lease(db: Database, worker_id: str, run_id: str) -> bool:
    with db.session() as session:
        result = session.execute(
            update(Run).where(Run.id == run_id, Run.lease_owner == worker_id,
                              Run.state.in_(("running", "cancelling")))
            .values(lease_until=time.time() + LEASE_SECONDS)
        )
        return result.rowcount == 1


def heartbeat(db: Database, worker_id: str):
    with db.session() as session:
        entry = session.get(WorkerHeartbeat, worker_id)
        if entry:
            entry.checked_at = time.time()
        else:
            session.add(WorkerHeartbeat(id=worker_id, checked_at=time.time()))


class RunContext:
    def __init__(self, db: Database, run: Run, worker_id: str):
        self.db, self.run, self.worker_id = db, run, worker_id
        self._derived: list[Attachment] = []

    def check(self):
        with self.db.session() as session:
            run = session.get(Run, self.run.id)
            self._check_ownership(run)

    def _check_ownership(self, run: Run | None):
        if not run or run.lease_owner != self.worker_id or run.state != "running":
            raise RunStopped()

    def emit(self, stage: str, kind: str, message: str, **details: Any):
        with self.db.session() as session:
            run = lock_run(session, self.run.id)
            self._check_ownership(run)
            append_event(session, run, kind, stage, message, details)

    def stage_attachment(self, name: str, content_type: str, data: bytes) -> str:
        self.check()
        attachment_id = uid()
        self._derived.append(Attachment(
            id=attachment_id, case_id=self.run.case_id, name=name, content_type=content_type,
            size=len(data), data=data,
        ))
        return attachment_id

    def complete(self, result: dict | None, error: str | None = None):
        with self.db.session() as session:
            run = lock_run(session, self.run.id)
            if not run or run.lease_owner != self.worker_id:
                return
            if run.state == "cancelling":
                finish(session, run, "canceled", "Investigation canceled.")
            elif result is not None:
                session.add_all(self._derived)
                finish(session, run, "completed", "Evidence report is ready.", result)
            else:
                finish(session, run, "failed", error or "The investigation failed. Try starting a new run.")
