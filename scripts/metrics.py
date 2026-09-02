"""
metrics.py — Prometheus metrics + best-effort Pushgateway push for MIG's
host-side reconciliation/remediation pipeline (ITDR Wave, Sub-wave 1).

reconcile.py and remediate.py run as fresh systemd-timer-invoked processes,
not long-running servers — there is nothing for Prometheus to scrape
directly. Metrics are recorded on prometheus_client's default registry
during the run, then pushed once at the end via push_metrics(), same
pattern as grc-access-ai's certifier/cert_engine.py push_metrics().

push_to_gateway() REPLACES a job's metric group wholesale on each push
rather than accumulating it — every metric below reflects only the most
recent run's outcome, not a running total. See
k8s/prometheus/rules-configmap.yaml for how the alerting rules are shaped
around that.

Every push is best-effort and non-blocking by design: a metrics outage
must never fail the reconciliation/remediation run it's describing.
push_metrics() catches and logs, never raises.
"""

import logging
import os

from prometheus_client import Counter, Gauge, Histogram, REGISTRY, push_to_gateway

log = logging.getLogger("metrics")

RECONCILIATION_RUNS = Counter(
    "mig_reconciliation_runs_total", "Reconciliation runs this process recorded, by outcome", ["status"]
)
RECONCILIATION_DURATION = Histogram(
    "mig_reconciliation_duration_seconds", "run_reconciliation() wall-clock duration"
)
RECONCILIATION_LAST_SUCCESS = Gauge(
    "mig_reconciliation_last_success_timestamp_seconds",
    "Unix timestamp of the last successful reconciliation run — the primary "
    "staleness signal (see rules-configmap.yaml's MIGReconciliationStale), "
    "since a Gauge read directly is unaffected by push-replace semantics.",
)
FINDINGS_TOTAL = Counter(
    "mig_findings_total", "Findings produced by this run, by type", ["finding_type"]
)
REMEDIATION_ACTIONS = Counter(
    "mig_remediation_actions_total",
    "Remediation actions taken this run, by finding type and outcome",
    ["finding_type", "outcome"],
)
DEADLETTER_ALERTS = Counter(
    "mig_deadletter_alerts_total",
    "SNS publishes that failed and were dead-lettered this run (see alerting.py::_write_deadletter)",
)


def record_reconciliation_run(status: str, duration_seconds: float, findings: list[dict]) -> None:
    """
    status: "success" or "failure". findings is only meaningful when
    status == "success" — a failed run's fetch step aborted before any
    findings existed, so callers should pass [] on failure.
    """
    RECONCILIATION_RUNS.labels(status=status).inc()
    RECONCILIATION_DURATION.observe(duration_seconds)
    if status == "success":
        RECONCILIATION_LAST_SUCCESS.set_to_current_time()
        counts: dict[str, int] = {}
        for f in findings:
            counts[f["finding_type"]] = counts.get(f["finding_type"], 0) + 1
        for finding_type, count in counts.items():
            FINDINGS_TOTAL.labels(finding_type=finding_type).inc(count)


def record_remediation_action(finding_type: str, outcome: str) -> None:
    """outcome: one of auto_remediated | alert_only | circuit_breaker_tripped (ADR-007's vocabulary)."""
    REMEDIATION_ACTIONS.labels(finding_type=finding_type, outcome=outcome).inc()


def record_deadletter_alert() -> None:
    DEADLETTER_ALERTS.inc()


def push_metrics(job_name: str) -> None:
    """
    Best-effort push to PUSHGATEWAY_URL. No-op if unset (local dev, tests,
    or any environment without a deployed Pushgateway) — callers never need
    to guard this themselves. Never raises: a metrics outage must not fail
    the reconciliation/remediation run it's describing.
    """
    gateway = os.environ.get("PUSHGATEWAY_URL")
    if not gateway:
        return
    try:
        push_to_gateway(gateway, job=job_name, registry=REGISTRY)
        log.info(f"Pushed metrics to Pushgateway at {gateway} (job={job_name})")
    except Exception as e:
        log.error(f"Failed to push metrics to Pushgateway (job={job_name}): {e}")
