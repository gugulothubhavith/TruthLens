# TruthLens

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="frontend/assets/truthlens-lockup-dark.svg">
  <img src="frontend/assets/truthlens-lockup-light.svg" alt="TruthLens" width="190">
</picture>

TruthLens is a self-hosted, invite-only workspace for teams investigating public claims. It captures source passages, shows how each passage relates to a claim, and records the gaps that limit a finding. Case owners decide which teammates can see each investigation.

## Start on Windows

Install [Docker Desktop with the WSL 2 backend](https://docs.docker.com/desktop/setup/install/windows-install/), then run the launchers from the repository root.

```bat
setup.bat
run.bat
```

Setup prepares the services and prompts for the first administrator’s email and password. Choose **Complete run** in the launcher and sign in at [http://127.0.0.1:8000](http://127.0.0.1:8000). The launcher uses an existing SQLite workspace when detected. A fresh checkout defaults to Docker with PostgreSQL.

See the [setup and operations guide](WORKSPACE.md) for Linux, macOS, Docker commands, email delivery, and optional providers.

## First investigation

1. Create a case and choose **Claim**, **Link**, **Text**, **Image**, or **Batch**. The Claim tab includes examples.
2. Enable **Search the public web** if you can send a derived query to the configured search engines. The optional NVIDIA NIM comparison also needs workspace approval and permission on the run.
3. Start the investigation and follow **Research activity** for captured sources, provider outcomes, and coverage.
4. Open the report. Read the cited passages, use **Graph** to explore publishers by claim, and export HTML, JSON, or single-claim ClaimReview metadata when available.
5. Use **Share** to assign a teammate and send a private case link. Use **Case actions** to rename, archive, restore, or delete the case.

Claim findings distinguish **Likely true**, **Likely false**, **Sources disagree**, and **Not enough evidence**. Partial discovery, inaccessible pages, and conflicting sources appear in the report. Image inspection describes provenance and recompression signals. An image’s authenticity can remain undetermined.

## Documentation

| Document | What it covers |
| --- | --- |
| [Setup and operations](WORKSPACE.md) | Installation, accounts, provider setup, backups, and troubleshooting |
| [Architecture](ARCHITECTURE.md) | Services, data ownership, the investigation pipeline, and job recovery |
| [Changelog](CHANGELOG.md) | User-facing changes and upgrade notes |
| [Contributing](CONTRIBUTING.md) | Development setup, verification, and pull requests |
| [Code of conduct](CODE_OF_CONDUCT.md) | Community standards and reporting |
| [Security](SECURITY.md) | Private vulnerability reporting and deployment boundaries |
| [Release guide](RELEASING.md) | Pre-push checks and GitHub publication |

## License

TruthLens-authored code is available under the [MIT License](LICENSE). Bundled components retain their own licenses. See the [third-party notices](THIRD_PARTY_NOTICES.md) for SearXNG, Manrope, and the Liquid Glass engine.
