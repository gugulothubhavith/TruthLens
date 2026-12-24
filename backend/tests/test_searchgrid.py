"""Unit tests for the SearchGrid adapter without requiring Docker or network."""

from utils.searchgrid import SearchGridClient, SearchGridConfig, canonical_url


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return FakeResponse(self.payload)


def test_canonical_url_removes_tracking_and_fragments():
    assert canonical_url("https://Example.com/story?utm_source=x&id=42#section") == "https://example.com/story?id=42"
    assert canonical_url("javascript:alert(1)") == ""
    assert canonical_url("https://user:pass@example.com/story") == ""


def test_search_normalises_deduplicates_and_limits_one_domain():
    session = FakeSession(
        {
            "results": [
                {"url": "https://www.reuters.com/a?utm_campaign=one", "title": "Reuters A", "content": "A", "engines": ["reuters"]},
                {"url": "https://reuters.com/b", "title": "Reuters B", "content": "B", "engines": ["reuters"]},
                {"url": "https://reuters.com/c", "title": "Reuters C", "content": "C", "engines": ["reuters"]},
                {
                    "url": "https://who.int/report",
                    "title": "WHO",
                    "content": "C",
                    "engines": ["bing"],
                    "img_src": "https://cdn.who.int/evidence.png",
                },
                {"url": "javascript:alert(1)", "title": "Unsafe", "content": "D"},
            ]
        }
    )
    client = SearchGridClient(
        SearchGridConfig("http://searchgrid:8080", 2, 10, True, max_results_per_domain=2),
        session=session,
    )

    results = client.search("Example claim", limit=10)

    assert [result["domain"] for result in results] == ["reuters.com", "reuters.com", "who.int"]
    assert results[0]["url"] == "https://www.reuters.com/a"
    assert results[-1]["image_url"] == "https://cdn.who.int/evidence.png"
    assert session.calls[0][1]["params"]["format"] == "json"


def test_search_returns_empty_without_request_when_disabled():
    session = FakeSession({"results": []})
    client = SearchGridClient(SearchGridConfig("http://searchgrid:8080", 2, 10, False), session=session)

    assert client.search("Example claim") == []
    assert session.calls == []


def test_case_search_does_not_combine_selected_engines_with_category_defaults():
    session = FakeSession({"results": [{"url": "https://example.org/source", "title": "Evidence"}],
                           "unresponsive_engines": [["bing", "timeout"]]})
    client = SearchGridClient(SearchGridConfig("http://searchgrid:8080", 12, 10, True), session=session)
    state, results = client.search_observed("Sample claim", categories="general,science")
    assert state == "partial" and len(results) == 1
    params = session.calls[0][1]["params"]
    assert params["engines"] == "bing,mwmbl,openalex"
    assert "categories" not in params


def test_search_fans_out_to_pages_and_preserves_domain_diversity():
    class PagedSession:
        def __init__(self):
            self.calls = []

        def get(self, url, **kwargs):
            self.calls.append((url, kwargs))
            page = kwargs["params"]["pageno"]
            return FakeResponse({
                "results": [
                    {
                        "url": f"https://example{page}.org/report",
                        "title": f"Evidence page {page}",
                        "content": "Independent evidence",
                        "engines": ["arxiv"],
                    }
                ]
            })

    session = PagedSession()
    client = SearchGridClient(
        SearchGridConfig("http://searchgrid:8080", 2, 20, True, max_pages=3),
        session=session,
    )

    results = client.search("Claim with broad coverage", limit=20)

    assert {call[1]["params"]["pageno"] for call in session.calls} == {"1", "2", "3"}
    assert [result["domain"] for result in results] == ["example1.org", "example2.org", "example3.org"]


def test_search_many_deduplicates_queries_and_preserves_input_order():
    session = FakeSession({
        "results": [
            {"url": "https://who.int/example", "title": "WHO", "content": "Evidence", "engines": ["bing"]}
        ]
    })
    client = SearchGridClient(
        SearchGridConfig("http://searchgrid:8080", 2, 10, True, max_pages=1, parallel_queries=2),
        session=session,
    )

    result_sets = client.search_many(["first claim", "second claim", "first claim", ""])

    assert [len(result_set) for result_set in result_sets] == [1, 1, 1, 0]
    assert len(session.calls) == 2
