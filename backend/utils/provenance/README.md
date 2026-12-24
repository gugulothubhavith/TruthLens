# TruthLens evidence and provenance

The private workspace stores evidence with the investigation report. A citation may include the source URL, captured excerpt, capture time, text offset, and the relationship to the claim. Authorized case members can inspect these items through the report and graph.

## Report exports and image signals

- Export HTML or JSON from a completed report. A report with one finding can also produce [ClaimReview JSON-LD](https://schema.org/ClaimReview) via `/api/workspace/runs/{run_id}/export?format=claimreview`.
- Image reports distinguish recompression signals, provenance markers, and credentials read with an optional C2PA SDK. A marker or a recompression difference alone does not establish the image’s origin.
- Captured text and exported records can contain private or third-party material. Apply your case’s sharing rules to the export.

## Legacy provenance helpers

The optional loopback compatibility API has separate ClaimReview and verdict-ledger routes. The legacy ledger can use a hash chain and optional signing, with local records stored in `backend/provenance_ledger.jsonl` by default. The private workspace stores its reports in the workspace database. The standard workspace setup keeps legacy endpoints disabled.

See [Architecture](../../../ARCHITECTURE.md) for evidence storage and [Setup and operations](../../../WORKSPACE.md) for configuration.
