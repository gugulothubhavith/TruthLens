# Security policy

## Supported code

The maintainers triage security reports against the current TruthLens `main` branch. Include a commit SHA or release tag so they can identify the affected code. SearXNG and other dependencies have separate upstream security processes.

## Report privately

Use GitHub’s [private vulnerability reporting form](https://github.com/gugulothubhavith/TruthLens/security/advisories/new) when it is enabled. If the form is unavailable, request a private contact channel from the maintainer in a general issue. Keep the public issue limited to that request.

Include the affected component and version, what you observed, the likely impact, and a way to reproduce the behavior with harmless fixture data. Share credentials, account information, private URLs, and case material only through an authorized channel when necessary. Reports about exposed credentials should identify the location and type of credential without including its value.

## Deployment boundaries

- Put shared workspaces behind trusted HTTPS and set `TL_WORKSPACE_ORIGIN` to the public browser origin. Keep `TL_LEGACY_LOCAL_API=0` in team deployments.
- Keep SearchGrid, Valkey, and PostgreSQL off the public network. The supplied workspace stack exposes the web app and SearchGrid on loopback.
- Store provider keys, SMTP credentials, database passwords, and signing material in server-side configuration. Keep local `.env` files and database backups out of version control.
- Choose public search and cloud AI settings according to your team’s data-handling rules. Review report exports and the permissions of their recipients.
- Keep runtime images and dependencies current. Follow the [SearXNG upstream record](third_party/SEARXNG_UPSTREAM.md) when updating the search service.

See the [architecture](ARCHITECTURE.md) for authorization and data flow and the [release guide](RELEASING.md) for repository checks.
