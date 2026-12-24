from dataclasses import replace
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

import main
from workspace.auth import COOKIE, issue_link
from workspace.jobs import RunContext, claim_next
from workspace.pipeline import Analyzer, run_pipeline
from workspace.store import Attachment, CaseActivity, CaseMember, PasswordCredential, Report, Run, RunEvent, User, WorkspacePolicy
from utils.ratelimit import RateLimiter


@pytest.fixture
def app(tmp_path, monkeypatch):
    settings = replace(main.workspace_settings, database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
                       embedded_worker=False, allow_legacy_local_api=False, smtp_host="", smtp_sender="")
    monkeypatch.setattr(main, "workspace_settings", settings)
    monkeypatch.setattr("workspace.accounts.login_attempts", RateLimiter(20))
    with TestClient(main.app) as client:
        yield client, main.app.state.workspace_db


def acknowledge(client, state=None, **changes):
    if state is None:
        state = client.get("/api/workspace/session").json()
    body = {key: state[key] for key in ("terms_version", "privacy_version")}
    return client.post("/api/workspace/auth/accept", json={
        **body, "accept_terms": True, "acknowledge_privacy": True, **changes,
    })


def register(client, database, email, name, *, admin=False, accept=True):
    with database.session() as session:
        user = User(email=email, name=name, admin=admin)
        session.add(user)
        session.flush()
        token = issue_link(session, user)
    response = client.post("/api/workspace/auth/exchange", json={"token": token})
    assert response.status_code == 200, response.text
    assert response.json()["accepted"] is False
    if accept:
        response = acknowledge(client, response.json())
        assert response.status_code == 200 and response.json()["accepted"], response.text
    return user, token


def create_case(client):
    response = client.post("/api/workspace/cases", json={"title": "Transit record verification"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def submit(client, case_id, key="submission-key-001", **details):
    body = {"kind": "claim", "values": ["A rail service opened in 2024."], "request_key": key, **details}
    return client.post(f"/api/workspace/cases/{case_id}/runs", json=body)


def test_public_assets_have_explicit_mime_and_cache_headers(app):
    import re

    client, _ = app
    assets = {
        "assets/manrope-440.woff2": "font/woff2",
        "assets/manrope-600.woff2": "font/woff2",
        "assets/manrope-690.woff2": "font/woff2",
        "assets/truthlens-lens.webp": "image/webp",
        "js/app/workspace.js": "text/javascript",
    }
    for filename, media_type in assets.items():
        url = "/static/" + filename
        response = client.get(url, headers={"Origin": "https://unrelated.example.org"})
        assert response.status_code == 200
        assert response.headers["content-type"].split(";")[0] == media_type
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "access-control-allow-origin" not in response.headers
        assert response.headers["cross-origin-resource-policy"] == "same-origin"
        cached = client.get(url, headers={"If-None-Match": response.headers["etag"]})
        assert cached.status_code == 304
        assert cached.headers["cache-control"] == response.headers["cache-control"]
    root = client.get("/")
    match = re.search(r'src="(/static/ui/([a-f0-9]{16})/js/app/)workspace.js"', root.text)
    assert match
    prefix, revision = match.groups()
    assert client.get(prefix + "workspace.js").status_code == 200
    module = client.get(prefix + "dialogs.js")
    assert module.status_code == 200 and "graph-picker-options" in module.text
    assert client.get(f"/static/ui/{revision}/style.css").status_code == 200
    assert client.get(f"/static/ui/{revision}/js/vendor/liquid-glass.js").status_code == 200
    assert client.get(prefix.replace(revision, "stale") + "dialogs.js").status_code == 404
    assert all(f"{directive} " in root.headers["content-security-policy"]
               for directive in ("default-src", "script-src", "style-src", "img-src", "font-src", "connect-src"))


def test_only_owner_can_delete_case_and_its_child_records(app):
    owner, database = app
    register(owner, database, "owner@example.org", "Owner")
    teammate = TestClient(main.app)
    register(teammate, database, "peer@example.org", "Peer", admin=True)
    case_id = create_case(owner)
    url = f"/api/workspace/cases/{case_id}"
    assert owner.put(url + "/members", json={"email": "peer@example.org"}).status_code == 200
    queued = submit(owner, case_id).json()
    with database.session() as session:
        session.add(Attachment(case_id=case_id, name="evidence.txt", content_type="text/plain",
                               size=8, data=b"evidence"))
    assert teammate.delete(url).status_code == 404
    assert owner.delete(url).status_code == 409
    assert owner.post(f"/api/workspace/runs/{queued['id']}/cancel").status_code == 200
    with database.session() as session:
        session.add(Report(run_id=queued["id"], case_id=case_id, data={"title": "Fixture report"}))
    other_case = create_case(owner)
    assert owner.delete(url).status_code == 204
    assert owner.get(url).status_code == teammate.get(url).status_code == 404
    assert owner.get(f"/api/workspace/cases/{other_case}").status_code == 200
    with database.session() as session:
        for table in (Attachment, CaseActivity, CaseMember, Report, Run):
            assert not session.scalar(select(func.count()).select_from(table).where(table.case_id == case_id))
        assert not session.scalar(select(func.count()).select_from(RunEvent).where(RunEvent.run_id == queued["id"]))


def test_case_permissions_and_revocation(app):
    client, database = app
    owner, token = register(client, database, "owner@example.org", "Owner", admin=True)
    assert client.post("/api/workspace/auth/exchange", json={"token": token}).status_code == 401
    case_id = create_case(client)
    peer = TestClient(main.app)
    reviewer, _ = register(peer, database, "teammate@example.org", "Teammate")
    outsider = TestClient(main.app)
    register(outsider, database, "outsider@example.org", "Unassigned administrator", admin=True)
    assert outsider.get(f"/api/workspace/cases/{case_id}").status_code == 404
    assert client.put(f"/api/workspace/cases/{case_id}/members", json={"email": reviewer.email}).status_code == 200
    assert peer.get(f"/api/workspace/cases/{case_id}").status_code == 200
    queued = submit(client, case_id)
    assert queued.status_code == 202, queued.text
    run_id = queued.json()["id"]
    assert peer.get(f"/api/workspace/runs/{run_id}/events?once=true").status_code == 200
    assert outsider.get(f"/api/workspace/runs/{run_id}/events?once=true").status_code == 404
    assert peer.post(f"/api/workspace/runs/{run_id}/cancel").status_code == 403
    assert client.delete(f"/api/workspace/cases/{case_id}/members/{reviewer.id}").status_code == 204
    assert peer.get(f"/api/workspace/runs/{run_id}/events?once=true").status_code == 404
    assert client.get("/api/history").status_code == 404


def test_embedded_worker_publishes_a_local_report(tmp_path, monkeypatch):
    settings = replace(main.workspace_settings, database_url=f"sqlite:///{(tmp_path / 'worker.db').as_posix()}",
                       embedded_worker=True, allow_legacy_local_api=False)
    monkeypatch.setattr(main, "workspace_settings", settings)
    with TestClient(main.app) as owner:
        register(owner, main.app.state.workspace_db, "worker-check@example.org", "Worker check")
        case_id = create_case(owner)
        queued = submit(owner, case_id, web=False, allow_ai=False)
        assert queued.status_code == 202, queued.text
        run_id = queued.json()["id"]
        endpoint = f"/api/workspace/runs/{run_id}"
        deadline = monotonic() + 15
        while monotonic() < deadline:
            response = owner.get(endpoint)
            assert response.status_code == 200
            if response.json()["state"] in {"completed", "failed", "canceled"}:
                break
            sleep(.15)
        assert response.json()["state"] == "completed", owner.get(endpoint + "/events?once=true").text
        report = owner.get(endpoint + "/report")
        assert report.status_code == 200
        graph = owner.get(f"/api/workspace/cases/{case_id}/graph").json()
        assert graph["nodes"][0]["verdict"] == "inconclusive"
        assert graph["nodes"][0]["run_id"] == run_id and not graph["edges"]


def test_pipeline_replays_events_and_publishes_cited_report(app, monkeypatch):
    from workspace import pipeline

    client, database = app
    register(client, database, "owner@example.org", "Owner")
    case_id = create_case(client)
    domains = ("transport-a.example.org", "transport-b.example.net")

    class Search:
        def search_observed(self, query, **opts):
            return "ok", [{"url": f"https://{host}/article", "domain": host, "title": "Rail opening"} for host in domains]

    monkeypatch.setattr(pipeline.searchgrid, "get_client", lambda: Search())
    monkeypatch.setattr(pipeline.nvidia_gateway, "chat", lambda *args, **kwargs: pytest.fail("Cloud AI is disabled"))
    def extract(url):
        from urllib.parse import urlsplit
        domain = urlsplit(url).hostname
        prefix = "Regional timetable: " if domain == domains[0] else "Official archive entry: "
        return {"url": url, "domain": domain, "title": "Rail opening", "captured_at": 200,
                "published_at": "2024", "text": prefix + "A rail service opened in 2024."}
    monkeypatch.setattr(pipeline.sources, "article", extract)
    created = submit(client, case_id, web=True)
    assert created.status_code == 202, created.text
    run_id = created.json()["id"]
    assert submit(client, case_id, web=True).json()["id"] == run_id
    assert submit(client, case_id, web=False).status_code == 409
    first = client.get(f"/api/workspace/runs/{run_id}/events?once=true").json()
    assert [row["type"] for row in first["events"]] == ["queued"]
    run = claim_next(database, "worker-a")
    assert run and claim_next(database, "worker-b") is None
    context = RunContext(database, run, "worker-a")
    context.complete(run_pipeline(context))
    replay = client.get(f"/api/workspace/runs/{run_id}/events?once=true&after={first['cursor']}").json()
    assert replay["state"] == "completed"
    assert [row["seq"] for row in replay["events"]] == list(range(2, replay["cursor"] + 1))
    assert replay["events"][-1]["type"] == "completed"
    data = client.get(f"/api/workspace/runs/{run_id}/report").json()["report"]
    assert data["findings"][0]["verdict"] == "supported"
    assert data["mode"] == "local"
    assert len(data["citations"]) == 2
    assert client.get(f"/api/workspace/runs/{run_id}/export").json()["report"] == data
    assert client.get(f"/api/workspace/runs/{run_id}/education").json() == {"materials": {}}
    quiz = client.post(f"/api/workspace/runs/{run_id}/education", json={"kind": "quiz", "count": 2})
    assert quiz.status_code == 200 and len(quiz.json()["questions"]) == 2
    assert client.get(f"/api/workspace/runs/{run_id}/education").json()["materials"]["quiz"] == quiz.json()
    assert client.delete(f"/api/workspace/cases/{case_id}").status_code == 204
    assert client.get(f"/api/workspace/runs/{run_id}/education").status_code == 404


def test_local_comparison_respects_negation_context_and_dates():
    from workspace.pipeline import local_stance

    claim = "The Great Wall of China is visible from the Moon with the naked eye."
    assert local_stance(claim, "The Great Wall of China cannot be seen from the Moon with the naked eye.") == "contradicts"
    assert local_stance(claim, "The Great Wall of China can be seen from low Earth orbit with the naked eye.") == "context"
    assert local_stance(claim, "A guide claimed the Great Wall of China is visible from the Moon with the naked eye.") == "context"
    dated = "North Harbor night rail began public operation in May 2024."
    assert local_stance(dated, "The record states " + dated) == "supports"


def test_cancel_wins_before_report_publication(app):
    client, database = app
    register(client, database, "owner@example.org", "Owner")
    run_id = submit(client, create_case(client)).json()["id"]
    run = claim_next(database, "worker")
    context = RunContext(database, run, "worker")
    assert client.post(f"/api/workspace/runs/{run_id}/cancel").json()["state"] == "cancelling"
    context.complete({"summary": "A late worker result"})
    assert client.get(f"/api/workspace/runs/{run_id}").json()["state"] == "canceled"
    assert client.get(f"/api/workspace/runs/{run_id}/report").status_code == 404


def test_cloud_setting_is_checked_for_every_attempt(app, monkeypatch):
    _, database = app
    attempts = []
    from workspace import pipeline
    from types import SimpleNamespace

    monkeypatch.setattr(pipeline.nvidia_gateway, "available", lambda: True)
    with database.session() as session:
        session.add(WorkspacePolicy(id=1, nvidia=True, cloud_media=False))

    def chat(*args, **kwargs):
        attempts.append(kwargs)
        with database.session() as session:
            session.get(WorkspacePolicy, 1).nvidia = False
        return '{"items":[{"id":"not-captured","stance":"supports"}]}'

    monkeypatch.setattr(pipeline.nvidia_gateway, "chat", chat)
    events = []
    context = SimpleNamespace(db=database, run=SimpleNamespace(payload={"allow_ai": True}),
                              check=lambda: None, emit=lambda *args, **details: events.append(details))
    evidence = [{"id": "captured", "excerpt": "A captured quotation.", "stance": "context"}]
    assert Analyzer(context).analyze_passages("A submitted claim.", evidence) is False
    assert len(attempts) == 1
    assert evidence[0]["stance"] == "context"
    assert [event["status"] for event in events if "status" in event] == ["invalid_response", "disabled"]


def test_email_invitation_and_verified_session(app, monkeypatch):
    client, database = app
    register(client, database, "admin@example.org", "Workspace admin", admin=True)
    outbox = []
    monkeypatch.setattr("workspace.accounts.mail_configured", lambda settings: True)
    monkeypatch.setattr("workspace.auth.send_sign_in", lambda settings, email, token: outbox.append((email, token)))
    invite = client.post("/api/workspace/admin/invitations", json={"email": "Invitee@example.org", "name": "Invitee"})
    assert invite.status_code == 201
    assert invite.json()["delivery"] == "sent"
    assert invite.json()["member"]["email"] == outbox[0][0]
    peer = TestClient(main.app)
    assert peer.get("/api/workspace/session").json()["user"] is None
    assert peer.post("/api/workspace/auth/exchange", json={"token": outbox[0][1]}).status_code == 200
    assert peer.post("/api/workspace/auth/exchange", json={"token": outbox[0][1]}).status_code == 401
    assert acknowledge(peer).status_code == 200
    assert peer.get("/api/workspace/cases").json()["cases"] == []
    member_id = invite.json()["member"]["id"]
    assert client.patch(f"/api/workspace/admin/team/{member_id}?active=false").status_code == 200
    assert peer.get("/api/workspace/cases").status_code == 401


def test_member_and_administrator_sign_in(app, monkeypatch):
    owner, database = app
    register(owner, database, "owner@example.org", "Workspace owner", admin=True)
    outbox = []
    monkeypatch.setattr("workspace.accounts.mail_configured", lambda settings: True)
    monkeypatch.setattr("workspace.auth.send_sign_in", lambda settings, email, token: outbox.append((email, token)))
    invitations = "/api/workspace/admin/invitations"
    request_link = "/api/workspace/auth/request"
    exchange = "/api/workspace/auth/exchange"
    anonymous = TestClient(main.app)
    member = TestClient(main.app)
    administrator = TestClient(main.app)
    member_email = "reader@example.org"
    admin_email = "new-admin@example.org"
    assert anonymous.post(invitations, json={"email": admin_email, "role": "admin"}).status_code == 401
    assert owner.post(invitations, json={"email": member_email, "role": "member"}).json()["member"]["admin"] is False
    assert owner.post(invitations, json={"email": member_email, "role": "admin"}).status_code == 409
    assert owner.post(invitations, json={"email": admin_email, "role": "admin"}).json()["member"]["admin"] is True
    assert [email for email, _ in outbox] == [member_email, admin_email]
    outbox.clear()

    wrong_role = anonymous.post(request_link, json={"email": member_email, "role": "admin"})
    assert wrong_role.status_code == 202 and not outbox
    assert anonymous.post(request_link, json={"email": admin_email, "role": "member"}).json() == wrong_role.json()
    assert not outbox
    assert anonymous.post(request_link, json={"email": member_email, "role": "member"}).json() == wrong_role.json()
    assert anonymous.post(request_link, json={"email": admin_email, "role": "admin"}).json() == wrong_role.json()
    assert [email for email, _ in outbox] == [member_email, admin_email]

    assert member.post(exchange, json={"token": outbox[0][1]}).json()["user"]["admin"] is False
    assert acknowledge(member).status_code == 200
    assert member.post(invitations, json={"email": "another-admin@example.org", "role": "admin"}).status_code == 403
    assert administrator.post(exchange, json={"token": outbox[1][1]}).json()["user"]["admin"] is True
    assert administrator.get("/api/workspace/admin/team").status_code == 428
    assert acknowledge(administrator).status_code == 200
    assert administrator.get("/api/workspace/admin/team").status_code == 200


def test_policy_gate_and_personal_profile(app):
    client, database = app
    for document in ("terms", "privacy", "cookies", "about"):
        assert client.get(f"/api/workspace/policies/{document}").json()["sections"]
    register(client, database, "owner@example.org", "Case owner", accept=False)
    assert client.get("/api/workspace/cases").status_code == 428
    assert client.get("/api/workspace/profile").status_code == 428
    assert acknowledge(client, accept_terms=False).status_code == 422
    assert acknowledge(client, privacy_version="0").status_code == 409
    assert acknowledge(client).status_code == 200
    assert acknowledge(client).status_code == 200
    response = client.patch("/api/workspace/profile", json={"name": "  Verified editor  ", "admin": True})
    assert response.json()["user"]["name"] == "Verified editor"
    assert response.json()["user"]["admin"] is False
    exported = client.get("/api/workspace/profile/export")
    assert exported.headers["content-disposition"] == 'attachment; filename="truthlens-profile.json"'
    assert exported.json() == response.json()
    assert exported.json()["privacy"]["acknowledged_at"] > 0


def test_password_setup_login_and_recovery(app, monkeypatch):
    client, database = app
    user, _ = register(client, database, "auth-owner@example.org", "Owner", admin=True)
    old_browser = TestClient(main.app)
    endpoint = "/api/workspace/auth/password"
    exchange = "/api/workspace/auth/exchange"
    original = "a long test-only passphrase"
    replacement = "another test-only passphrase"
    payload = {"email": user.email, "password": original}
    with database.session() as session:
        first = issue_link(session, user)
        unused = issue_link(session, user)
    assert old_browser.post(exchange, json={"token": first}).status_code == 200
    assert client.put(endpoint, json={"password": "short"}).status_code == 422
    response = client.put(endpoint, json={"password": original})
    assert response.status_code == 200 and response.json()["has_password"]
    assert not response.json()["can_set_password"]
    with database.session() as session:
        encoded = session.get(PasswordCredential, user.id).encoded
        assert encoded.startswith("$argon2id$") and original not in encoded
    assert old_browser.get("/api/workspace/profile").status_code == 401
    assert old_browser.post(exchange, json={"token": unused}).status_code == 401
    assert old_browser.post(endpoint, json={**payload, "role": "member"}).status_code == 401
    assert old_browser.post(endpoint, json=payload).json()["user"]["admin"]
    assert old_browser.put(endpoint, json={"password": replacement}).status_code == 403
    invalid = "sensitive-test-string" * 50
    rejected = old_browser.post(endpoint, json={**payload, "password": invalid})
    assert rejected.status_code == 422 and "sensitive-test-string" not in rejected.text

    outbox = []
    monkeypatch.setattr("workspace.accounts.mail_configured", lambda settings: True)
    monkeypatch.setattr("workspace.auth.send_sign_in", lambda settings, email, token, **options: outbox.append((token, options)))
    assert client.post("/api/workspace/auth/request", json={
        "email": user.email, "recovery": True,
    }).status_code == 202
    token, options = outbox[0]
    assert options == {"recovery": True}
    assert client.post(exchange, json={"token": token}).json()["can_set_password"]
    assert client.put(endpoint, json={"password": replacement}).status_code == 200
    assert old_browser.get("/api/workspace/profile").status_code == 401
    assert old_browser.post(endpoint, json=payload).status_code == 401
    assert old_browser.post(endpoint, json={**payload, "password": replacement}).status_code == 200
    assert old_browser.put(endpoint, json={"current_password": replacement, "password": original}).status_code == 200


def test_signup_is_invite_only_and_admin_can_decide(app, monkeypatch):
    admin, database = app
    requestor = TestClient(main.app)
    outbox = []
    monkeypatch.setattr("workspace.accounts.mail_configured", lambda settings: True)
    monkeypatch.setattr("workspace.auth.send_sign_in", lambda settings, email, token: outbox.append((email, token)))
    register(admin, database, "admin@example.org", "Workspace admin", admin=True)
    stranger = {"name": "New researcher", "email": "New@example.org"}
    assert requestor.post("/api/workspace/auth/signup", json=stranger).status_code == 202
    assert requestor.post("/api/workspace/auth/signup", json=stranger).status_code == 202
    assert requestor.post("/api/workspace/auth/request", json={"email": stranger["email"]}).status_code == 202
    assert not outbox
    assert requestor.get("/api/workspace/admin/access-requests").status_code == 401
    assert requestor.get("/api/workspace/cases").status_code == 401
    assert requestor.post("/api/workspace/auth/signup", json={**stranger, "email": "declined@example.org"}).status_code == 202
    pending = {item["email"]: item for item in admin.get("/api/workspace/admin/access-requests").json()["requests"]}
    assert set(pending) == {"new@example.org", "declined@example.org"}
    declined = pending["declined@example.org"]["id"]
    assert admin.post(f"/api/workspace/admin/access-requests/{declined}/decline").json()["state"] == "declined"
    assert not outbox
    request_id = pending["new@example.org"]["id"]
    response = admin.post(f"/api/workspace/admin/access-requests/{request_id}/approve")
    assert response.json() == {"state": "approved", "delivery": "sent"}
    assert admin.post(f"/api/workspace/admin/access-requests/{request_id}/approve").status_code == 404
    assert admin.get("/api/workspace/admin/access-requests").json()["requests"] == []
    assert len(outbox) == 1 and outbox[0][0] == "new@example.org"
    assert requestor.post("/api/workspace/auth/exchange", json={"token": outbox[0][1]}).status_code == 200
    assert requestor.get("/api/workspace/cases").status_code == 428
    assert acknowledge(requestor).status_code == 200
    assert requestor.get("/api/workspace/admin/access-requests").status_code == 403
    assert requestor.get("/api/workspace/cases").json()["cases"] == []


def test_session_controls_and_isolation(app):
    client, database = app
    user, _ = register(client, database, "owner@example.org", "Case owner")
    second = TestClient(main.app)
    third = TestClient(main.app)
    with database.session() as session:
        second_token = issue_link(session, user)
        third_token = issue_link(session, user)
    exchange = second.post("/api/workspace/auth/exchange", json={"token": second_token},
                           headers={"User-Agent": "Firefox/143.0"})
    assert exchange.status_code == 200 and exchange.json()["accepted"]
    assert all(flag in exchange.headers["set-cookie"] for flag in ("HttpOnly", "SameSite=strict", "Path=/api/workspace"))
    assert third.post("/api/workspace/auth/exchange", json={"token": third_token}).status_code == 200
    other_user = TestClient(main.app)
    register(other_user, database, "other@example.org", "Other researcher")
    sessions = client.get("/api/workspace/profile/sessions").json()["sessions"]
    assert len(sessions) == 3 and sum(session["current"] for session in sessions) == 1
    assert COOKIE not in str(sessions)
    here = next(session["id"] for session in sessions if session["current"])
    there = next(session["id"] for session in sessions if session["browser"] == "Firefox")
    assert client.delete(f"/api/workspace/profile/sessions/{here}").status_code == 409
    assert other_user.delete(f"/api/workspace/profile/sessions/{there}").status_code == 404
    assert client.delete(f"/api/workspace/profile/sessions/{there}").status_code == 204
    assert second.get("/api/workspace/profile").status_code == 401
    assert client.post("/api/workspace/profile/sign-out-other").json() == {"revoked": 1}
    assert third.get("/api/workspace/profile").status_code == 401
    assert other_user.get("/api/workspace/profile").status_code == 200
    assert client.post("/api/workspace/auth/sign-out").status_code == 204
    assert client.get("/api/workspace/profile").status_code == 401


def test_private_upload_and_report_exports(app, monkeypatch):
    from io import BytesIO

    from PIL import Image
    from workspace import pipeline

    owner, database = app
    register(owner, database, "owner@example.org", "Owner", admin=True)
    assert owner.put("/api/workspace/admin/policy", json={"nvidia": True, "cloud_vision": True}).status_code == 200
    monkeypatch.setattr(pipeline.nvidia_gateway, "available", lambda: True)
    monkeypatch.setattr(pipeline.nvidia_gateway, "vision", lambda *args, **kwargs: None)
    monkeypatch.setattr(pipeline.nvidia_gateway, "last_chat_status", lambda: "timeout")
    outsider = TestClient(main.app)
    register(outsider, database, "someone@example.org", "Someone")
    case_id = create_case(owner)
    image = BytesIO()
    Image.new("RGB", (24, 16), "white").save(image, "PNG")
    data = image.getvalue()
    uploaded = owner.post(f"/api/workspace/cases/{case_id}/attachments", files={"file": ("sample.png", data, "image/png")})
    assert uploaded.status_code == 201, uploaded.text
    asset_id = uploaded.json()["id"]
    assert outsider.get(f"/api/workspace/cases/{case_id}/attachments/{asset_id}").status_code == 404
    queued = owner.post(f"/api/workspace/cases/{case_id}/runs", json={
        "kind": "image", "request_key": "image-run-test-test", "attachment_id": asset_id, "allow_vision": True,
    })
    assert queued.status_code == 202, queued.text
    run = claim_next(database, "image-worker")
    context = RunContext(database, run, "image-worker")
    result = run_pipeline(context)
    context.complete(result)
    assert result["image"]["width"] == 24
    assert result["verdict"] == "origin_undetermined"
    assert result["mode"] == "local" and any("Cloud image inspection did not complete" in note for note in result["limitations"])
    preview = result["image"]["preview_id"]
    assert owner.get(f"/api/workspace/cases/{case_id}/attachments/{preview}").headers["content-type"] == "image/jpeg"
    assert outsider.get(f"/api/workspace/runs/{run.id}/export").status_code == 404


def test_controlled_import_preview_and_idempotency(app):
    client, database = app
    register(client, database, "owner@example.org", "Owner")
    case_id = create_case(client)
    path = f"/api/workspace/cases/{case_id}/history-import"
    data = {"records": [{"analysis_id": "legacy1", "title": "Legacy result", "summary": "Old evidence summary"}]}
    assert client.post(path, json=data).json()["imported"] == 1
    assert client.get(f"/api/workspace/cases/{case_id}").json()["runs"] == []
    data["preview"] = False
    assert client.post(path, json=data).json()["imported"] == 1
    assert client.post(path, json=data).json()["duplicates"] == 1
    runs = client.get(f"/api/workspace/cases/{case_id}").json()["runs"]
    assert len(runs) == 1 and runs[0]["kind"] == "import"
    result = client.get(f"/api/workspace/runs/{runs[0]['id']}/report").json()["report"]
    assert result["verdict"] == "legacy_snapshot"
    assert not result["citations"]


@pytest.mark.parametrize("kind,values", [
    ("text", ["A rail service opened in 2024. Another service opened in 2021."]),
    ("link", ["https://source.example.org/article"]),
    ("batch", ["https://source.example.org/article", "https://source.example.net/article"]),
])
def test_other_modes_complete_through_same_case_worker(app, monkeypatch, kind, values):
    from workspace import pipeline
    client, database = app
    register(client, database, "owner@example.org", "Owner")
    case_id = create_case(client)
    monkeypatch.setattr(pipeline.sources, "article", lambda url: {
        "url": url, "domain": "source.example.org", "title": "Test article", "captured_at": 100,
        "published_at": "2024", "text": "New train service has begun. The line began service in 2024.",
    })
    queued = client.post(f"/api/workspace/cases/{case_id}/runs", json={
        "kind": kind, "values": values, "request_key": "other-mode-fixture", "web": False,
    })
    assert queued.status_code == 202, queued.text
    run = claim_next(database, "mode-worker")
    context = RunContext(database, run, "mode-worker")
    context.complete(run_pipeline(context))
    report = client.get(f"/api/workspace/runs/{run.id}/report")
    assert report.status_code == 200
    data = report.json()["report"]
    assert data["kind"] == kind
    if kind == "batch":
        assert len(data["items"]) == 2


def test_new_media_investigations_are_rejected(app):
    client, database = app
    register(client, database, "owner@example.org", "Owner")
    result = submit(client, create_case(client), kind="media", values=["https://example.org/audio.mp3"])
    assert result.status_code == 422


def test_research_continues_past_repeated_publishers_and_the_old_page_limit(app, monkeypatch):
    from workspace import pipeline

    client, database = app
    register(client, database, "owner@example.org", "Owner")
    calls = []

    class Discovery:
        def search_observed(self, query, *, categories, page):
            calls.append(page)
            if page < 6:
                domain = "rail-blog.example.org"
                results = [{"url": f"https://{domain}/{page}", "domain": domain}]
            elif page == 6:
                domain = "public-record.gov"
                results = [{"url": f"https://{domain}/notice", "domain": domain}]
            else:
                results = []
            return ("ok" if results else "no_matches"), results

    def article(url):
        domain = url.split("/")[2]
        return {"url": url, "domain": domain, "title": "Rail archive", "captured_at": 200,
                "published_at": "2024",
                "text": ("A rail service opened in 2024." if domain.endswith(".gov") else
                         "Plans for a rail service in 2024 were discussed at the hearing.")}

    monkeypatch.setattr(pipeline.searchgrid, "get_client", lambda: Discovery())
    monkeypatch.setattr(pipeline.sources, "article", article)
    assert submit(client, create_case(client), web=True).status_code == 202
    run = claim_next(database, "worker")
    ctx = RunContext(database, run, "worker")
    result = run_pipeline(ctx)
    assert max(calls) == 6
    assert result["verdict"] == "supported"
    assert result["findings"][0]["coverage"]["documents"] == 6
    assert result["findings"][0]["research_stop"] == "corroborated"


def test_source_policy_rejects_non_public_urls():
    from workspace.sources import SourceUnavailable, public_target
    with pytest.raises(SourceUnavailable):
        public_target("http://localhost/article")
    with pytest.raises(SourceUnavailable):
        public_target("file:///article.txt")


def test_short_public_article_uses_visible_content_without_navigation(monkeypatch):
    from workspace import sources

    article = "The official archive confirms passenger service began in May 2024."
    html = f"""<html><head><title>Transit archive</title></head><body><nav>Primary navigation</nav>
    <main><article><time datetime="2024-05-20">May 20</time><h1>Transit notice</h1>
    <figure><figcaption>{article}</figcaption></figure>
    <p hidden>This paragraph must never be used as evidence on this public site.</p></article></main></body></html>"""
    monkeypatch.setattr(sources, "download",
                        lambda url, size: sources.Download(url, "text/html", html.encode(), 200))
    result = sources.article("https://example.org/notice")
    assert result["text"] == article
    assert result["title"] == "Transit notice"
