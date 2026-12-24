# Research evidence provenance

The authenticated platform API provides append-only source records and
human-reviewed claims:

- `POST /api/v1/platform/research/sources`
- `GET /api/v1/platform/research/sources`
- `POST /api/v1/platform/research/claims`
- `GET /api/v1/platform/research/claims`
- `POST /api/v1/platform/research/claims/{claim_id}/assess`

Source registration stores a URL, publisher, source type, optional publication
timestamp, user-supplied evidence text and SHA-256 content fingerprint. Exact
duplicate evidence text is rejected per user. NEXORA-X does not fetch URLs;
this avoids turning source registration into an SSRF-capable crawler.

Claims must reference registered sources and label each source as supporting,
contradicting or contextual. The registry reports source and publisher counts,
but does not infer scientific truth. A workspace administrator other than the
claim author may append a supported/contradicted/inconclusive assessment with
a rationale. Assessments are review records, not automated fact checks or
scientific/legal certification.
