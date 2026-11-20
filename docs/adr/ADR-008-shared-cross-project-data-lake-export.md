# ADR-008: Shared cross-project data lake export

**Date:** 2026-08-04
**Status:** Accepted — see naming note below

> **Naming note (2026-09-07):** The companion project referenced throughout
> this document was renamed (from an earlier working name) to
> `okta-aws-siem-stage2`, matching its Stage 1 sibling's naming
> (`okta-aws-siem`). Nothing about this ADR's decision, the shared bucket
> (`org-siem-logs`), or the Glue catalog (`okta_siem_db`) changed — only the
> producer repo's name. References to the old name below are preserved as
> originally written, consistent with how this repo handles other settled
> ADRs (see ADR-001's revision note for the same pattern).

> **Data-accuracy note (2026-10-16):** References below to `okta_siem_logs`
> as containing "real" session/token events are accurate as far as the
> events' origin, but the row counts are not distinct-event counts. Rows
> in this table include substantial duplication — sampled days show
> roughly 98-99% of rows repeating the same small set of events. The
> cause: the upstream poller reused the `published` timestamp of its own
> last event as the `since` value on Okta System Log polling-mode
> requests, which Okta documents as filtered and ordered by internal
> persistence time rather than `published`
> (https://developer.okta.com/docs/reference/system-log-query/), so the
> same already-seen events kept matching on later polls — not Kinesis
> Firehose's at-least-once delivery semantics, which this repo's build
> log originally attributed it to (see `ITDR_WAVE_BUILD_LOG.md`'s own
> correction note). The table has no event-id column, so a true
> per-event count isn't possible against it as defined today. Not fixed
> as of this note.

> **Revision note (2026-11-20):** The data-accuracy note above is preserved
> as written on 2026-10-16. On 2026-10-19, okta-aws-siem-stage2 added a
> `uuid` column to the `okta_siem_logs` Glue table and a Terraform-managed
> `okta_siem_logs_dedup` view that keeps one row per `uuid` (falling back
> to a key built from `target` and `published` when `uuid` is null), so a
> per-event count is now possible through that view, and "Not fixed as of
> this note" is superseded for that purpose. The base table still holds
> the duplicate rows. The upstream poller's timer was paused on
> 2026-10-16, so no new rows arrive from it. MIG's Grafana panel now
> queries the view, so the rows it shows are distinct events.

## Context

By Phase 4.6, MIG had its own working data lake pipeline: reconciliation
findings written to SQLite, ingested into MIG's own S3 bucket as
date-partitioned JSON Lines, registered in `mcig_findings_db.findings`,
queryable via Athena. That closed the loop for this project in isolation.

It didn't answer a different, real question this portfolio needed
answered: whether a governance finding in MIG and a raw identity-provider
event in a companion project (`okta-aws-siem-stage2`, which already
had a working `okta_siem_logs` Glue table of real Okta System Log events)
could be correlated against each other — a governance finding paired with
the actual session/token activity around it, the kind of join a real ITDR
capability depends on. MIG's own dedicated table, in MIG's own bucket, in
MIG's own catalog, couldn't answer that: Athena can't join across two
AWS accounts' worth of isolated infrastructure any more easily than two
unrelated companies' data warehouses can.

This is documenting a decision already made and already implemented, not
proposing a new one. The table this ADR describes
(`okta_siem_db.mcig_governance_findings`) was manually created on
2026-08-04 — a real Glue console registration, recorded in
the since-removed screenshot log's "Phase E: Cross-Project Shared Lake Verification &
Correlation" — before any Terraform for it existed. (Whether that same
session's join query genuinely returned correlated rows, as its own
screenshot description claims, is addressed honestly in Consequences
below — the later record doesn't fully agree with itself on this point.)
The Terraform that codifies it
(`terraform/shared_lake_export.tf`) wasn't written until 2026-08-22, as
part of the same pre-wave housekeeping pass documented in
`ADR-009-verification-methodology.md`'s habit 2 and 4 citations — manual
infrastructure first, IaC catching up to describe it afterward, the same
pattern later named explicitly for the GCP service accounts in Sub-wave
4's `UNGOVERNED_SERVICE_ACCOUNT` work. `ADR-008` was referenced by name in
code comments and commit messages from that point forward
(`scripts/config.py`, `scripts/s3_ingest.py`, `terraform/variables.tf`,
`BUILD_LOG.md`, and the since-removed screenshot log) — this document is the ADR those
references were always pointing at, written now rather than at the time.

## Decision

**Export MIG's findings into a second Glue table living in okta-aws-siem-stage2's existing
shared catalog, as a downstream copy, not a replacement for MIG's own
data lake.**

- **Ownership boundary, enforced in Terraform, not just convention**:
  `shared_lake_export.tf` references the shared bucket
  (`org-siem-logs`, owned by `okta-aws-siem-stage2`'s own Terraform
  state) via an `aws_s3_bucket` **data source** — a read-only lookup —
  never a `resource`. MIG's Terraform does not manage that bucket's
  lifecycle, policy, or existence. The Glue database itself
  (`okta_siem_db`) is referenced by literal name with no data source at
  all, since the Glue Data Catalog is account/region-global and the
  database already existed, created by okta-aws-siem-stage2.
- **Schema**: mirrors MIG's own existing `mcig_findings_db.findings`
  Athena schema (`run_timestamp`, `finding_id`, `finding_type`,
  `identity`, `detail`, `remediated`) rather than inventing a new shape,
  plus exactly one added column, `okta_username`. That addition is the
  entire reason the table needs to differ from MIG's own: okta-aws-siem-stage2's Okta event
  stream joins on the raw Okta username, not MIG's internal
  `canonical_id`. `s3_ingest.py::export_to_shared_lake()` resolves it
  per-finding from `identity_map`, and writes `okta_username=null` — not
  an error, an expected and documented case — for findings (like
  `ORPHANED_ACCOUNT`) that by definition often don't resolve to one.
- **Downstream copy, not system of record**: MIG's own ledger and MIG's
  own dedicated bucket stay authoritative regardless of whether this
  export succeeds. `export_to_shared_lake()`'s own docstring states this
  directly — the shared table exists for cross-project Athena
  correlation, nothing in MIG's own reconciliation correctness depends on
  it.
- **Fails closed, not fatal**: a failure writing to the shared bucket is
  caught, written to a local dead-letter file
  (`deadletter_shared_export.jsonl`), and logged — never raised. The
  reasoning is explicit in code: "a shared-catalog outage shouldn't block
  or fail this project's own reconciliation run." The whole export is
  also optional by design — gated on `SHARED_EXPORT_ENABLED` (default
  `true`) and a configured `SHARED_DATA_LAKE_BUCKET`, skipped with a log
  line rather than an error if either is missing.
- **No new IAM resource**: writes ride on MIG's existing execution
  identity, `<iam-admin-user>`, and its existing `AdministratorAccess` grant. The
  `.tf` file's own comment flags this rather than staying silent about
  it; it is expanded on below as its own named consequence, not resolved
  here.
- **The same pattern, extended, not reinvented, in Sub-wave 3**: when
  `iam-auditor-ai` needed the same shared-catalog access for its own
  findings, `shared_lake_export.tf` gained a sibling table,
  `iam_auditor_findings`, in the same `okta_siem_db` database, same
  ownership-boundary shape (literal database name, no new data source
  needed). Its row shape deliberately does **not** match
  `mcig_governance_findings` — iam-auditor-ai's own export writes one JSON object per
  scan run with a nested `findings` array, not one line per finding —
  and changing iam-auditor-ai's export format to match MIG's convention was
  considered and explicitly rejected as out of scope for that sub-wave.
  Full detail: `ADR-010-platform-wide-observability.md`, Act 4.

## Consequences

- **This export rides on a broad, general-purpose credential, not a
  scoped one.** `<iam-admin-user>`'s `AdministratorAccess` grant is what actually
  allows `export_to_shared_lake()` to write into another project's S3
  bucket — no IAM policy anywhere in MIG's Terraform grants this
  specifically, and no scoped role or cross-account trust relationship
  exists for this export in particular. This is a real limitation, stated
  plainly rather than smoothed over, consistent with how this wave's other
  ADRs (`ADR-009`) document open gaps rather than implying everything is
  scoped correctly by default. It is not resolved by this ADR — a scoped
  IAM policy limited to exactly this bucket/prefix, replacing reliance on
  a broad admin grant, is a real candidate for a future follow-up, not
  something retrofitted here.
- **Correlation depends on both sides staying healthy independently.**
  MIG's export can succeed while okta-aws-siem's own ingestion pipeline is stale or
  stopped (see `ADR-009`'s habit 3 citation — the okta-aws-siem pipeline was later
  confirmed stopped, not quiet, in Sub-wave 3) — the join being queryable
  says nothing about whether the data on the other side is current. This
  export's own health and the shared dataset's freshness are two
  separate questions, and this ADR only speaks to the first.
- **Manual-first, IaC-later has an honesty cost.** The table's Glue
  registration existed and was console-verified eighteen days before
  Terraform described it, and
  `ADR-008` was cited by name in code for that same span before this
  document existed. That gap is now closed, but it's the same category of
  drift this wave has repeatedly caught elsewhere (the missing
  `sns_log_review.tf` IAM policy, `<service-account-name>`'s own governance gap)
  — a real decision, correctly implemented, whose paper trail lagged the
  system it described.
- **A schema choice made once is now a constraint on two tables.**
  `mcig_governance_findings`'s one-row-per-finding JSONL shape and
  `iam_auditor_findings`'s array-per-scan-run shape are permanently
  different, by explicit decision (above). Any future correlation query
  or dashboard panel joining across both must account for that
  difference (`CROSS JOIN UNNEST(findings)` on the iam-auditor-ai side) rather than
  assuming a uniform row shape — documented here so it isn't
  rediscovered as a surprise.
- **Two records from different points across this repo's multi-session
  build history, each reflecting the system's state at the moment it was
  written.** The since-removed screenshot log's Phase E entries (2026-08-04) record an
  earlier working join — a screenshot captioned "Athena Web Console
  rendering correlated row results proving ADR-008 schema unification
  across project boundaries." A later `BUILD_LOG.md` entry ("Cross-Project
  Athena Correlation — Root Cause Found and Fixed (okta-aws-siem-stage2 Side)") records a
  real okta-aws-siem-stage2 side schema bug found afterward — `okta_siem_logs`'s `actor`
  struct was missing `alternateId`, so the join predicate matched nothing
  — and its fix, describing the post-fix re-run as "the first real query
  ever run against the join." This repo's build history spans many
  separate sessions (the same pattern `iam-auditor-ai`'s own build log
  names directly when investigating MIG's history — "MIG's own build
  history is itself fragmented across 7-8 separate chat sessions," that
  repo's `ADR-001`, habit 3), so it isn't fully clear from the record
  whether the earlier join ran against different data, was affected by a
  condition that changed in between, or whether the later entry's "first
  real query" phrasing was written without full visibility into the
  earlier session. That ambiguity is left honestly unresolved here rather
  than guessed at. What is independently verifiable and stated with
  confidence: the okta-aws-siem-stage2 side schema defect was real, confirmed via
  `SHOW CREATE TABLE` and a direct `SELECT` showing `login: null` on every
  row, and the fix's re-run returned genuine matched rows (`guest-frank`,
  matched against real Okta event history).
- **A separate, later join zero-rowed for an unrelated and fully
  understood reason.** In the ITDR Wave (`ADR-010`, Act 4), the *newer*
  correlation query — `mcig_governance_findings` joined against iam-auditor-ai's
  `iam_auditor_findings`, not the okta-aws-siem-stage2 join discussed above — returned zero
  rows against current lab data, honestly documented as a real data-
  overlap gap (this lab's flagged identities don't currently exist as
  real IAM users in the shared AWS account), not a defect in either
  export path. Two different joins, two different zero-row episodes, two
  different real explanations — kept distinct here rather than
  conflated.
