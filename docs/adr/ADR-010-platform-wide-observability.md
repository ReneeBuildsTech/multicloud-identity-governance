# ADR-010: Platform-wide observability — the ITDR Wave, end to end

**Date:** 2026-08-25
**Status:** Accepted

## Context

The ITDR Wave (`feature/observability-hardening`) spans two repos — this
one and `iam-auditor-ai` — across five sub-waves. Individually, each
sub-wave's build log (`ITDR_WAVE_BUILD_LOG.md` in both repos) records real
findings, bugs, and root causes as they happened, chronologically. This
ADR is deliberately not that: it's the retrospective shape of the whole
wave, told as a five-act arc, written so it can also stand on its own as
an answer to "walk me through this project's observability work" — every
act names what was built, the concrete live proof behind it, and why it
was the right next move given what the previous act had just proven or
exposed.

Companion document: `ADR-009-verification-methodology.md` (this repo) and
`iam-auditor-ai`'s `ADR-001-verification-methodology.md` name the
*discipline* applied throughout this wave. This ADR is the *narrative* —
what that discipline was applied to, and in what order.

## Decision

### Act 1 — Instrumentation parity (Sub-wave 1: Foundation)

Prometheus, Pushgateway, and Grafana were stood up in both `mig` and
`iam-auditor` namespaces, provisioned as code via Ansible
(`kubernetes.core.k8s` applying every manifest, dashboards included), each
workload wrapped in a per-pod-scoped `NetworkPolicy` (default-deny +
explicit allow-list, never namespace-wide), and instrumented with
best-effort, non-blocking metrics wired into each repo's real pipeline.

The two repos are structurally different — MIG's split
`reconcile.py`/`remediate.py` processes versus `iam-auditor-ai`'s single
linear `cron_runner.py` pipeline — and the instrumentation was adapted to
each shape rather than force-copied, which is itself the point: this
proves the pattern generalizes, not that one namespace's config was
duplicated into a second.

Live proof, both namespaces: a real, non-mock reconciliation/scan run
(MIG: 12 findings; `iam-auditor-ai`: 4 flagged items) with every resulting
metric cross-checked against Prometheus, and the same panel query
re-confirmed resolving through Grafana's own datasource-proxy API — not
just that the datasource was reachable. NetworkPolicy proven in both
directions in both namespaces: the real pushes succeeding, and a
throwaway unlabeled pod failing identically (`curl: (7)`) against all
three Services in each. RBAC audit in both namespaces: no
`kube-api-access-*` token mounted, no elevated grants, confirmed via live
`kubectl auth can-i --list`, not manifest inspection.

Real friction surfaced here that shaped later acts: a NodePort SNAT
hairpin nobody had hit before (this is the first pod on this cluster ever
pushed to from outside the pod network), independently re-verified in
`iam-auditor`'s own namespace rather than assumed to carry over; and an
RBAC audit script that caught a false-positive in its own first draft
before it caught anything real. Both are small, but they set the tone the
rest of the wave holds to — verify, don't assume, even inside the tooling
built to do the verifying.

### Act 2 — Measured detection accuracy (Sub-wave 2: Detection & findings)

Two additions, on two different axes of "does detection actually work":

- **Breadth**: a 4th finding-type category, `azure_rbac`, six rules each
  tied to a cited real source (CIS Azure Foundations Benchmark, Microsoft
  Defender for Cloud's own current recommendation text, MITRE ATT&CK),
  fixture-grounded because no live Azure tenant exists anywhere in this
  portfolio — a real, documented access constraint (`ADR-006`), not an
  unbuilt feature. `detail`-level occurrence-timestamp threading was also
  extended where real data supported it (`access_key_1_last_used_date` for
  `INACTIVE_CREDENTIAL`) and explicitly *not* invented where it didn't —
  four of five finding types stayed on a clearly labeled
  first-detected proxy rather than a fabricated occurrence signal.
- **Accuracy, measured rather than assumed**: eight structured
  known-good/known-bad/adversarial test cases were run against the real
  scoring functions *before* any code changed. Two real bugs were found
  and fixed as a direct result — a wildcard-resource matching gap and a
  silently-skipped unparseable date — with regression tests using the
  exact inputs that surfaced them. One further real limitation
  (`_is_broad_scope()`'s scope-string-only check) was found and
  deliberately left unfixed, documented rather than patched around,
  because it's a genuinely harder graph-traversal problem.

This is the wave's "how do you know detection is actually correct, not
just that it runs" chapter — the shift from a rule existing in code to a
rule's behavior being measured against cases with a known right answer.

### Act 3 — Detective-to-responsive via JIT (bridging Sub-wave 2 into Sub-wave 3)

Of all 13 rules now spanning `policy`/`credential`/`azure_rbac`,
`STALE_ROLE_ASSIGNMENT_90_DAYS` was picked as the one remediation candidate
— not for convenience, but because Azure PIM's eligible-vs-active model
exists specifically to convert exactly this condition (standing, rarely-
used privileged access) into activate-on-demand access. The live-testable
alternative, `CREDENTIALS_UNUSED_90_DAYS` (real AWS, real writes), was
explicitly rejected: building a live remediation for it would reopen the
exact "synthetic input, real destructive AWS calls" risk class already
flagged and deliberately left untriggered for this repo's own
`RemediationEngine` in Act 1. `remediate_stale_role_assignment()` is
correspondingly a state migration, not a binary remediated flag — grounded
in the real Azure Resource Manager PIM API shape
(`roleEligibilityScheduleRequests`), every result explicitly marked
simulated, citing `ADR-006` directly rather than re-explaining the
blocker.

Scoping this also closed a landmine before it could be rediscovered later:
`cron_runner.py`'s remediation dispatch would have silently mishandled any
future `azure_rbac` finding (`Changes: []`, no crash) — reproduced with a
real regression test, then fixed with an explicit branch, even though
nothing currently triggers the bad path.

This act is the wave's demonstration of restraint as a design principle:
the JIT capability was built to the same "real API shape, explicitly
labeled simulated" standard as the rest of `azure_rbac`, rather than
either skipped for being hard to verify live, or half-built with real
destructive calls to make the demo look more finished than the underlying
risk posture justifies.

### Act 4 — Unified correlation / ITDR payoff (Sub-wave 3: Cross-project layer)

Three things, all built and verified live:

- **Alertmanager routing**: both repos' Prometheus instances now point at
  a shared Alertmanager (`alertmanager.keycloak.svc.cluster.local:9093`),
  with matching `NetworkPolicy` egress on both sides and a live edit to
  the shared Alertmanager's own ingress rules. Verified with real
  propagation, not just discovery of the endpoint: after a Prometheus
  restart in each namespace, two separate alerts —
  `MIGReconciliationStale` (in `mig`) and `IAMAuditorScanStale` (in
  `iam-auditor`) — each independently transitioned `pending` → `firing`
  and were confirmed `active` in the shared Alertmanager's own
  `/api/v2/alerts`, in the same verification pass. That's two
  independently-firing alerts proving two independently-correct routing
  paths into one shared Alertmanager — not one alert shared between
  namespaces.
- **Cross-project correlation dashboard**: a new Glue table
  (`iam_auditor_findings`) alongside MIG's existing export, joined via
  Athena against `mcig_governance_findings` on identity. The real query
  returns zero rows — the honest, explained result (this lab's flagged
  identities don't overlap with real IAM users in the shared AWS account
  the way a production environment's would), not an error and not hidden.
  The join capability is real and code-verified; a live-fired example
  simply doesn't exist yet in this data. The panel title says so directly.
- **Session/token risk signal**: a historical Okta System Log dataset
  (`okta_siem_logs`, from a companion project) joined against MIG's
  findings, real rows returned — but only after confirming, via three
  independent live signals (no poller Lambda, no scheduling rule, a frozen
  DynamoDB cursor), that the source pipeline was actually stopped, not
  merely quiet. Labeled a historical snapshot in the panel title itself,
  not just in this repo's docs.
  **Revision note (2026-11-20):** "actually stopped" is superseded; see the
  revision note on `okta_siem_logs` further down. The panel now reads the
  deduplicated `okta_siem_logs_dedup` view.

This act is the actual "ITDR" payoff: two independently built detection
engines now share one response layer and one correlation surface. The
zero-row correlation result and the honestly-labeled historical snapshot
aren't gaps this ADR is glossing over — they're the verification
discipline (`ADR-009`) visibly operating on the wave's own centerpiece
feature, not just on smaller infrastructure pieces.

### Act 5 — Forward-looking NHI coverage (Sub-wave 4: NHI governance)

The entitlement engine — `check_identity_map_drift()`'s live-vs-static
comparison pattern, reused rather than reinvented — was extended to a new
`UNGOVERNED_SERVICE_ACCOUNT` finding type, scoped deliberately narrow
(GCP service accounts only; AWS IAM roles, Kubernetes RBAC, and any
MFA-equivalent or `INACTIVE_CREDENTIAL`-style check for non-human
identities all named as explicit, out-of-scope boundaries rather than left
ambiguous).

The live-fire proof was the gate the user set before this check's
credibility was accepted: a real `run_reconciliation.sh` run,
end-to-end, fired `UNGOVERNED_SERVICE_ACCOUNT` on
`<service-account-name>@<gcp-project-id>.iam.gserviceaccount.com` — this repo's own
reconciliation engine, discovering that it had never been able to see the
service account it itself runs as. The same run surfaced a second,
unplanned finding (`orphan-svc`), investigated rather than dismissed,
traced to a real conflict already present in uncommitted local edits, and
flagged rather than silently corrected.

This closes the wave's arc deliberately: an entitlement engine that began
Sub-wave 1 governing only human identities ends the wave able to see — and
flag — the non-human identity it itself runs as. It's named "forward-
looking" because the scope is intentionally narrow; the out-of-scope
boundaries are the honest map of how much further real NHI governance
would need to go.

## Consequences

**If asked to summarize this wave in one sentence**: two independently
built identity-governance pipelines went from silently running in
isolation to being instrumented, measured for detection accuracy, given a
restrained (simulated, not live-destructive) response capability, wired
into a shared correlation and alerting layer, and finally turned back on
themselves to govern the non-human identity running the governance engine.

**Named gaps, carried forward on purpose, not hidden in the summary above:**

- `RemediationEngine` (MIG) has no production trigger — a functional gap,
  not an observability one (Act 1).
- `cron_runner.py`'s (`iam-auditor-ai`) crontab trigger remains commented
  out, cause not fully traced — a scheduling gap (Act 1).
- `azure_rbac` has zero live data anywhere in this portfolio, by a real,
  documented constraint (`ADR-006`), not an oversight (Act 2/3).
- The cross-project correlation query has zero live-fired rows in this
  lab's current data (Act 4).
- `okta_siem_logs` is a static historical snapshot, not a live feed, and
  its source pipeline is confirmed stopped, not merely quiet (Act 4).
  **Revision note (2026-11-20):** "confirmed stopped" is superseded. Rows
  were still arriving through 2026-10-16 from a hand-deployed poller on
  okta-aws-siem-stage2's EC2 instance, whose timer was paused that day, so
  the table is a static snapshot as of that date. The panel now reads the
  deduplicated `okta_siem_logs_dedup` view (see `ADR-008`'s revision note).
- NHI governance covers exactly one identity class (GCP service accounts)
  of several real ones (AWS IAM roles, k8s RBAC) that remain unaddressed
  (Act 5).

None of these are corrected by this ADR — naming them plainly, in the
same document that tells the wave's success narrative, is itself the
verification discipline (`ADR-009`) being applied to how the wave
describes its own outcome, not just to the code inside it.
