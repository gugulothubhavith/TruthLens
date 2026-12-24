from __future__ import annotations

import asyncio
import logging
import signal
import sys
import time
from contextlib import suppress
from uuid import uuid4
from sqlalchemy import func, select

from .config import Settings
from .jobs import InvestigationError, RunContext, RunStopped, claim_next, heartbeat, renew_lease
from .pipeline import run_pipeline
from .store import Database, WorkerHeartbeat

logger = logging.getLogger("truthlens.workspace.worker")


async def worker_loop(db: Database, stopping: asyncio.Event | None = None):
    worker_id = uuid4().hex
    while stopping is None or not stopping.is_set():
        try:
            await asyncio.to_thread(heartbeat, db, worker_id)
            run = await asyncio.to_thread(claim_next, db, worker_id)
            if run is None:
                await asyncio.sleep(1)
                continue
            ctx = RunContext(db, run, worker_id)
            keep_alive = asyncio.create_task(maintain_lease(ctx))
            try:
                result = await asyncio.to_thread(run_pipeline, ctx)
                await asyncio.to_thread(ctx.complete, result)
            except RunStopped:
                await asyncio.to_thread(ctx.complete, None)
            except InvestigationError as exc:
                await asyncio.to_thread(ctx.complete, None, str(exc))
            except Exception:
                logger.error("Investigation pipeline failed for run %s", run.id)
                await asyncio.to_thread(ctx.complete, None)
            finally:
                keep_alive.cancel()
                with suppress(asyncio.CancelledError):
                    await keep_alive
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Workspace worker loop failed")
            await asyncio.sleep(3)


async def maintain_lease(ctx: RunContext):
    while True:
        await asyncio.sleep(12)
        await asyncio.to_thread(heartbeat, ctx.db, ctx.worker_id)
        if not await asyncio.to_thread(renew_lease, ctx.db, ctx.worker_id, ctx.run.id):
            return


async def run_standalone_worker(db: Database):
    stopping = asyncio.Event()
    if sys.platform != "win32":
        loop = asyncio.get_running_loop()
        loop.add_signal_handler(signal.SIGTERM, stopping.set)
        loop.add_signal_handler(signal.SIGINT, stopping.set)
    try:
        await worker_loop(db, stopping)
    finally:
        db.engine.dispose()


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    logging.basicConfig(level=logging.INFO)
    database = Database(Settings.from_env().database_url)
    if sys.argv[1:] == ["--health"]:
        with database.session() as session:
            last = session.scalar(select(func.max(WorkerHeartbeat.checked_at)))
        sys.exit(0 if last and time.time() - last < 35 else 1)
    database.initialize()
    asyncio.run(run_standalone_worker(database))
