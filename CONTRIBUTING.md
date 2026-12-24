# Contributing to TruthLens

Use the [issue chooser](https://github.com/gugulothubhavith/TruthLens/issues/new/choose) for bugs, documentation gaps, and feature ideas. Describe the user workflow and include enough context to reproduce it with public or synthetic data. For vulnerabilities, use the [private reporting instructions](SECURITY.md). Follow the [Code of Conduct](CODE_OF_CONDUCT.md) in issues, pull requests, and other project spaces.

## Development setup

1. Fork [TruthLens](https://github.com/gugulothubhavith/TruthLens), clone your fork, and create a branch from the current `main`.
2. Follow [Local Python development](WORKSPACE.md#local-python-development) to activate a Python 3.11 environment and build the frontend with Node.js 24.
3. Use fixture evidence for development by default. Enable [real providers](WORKSPACE.md#configure-searchgrid-and-nvidia-nim) only when a change requires live integration testing.

Private workspace changes usually belong in [`backend/workspace/`](backend/workspace/) or [`frontend/src/`](frontend/src/). The [architecture guide](ARCHITECTURE.md) describes the request, worker, storage, and provider boundaries.

## Verification

Run these commands from the repository root with your Python environment active.

```bash
python -m pip install -r backend/requirements-workspace.txt pytest langgraph playwright
npm ci --prefix frontend
npm run check --prefix frontend
npm run build --prefix frontend
python -m compileall -q backend/main.py backend/workspace backend/utils backend/tests
cd backend
python -m pytest tests -q
cd ..
python -m playwright install chromium firefox webkit
python scripts/check_workspace_browser.py
```

Install browser runtime dependencies on Linux as needed with `python -m playwright install --with-deps chromium firefox webkit`. On Windows, the Chromium verification uses installed Google Chrome. The browser fixture uses temporary SQLite storage, sample sign-ins, and synthetic sources. The PostgreSQL queue test runs when `TL_WORKSPACE_DB_TEST_URL` points to a dedicated test database with permission to create and remove a temporary schema. CI supplies that database.

For deployment changes, validate Compose with a local [Docker configuration](.env.example). Review the resulting services and check startup using the commands in [Setup and operations](WORKSPACE.md#docker-compose-on-linux-macos-or-windows).

```bash
docker compose -f docker-compose.yml -f docker-compose.workspace.yml config --quiet
```

## Pull requests

- Explain the observed problem, the change, and how you verified it. Keep unrelated formatting changes out of the patch.
- For a bug fix, include a focused regression test when the existing suite would miss it. For UI changes, include synthetic screenshots or a brief description of the browser and viewport tested.
- Update [the changelog](CHANGELOG.md) for user-facing changes and update environment examples when configuration changes.
- Commit the TypeScript source and its generated `frontend/js/app/` modules together. Run `npm run build --prefix frontend` before reviewing the diff.
- Use public or synthetic examples. Review commits and attachments for credentials, private case content, email links, database files, and provider logs.
- Keep the SearXNG snapshot and license notices intact. Read the [upstream record](third_party/SEARXNG_UPSTREAM.md) before proposing a snapshot update.

## License and acknowledgements

The project uses the [MIT License](LICENSE) for TruthLens-authored code. Contributions to that code follow the project license. Retain upstream terms and attributions when contributing third-party material. See [Third-party notices](THIRD_PARTY_NOTICES.md).
