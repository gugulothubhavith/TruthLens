"""Loopback-only browser fixture. Uses a temporary database and fictional evidence."""
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main
from workspace import pipeline


class FixtureDiscovery:
    config = SimpleNamespace(enabled=True)

    def readiness(self):
        return "online"

    def search_observed(self, query, **options):
        time.sleep(2.6)
        return "ok", [
            {"url": "https://transport-review.example.org/archive", "domain": "transport-review.example.org",
             "title": "Published operating timetable"},
            {"url": "https://rail-register.example.net/archive", "domain": "rail-register.example.net",
             "title": "Regional transport register"},
        ]


def source(url):
    from urllib.parse import urlsplit
    time.sleep(0.35)
    host = urlsplit(url).hostname
    first = host == "transport-review.example.org"
    return {
        "url": url, "title": "Published operating timetable" if first else "Regional transport register",
        "domain": host, "captured_at": time.time(), "published_at": "2024-05-20",
        "text": ("The operator published this timetable on May 20. North Harbor night rail began public operation in May 2024."
                 if first else "The regional transport record lists the beginning of passenger service. "
                 "The record states North Harbor night rail began public operation in May 2024."),
    }


pipeline.searchgrid.get_client = lambda: FixtureDiscovery()
pipeline.sources.article = source

if __name__ == "__main__":
    uvicorn.run(main.app, host="127.0.0.1", port=int(os.getenv("TL_BROWSER_TEST_PORT", "18905")))
