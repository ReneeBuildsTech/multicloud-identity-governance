#!/bin/bash
# session_start.sh
# Idempotent 6-check session initialization for multicloud-identity-governance v2.
# Run at the start of every work session:
#   bash ~/multicloud-identity-governance/scripts/session_start.sh

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="${PROJECT_DIR}/logs/sessions"
VENV_ACTIVATE="${PROJECT_DIR}/venv/bin/activate"

# shellcheck disable=SC1091
[ -f "${PROJECT_DIR}/.env" ] && set -a && source "${PROJECT_DIR}/.env" && set +a
[ -z "${AWS_ACCOUNT_ID:-}" ] && echo "[FAIL] AWS_ACCOUNT_ID not set — check .env" && exit 1

echo "=============================================="
echo " Multicloud Identity Governance v2 — Session Startup"
echo " $(date)"
echo "=============================================="

# 1. Clock sync
echo ""
echo "[1/6] Checking clock synchronization..."
SYNC_STATUS=$(timedatectl status | grep "synchronized" | awk '{print $NF}')
if [ "$SYNC_STATUS" != "yes" ]; then
    echo "      [WARN] Resyncing clock..."
    sudo timedatectl set-ntp false && sudo timedatectl set-ntp true && sleep 5
    SYNC_STATUS=$(timedatectl status | grep "synchronized" | awk '{print $NF}')
    [ "$SYNC_STATUS" != "yes" ] && echo "      [FAIL] Clock sync failed." && exit 1
fi
echo "      [OK] Clock synchronized"

# 2. Network
echo ""
echo "[2/6] Checking network..."
ping -c 1 -W 3 8.8.8.8 &>/dev/null || { echo "      [FAIL] No network."; exit 1; }
echo "      [OK] Network reachable"

# 3. Python venv
echo ""
echo "[3/6] Activating Python venv..."
[ ! -f "$VENV_ACTIVATE" ] && echo "      [FAIL] venv not found. Run Step 0.8." && exit 1
# shellcheck disable=SC1090
source "$VENV_ACTIVATE"
echo "      [OK] venv active: $(which python3)"

# 4. AWS auth
echo ""
echo "[4/6] Verifying AWS auth..."
CALLER=$(aws sts get-caller-identity --query 'Account' --output text 2>/dev/null || echo "FAILED")
[ "$CALLER" != "$AWS_ACCOUNT_ID" ] && echo "      [FAIL] AWS auth failed. Got: ${CALLER}" && exit 1
echo "      [OK] AWS account: ${AWS_ACCOUNT_ID} (<iam-admin-user>)"

# 5. GCP auth
echo ""
echo "[5/6] Verifying GCP auth..."
GCP_ACCOUNT=$(gcloud auth list --filter="status:ACTIVE" --format="value(account)" 2>/dev/null || echo "NONE")
if [ "$GCP_ACCOUNT" = "NONE" ] || [ -z "$GCP_ACCOUNT" ]; then
    echo "      [FAIL] No active GCP auth. Run: gcloud auth login"
    exit 1
fi
echo "      [OK] GCP active account: ${GCP_ACCOUNT}"

# 6. Start terminal logger
echo ""
echo "[6/6] Starting terminal session logger..."
SESSION_LOG="${LOG_DIR}/session-$(date +%Y%m%d-%H%M%S).log"
mkdir -p "$LOG_DIR"
echo "      [OK] Log: ${SESSION_LOG}"
echo ""
echo "=============================================="
echo " All 6 checks passed. Starting session log."
echo " Type 'exit' when done to close the recorder."
echo "=============================================="
echo ""
script -q -f "$SESSION_LOG"
