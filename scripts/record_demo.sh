#!/bin/bash
set -euo pipefail

# record_demo.sh — Records a terminal demo via asciinema, then gates the
# upload behind a gitleaks secret scan. Never uploads without a clean scan.

PROJECT_DIR="/home/user/multicloud-identity-governance"
RECORDINGS_DIR="${PROJECT_DIR}/recordings"
mkdir -p "$RECORDINGS_DIR"

NAME="${1:-}"
TIMESTAMP=$(date -u +%Y%m%d_%H%M%S)

if [ -n "$NAME" ]; then
    CAST_FILE="${RECORDINGS_DIR}/${NAME}.cast"
    if [ -f "$CAST_FILE" ]; then
        echo "WARNING: ${CAST_FILE} already exists — appending timestamp to avoid overwriting a previous take."
        CAST_FILE="${RECORDINGS_DIR}/${NAME}_${TIMESTAMP}.cast"
    fi
else
    CAST_FILE="${RECORDINGS_DIR}/mcig_demo_${TIMESTAMP}.cast"
fi

echo "=== Starting asciinema recording ==="
echo "Press Ctrl+D or type 'exit' when the demo is complete."
echo ""

asciinema rec "$CAST_FILE"

echo ""
echo "=== Recording stopped. Running secret scan before upload... ==="

if ! command -v gitleaks &> /dev/null; then
    echo "FATAL: gitleaks not found. Cannot verify recording is clean. Aborting upload."
    exit 1
fi

# gitleaks scans files/dirs, not stdin directly for arbitrary files, so we
# use --no-git mode against the single cast file
if gitleaks detect --no-git --source "$CAST_FILE" --no-banner; then
    echo ""
    echo "=== Secret scan clean. Recording ready for self-hosting. ==="
    echo "Cast file: ${CAST_FILE}"
else
    echo ""
    echo "!!! SECRET SCAN FAILED — recording flagged, do not publish. !!!"
    echo "Review ${CAST_FILE} manually and redact before using."
    exit 1
fi