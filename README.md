# Horizon Europe Qlik Open Data Cache

Versioned aggregate Horizon Europe proposal and application statistics derived from
the European Commission R&I Proposals Qlik analytics application.

## Latest Dataset

- 699 Qlik Call IDs
- 2,839 distinct Qlik Topic Codes
- 0 failed call snapshots
- Schema version 1

Download [`horizon-europe-qlik-calls.zip`](horizon-europe-qlik-calls.zip) and its
[`SHA-256 checksum`](horizon-europe-qlik-calls.zip.sha256) directly from this repository.
The small [`latest.json`](latest.json) file provides machine-readable version metadata.

## Using The Data

In the TA Horizon Europe Dashboard, open **Settings > Applications Cache**, choose
**Import Qlik Cache**, and select `horizon-europe-qlik-calls.zip`.

The ZIP contains:

- `manifest.json`: schema, coverage, generation date and call-file index.
- `calls/*.json`: one aggregate snapshot per Call ID.
- `indices/topics.json`: the call-to-topic index and topic-level Qlik metrics.

## Scope

This package contains aggregate statistics and one-dimensional breakdowns queried
per master call. It does not contain row-level applications and cannot calculate every
arbitrary cross-dimensional intersection offline. For example, a topic total is present,
but a new Topic + Country + SME combination requires a separately cached Qlik query.

## Source And Attribution

Source data: European Commission, R&I Proposals analytics application. Repackaged
into a per-call cache by the TA Horizon Europe Dashboard project. The European
Commission is not responsible for this derived distribution.

The European Commission's general legal notice states that, unless a more specific
notice applies, EU-owned website content is available under CC BY 4.0 with attribution
and an indication of changes: https://commission.europa.eu/legal-notice_en

Users remain responsible for respecting any page-specific notice and third-party rights.

## Integrity And Versioning

Verify the ZIP against `horizon-europe-qlik-calls.zip.sha256` before importing it.
Dataset versions use dated tags such as `qlik-data-2026-07-11`. Live Qlik figures may
change after a release, so always cite the version tag and generation date.
