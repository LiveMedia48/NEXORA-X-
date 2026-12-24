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


## Public scholarly discovery connectors

NEXORA-X can search Crossref bibliographic metadata and arXiv preprints through
fixed HTTPS API origins. Search results include the external identifier,
publication URL, authors, publication date and available abstract/summary.
The dashboard allows an operator to import one selected result into the
workspace evidence registry. Search is not a scientific assessment: original
publications must be reviewed and claims still require evidence-linked human
assessment. Requests are bounded to ten results and 2 MiB responses; redirects
are blocked and query text is never used as a hostname or arbitrary URL.
Patent-office ingestion remains separate because official data access and
jurisdiction-specific API terms vary.


The bounded research_publication_search read-only agent tool exposes the same
Crossref/arXiv connectors to multi-provider AI tool-agent runs. It is limited
to five records per call and inherits the same external-source and human-review
limitations.
