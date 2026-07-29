# ADR-007: Remediation Circuit Breaker

**Date:** 2026-07-28
**Status:** Accepted

## Context

Per ADR-004, the reconciliation engine automatically deactivates accounts in
Okta when an `ORPHANED_ACCOUNT` finding is detected. Automated remediation
with no upper bound carries real risk: a bug in the diff logic, a malformed
or incomplete API response from Okta/AWS/GCP, an authentication failure
misread as "all accounts absent," or an unexpected data shape could all
plausibly cause the engine to classify a large number of legitimate active
accounts as orphaned in a single run — and then act on that classification
automatically, at scale, before a human notices.

This is a materially different risk profile than a single false positive.
One incorrect deactivation is an inconvenience, correctable on review. Ten or
more incorrect deactivations in one run, executed automatically, is an
incident the automation itself would have caused.

## Decision

**Add a remediation circuit breaker.** Before executing any remediation
action for a given run, the engine counts the total number of
`ORPHANED_ACCOUNT` findings that would trigger automated deactivation. If
that count exceeds a configured threshold (default: **5**), the engine:

1. **Halts all remediation for that run** — no Okta deactivation calls are
   made
2. Fires a distinct `CIRCUIT_BREAKER_TRIPPED` SNS alert, separate from the
   normal findings alert, so it can't be missed or filtered the same way
3. Writes the full finding set to S3 and SQLite tagged `pending_review`
   instead of `remediated`
4. Requires manual review and explicit re-run (or manual remediation) before
   any of the flagged findings are acted on automatically

The threshold is configurable (environment variable, not hardcoded) so it
can be tuned as the real identity population grows, but defaults
conservatively low given this is a lab-scale environment where 5+
simultaneous legitimate orphans in one run would already be unusual.

## Consequences

**Positive:**
- Converts a potential mass-deactivation incident into a paused,
  reviewable state — the single highest-leverage safety addition available
  for this architecture
- Distinct alert type means a circuit breaker trip cannot be silently
  absorbed into normal findings-alert noise
- Threshold is tunable without a code change, so it scales with the
  environment rather than requiring a redeploy
- Directly testable in isolation (`tests/test_circuit_breaker.py`, Phase
  4.7) — a fixture with a deliberately large finding set is a
  straightforward, deterministic test case

**Negative:**
- A genuine mass-deactivation event (e.g., a real bulk offboarding) would
  also trip the breaker and require manual intervention rather than
  automatic handling — an acceptable tradeoff, since bulk legitimate
  offboarding is rare enough in this environment to warrant a human
  checkpoint anyway
- Adds one more piece of state (`pending_review` vs `remediated`) to track
  and eventually clear through manual review
- Threshold tuning is a judgment call with no universally correct number —
  documented here as a starting point (5), not a permanent constant
