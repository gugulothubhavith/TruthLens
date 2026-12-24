from __future__ import annotations

import asyncio
import html
import json
import time
from pathlib import PurePosixPath
from typing import Annotated, Literal

from fastapi import APIRouter, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError

from utils import nvidia_gateway, searchgrid
from utils.education import quiz_generator
from utils.provenance.claimreview import to_claimreview
from utils.ratelimit import RateLimiter
from utils.source_credibility import get_source_credibility_context

from . import auth, policies
from .accounts import router as accounts_router
from .identity import Admin, DB, EmailInput, Member, email_address, who
from .jobs import TERMINAL, append_event, describe_event, describe_run, finish, lock_run
from .store import (
    Attachment, Case, CaseActivity, CaseMember, Database, Report, Run,
    RunEvent, RunMaterial, User, WorkerHeartbeat, WorkspacePolicy,
)

router = APIRouter(prefix="/api/workspace", tags=["Private workspace"])
router.include_router(accounts_router)
provider_checks = RateLimiter(rate_per_min=3)
MAX_UPLOAD = 10 * 1024 * 1024
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=160)]
Key = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{12,80}$")]
InputValue = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30_000)]


class CaseInput(BaseModel):
    title: Title
    notes: str = Field(default="", max_length=4_000)


class CaseUpdate(BaseModel):
    title: Title | None = None
    notes: str | None = Field(default=None, max_length=4_000)
    archived: bool | None = None


class RunInput(BaseModel):
    kind: Literal["claim", "link", "text", "image", "batch"]
    request_key: Key
    values: list[InputValue] = Field(default_factory=list, max_length=5)
    attachment_id: str | None = Field(default=None, max_length=32)
    web: bool = False
    allow_ai: bool = True
    allow_vision: bool = False


class PolicyInput(BaseModel):
    nvidia: bool
    cloud_vision: bool = False


class EducationInput(BaseModel):
    kind: Literal["quiz", "worksheet"]
    count: int = Field(default=5, ge=1, le=15)


def case_access(session, case_id: str, user_id: str, *, owner: bool = False, lock: bool = False) -> Case:
    allowed = Case.owner_id == user_id
    if not owner:
        assigned = select(CaseMember.case_id).where(CaseMember.user_id == user_id)
        allowed = or_(allowed, Case.id.in_(assigned))
    key = (Case.id == case_id, allowed)
    if lock:
        # A write lock serializes case mutations on SQLite as well as PostgreSQL.
        statement = update(Case).where(*key).values(updated_at=Case.updated_at).returning(Case)
    else:
        statement = select(Case).where(*key)
    case = session.scalar(statement)
    if case is None:
        raise HTTPException(404, "Case is unavailable.")
    return case


def run_access(session, run_id: str, user_id: str) -> Run:
    run = session.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "Investigation is unavailable.")
    case_access(session, run.case_id, user_id)
    return run


def case_info(case: Case, viewer: str) -> dict:
    return {"id": case.id, "title": case.title, "notes": case.notes, "owner_id": case.owner_id,
            "can_manage": viewer == case.owner_id, "updated_at": case.updated_at,
            "created_at": case.created_at, "archived": case.archived}


def record(session, case: Case, user: User, action: str, **details):
    session.add(CaseActivity(case_id=case.id, actor_id=user.id, action=action, details=details))
    case.updated_at = time.time()


@router.get("/admin/policy")
def get_policy(user: Admin, database: DB):
    with database.session() as session:
        row = session.get(WorkspacePolicy, 1)
        return {"nvidia": bool(row and row.nvidia), "cloud_vision": bool(row and row.cloud_media)}


@router.put("/admin/policy")
def put_policy(body: PolicyInput, user: Admin, database: DB):
    with database.session() as session:
        row = session.get(WorkspacePolicy, 1)
        if row is None:
            row = WorkspacePolicy(id=1)
            session.add(row)
        row.nvidia = body.nvidia
        row.cloud_media = body.nvidia and body.cloud_vision
        row.updated_at = time.time()
        return {"nvidia": row.nvidia, "cloud_vision": row.cloud_media}


@router.post("/admin/provider-check/{name}")
def check_provider(name: Literal["searchgrid", "nvidia"], user: Admin, database: DB):
    if not provider_checks.allow(f"{user.id}:{name}"):
        raise HTTPException(429, "Wait a minute before checking this provider again.")
    started = time.monotonic()
    if name == "searchgrid":
        state, matches = searchgrid.get_client().search_observed(
            "NASA Earth observation", categories="general", limit=5)
        result = {"state": state, "candidates": len(matches)}
    else:
        with database.session() as session:
            policy = session.get(WorkspacePolicy, 1)
            if not policy or not policy.nvidia:
                return {"state": "disabled"}
        answer = nvidia_gateway.chat(
            [{"role": "user", "content": 'Return only this JSON object: {"ready":true}'}],
            max_tokens=128, temperature=0, retries=1, timeout=20,
        )
        state = "ok" if answer and nvidia_gateway.parse_json(answer) == {"ready": True} else (
            "invalid_response" if answer else nvidia_gateway.last_chat_status()
        )
        result = {"state": state, "model": nvidia_gateway.resolve_model("GENERAL")}
    return {**result, "elapsed_ms": round((time.monotonic() - started) * 1000)}


@router.get("/status")
def status(user: Member, database: DB):
    now = time.time()
    discovery = searchgrid.get_client().readiness()
    with database.session() as session:
        row = session.get(WorkspacePolicy, 1)
        heartbeat_at = session.scalar(select(func.max(WorkerHeartbeat.checked_at)))
        result = {
            "worker": {"state": "online" if heartbeat_at and now - heartbeat_at < 35 else "offline",
                       "last_signal": heartbeat_at},
            "searchgrid": {"state": discovery},
            "nvidia": {"state": "configured" if row and row.nvidia and nvidia_gateway.available()
                       else "not_configured" if row and row.nvidia else "disabled",
                       "model": nvidia_gateway.resolve_model("GENERAL")},
        }
        if user.admin:
            recent = session.scalars(
                select(RunEvent).where(RunEvent.kind == "provider").order_by(RunEvent.at.desc()).limit(180)
            ).all()
            providers = {"SearchGrid": "searchgrid", "NVIDIA NIM": "nvidia"}
            observed = set()
            for entry in recent:
                name = providers.get(entry.details.get("provider"))
                state = entry.details.get("status")
                if not name or name in observed or state in {"disabled", "blocked_by_policy", "skipped"}:
                    continue
                if name == "nvidia" and (entry.details.get("modality") == "vision"
                                         or entry.details.get("model") != result["nvidia"]["model"]):
                    continue
                observed.add(name)
                configured = result.get(name, {}).get("state") in {"configured", "online"}
                snapshot = {"last_outcome": state, "last_signal": entry.at}
                if configured and now - entry.at < 900:
                    snapshot["state"] = (
                        "online" if state in {"ok", "no_matches"}
                        else "partial" if name == "searchgrid" and state == "partial" and entry.details.get("candidates")
                        else "degraded"
                    )
                result.setdefault(name, {}).update(snapshot)
            result["queue"] = {state: count for state, count in session.execute(
                select(Run.state, func.count()).group_by(Run.state)
            )}
    return result


@router.get("/cases")
def cases(user: Member, database: DB, archived: bool = False, query: str = Query("", max_length=160)):
    with database.session() as session:
        shared = select(CaseMember.case_id).where(CaseMember.user_id == user.id)
        statement = select(Case).where(
            or_(Case.owner_id == user.id, Case.id.in_(shared)), Case.archived == archived,
        )
        if query.strip():
            statement = statement.where(Case.title.icontains(query.strip(), autoescape=True))
        rows = session.scalars(statement.order_by(Case.updated_at.desc()).limit(100)).all()
        return {"cases": [case_info(case, user.id) for case in rows]}


@router.post("/cases", status_code=201)
def create_case(body: CaseInput, user: Member, database: DB):
    with database.session() as session:
        case = Case(owner_id=user.id, title=body.title, notes=body.notes.strip())
        session.add(case)
        session.flush()
        record(session, case, user, "case_created")
        return case_info(case, user.id)


@router.get("/cases/{case_id}")
def get_case(case_id: str, user: Member, database: DB):
    with database.session() as session:
        case = case_access(session, case_id, user.id)
        assigned = select(CaseMember.user_id).where(CaseMember.case_id == case.id)
        people = session.scalars(select(User).where(or_(User.id == case.owner_id, User.id.in_(assigned)))
                                 .order_by(User.name)).all()
        runs = session.scalars(select(Run).where(Run.case_id == case.id)
                               .order_by(Run.created_at.desc()).limit(50)).all()
        return {"case": case_info(case, user.id), "members": [{"id": item.id, "name": item.name,
                "email": item.email, "active": item.active} for item in people],
                "runs": [describe_run(run) for run in runs]}


@router.patch("/cases/{case_id}")
def change_case(case_id: str, body: CaseUpdate, user: Member, database: DB):
    with database.session() as session:
        case = case_access(session, case_id, user.id, owner=True, lock=True)
        values = body.model_dump(exclude_none=True)
        for key, value in values.items():
            setattr(case, key, value)
        if values:
            record(session, case, user, "case_updated", fields=list(values))
        return case_info(case, user.id)


@router.delete("/cases/{case_id}", status_code=204)
def delete_case(case_id: str, user: Member, database: DB):
    with database.session() as session:
        case = case_access(session, case_id, user.id, owner=True, lock=True)
        pending = session.scalar(select(Run.id).where(
            Run.case_id == case.id, Run.state.not_in(TERMINAL),
        ).limit(1))
        if pending:
            raise HTTPException(409, "Finish or cancel active investigations before deleting this case.")
        run_ids = select(Run.id).where(Run.case_id == case.id)
        session.execute(delete(RunMaterial).where(RunMaterial.run_id.in_(run_ids)))
        session.execute(delete(RunEvent).where(RunEvent.run_id.in_(run_ids)))
        for model in (Report, Run, Attachment, CaseActivity, CaseMember):
            session.execute(delete(model).where(model.case_id == case.id))
        session.delete(case)


@router.get("/cases/{case_id}/activity")
def activity(case_id: str, user: Member, database: DB):
    with database.session() as session:
        case_access(session, case_id, user.id)
        events = session.execute(select(CaseActivity, User.name)
            .join(User, CaseActivity.actor_id == User.id)
            .where(CaseActivity.case_id == case_id)
            .order_by(CaseActivity.created_at.desc()).limit(100)).all()
        return {"activity": [{"action": item.action, "details": item.details, "at": item.created_at,
                               "actor": name} for item, name in events]}


@router.put("/cases/{case_id}/members")
def assign(case_id: str, body: EmailInput, user: Member, database: DB):
    email = email_address(body.email)
    with database.session() as session:
        case = case_access(session, case_id, user.id, owner=True, lock=True)
        current = session.scalar(select(User).where(User.email == email, User.active.is_(True)))
        if current is None:
            raise HTTPException(404, "Invite the teammate to the workspace first.")
        if current.id != case.owner_id and session.get(CaseMember, (case.id, current.id)) is None:
            session.add(CaseMember(case_id=case.id, user_id=current.id))
            record(session, case, user, "teammate_assigned", teammate=current.name)
        return {"member": who(current)}


@router.delete("/cases/{case_id}/members/{member_id}", status_code=204)
def unassign(case_id: str, member_id: str, user: Member, database: DB):
    with database.session() as session:
        case = case_access(session, case_id, user.id, owner=True, lock=True)
        assignment = session.get(CaseMember, (case.id, member_id))
        if assignment:
            session.delete(assignment)
            removed = session.get(User, member_id)
            record(session, case, user, "teammate_unassigned", teammate=removed.name if removed else "Team member")


@router.post("/cases/{case_id}/attachments", status_code=201)
def attach(case_id: str, user: Member, database: DB, file: UploadFile = File(...)):
    with database.session() as session:
        case = case_access(session, case_id, user.id)
        if case.archived:
            raise HTTPException(409, "Restore the case before uploading.")
        data = file.file.read(MAX_UPLOAD + 1)
        if not data or len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Choose an image from 1 byte to 10 MB.")
        from io import BytesIO
        from PIL import Image
        try:
            with Image.open(BytesIO(data), formats=["JPEG", "PNG", "GIF", "WEBP", "BMP"]) as image:
                if image.width * image.height > 25_000_000:
                    raise HTTPException(413, "The image exceeds 25 megapixels.")
                media = Image.MIME[image.format]
                image.verify()
        except (OSError, ValueError, KeyError, Image.DecompressionBombError) as exc:
            raise HTTPException(422, "Choose a valid JPEG, PNG, WebP, GIF, or BMP image.") from exc
        name = PurePosixPath((file.filename or "image").replace(chr(92), "/")).name[:180]
        item = Attachment(case_id=case.id, name=name or "image", content_type=media,
                          size=len(data), data=data)
        session.add(item)
        session.flush()
        record(session, case, user, "attachment_added", name=item.name)
        return {"id": item.id, "name": item.name, "size": item.size, "content_type": item.content_type}


@router.get("/cases/{case_id}/attachments/{attachment_id}")
def attachment(case_id: str, attachment_id: str, user: Member, database: DB):
    with database.session() as session:
        case_access(session, case_id, user.id)
        asset = session.scalar(select(Attachment).where(Attachment.case_id == case_id, Attachment.id == attachment_id))
        if not asset:
            raise HTTPException(404, "Attachment is unavailable.")
        return Response(asset.data, media_type=asset.content_type, headers={"X-Content-Type-Options": "nosniff"})


def build_payload(body: RunInput, attachment_row: Attachment | None) -> dict:
    from urllib.parse import urlsplit

    if body.kind == "image":
        if not attachment_row or body.values:
            raise HTTPException(422, "Choose an image from this case.")
        label = attachment_row.name
    else:
        if body.attachment_id or not body.values or (body.kind != "batch" and len(body.values) != 1):
            raise HTTPException(422, "Provide an input for this investigation.")
        first = body.values[0]
        if body.kind in {"link", "batch"}:
            for value in body.values:
                try:
                    parsed = urlsplit(value)
                    valid = parsed.scheme in {"http", "https"} and bool(parsed.hostname) and parsed.username is None
                except ValueError:
                    valid = False
                if not valid or len(value) > 2048:
                    raise HTTPException(422, "Enter a complete public HTTP or HTTPS URL.")
            label = f"Batch of {len(body.values)} links" if body.kind == "batch" else urlsplit(first).hostname or "Source"
        else:
            min_length = 10 if body.kind == "claim" else 20
            if len(first) < min_length or (body.kind == "claim" and len(first) > 2000):
                raise HTTPException(422, "Provide a claim or article excerpt with enough detail to investigate.")
            label = " ".join(first.split())[:135]
    return {
        "label": label, "values": body.values, "attachment_id": body.attachment_id,
        "web": body.web, "allow_ai": body.allow_ai, "allow_media": body.kind == "image" and body.allow_vision,
    }


@router.post("/cases/{case_id}/runs", status_code=202)
def start_run(case_id: str, body: RunInput, user: Member, database: DB):
    payload = None
    try:
        with database.session() as session:
            case = case_access(session, case_id, user.id, lock=True)
            if case.archived:
                raise HTTPException(409, "Restore the case before starting an investigation.")
            attached = session.scalar(select(Attachment).where(
                Attachment.case_id == case_id, Attachment.id == body.attachment_id,
            )) if body.attachment_id else None
            payload = build_payload(body, attached)
            existing = session.scalar(select(Run).where(Run.case_id == case_id, Run.request_key == body.request_key))
            if existing:
                if existing.payload != payload or existing.kind != body.kind:
                    raise HTTPException(409, "This request key belongs to a different investigation.")
                return describe_run(existing)
            queued = session.scalar(select(func.count()).select_from(Run).where(
                Run.case_id == case_id, Run.state.in_(("queued", "running", "cancelling")),
            ))
            if queued >= 4:
                raise HTTPException(429, "This case already has four pending investigations.")
            run = Run(case_id=case_id, author_id=user.id, kind=body.kind, request_key=body.request_key, payload=payload)
            session.add(run)
            session.flush()
            append_event(session, run, "queued", "queue", "Investigation queued.", {"state": "queued"})
            record(session, case, user, "investigation_started", run_id=run.id, kind=run.kind)
            return describe_run(run)
    except IntegrityError as exc:
        with database.session() as session:
            case_access(session, case_id, user.id)
            existing = session.scalar(select(Run).where(Run.case_id == case_id, Run.request_key == body.request_key))
            if existing and existing.payload == payload and existing.kind == body.kind:
                return describe_run(existing)
        raise HTTPException(409, "This request could not be queued. Try again.") from exc


@router.get("/runs/{run_id}")
def run_status(run_id: str, user: Member, database: DB):
    with database.session() as session:
        return describe_run(run_access(session, run_id, user.id))


@router.post("/runs/{run_id}/cancel")
def cancel(run_id: str, user: Member, database: DB):
    with database.session() as session:
        authorized = run_access(session, run_id, user.id)
        case = session.get(Case, authorized.case_id)
        if user.id not in {case.owner_id, authorized.author_id}:
            raise HTTPException(403, "Only the case owner or the investigator can cancel this run.")
        run = lock_run(session, run_id)
        if run.state == "queued":
            finish(session, run, "canceled", "Investigation canceled before it started.")
        elif run.state == "running":
            run.state = "cancelling"
            append_event(session, run, "cancel_requested", run.stage, "Cancellation requested.", {"state": "cancelling"})
        return describe_run(run)


@router.get("/runs/{run_id}/events")
async def events(run_id: str, request: Request, user: Member, database: DB,
                 after: int = Query(0, ge=0, le=1_000_000), once: bool = False):
    try:
        cursor = max(after, min(1_000_000, int(request.headers.get("Last-Event-ID", "0"))))
    except ValueError as exc:
        raise HTTPException(400, "The event cursor is invalid.") from exc

    def read_page(position: int):
        with database.session() as session:
            viewer = auth.user_for_session(session, request.cookies.get(auth.COOKIE))
            if not viewer:
                raise HTTPException(401, "Sign in to the workspace.")
            if not policies.acceptance(session, viewer.id):
                raise HTTPException(428, "Read the updated workspace policies.")
            run = run_access(session, run_id, viewer.id)
            if position > run.cursor:
                raise HTTPException(409, "Refresh the run snapshot before resuming events.")
            rows = session.scalars(select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.seq > position)
                                   .order_by(RunEvent.seq).limit(100)).all()
            return [describe_event(row) for row in rows], run.state, run.cursor

    first = await asyncio.to_thread(read_page, cursor)
    if once:
        return {"events": first[0], "state": first[1], "cursor": first[2]}

    async def stream():
        position = cursor
        page = first
        last_heartbeat = time.monotonic()
        while True:
            for row in page[0]:
                position = row["seq"]
                yield f"id: {position}\nevent: run\ndata: {json.dumps(row, ensure_ascii=False)}\n\n"
            if page[1] in TERMINAL and position >= page[2]:
                yield f'event: end\ndata: {json.dumps({"state": page[1]})}\n\n'
                return
            if time.monotonic() - last_heartbeat >= 8:
                yield ": heartbeat\n\n"
                last_heartbeat = time.monotonic()
            if position >= page[2]:
                await asyncio.sleep(.65)
            try:
                page = await asyncio.to_thread(read_page, position)
            except HTTPException:
                yield 'event: access\ndata: {"status":"unavailable"}\n\n'
                return

    return StreamingResponse(stream(), media_type="text/event-stream", headers={
        "Cache-Control": "private, no-store, no-transform", "X-Accel-Buffering": "no",
    })


def load_report(session, run_id, user_id):
    run = run_access(session, run_id, user_id)
    report = session.get(Report, run.id)
    if not report:
        raise HTTPException(404, "This investigation has no published report.")
    return run, report


@router.get("/runs/{run_id}/report")
def report(run_id: str, user: Member, database: DB):
    with database.session() as session:
        run, item = load_report(session, run_id, user.id)
        return {"run_id": run.id, "case_id": run.case_id, "created_at": item.created_at,
                "schema_version": item.schema_version, "report": item.data}


@router.get("/runs/{run_id}/export")
def export_report(run_id: str, user: Member, database: DB, format: Literal["json", "html", "claimreview"] = "json"):
    with database.session() as session:
        run, item = load_report(session, run_id, user.id)
        package = {"run_id": run.id, "case_id": run.case_id, "schema_version": item.schema_version,
                   "created_at": item.created_at, "report": item.data}
        if format == "claimreview":
            findings = item.data.get("findings", [])
            if len(findings) != 1:
                raise HTTPException(422, "ClaimReview export requires a report on one claim.")
            found = findings[0]
            from datetime import datetime, timezone

            scores = {"supported": 85, "contradicted": 15, "disputed": 50}
            names = {
                "supported": "Supported by captured evidence",
                "contradicted": "Contradicted by captured evidence",
                "disputed": "Conflicting evidence", "inconclusive": "Inconclusive",
            }
            verdict = found["verdict"]
            package = to_claimreview({"claim": found["claim"], "score": scores.get(verdict),
                                      "summary": found["summary"], "analysis_id": run_id})
            package["author"] = {"@type": "Organization", "name": "TruthLens workspace"}
            package["dateCreated"] = datetime.fromtimestamp(item.created_at, timezone.utc).isoformat()
            if verdict not in scores:
                package["reviewRating"] = {"@type": "Rating"}
            package["reviewRating"]["alternateName"] = names.get(verdict, "Inconclusive")
            package["citation"] = [
                {"@type": "CreativeWork", "url": citation["url"], "name": citation["title"]}
                for citation in item.data.get("citations", []) if citation["id"] in found["citations"]
            ]
        if format == "html":
            data = item.data
            title = html.escape(str(data.get("title", "TruthLens report")))
            verdict = html.escape(str(data.get("verdict", "")).replace("_", " "))
            content = [f"<h1>{title}</h1><p><strong>{verdict}</strong></p><p>{html.escape(str(data.get('summary', '')))}</p>"]
            for claim in data.get("findings", []):
                content.append(f"<h2>{html.escape(claim['claim'])}</h2><p>{html.escape(claim['summary'])}</p>")
                content += [f"<p>{html.escape(limit)}</p>" for limit in claim.get("limitations", [])]
            content.append("<h2>Captured evidence</h2>")
            for citation in data.get("citations", []):
                content.append(f"<article><h3>{html.escape(citation['title'])}</h3><p>{html.escape(citation['url'])}</p>"
                               f"<blockquote>{html.escape(citation['excerpt'])}</blockquote></article>")
            document = ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                        f"<title>{title}</title><main><p>TruthLens evidence report · {run_id}</p>{''.join(content)}</main></html>")
            return Response(document, media_type="text/html", headers={"Content-Disposition":
                            f'attachment; filename="truthlens-{run_id[:8]}.html"'})
        return Response(json.dumps(package, indent=2, ensure_ascii=False), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="truthlens-{run_id[:8]}-{format}.json"'})


@router.get("/cases/{case_id}/graph")
def graph(case_id: str, user: Member, database: DB):
    with database.session() as session:
        case_access(session, case_id, user.id)
        reports = session.execute(
            select(Report, Run).join(Run, Run.id == Report.run_id).where(Report.case_id == case_id)
            .order_by(Report.created_at.desc(), Report.run_id)
        ).all()
        nodes, edges = {}, {}
        for item, run in reports:
            data = item.data
            by_citation = {c["id"]: c for c in data.get("citations", [])}
            for index, finding in enumerate(data.get("findings", []), 1):
                claim_id = f"{item.run_id}-{index}"
                nodes[claim_id] = {
                    "id": claim_id, "label": finding["claim"], "kind": "claim",
                    "run_id": run.id, "verdict": finding.get("verdict", "inconclusive"),
                    "summary": finding.get("summary", ""), "created_at": run.created_at,
                }
                for citation_id in dict.fromkeys(finding.get("citations", [])):
                    citation = by_citation.get(citation_id)
                    if not citation or not citation.get("domain"):
                        continue
                    domain = citation["domain"]
                    nodes[domain] = {"id": domain, "label": domain, "kind": "source"}
                    stance = citation.get("stance", "context")
                    edge = edges.setdefault((claim_id, domain, stance), {
                        "from": claim_id, "to": domain, "stance": stance, "evidence": [],
                    })
                    edge["evidence"].append({
                        "id": citation_id, "title": citation.get("title") or domain,
                        "url": citation.get("url", ""), "excerpt": citation.get("excerpt", ""),
                    })
        return {"nodes": list(nodes.values()), "edges": list(edges.values()), "report_count": len(reports)}


@router.get("/source-library")
def source_profile(user: Member, domain: str = Query(min_length=3, max_length=250)):
    return get_source_credibility_context(domain)


@router.get("/runs/{run_id}/education")
def saved_education(run_id: str, user: Member, database: DB):
    with database.session() as session:
        load_report(session, run_id, user.id)
        rows = session.scalars(select(RunMaterial).where(RunMaterial.run_id == run_id)).all()
        return {"materials": {row.kind: row.data for row in rows}}


@router.post("/runs/{run_id}/education")
def education(run_id: str, body: EducationInput, user: Member, database: DB):
    with database.session() as session:
        run, item = load_report(session, run_id, user.id)
        case_access(session, run.case_id, user.id, lock=True)
        data = item.data
        if not data.get("citations"):
            raise HTTPException(409, "Learning materials require captured source passages.")
        claims = [finding["claim"] for finding in data.get("findings", [])][:10]
        title = data.get("title", "")
        if body.kind == "worksheet":
            material = quiz_generator.generate_worksheet(topic=title, claims=claims, num_prompts=body.count)
        else:
            material = quiz_generator.generate_quiz(topic=title, claims=claims, num_questions=body.count, allow_nvidia=False)
        row = session.get(RunMaterial, (run.id, body.kind))
        if row:
            row.data = material
        else:
            session.add(RunMaterial(run_id=run.id, kind=body.kind, data=material))
        return material


class HistorySnapshot(BaseModel):
    analysis_id: str = Field(default="", max_length=100)
    title: str = Field(default="Imported analysis", max_length=300)
    summary: str = Field(default="", max_length=4000)
    analyzed_at: str = Field(default="", max_length=70)
    credibility_label: str = Field(default="", max_length=100)


class HistoryImport(BaseModel):
    records: list[HistorySnapshot] = Field(min_length=1, max_length=100)
    preview: bool = True


@router.post("/cases/{case_id}/history-import")
def import_history(case_id: str, body: HistoryImport, user: Member, database: DB):
    """Explicitly attach legacy summaries to one case without inventing evidence."""
    with database.session() as session:
        case = case_access(session, case_id, user.id, owner=True, lock=True)
        if case.archived:
            raise HTTPException(409, "Restore the case before importing.")
        seen = set(session.scalars(select(Run.request_key).where(Run.case_id == case_id,
                                    Run.kind == "import")).all())
        added, duplicate = 0, 0
        for snapshot in body.records:
            original = snapshot.model_dump()
            key = "import-" + auth.digest(json.dumps(original, sort_keys=True))[:60]
            if key in seen:
                duplicate += 1
                continue
            seen.add(key)
            added += 1
            if body.preview:
                continue
            run = Run(case_id=case_id, author_id=user.id, kind="import", request_key=key,
                      payload={"label": snapshot.title or "Imported analysis"})
            session.add(run)
            session.flush()
            finish(session, run, "completed", "Legacy summary imported with its original source limitations.", {
                "title": snapshot.title or "Imported analysis", "kind": "import", "verdict": "legacy_snapshot",
                "summary": snapshot.summary or "A summary was not saved by the earlier workflow.",
                "legacy": original,
                "limitations": ["This entry is an imported summary. Its original evidence is not attached."],
                "findings": [], "citations": [], "mode": "legacy",
            })
        if not body.preview and added:
            record(session, case, user, "history_imported", imported=added)
        return {"preview": body.preview, "imported": added, "duplicates": duplicate}


@router.get("/integrations")
def integrations(user: Member, database: DB):
    import importlib.util
    with database.session() as session:
        policy = session.get(WorkspacePolicy, 1)
        enabled = bool(policy and policy.nvidia)
    return {"features": [
        {"name": "SearchGrid discovery", "state": searchgrid.get_client().readiness(),
         "note": "Each investigation records whether the configured service returned usable results."},
        {"name": "NVIDIA NIM", "state": "configured" if enabled and nvidia_gateway.available() else
         "not_configured" if enabled else "disabled", "note": "Team policy controls cloud text comparison and image inspection."},
        {"name": "Content Credentials reader", "state": "available" if importlib.util.find_spec("c2pa") else "optional",
         "note": "Image inspections show metadata markers separately from manifest validation."},
        {"name": "Browser extension", "state": "available",
         "note": "Open a selected statement in an authenticated workspace tab."},
        {"name": "LMS launch", "state": "legacy",
         "note": "Existing LTI routes require separate LMS registration and a reviewed deployment."},
    ]}
