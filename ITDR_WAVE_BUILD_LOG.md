# ITDR Wave — Build Log

Dedicated wave build log per CLAUDE.md's convention (separate from this repo's own `BUILD_LOG.md`). Covers Sub-wave 1 (Foundation) for `multicloud-identity-governance` (MIG). `iam-auditor-ai` (P4) gets its own copy of this same log for its own pass.

Branch: `feature/observability-hardening`.

## Sub-wave 1: Foundation

### Scope actually built
- `mig` namespace: Prometheus (static Pushgateway scrape target, plain rule-file alerting, no Operator/CRDs), Pushgateway (NodePort bridge for host-side pushes), Grafana (one dashboard, Prometheus-only datasource).
- `ansible/playbooks/provision_mig_observability.yml` — `kubernetes.core.k8s`
  module applies every manifest under `k8s/`, including the Grafana dashboard (built from the committed `dashboard.json` via
  `lookup('file', ...)`, not `kubectl create configmap --from-file`).
- Per-pod-scoped `NetworkPolicy` for all three workloads (default-deny + explicit allow-lists).
- `scripts/metrics.py` — real instrumentation wired into `reconcile.py`, `remediate.py`, and `alerting.py`, all best-effort/non-blocking.
- `k8s/rbac_audit.sh` — live per-workload RBAC sweep.

### Finding: NodePort host→pod source IP was NOT what was assumed
The plan's working assumption — that `externalTrafficPolicy: Local` on a
single-node cluster would preserve the real client IP (loopback or the VM's LAN IP) for the Pushgateway's NodePort — was wrong, and was tested live rather than shipped on faith.

Test: `tcpdump -i any -n "port 9091 or port 30091"` while curl-POSTing to both `http://127.0.0.1:30091/...` and `http://DENYLIST_ENTRY_24:30091/...`
from the same VM the k3s node runs on. Both arrived at the pod's veth as `10.42.0.1.<srcport> > 10.42.0.107.9091` — SNAT'd to `10.42.0.1`, the cni0 bridge gateway address, regardless of which host-side address was used.

Root cause: `externalTrafficPolicy: Local`'s SNAT-skip guarantee is specifically about traffic arriving from a genuinely external network
interface. Traffic that originates ON the same node as the NodePort it's calling is a "hairpin" case, and kube-proxy still masquerades it to the bridge gateway address regardless of that setting. This is the first pod on this cluster ever pushed to from *outside* the pod network — `pam-sim`'s and `grc-access-ai`'s Pushgateway pushes both originate from in-cluster
Jobs/pods, reachable via an ordinary `podSelector` rule, so this exact scenario never came up on those builds.

Fix: `k8s/pushgateway/network-policy.yaml`'s ingress rule allows `ipBlock: 10.42.0.1/32` (the real observed source) instead of the originally-planned loopback/LAN-IP `ipBlock`. Verified working after the
policy was live: a real push through the NodePort succeeded, and Prometheus scraped and served the pushed value on query (`test_metric_value` → `99`) with the policy enforced, not before it.

### Finding: `RemediationEngine` has no production trigger `remediate.py`'s `RemediationEngine` is only ever instantiated by `tests/test_circuit_breaker.py`. `run_reconciliation.sh` only invokes
`reconcile.py`; nothing in this repo calls `RemediationEngine.remediate()` outside of tests. `BUILD_LOG.md` does describe a real historical
"First Successful End-to-End Remediation Run," so it has been exercised manually at some point, but there is no current automated/scheduled path that runs it. This is a real, standing gap — not fixed here. Wiring
remediation into the automated pipeline is a functional change, not an observability one, and is out of scope for this sub-wave.

Direct consequence for this sub-wave: `RemediationEngine.remediate()` also makes real, unguarded external calls regardless of whether its input findings are synthetic — `Ledger(db_path=config.db_path)` writes to the real production ledger, `_remediate_inactive_credential()` calls real AWS
IAM (`get_access_key_ids`/`delete_access_key`) with no try/except around either call, and `_send_alert()` calls real `sns.publish()` for every alert-only finding. Calling it with plain synthetic findings and real clients would have real side effects (a real SNS notification to real subscribers, or a real AWS IAM key deletion) — confirmed by reading the method, not assumed.

Given that, `remediate()`'s metrics instrumentation
(`record_remediation_action()` + `push_metrics("mig_remediate")`) was verified only via the same mocking pattern `test_circuit_breaker.py` already uses (`boto3.client`, `AWSClient`, and `Ledger` all mocked) — see `tests/test_metrics.py`'s `mocked_engine` fixture and its four
`test_remediate_*` cases, all passing. **This is not a live/production verification of `remediate.py`'s metrics push** — only `reconcile.py`'s push was verified against the real deployed Pushgateway (see below). The gap between "instrumented and unit-tested" and "proven against a real
Pushgateway" for the `mig_remediate` job specifically remains open.

### Verified live: a real `reconcile.py` run, end to end Ran a real reconciliation (`python3 -m scripts.reconcile`, live Okta/AWS/GCP, `PUSHGATEWAY_URL` pointed at the deployed Pushgateway's NodePort):

- Real run: 12 findings (`IDENTITY_MAP_DRIFT`: 5, `MISSING_MFA`: 2,
  `ORPHANED_ACCOUNT`: 5).
- `mig_reconciliation_runs_total{status="success",job="mig_reconcile"}` → `1`
- `mig_findings_total` by type, queried from Prometheus, matched the run's
  own logged finding counts exactly (5/2/5).
- `mig_deadletter_alerts_total{job="mig_reconcile"}` → `0`
- Confirmed the same panel query resolving through **Grafana's own
  datasource proxy** (`/api/datasources/proxy/uid/prometheus/api/v1/query`),
  not just Prometheus directly — the dashboard genuinely renders this data,
  not just "the datasource is reachable."

### Side effect: this run resolved a previously-logged open gap
`BUILD_LOG.md` (committed earlier this session, before this sub-wave)
flagged `sns_log_review.tf`'s IAM grant as "genuinely unknown" — no
`aws_iam_policy`/`aws_iam_role_policy` resource exists in this repo's
terraform for any SNS topic, so it was unverified whether the reconciliation engine's execution role could actually publish to the new
`mcig-log-review` topic. This run's `review_run()` flagged 12 recurring findings and fired a real alert to that exact topic. `logs/deadletter_alerts.jsonl`'s
last modification predates this run (2026-08-04, an old test entry with a fake topic ARN) — no new entry was written, meaning the publish succeeded. That specific gap is now resolved with live evidence, not by inference. (The IAM policy still isn't in this repo's terraform — that part of the original finding stands — but the practical uncertainty "does it actually work" is answered: yes.)

### NetworkPolicy verified both directions, not just the happy path
Positive: the real push above succeeded through `pushgateway-netpol`;
Prometheus's scrape of Pushgateway shows `up`; Grafana's dashboard proxy successfully queried Prometheus through `prometheus-netpol`.

Negative: launched a throwaway pod (`netpol-deny-test`, no matching `app` label) in the `mig` namespace and attempted to reach all three
Services. All three attempts failed identically — curl exit code 7
("Failed to connect"), confirming default-deny is actually enforced, not just that the intended paths happen to work:
```
curl: (7) Failed to connect to prometheus.mig.svc.cluster.local port 9090
curl: (7) Failed to connect to pushgateway.mig.svc.cluster.local port 9091
curl: (7) Failed to connect to grafana.mig.svc.cluster.local port 3000
```

### RBAC audit: clean, and the audit script caught its own bug first
`k8s/rbac_audit.sh`'s first draft cross-referenced Prometheus's scrape config for `kubernetes_sd_configs` with a plain `grep` on the **source file** — which false-positived, because the file's own explanatory comment names `kubernetes_sd_configs` while describing its absence. Fixed to query the **live ConfigMap's actual data** via `kubectl get configmap ... -o jsonpath` instead of the file on disk — the exact discipline this
audit exists to enforce (verify live state, don't trust a document that merely describes it), caught against its own first draft.

Final live output, all three workloads:
- All three pods run as the `default` ServiceAccount with
  `automountServiceAccountToken: false` explicitly set.
- Structural check confirmed **no** `kube-api-access-*` volume is mounted
  on any of the three pods — the token is genuinely absent, not just
  declared absent in the manifest.
- `kubectl auth can-i --list --as=system:serviceaccount:mig:default` shows
  only the baseline self-review grants every authenticated identity gets
  (`selfsubjectreviews`, `selfsubjectaccessreviews`,
  `selfsubjectrulesreviews`, read-only discovery endpoints) — nothing   workload-specific, nothing elevated.
- Live scrape config confirmed to contain zero `kubernetes_sd_configs`
  occurrences — consistent with why none of these three pods need K8s API  access at all. No KUBE_PING-style finding here: with the token
  structurally absent, that class of silent dependency isn't just   unobserved, it's impossible.

### Build friction, recorded plainly
- **`ansible_python_interpreter` pitfall**: the first playbook run failed
  (`Failed to import the required Python library (kubernetes)`) because
  Ansible's interpreter auto-discovery picked up whatever venv happened to   be active in the invoking shell (`multicloud-identity-governance/venv`),
  not the interpreter `kubernetes.core.k8s` actually needs. Fixed by  pinning `ansible_python_interpreter=/usr/bin/python3` explicitly in
  `ansible/inventory/hosts.ini` rather than relying on ambient shell state — this project's own `session_start.sh` activates that exact venv
  as its documented normal workflow, so an unpinned interpreter would have silently broken this playbook for any future run from a normal session.
- The `kubernetes` Python client wasn't installed for `/usr/bin/python3`
  at all (only `ansible` itself was `~/.local`-installed) — required
  `python3 -m pip install --user kubernetes` before the module would load.
- `multicloud-identity-governance/venv` had drifted from
  `requirements.txt` — `pytest` and `python-dotenv` were missing entirely, and `boto3`/`botocore`/`certifi`/`requests` were newer, unpinned
  versions. `pip install -r requirements.txt` resynced it. Unrelated to this sub-wave's changes, but discovered while trying to run the test
  suite.
- Second Ansible re-run reported a cosmetic warning on the Grafana
  `NetworkPolicy` task ("No meaningful diff was generated, but the API may not be idempotent (only metadata.generation or metadata.resourceVersion
  were changed)") — the task still reported `ok`, not `changed`, and the play recap showed `changed=0` overall, so this did not affect the
  idempotency proof; noted rather than silently dropped.

### Known gaps carried forward (not fixed this sub-wave, on purpose)
1. `RemediationEngine` has no production trigger (above) — functional gap, not observability, out of scope.
2. `remediate.py`'s metrics push is verified via mocks only, not against the real deployed Pushgateway — a consequence of (1), not something this sub-wave attempted to work around.
3. No Alertmanager routing configured — `prometheus/rules-configmap.yaml`'s
   alerts are loaded and evaluated (visible via Prometheus's own `/alerts` API) but not routed anywhere. Per CLAUDE.md, Alertmanager routing
   (including cross-project consistency with `iam-auditor-ai`) is Sub-wave 3 scope.
4. Grafana is reachable via `kubectl port-forward` only (confirmed decision, matches `pam-sim`'s Wave 2 pattern) — no ingress route this sub-wave.

## Sub-wave 2: Detection & findings

### Occurrence-timestamp pre-check (gates the detection-latency metric's design)

Checked directly, not assumed: `scripts/ledger.py`'s schema has exactly
one timestamp column, `run_timestamp`, generated via
`datetime.now(timezone.utc)` at write time — a detection/write timestamp,
not an occurrence one. Checked every finding constructor in `scripts/diff.py`
and the upstream client code too:

| Finding type | Occurrence timestamp today? | What's available upstream but not threaded through |
|---|---|---|
| `ORPHANED_ACCOUNT` | None | Okta's raw user object has `statusChanged`; `okta_client.py::get_users()` only extracts `id`/`username`/`status` |
| `MISSING_MFA` | None | No AWS API exposes this without CloudTrail, not queried anywhere |
| `INACTIVE_CREDENTIAL` | Only `access_key_1_last_rotated` (rotation time, not occurrence) | `access_key_1_last_used_date` was available in the credential report row but not extracted |
| `GCP_SA_KEY_SPRAWL` | None | Cloud Asset Inventory's key resource may carry `validAfterTime` — unconfirmed, `gcp_client.py` only greps for the `USER_MANAGED` substring and discards the rest |
| `IDENTITY_MAP_DRIFT` | None | Pure config-vs-live-state comparison at scan time; no source event to anchor to |

**No real occurrence timestamp exists anywhere in this data model.**
Confirmed by reading the schema and every finding constructor.

**Approved fallback**: use the earliest `run_timestamp` for a given
`finding_id` as a "first-detected" proxy, explicitly labeled as
*time-since-first-detected-by-MIG*, not true occurrence-to-detection
latency, bounded below by the ~6h reconciliation cadence. To be documented
explicitly wherever the detection-latency metric is surfaced (dashboard,
future ADR) once built — not yet built as of this entry.

**Implemented now, scoped and small**: `access_key_1_last_used_date`
threaded through `aws_client.py::get_findings_data()` into
`INACTIVE_CREDENTIAL`'s `detail` — a genuinely better real occurrence
proxy than `access_key_1_last_rotated` for this one finding type, cheap
to add since the credential report row already carries it. The other four
finding types stay on the first-detected proxy only — not over-engineered
with signals that don't exist upstream. Covered by a new test,
`test_inactive_credential_carries_last_used_date_as_occurrence_proxy`
(`tests/test_diff_logic.py`). Full suite re-run: 63 passed.

### Finding: unused `msal==1.31.0` dependency in `requirements.txt`

Discovered while confirming zero Azure data sources exist in this
portfolio (see `iam-auditor-ai/ITDR_WAVE_BUILD_LOG.md`'s azure_rbac entry
for the full investigation — this repo's `ADR-006` is what that
investigation cross-references). `grep -rln "import msal"` across the
whole repo returns nothing — the dependency is listed but never imported
anywhere in `scripts/`. Almost certainly leftover from the original
pre-`ADR-006` tri-cloud plan (Azure/Entra auth was going to use MSAL),
never cleaned up when Azure was deferred.

**Not removed as part of this sub-wave.** Flagging per instruction rather
than acting unilaterally: this is unrelated to the `azure_rbac` scoring
work actually being built (that work lives entirely in `iam-auditor-ai`,
fixture-based, no Azure SDK involved at all), and dependency removal is
the kind of change that deserves its own deliberate commit rather than
riding along inside a detection-logic commit. Recommend a separate,
small cleanup pass — not urgent (an unused dependency has no runtime
effect), but real, minor drift worth closing eventually.

## Sub-wave 3: Cross-project layer

### Investigation before building (per explicit instruction)

- **Alertmanager**: confirmed live before wiring to it, not assumed — a
  real Alertmanager (`pod/alertmanager-5f7554dbcc-4c5bc`, `1/1 Running`)
  already exists in the `keycloak` namespace on this shared cluster,
  matching `grc-access-ai`'s own established pattern. Neither `mig` nor
  `iam-auditor` had an `alerting:` block configured — both genuinely
  unrouted, nothing had drifted since Sub-wave 1.
- **Correlation anchor**: re-confirmed `azure_rbac` is still fixture-only
  (no code changes since Sub-wave 2) — disqualified as an anchor. Found
  real structural overlap instead: MIG and `iam-auditor-ai` audit the
  *same* AWS account (`123456789012`, confirmed via both repos' own
  config, not inferred). Also found a real limit on that overlap before
  building around it — see below.
- **Session/token signal**: Okta's System Log API is live and reachable
  (`GET /api/v1/logs → HTTP 200`) with credentials already configured for
  MIG, unlike Azure. Found that real infrastructure for this already
  exists in `project-3-okta-siem-stage2` — a working `okta_siem_logs`
  Glue table (45,337 real rows, real session/token event types) already
  successfully joined against MIG's findings once, documented in this
  file's own P3-correlation entry above.

### Finding: P3's Okta ingestion pipeline is confirmed stopped, not quiet

A separate, flaggable finding from the correlation-anchor investigation —
infrastructure that worked, was used successfully once (the documented
join above), and silently went stale with nothing catching it until this
investigation:

- **No poller Lambda exists in the account.** `aws lambda list-functions`
  shows exactly three functions total (`rbasis-promo-check`,
  `okta-siem-responder` — a reactive failed-login handler, not an
  ingestion poller — and `compliance-monitor-ingestor`, belonging to a
  different project). Nothing named or shaped like an Okta System Log
  poller exists.
- **No scheduled EventBridge rule exists that could invoke one.** Both
  live rules (`okta-failed-logins`, `org-compliance-drift`) are
  event-pattern-based, not `rate()`/`cron()` schedules.
- **The DynamoDB cursor table (`okta-siem-cursor`) is frozen at exactly
  `2026-08-06T19:09:40.648Z`** — the identical timestamp as
  `okta_siem_logs`'s most recent row. A poller that's merely quiet (still
  scheduled, just finding nothing new) would still checkpoint forward on
  each run; this cursor hasn't moved since that exact moment, and there's
  no deployed mechanism left that could move it.

**Decision**: reuse `okta_siem_logs` as-is, explicitly labeled as a
historical snapshot (data through 2026-08-06), not a live feed. Reviving
P3's poller is out of scope for this sub-wave — that's P3's own
maintenance, not ITDR Wave. Every panel/query using this table carries
the label in its own title, not just in this doc (see the Grafana panel
below).

### Built and verified live: Alertmanager routing

`k8s/prometheus/configmap.yaml` now has an `alerting: alertmanagers:`
block pointing at `alertmanager.keycloak.svc.cluster.local:9093`.
`k8s/prometheus/network-policy.yaml` got a matching egress rule. The
shared Alertmanager's own `NetworkPolicy` (in the `keycloak` namespace —
not this repo, no accessible source-of-truth file found for it, edited
live via `kubectl apply` with the full existing spec preserved and two
new ingress entries added, mirroring the existing `grc-p1` entry exactly)
needed updating too — a Prometheus egress rule alone isn't sufficient,
NetworkPolicy is enforced on both ends.

Verified with real propagation, not just discovery:
```
$ curl .../api/v1/alertmanagers
{"activeAlertmanagers": [{"url": "http://alertmanager.keycloak.svc.cluster.local:9093/api/v2/alerts"}]}
```
Then polled a real alert (`MIGReconciliationStale`) through its actual
`pending` → `firing` transition (`for: 5m`, ~5.5 minutes observed) after
a Prometheus restart, and confirmed it — along with `iam-auditor-ai`'s
`IAMAuditorScanStale` — showing as `active` in Alertmanager's own
`/api/v2/alerts`:
```
MIGReconciliationStale | active | {alertname, job=mig_reconcile, severity=critical}
IAMAuditorScanStale    | active | {alertname, job=iam_auditor_scan, severity=critical}
```
Both namespaces' real routing confirmed end-to-end.

### Built and verified live: cross-project correlation dashboard

**Data layer**: `terraform/shared_lake_export.tf` gained a sibling
`aws_glue_catalog_table.iam_auditor_findings` for P4's existing
`source=iam-auditor/...` S3 prefix. Deliberately a different row shape
from `mcig_governance_findings` — documented in the `.tf` file itself,
not left as an unexplained inconsistency: this project's own export is
JSON Lines (one finding per line); `iam-auditor-ai`'s `ship_to_s3()`
writes one JSON object per scan run with `findings` as a nested array
(confirmed by reading a real report file). Not changed to match —
reusing the existing format was the explicit brief. Querying at
finding-granularity requires `CROSS JOIN UNNEST(findings)`.

Applied with `terraform apply -target=aws_glue_catalog_table.iam_auditor_findings`
(scoped away from an unrelated pre-existing required variable,
`alert_email`, that belongs to `sns_log_review.tf` and has nothing to do
with this table): `Apply complete! Resources: 1 added, 0 changed, 0 destroyed.`

**A real data anomaly found and explained, not hidden**: the first test
query returned `NULL` for `severity`/`findingtype` on older P4 records.
Traced to a real cause, not a schema bug: `iam-auditor-ai`'s commit
`b5f3f32` (2026-08-10) is when `Severity` computation was *first added*
to `risk_scorer.py` at all ("risk_scorer.py never actually computed this
despite the dashboard schema... treating it as a stored field") —
records from before that date genuinely don't have the field. Confirmed
by reading a real pre-fix report file directly, and confirmed the
most-recent (post-fix) partition is correctly typed
(`severity=CRITICAL`, `findingtype=policy`, etc.).

**The correlation query itself, run for real**: joins
`mcig_governance_findings` against P4's credential findings (matching on
`identity` as a substring of P4's `PolicyName`, since
`score_credentials()` embeds the username there —
`f'IAM User: {username} (credential hygiene)'` — rather than in a clean
separate column). Real execution, **zero rows** — exactly the documented
known limitation, not an error:
```
columns: [mig_identity, mig_finding_type, p4_job_id, p4_scan_time, p4_policy_name, p4_severity]
row count: 0
```
Confirmed why, live: `aws iam list-users` shows MIG's flagged lab
identities (`admin-user`, `guest-eve`, `guest-svc`, `guest-frank`) simply
don't exist as real IAM users in the shared account; `orphan-drift-user`
exists but has zero access keys (its inactive key was already deleted by
MIG's own remediation testing — see the "First Successful End-to-End
Remediation Run" entry earlier in this log); `DENYLIST_ENTRY_27` has a real active
key but is this environment's own legitimate, actively-used operational
credential, not a plausible finding for either tool. **The join
capability is real and code-verified. No honest live-fired example
exists yet.** Stated here plainly, not smoothed over.

**Grafana**: added the official `grafana-athena-datasource` plugin
(signed, no unsigned-plugin flag needed) to MIG's Grafana, with real AWS
credentials provisioned via Grafana's native `$__env{}` secret-reference
syntax — the committed `datasources-configmap.yaml` never contains the
actual key material, only a reference; the real values live in a new
Ansible-applied Secret (`mig-grafana-athena-aws-creds`), same
never-committed posture as the admin password. Grafana's own
`NetworkPolicy` needed a new HTTPS egress rule (same `ipBlock`-except-
cluster-CIDRs pattern `grc-access-ai` already established for its own
AWS egress, not invented here).

Verified via Grafana's real backend query API (`/api/ds/query`), not
just that the datasource is configured:
```
Panel 8 (Correlation):        HTTP 200, row count: 0   (the documented limitation, confirmed live)
Panel 9 (Session/token, historical): HTTP 200, row count: 10, real rows returned
```
Both panel titles carry their caveats directly (not just in this doc):
panel 8 is titled "...(KNOWN LIMITATION: no live-fired example yet)";
panel 9 is titled "...— HISTORICAL SNAPSHOT (data through 2026-08-06, NOT
live)".

### Build friction, recorded plainly

- The session/token correlation query initially returned many duplicate
  rows. Root-caused, not just patched around: MIG's ledger has ~20
  historical rows per identity (one per reconciliation run), so an
  unaggregated join against `okta_siem_logs` multiplied every real Okta
  event by every historical MIG row for that identity. Fixed with a
  `SELECT DISTINCT` CTE on the MIG side. A second, smaller duplication
  remained after that fix — traced to `okta_siem_logs` itself containing
  genuine duplicate event deliveries (consistent with Kinesis Firehose's
  at-least-once delivery semantics) — resolved with an outer
  `SELECT DISTINCT` rather than treated as a MIG-side bug, since it isn't
  one.
- `terraform plan`/`apply` initially failed on `sns_log_review.tf`'s
  `alert_email` variable, an unrelated pre-existing required variable
  with no stored value anywhere (not in `.tfvars`, not in a `TF_VAR_*`
  env var). Resolved correctly, not by fabricating a value for something
  real: scoped the plan/apply to just the new resource with `-target`,
  supplying `alert_email` only as an explicitly-unused placeholder
  (Terraform resolves all variables to build the config graph regardless
  of targeting, but `-target` guarantees that value is never actually
  used to modify the SNS subscription resource).
- A live `kubectl rollout restart` was required on both `mig`'s and
  `iam-auditor`'s Prometheus Deployments after the ConfigMap change —
  mounted ConfigMap updates don't get live-reloaded into an already-
  running Prometheus process by kubelet alone.

### Known gaps carried forward (not fixed this sub-wave, on purpose)

1. Cross-project correlation has zero live-fired examples — real
   capability, unverified in production (above).
2. `okta_siem_logs` is a static historical snapshot (through
   2026-08-06), not a live feed — P3's poller is confirmed stopped and
   not being revived here (above).
3. Alertmanager routing is now live for both namespaces, but no actual
   notification receiver (email/Slack/etc.) was configured on the shared
   Alertmanager itself — that's the Alertmanager's own config, owned by
   whichever project (`keycloak-iam-lab`) set it up, out of scope to
   change here. Alerts route correctly and are visible via Alertmanager's
   own API; whether anything downstream of Alertmanager notifies a human
   was not investigated.
