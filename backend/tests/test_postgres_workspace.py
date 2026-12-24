import os
from concurrent.futures import ThreadPoolExecutor
import time
import uuid

import pytest
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.engine import make_url

from workspace.jobs import RunContext, append_event, claim_next
from workspace.store import Case, Database, Report, Run, RunEvent, User


@pytest.mark.skipif(not os.getenv("TL_WORKSPACE_DB_TEST_URL"), reason="PostgreSQL test DSN is not configured")
def test_postgres_concurrent_claim_recovery_and_publication():
    url = make_url(os.environ["TL_WORKSPACE_DB_TEST_URL"])
    schema = "truthlens_test_" + uuid.uuid4().hex
    service = create_engine(url)
    with service.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    scoped = url.update_query_dict({"options": f"-csearch_path={schema}"})
    try:
        db = Database(scoped.render_as_string(hide_password=False))
        db.initialize()
        with db.session() as session:
            person = User(email="postgres-validator@example.org", name="Test")
            session.add(person)
            session.flush()
            case = Case(owner_id=person.id, title="Durability fixture")
            session.add(case)
            session.flush()
            run = Run(case_id=case.id, author_id=person.id, kind="claim",
                      payload={"label":"Test","values":["A source-backed test claim."], "web":False},
                      request_key="pg-verification-001")
            session.add(run)
            session.flush()
            append_event(session, run, "queued", "queue", "Queued")
            run_id = run.id

        with ThreadPoolExecutor(max_workers=2) as pool:
            candidates = list(pool.map(lambda index: claim_next(db, f"worker-{index}"), range(2)))
        claimed = [result for result in candidates if result]
        assert len(claimed) == 1, claimed
        before = claimed[0]
        with db.session() as session:
            session.execute(update(Run).where(Run.id == run_id).values(lease_until=time.time() - 1))
        after = claim_next(db, "recovered-worker")
        assert after and after.id == run_id and after.attempt == 2
        RunContext(db, before, before.lease_owner).complete({"summary": "Stale result"})
        RunContext(db, after, "recovered-worker").complete({"summary": "Final result"})
        with db.session() as session:
            assert session.get(Run, run_id).state == "completed"
            assert session.get(Report, run_id).data["summary"] == "Final result"
            events = session.scalars(select(RunEvent).where(RunEvent.run_id == run_id).order_by(RunEvent.seq)).all()
            assert [row.kind for row in events] == ["queued", "started", "worker_recovered", "completed"]
            assert [row.seq for row in events] == [1, 2, 3, 4]
        db.engine.dispose()
    finally:
        with service.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        service.dispose()
