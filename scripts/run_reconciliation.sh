#!/bin/bash
set -euo pipefail

# run_reconciliation.sh — Pre-flight checks + invocation wrapper for
# reconcile.py, designed to run unattended via systemd timer (no
# interactive session, no manually-exported env vars).

PROJECT_DIR="${PROJECT_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"
LOG_FILE="${PROJECT_DIR}/logs/reconcile_$(date -u +%Y%m%d_%H%M%S).log"

mkdir -p "${PROJECT_DIR}/logs"

echo "=== Pre-flight checks: $(date -u) ===" | tee -a "$LOG_FILE"

# 1. Clock sync check — signature errors (SignatureDoesNotMatch) happen
# silently otherwise, as discovered during Phase 4.4 testing
if ! chronyc tracking > /dev/null 2>&1; then
    echo "FATAL: chronyd not responding, cannot verify clock sync" | tee -a "$LOG_FILE"
    exit 1
fi
OFFSET=$(chronyc tracking | grep "System time" | awk '{print $4}')
echo "Clock offset: ${OFFSET}s" | tee -a "$LOG_FILE"

# 2. Basic network reachability — fail fast with a clear message rather
# than a confusing timeout deep in the Python client code
for HOST in api.okta.com iam.amazonaws.com sts.googleapis.com; do
    if ! curl -s --max-time 5 -o /dev/null "https://${HOST}"; then
        echo "WARNING: ${HOST} not reachable, reconciliation may fail" | tee -a "$LOG_FILE"
    fi
done

# 3. Export AWS credentials as env vars — required for GCP client's WIF
# auth chain (google-auth's AWS credential source reads env vars, not
# ~/.aws/credentials directly). See BUILD_LOG.md Phase 4.4 entry.
export AWS_ACCESS_KEY_ID=$(aws configure get aws_access_key_id)
export AWS_SECRET_ACCESS_KEY=$(aws configure get aws_secret_access_key)
export AWS_REGION=us-east-1

if [ -z "$AWS_ACCESS_KEY_ID" ] || [ -z "$AWS_SECRET_ACCESS_KEY" ]; then
    echo "FATAL: AWS credentials not found via 'aws configure get'" | tee -a "$LOG_FILE"
    exit 1
fi

echo "Pre-flight checks passed. Starting reconciliation." | tee -a "$LOG_FILE"

cd "$PROJECT_DIR"
"${PROJECT_DIR}/venv/bin/python3" -m scripts.reconcile 2>&1 | tee -a "$LOG_FILE"

EXIT_CODE=${PIPESTATUS[0]}
echo "reconcile.py exited with code: $EXIT_CODE" | tee -a "$LOG_FILE"

if [ "$EXIT_CODE" -eq 0 ]; then
    echo "Reconciliation succeeded — regenerating public status page..." | tee -a "$LOG_FILE"
    if ! "${PROJECT_DIR}/venv/bin/python3" -m scripts.generate_status 2>&1 | tee -a "$LOG_FILE"; then
        echo "WARNING: status page generation/publish failed — reconciliation itself succeeded" | tee -a "$LOG_FILE"
    fi
else
    echo "Reconciliation failed (exit $EXIT_CODE) — skipping status page update" | tee -a "$LOG_FILE"
fi

exit $EXIT_CODE
exit $EXIT_CODE