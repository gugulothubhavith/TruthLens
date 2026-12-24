# TruthLens setup and operations

Use the Windows launcher for an integrated start and stop workflow. Docker Compose provides the same team stack on Linux and macOS. For frontend or API development, the local Python server can run against SQLite with optional providers disabled.

| Mode | Runtime | Stored data |
| --- | --- | --- |
| Docker | FastAPI web service and a separate worker | PostgreSQL in the `workspace-data` volume |
| Local | Python web service with an embedded worker | `backend/workspace.sqlite3` by default |

Use the same mode when restarting a workspace. To move between databases, plan a data migration and verify it against a backup. The browser and API share a single origin.

## Windows launchers

Install Docker Desktop with its Linux engine enabled. Install Python 3.11 and Node.js 24 if you intend to use local mode or work on the source.

```bat
setup.bat
run.bat
```

On a fresh checkout, setup creates random Compose secrets in the ignored root `.env`, builds the app, starts its dependencies, and prompts for an administrator email and password. An existing `backend/workspace.sqlite3` makes **Auto** select local mode. Choose `-Mode Local` or `-Mode Docker` to select a specific setup.

| Command | Effect |
| --- | --- |
| `run.bat` | Open the interactive launcher |
| `run.bat run` | Start the selected workspace and open the browser after the services are ready |
| `run.bat run -Mode Docker` | Start the full Docker workspace and open its browser address |
| `run.bat start-docker` | Start the full Docker stack without opening a browser |
| `run.bat stop-docker` | Stop this checkout’s Docker services, including public search and Neo4j if started |
| `run.bat remove-docker` | Stop and remove this checkout’s Docker containers while keeping images and data volumes |
| `run.bat stop` | Stop this checkout’s local workspace processes and Docker services |
| `run.bat status` | Show local readiness and Docker container status |

The default workspace and search ports are 8000 and 8081. Use `-Port` and `-SearchPort` to override them. If local TruthLens already uses 8000, the default Docker launch tries 8001. Pass `-NoBrowser` for unattended runs and `-SkipAdmin` to skip the bootstrap prompt in setup. On `stop`, `-Port` limits the local process stop to that port. Stop commands preserve the workspace databases and Docker volumes.

Docker Desktop and `run.bat status` still list stopped containers as **Exited**. The launcher reports an error if Docker is unavailable or if a TruthLens container is still active after shutdown.

Use option **7** in `run.bat` to remove the stopped containers. Docker Desktop shows an image as **Unused** once no container uses it. The images remain downloaded, and `run.bat start-docker` recreates the containers using the existing database volume. [Docker Images view](https://docs.docker.com/desktop/use-desktop/images/)

## Docker Compose on Linux, macOS, or Windows

Install Docker with Compose v2 and clone the [GitHub repository](https://github.com/gugulothubhavith/TruthLens). From the repository root, copy [the Docker configuration example](.env.example) to `.env`. Set these values in that file.

| Setting | What to enter |
| --- | --- |
| `TL_SEARCHGRID_SECRET` | A random secret for the SearXNG service |
| `TL_WORKSPACE_DB_PASSWORD` | A separate random PostgreSQL password |
| `TL_WORKSPACE_INTERNAL_DATABASE_URL` | `postgresql+psycopg://truthlens:ENCODED_PASSWORD@workspace-db:5432/truthlens`, with the database password URL-encoded |
| `TL_WORKSPACE_ORIGIN` | The browser origin. Use `http://127.0.0.1:8000` for local preview |

Use your password manager or run `openssl rand -hex 32` separately for each secret. Hexadecimal passwords can be inserted directly into the database URL. Run these commands from the repository root.

```bash
docker compose -f docker-compose.yml -f docker-compose.workspace.yml config --quiet
docker compose -f docker-compose.yml -f docker-compose.workspace.yml up -d --build --wait workspace workspace-worker
docker compose -f docker-compose.yml -f docker-compose.workspace.yml exec workspace python -m workspace.bootstrap admin@example.org --set-password
```

Replace `admin@example.org` with your address. The prompt sets the password without displaying it. Open [http://127.0.0.1:8000](http://127.0.0.1:8000) and complete the workspace acknowledgements. The worker, web app, PostgreSQL, SearXNG, and Valkey are part of this stack. The legacy Neo4j service is outside these startup commands.

To stop all services for this Compose project and preserve its volumes, run the following command.

```bash
docker compose -f docker-compose.yml -f docker-compose.workspace.yml stop
```

Before moving or renaming an existing checkout, set `COMPOSE_PROJECT_NAME` in its root `.env` to the name of the existing Docker Compose project. Use `docker compose ls --all` to look up that name. Keep `.env` with the checkout so Compose can find the existing containers and named volumes after the move. [Docker Compose project names](https://docs.docker.com/compose/how-tos/project-name/)

## Local Python development

Install Python 3.11 and Node.js 24. From the repository root, create and activate a virtual environment using the command for your shell.

```text
python -m venv .venv
PowerShell: .\.venv\Scripts\Activate.ps1
Command Prompt: .venv\Scripts\activate.bat
Bash or Zsh: source .venv/bin/activate
```

After moving a checkout, recreate its Python virtual environment at the new path so installed commands resolve the right interpreter. [Python virtual environments](https://docs.python.org/3/library/venv.html#how-venvs-work)

Then install and build the workspace.

```bash
python -m pip install -r backend/requirements-workspace.txt
npm ci --prefix frontend
npm run build --prefix frontend
cd backend
python -m workspace.bootstrap admin@example.org --set-password
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Copy [`backend/.env.example`](backend/.env.example) to `backend/.env` to override Python settings. Set `TL_SEARCHGRID_ENABLED=false` for a local-only session. To add public search, set `TL_SEARCHGRID_SECRET` in the root Compose `.env`, then start the two search services with `docker compose up -d --wait searchgrid` from the repository root. Point the Python app at `http://127.0.0.1:8081` and restart it after changing server settings.

## Accounts and email

- The bootstrap command creates the first administrator. The sign-in screen is shared by administrators and members.
- Configure SMTP on the workspace server before inviting teammates or using email recovery. Set `TL_WORKSPACE_SMTP_HOST`, `TL_WORKSPACE_SMTP_FROM`, the provider’s port and mode, and credentials if required. Use `starttls` or `ssl` for an external SMTP server. Plain SMTP is reserved for loopback or Mailpit development.
- **Administration → Team members** sends invitations and manages access. **Create account** submits an access request for review. Once the administrator approves it and the invitation is delivered, the recipient verifies their address and can set a password.
- Sign-in and recovery links expire after 20 minutes and are single-use. A browser session expires after 12 hours. Use **Profile → Sessions** to review or end sessions.
- Case owners assign active teammates from **Share**. Case links and exports can contain sensitive information. Anyone receiving an export can keep a copy independently of workspace access.

## Configure SearchGrid and NVIDIA NIM

Public discovery sends a derived query to SearXNG and its configured engines. TruthLens starts with Bing and Mwmbl and includes OpenAlex for research queries. Use `TL_SEARCHGRID_CASE_ENGINES` and `TL_SEARCHGRID_CASE_RESEARCH_ENGINES` if your SearXNG instance uses other engines. `TL_CASE_RESEARCH_SECONDS` defaults to 45 seconds per claim. Individual in-flight requests can finish after the scheduling window.

NVIDIA NIM starts disabled. Set `NVIDIA_API_KEY` server-side, restart the workspace, then enable it in **Administration → Provider settings**. Text analysis can send the claim and selected excerpts when the run allows AI. Cloud image inspection also requires workspace and run-level image permission. The default model IDs and optional endpoint override are in [the environment example](backend/.env.example).

**Check SearchGrid** and **Check NVIDIA NIM** in **Workspace status** use public or synthetic sample data. Partial search results and provider failures are recorded in the timeline. Local evidence comparison and local image inspection remain available when cloud inference fails.

## Team deployment

- Use PostgreSQL, a separate worker, configured SMTP, and a trusted HTTPS reverse proxy. Set `TL_WORKSPACE_ORIGIN` to the actual browser origin. HTTPS origins enable Secure session cookies automatically.
- Keep the app and SearchGrid bound to loopback or an internal service network. Keep PostgreSQL and Valkey private and `TL_LEGACY_LOCAL_API=0` on shared deployments.
- Forward the workspace origin and configure the proxy to stream server-sent events without buffering. Keep access to the workspace restricted to your team.
- Back up workspace records and attachments. Test restores before relying on the deployment. For PostgreSQL, take a database backup and restore it into a separate test database. For SQLite, use SQLite’s backup mechanism or take a copy after stopping the app.
- Review the in-app terms, privacy notice, retention practices, and provider settings for your deployment. Policy text and acknowledgement versions live in [`backend/workspace/policies.py`](backend/workspace/policies.py).

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Browser cannot reach TruthLens | Run `run.bat status` on Windows or inspect `docker compose ... ps`. Read `logs/workspace-8000.err.log` for the default local port or the `workspace` container logs for Docker. |
| Run stays queued | Check the worker or embedded worker setting. In Docker, inspect the `workspace-worker` service and verify it points to the workspace PostgreSQL database. |
| Public search is partial or unavailable | Open [SearchGrid health](http://127.0.0.1:8081/healthz) on the default port and run the sample search from **Workspace status**. Read the timeline for engine failures and inaccessible pages. |
| NVIDIA model or credential check fails | Verify the server-side key, endpoint, enabled provider policy, and model availability. Run the sample check before enabling the provider on cases. |
| An invitation or reset email does not arrive | Check the SMTP sender, mode, port, credentials, workspace origin, and server logs. A fresh local administrator can use the password bootstrap without SMTP. |
| App works on one hostname but sessions fail on another | Open the exact `TL_WORKSPACE_ORIGIN` used at startup. Check the public HTTPS origin and reverse-proxy configuration for a team deployment. |

Run the verification commands in [Contributing](CONTRIBUTING.md) to check the built app and browser workflows. See [Architecture](ARCHITECTURE.md) for data flow and [Security](SECURITY.md) for private vulnerability reporting.
