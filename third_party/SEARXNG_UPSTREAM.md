# SearXNG upstream record

TruthLens uses [SearXNG](https://github.com/searxng/searxng) as the private
web-discovery service behind **SearchGrid**.  It is not rebranded or forked;
TruthLens-specific behavior is configured in `services/searchgrid/` and
implemented in `backend/utils/searchgrid.py`.

- Upstream repository: `https://github.com/searxng/searxng.git`
- Pinned commit: `5f4005996e387985353e9300fd171e0b0045dd1a`
- License: GNU Affero General Public License v3.0 or later (AGPL-3.0-or-later)
- Source snapshot: `third_party/searxng-source/`

## Windows checkout note

The upstream tree includes sample configuration files with `:` in their names.
Windows cannot check out those filenames. The local export in
`third_party/searxng-source/` omits `utils/templates/**`, which the Docker
deployment does not use. The repository also ignores editor settings under
`.vscode/`. A maintainer’s scratch checkout may exist at
`third_party/searxng/` and is excluded from Git.

## Upgrade procedure

1. Review the upstream release, licence, and security notes.
2. Update the commit here and refresh the snapshot.
3. Pin `SEARXNG_IMAGE` to the tested release tag or digest.
4. With the root Compose environment configured, start the search service with
   `docker compose up -d --wait searchgrid` and run
   `python -m pytest tests/test_searchgrid.py -q` from `backend/`.

The source snapshot records the upstream commit listed above. The deployment
image is selected separately by `SEARXNG_IMAGE`. Record the deployed image’s
matching source when shipping it. For redistribution or network use of a
modified SearXNG service, consult its [AGPL license](searxng-source/LICENSE)
and the [repository’s third-party notices](../THIRD_PARTY_NOTICES.md).
