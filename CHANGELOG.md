# Changelog

This log tracks user-facing changes to TruthLens. It follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## Unreleased

### Added

- Invite-only workspace with case ownership, assigned teammates, private report sharing, and case activity.
- Claim, Link, Text, Image, and Batch investigations with persistent worker jobs, cancellation, and replayable live activity.
- Captured evidence, claim-specific findings, searchable evidence graphs, and HTML, JSON, and single-claim ClaimReview exports.
- Password sign-in, account requests, invitation and recovery email flows, profile exports, session controls, and device preferences.
- Windows setup and launcher menus for local and Docker modes. The Docker stack uses PostgreSQL, a separate worker, SearXNG, and Valkey.

### Changed

- Public discovery can follow additional result pages while new evidence is available. Reports explain search coverage, competing evidence, and why research stopped.
- NVIDIA NIM is optional, under workspace policy and per-run permission. Image inspection can run locally.
- GitHub documentation now covers installation, architecture, community standards, reporting, verified release commands, and bundled license notices.

### Fixed

- Case switching clears the previous report and timeline before loading the next case.
- Graph selection handles long claims and narrow viewports. The workspace serves versioned frontend asset URLs.
- The launcher checks service readiness before opening the browser. Stop commands preserve workspace data.
- Short public article pages with readable captions can be captured for Link and Batch investigations.

### Removed

- Removed the Media investigation mode and standalone audio/video transcription route. Use Text for a transcript you already have.

### Upgrade notes

- The default local workspace uses SQLite. The Docker workspace uses PostgreSQL. Switching modes opens the database for that mode.
- Legacy analysis history can be imported into a private case as historical summaries. See [Setup and operations](WORKSPACE.md) before changing a running deployment.
