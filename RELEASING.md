# Preparing a TruthLens release

Use the canonical [TruthLens GitHub repository](https://github.com/gugulothubhavith/TruthLens). These checks cover publishing the source and preparing a tagged release when there is one.

## Before pushing

1. Review the working tree and the staged patch. Include the app source, compiled frontend modules, launch scripts, Compose configuration, public environment examples, documentation, and relevant fixtures. Keep real `.env` files, database and ledger data, case exports, private keys, local tooling files, and private screenshots out of the index.
2. Run the [verification commands](CONTRIBUTING.md#verification). Check the app in an isolated workspace. Verify front-end compilation, API and PostgreSQL tests, browser workflows, and Docker configuration.
3. Review the setup instructions with a clean environment. Check first administrator setup, service readiness, and start/stop behavior. If sending mail or using a live provider is part of your release claim, test it separately with public or synthetic inputs.
4. Check documentation links and [third-party notices](THIRD_PARTY_NOTICES.md). Confirm that `backend/main.py` and the frontend package and lockfile agree on the workspace version. The browser extension has its own manifest version.
5. Confirm that GitHub’s community profile recognizes the README, license, contribution guide, code of conduct, security policy, and issue templates. Check Actions on the publication branch after pushing.

```bash
git status --short
git diff --check
git diff --cached --check
git diff --cached --name-status
```

GitHub blocks regular Git files larger than 100 MiB. Check large assets and distribution artifacts before committing. [GitHub file size limits](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github)

## GitHub repository settings

- Update the repository description to match the current scope. Suggested text: “Self-hosted evidence workspace for teams investigating claims, with cited reports, case sharing, and optional NVIDIA NIM.”
- Enable [private vulnerability reporting](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/configure-vulnerability-reporting/configure-for-a-repository) so the primary contact in [SECURITY.md](SECURITY.md) works.
- Review repository protection and dependency and secret-scanning settings available for the project. Use [GitHub’s repository best practices](https://docs.github.com/en/repositories/creating-and-managing-repositories/best-practices-for-repositories) for the settings that fit your maintenance workflow.

## Cutting a tagged release

Keep changes under **Unreleased** in [CHANGELOG.md](CHANGELOG.md) until a version is published. For a release, choose the version, move its notes into a dated section, merge the verified changes, and tag that exact commit. Publish GitHub release notes with setup changes, data migration steps, license notices, and known limitations that affect users.

The web application and worker share one Docker image. If publishing an image separately, build both from the same release commit, use a versioned tag, and record the corresponding source revision.
