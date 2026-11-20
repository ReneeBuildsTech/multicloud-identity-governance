# ADR-009: Verification methodology — live proof and negative testing over config review

**Date:** 2026-08-25
**Status:** Accepted

## Context

This is the ITDR Wave's closing pass (Sub-wave 5), and this ADR names a
discipline that was never written down as a standing rule in this repo —
it just kept happening, independently, across unrelated pieces of work:
NetworkPolicies, RBAC grants, WIF federation, an alerting wrapper, an
identity-drift check. Two companion repos wrote the same ADR earlier in
this portfolio's history — `keycloak-iam-lab`
(`docs/adr/0004-verification-methodology.md`) and `grc-access-ai`
(`docs/adr/0001-verification-methodology.md`) — and this one follows their
structure deliberately rather than inventing a new format: five
verification habits, each grounded in a real, cited instance from this
repo's own build logs, not asserted in the abstract. `iam-auditor-ai`
gets its own sibling ADR for this same wave, grounded in its own examples
(`docs/adr/ADR-001-verification-methodology.md` in that repo).

The problem this addresses: infrastructure and multi-cloud governance work
is easy to under-verify. A `NetworkPolicy` rule, an IAM-role grant, a
WIF-federated credential, or an identity-drift check can all look correct
in the diff while being subtly wrong in ways that only surface under a
real denial attempt, a real restart, or a real cross-check against live
state. More than once across this wave — and before it — that gap, between
"the code looks right" and "it's been shown to actually work," is where
the real bug or the real gap turned out to live.

**This predates the wave.** The clearest evidence the discipline was
already active, not adopted partway through, is a six-commit housekeeping
pass with no ITDR Wave scope of its own, immediately preceding Sub-wave 1
(`fa910dd`..`e7d4c89`, 2026-08-22): a live-validity fix to identity-drift
detection, a dead-letter wrapper for a previously silent alerting failure
mode, a genuinely-unknown IAM gap recorded rather than assumed closed, and
a file deletion made only after confirming its would-be replacement didn't
exist. The same week, a cross-repo mixup (this repo's own `CLAUDE.md`
turning up, untracked, inside `iam-auditor-ai`'s working tree) was caught
the identical way. These are cited below alongside this wave's own
sub-wave examples, not set apart as a separate, earlier era — it's the
same five habits, exercised before there was a wave to name them after.

## Decision

Five verification habits, adopted as standing practice, each grounded in
real instances — pre-wave and in-wave — from this repo's own history:

### 1. Negative-test every grant or policy, not just the positive case

A policy is only proven once you've shown what it refuses, under a real
connection attempt, not inferred from the rule text.

- **NetworkPolicy default-deny** (Sub-wave 1): after scoping Prometheus,
  Pushgateway, and Grafana each to their own explicit allow-lists, a
  throwaway pod (`netpol-deny-test`, no matching `app` label) was actually
  run against all three Services. All three failed identically —
  `curl: (7) Failed to connect` — confirming default-deny was real and
  enforced, paired with the positive case already proven by a genuine
  Pushgateway push and Grafana's own successful datasource-proxy query
  through the same policies.

### 2. Live verification over config review

"The file/config says X" and "the live system actually does X" are
different claims, and only the second one matters.

- **Pre-wave, `fa910dd` (2026-08-22)**: `is_orphaned()` previously fired
  only when an identity had no `okta_username` recorded in
  `identity_map.json` at all — missing the more dangerous real case: an
  identity still mapped to an Okta account that Okta had since deactivated
  or deleted. Fixed to check live Okta validity (a freshly fetched
  `okta_valid_usernames` set) rather than stored map presence, and
  `check_identity_map_drift()` added as an independent live-vs-static pass
  producing its own `IDENTITY_MAP_DRIFT` finding type.
- **Pre-wave, `50df9b2` (2026-08-22)**: before deleting `Walkthrough_v1.md`,
  confirmed live in the repo — not assumed — that no v2/v3 file or README
  existed to supersede it. Recorded in the commit message itself as "not a
  rename/supersession," a decision made on a checked absence.
- **The NodePort SNAT-hairpin discovery** (Sub-wave 1): the working
  assumption — that `externalTrafficPolicy: Local` would preserve the real
  client IP for the Pushgateway's NodePort — was tested live with
  `tcpdump` rather than shipped on faith. Both loopback and LAN-IP source
  addresses arrived at the pod's veth SNAT'd to `10.42.0.1`, the cni0
  bridge gateway — a same-node "hairpin" case the config alone gave no
  indication of. The NetworkPolicy's ingress rule was corrected to the
  real observed source, then verified working with a real push after the
  policy was live, not before it.
- **The RBAC audit script catching its own bug** (Sub-wave 1):
  `k8s/rbac_audit.sh`'s first draft cross-referenced Prometheus's scrape
  config with a plain `grep` on the *source file*, which false-positived
  on the file's own explanatory comment. Fixed to query the *live
  ConfigMap's actual data* via `kubectl get configmap ... -o jsonpath` —
  the exact discipline the audit exists to enforce, caught against its own
  first draft.

### 3. Verify a dependency's current state before building on its historical output

Data that worked once and infrastructure that's merely quiet are not the
same as data and infrastructure that are still live — confirmed directly,
not inferred from a prior success.

- **The okta-aws-siem Okta-ingestion pipeline, confirmed stopped, not quiet**
  (Sub-wave 3): before building a cross-project session/token correlation
  panel on `okta_siem_logs`, three independent live signals were checked:
  no poller Lambda exists in the account (`aws lambda list-functions`
  shows three unrelated functions), no scheduled EventBridge rule exists
  that could invoke one (both live rules are event-pattern-based, not
  `rate()`/`cron()`), and the DynamoDB cursor table is frozen at the exact
  same timestamp as the table's most recent row — a poller that was merely
  quiet would still checkpoint forward on each run. Decision: reuse the
  table as an explicitly labeled historical snapshot, with the caveat
  carried into the panel title itself, not just this log.
  **Revision note (2026-11-20):** "Confirmed stopped" is superseded. That
  finding reflected a point-in-time check of the three signals above, and
  rows were in fact still being delivered through 2026-10-16 by a
  hand-deployed poller on okta-aws-siem-stage2's EC2 instance, whose timer
  was paused that day (see `ADR-008`'s data-accuracy note). The panel now
  reads the deduplicated `okta_siem_logs_dedup` view; the signals above are
  preserved as written.

### 4. Correct your own claims — or state honest uncertainty — when evidence doesn't cleanly resolve

- **Pre-wave, the `sns_log_review.tf` known gap** (2026-08-22, following
  `cf4b5a0`): two open items recorded plainly rather than smoothed over —
  no `aws_iam_policy`/`aws_iam_role_policy` resource exists anywhere in
  this repo's Terraform for the new `mcig-log-review` SNS topic, so
  whether the reconciliation engine's execution role can actually publish
  to it was stated as "genuinely unknown," not assumed fine because the
  `.tf` file's own comment implied a policy existed to go find; and
  `review_run()`'s live execution status was stated as unverified, not
  claimed working. (Later, in Sub-wave 1's real reconciliation run, the
  practical question was answered live — a real alert fired to that exact
  topic — closing the uncertainty with evidence rather than by review.)
- **The WIF 504-vs-403 confound** (Sub-wave 4): after fixing a missing
  IAM-Admin-API grant and a separate AWS-env-var/IMDS-timeout bug, both
  independently plausible causes of the original `504`s, the two were
  never cleanly isolated from each other — doing so would have required
  reverting a live, correct, user-approved IAM binding purely for a
  control test. Stated explicitly as an open question, not a confirmed
  finding: "plausible and consistent with what was observed... but was
  **not independently proven**."

### 5. Follow the investigation to the real root cause, even when it surfaces an uncomfortable finding

- **The cross-repo `CLAUDE.md` mixup** (contemporaneous with the pre-wave
  cleanup, `9cfe8a1` added this repo's own `CLAUDE.md` on 2026-08-22): a
  copy of this file, with this repo's content, was later found untracked
  inside `iam-auditor-ai`'s working tree during that repo's own Sub-wave 1
  investigation-before-building pass — caught by checking `git status`
  rather than assumed correct because a file existed at the expected path.
  Corrected by replacing it with a real `iam-auditor-ai` `CLAUDE.md` (see
  that repo's `ITDR_WAVE_BUILD_LOG.md` and its own `ADR-001`).
- **The `<service-account-name>` self-governance gap** (Sub-wave 4): the task was
  "add an `UNGOVERNED_SERVICE_ACCOUNT` check for GCP service accounts."
  Building it surfaced that the reconciliation engine itself had never
  been able to see the service-account it runs as — confirmed live and
  end-to-end via a real `run_reconciliation.sh` run, not a standalone
  probe, firing on `<service-account-name>@<gcp-project-id>.iam.gserviceaccount.com`
  exactly as gated. The same live run surfaced a second, unplanned finding
  (`orphan-svc`) — investigated rather than dismissed as noise, traced to
  a real pre-existing conflict in uncommitted local edits, and flagged
  rather than silently fixed, per the standing instruction not to touch
  unrelated dirty state.

## Consequences

- **Slower, and the build log is long.** Every citation above is time a
  "the diff looks right" pass wouldn't have spent — including the pre-wave
  examples, which cost real time on work with no ITDR Wave scope of its
  own. Accepted deliberately: in this repo's own history, that time is
  what caught a live-invalid identity mapping, an unroutable alert design,
  a genuinely unknown IAM gap, a wrong-repo config file, and an entitlement
  engine that didn't govern its own identity.
- **Verification artifacts (tcpdump output, live query results,
  before/after finding counts, explicitly-stated open questions) belong in
  the build log alongside the change**, not just the final passing state —
  this is why `ITDR_WAVE_BUILD_LOG.md` and `BUILD_LOG.md` both document
  dead ends and honest uncertainty, not just successes.
- **Not a correctness guarantee.** This catches a specific, recurring
  failure mode — governance or infrastructure logic that looks correct but
  was never exercised against a real denial, a real restart, or a real
  cross-check against live state — not a substitute for design review, and
  it doesn't cover failure modes that only appear under production load or
  scale this lab doesn't reproduce.
- New work in this repo — and any future wave — is expected to hold itself
  to the same five habits and to cite the specific verification performed
  (command, output, build-log section) rather than assert that something
  was verified.
