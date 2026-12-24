# TruthLens architecture

TruthLens uses a same-origin browser UI, a FastAPI workspace API, and a persistent investigation queue. Docker runs the API and worker independently on the same application image. The local preview runs the worker in the API process.

## Components and data flow

```mermaid
flowchart LR
    Browser["Browser · TypeScript UI"] -->|"Session, cases, SSE, exports"| API["FastAPI workspace API"]
    API -->|"Accounts, access, queue, reports"| DB[("PostgreSQL or SQLite")]
    Worker["Investigation worker"] -->|"Lease jobs, save events and evidence"| DB
    Worker -->|"Derived public query when enabled"| Search["SearchGrid · SearXNG"]
    Search --> Cache[("Valkey")]
    Search --> Engines["Public search engines"]
    Worker -->|"Read public source URLs"| Publishers["Public publishers"]
    Worker -.->|"Permitted claim text, excerpts or image"| NIM["Optional NVIDIA NIM"]
    API -.->|"Invitations and recovery links"| SMTP["Optional SMTP service"]
```

| Component | Implementation |
| --- | --- |
| Browser | TypeScript in [`frontend/src/`](frontend/src/), distributed as compiled modules in [`frontend/js/app/`](frontend/js/app/) |
| HTTP entry point | [`backend/main.py`](backend/main.py) serves the frontend, workspace routes, and static asset revisions |
| Private workspace | [`backend/workspace/`](backend/workspace/) handles sessions, access rules, reports, and provider settings |
| Queue and worker | [`jobs.py`](backend/workspace/jobs.py) and [`worker.py`](backend/workspace/worker.py) lease and process runs |
| Research | [`pipeline.py`](backend/workspace/pipeline.py) compares evidence, [`sources.py`](backend/workspace/sources.py) captures public text, and [`searchgrid.py`](backend/utils/searchgrid.py) queries SearXNG |
| Storage | [`store.py`](backend/workspace/store.py) defines case, account, attachment, event, report, and policy records with SQLAlchemy |
| Deployment | [`docker-compose.yml`](docker-compose.yml) runs search and cache. [The workspace overlay](docker-compose.workspace.yml) adds PostgreSQL, the web app, and the worker |

The default browser workspace listens on loopback. Docker keeps PostgreSQL and Valkey on the internal network. Valkey supports SearXNG. The workspace database owns the case records and job queue.

## An investigation from request to report

1. **Submit.** A case member submits a Claim, Link, Text, Image, or Batch investigation. The API validates the input and saves a queued run. A request key prevents duplicate submissions when the browser retries.
2. **Claim the work.** The worker takes a renewable database lease. A new worker can reclaim a run after a lease expires. Publication checks lease ownership so an old worker cannot overwrite the recovered result.
3. **Discover and capture.** SearchGrid sends derived queries when public discovery is enabled. The worker follows new result pages, deduplicates URLs, and captures readable public pages. Repeated or exhausted pages, sufficient corroboration, and the per-claim research budget can end discovery.
4. **Compare.** The worker records excerpts, offsets, source URLs, capture times, publisher grouping, and whether the passage supports, contradicts, or provides context for the claim. It checks the available evidence for independent agreement and conflicting passages. If allowed, NVIDIA NIM can assist with comparison. Image runs inspect the submitted file’s markers and recompression and can optionally request cloud image analysis.
5. **Publish and replay.** A stored report and its events survive browser reloads. The UI reconnects using event IDs over server-sent events. Completing, canceling, or failing a run updates the saved state. Users can inspect linked sources in the graph and export the report.

Findings apply to individual claims and their captured evidence. Link and Text runs can contain several findings, and Batch contains one result per input link. Reports distinguish reviewed statements from unchecked statements and record inconclusive results and sources that failed to load. Review automated findings before relying on them.

## Access and data boundaries

- Workspace administrators manage invitations, team access, and provider settings. Case owners and assigned teammates can open a case. Sharing a URL does not grant membership.
- The database stores case inputs, captured text, attachments, timeline events, reports, access records, and account data. Users can export reports and profile data. Exported files follow the recipient’s handling rules outside the application.
- The same-origin UI uses an HTTP-only session cookie. Access and policy acknowledgement are checked again when events are replayed. Sessions and one-time links have expirations.
- Public search may disclose the derived query to the engines configured in SearXNG. Cloud AI only receives eligible inputs when the workspace policy and run settings permit it. Search results and model outputs are treated as input data.
- Public capture accepts supported HTTP and HTTPS destinations, checks addresses and redirect targets, and bounds the size and time of downloads. See [Security](SECURITY.md) before changing this boundary.

## APIs and compatibility

The signed-in API is under `/api/workspace`. A running instance serves its schema at `/openapi.json`. The run event endpoint is `GET /api/workspace/runs/{run_id}/events`, with replay by `after` or `Last-Event-ID`. Passing `once=true` returns a JSON event page.

Reports support HTML and JSON downloads. A report with a single claim can also export [Schema.org ClaimReview](https://schema.org/ClaimReview) metadata. Keep internal case and capture data private when preparing an export for distribution.

The Chromium extension passes selected text to the signed-in workspace by opening the configured origin. It uses the same case access checks as the normal browser UI. The old standalone analysis endpoints are an opt-in loopback compatibility surface. The private workspace and Docker deployment keep them disabled.

See [Setup and operations](WORKSPACE.md) for configuration and [Contributing](CONTRIBUTING.md) for verification commands.
