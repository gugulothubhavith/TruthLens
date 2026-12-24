# TruthLens learning tools

The private workspace offers a quiz or worksheet for a report with captured source passages. Open **Learning tools** on the report, select the format and item count, then generate the material. The workspace uses the local generator and saves the result with the investigation. Access follows the same case permissions as the report.

| Endpoint | Purpose |
| --- | --- |
| `POST /api/workspace/runs/{run_id}/education` | Generate and save a quiz or worksheet |
| `GET /api/workspace/runs/{run_id}/education` | Retrieve the saved material |

## Legacy integrations

The legacy loopback API has standalone quiz and worksheet routes. Those helpers can optionally use an NVIDIA model. See the route definitions in [`backend/main.py`](../../main.py).

The LTI 1.3 integration in [`lti.py`](lti.py) is a separate scaffold. It requires individual LMS registration, compatible configuration, and signing keys. Grade passback is incomplete. The standard private workspace setup keeps the legacy routes disabled.

See [Setup and operations](../../../WORKSPACE.md) for the supported workspace workflow.
