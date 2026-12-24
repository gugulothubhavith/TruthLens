"""Regression checks for the browser-facing investigation contracts."""

import asyncio
import base64
import json
from dataclasses import replace
from contextlib import aclosing
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import main
from utils import deep_research_agent
from utils import forensics


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "_FRONTEND_DIR", tmp_path)
    monkeypatch.setattr(main, "workspace_settings", replace(main.workspace_settings, allow_legacy_local_api=True))
    monkeypatch.setattr(forensics, "nvidia_available", lambda: False)
    return TestClient(main.app, client=("127.0.0.1", 50000))


@pytest.fixture
def png():
    data = BytesIO()
    Image.new("RGB", (30, 20), "white").save(data, "PNG")
    return data.getvalue()


def test_image_accepts_upload_and_json_on_the_same_route(client, tmp_path, png):
    uploaded = client.post("/api/analyze/image", files={"file": ("test.png", png, "image/png")})
    assert uploaded.status_code == 200
    result = uploaded.json()
    assert result["format"] == "png"
    assert result["score"] == 0
    assert result["is_manipulated"] is False
    assert (tmp_path / result["ela_url"].lstrip("/")).is_file()
    assert len(list((tmp_path / "ela_images").iterdir())) == 1

    encoded = base64.b64encode(png).decode("ascii")
    report = client.post("/api/analyze/image", json={"image_base64": encoded})
    assert report.status_code == 200
    assert report.json()["width"] == 30
    assert "ela_url" not in report.json()


def test_image_rejects_non_image_input(client):
    response = client.post("/api/analyze/image", json={"image_base64": "dGV4dA=="})
    assert response.status_code == 400


def read_events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_stream_delivers_a_terminal_report(client, monkeypatch):
    async def events(claim):
        yield {"type": "status", "message": "Searching"}
        yield {"type": "complete", "report": {"claim": claim, "verdict": "UNVERIFIED"}}

    monkeypatch.setattr(deep_research_agent, "run_deep_research_stream", events)
    response = client.post("/api/deep-research/stream", json={"claim": "  A sample test claim.  "})
    assert response.headers["content-type"].startswith("text/event-stream")
    items = read_events(response)
    assert [item["type"] for item in items] == ["status", "complete", "done"]
    assert items[1]["report"]["claim"] == "A sample test claim."


def test_stream_failure_has_no_verdict(client, monkeypatch):
    async def events(_claim):
        yield {"type": "status", "message": "Searching"}
        raise RuntimeError("Failure inside research")

    monkeypatch.setattr(deep_research_agent, "run_deep_research_stream", events)
    response = client.post("/api/deep-research/stream", json={"claim": "A sample test claim."})
    items = read_events(response)
    assert [item["type"] for item in items] == ["status", "error", "done"]
    assert "Failure inside research" not in response.text


def test_closing_research_stream_cancels_graph(monkeypatch):
    from utils.graph_orchestrator import deep_research_graph

    async def exercise():
        stopped = asyncio.Event()

        async def run(state):
            try:
                await state["event_queue"].put({"type": "status", "message": "Running"})
                await asyncio.Event().wait()
            finally:
                stopped.set()

        monkeypatch.setattr(deep_research_graph, "ainvoke", run)
        async with aclosing(deep_research_agent.run_deep_research_stream("A sample test claim.")) as stream:
            await anext(stream)
            assert (await anext(stream))["message"] == "Running"
        assert stopped.is_set()

    asyncio.run(exercise())


def test_synthesis_requires_evidence_with_stance():
    from utils.agents.synthesis_agent import _compute_verdict

    data = _compute_verdict([{"stance": "MENTIONS", "is_irrelevant": False}], {})
    assert data["verdict"] == "UNVERIFIED"


def test_history_has_explicit_bounds(client):
    assert client.get("/api/history?limit=0").status_code == 422
    assert client.get("/api/history?limit=101").status_code == 422
