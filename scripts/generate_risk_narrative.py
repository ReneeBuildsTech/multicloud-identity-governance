#!/usr/bin/env python3
"""
generate_risk_narrative.py — Standalone, optional extension (Step 6.5.3).

Looks up a single finding from the local reconciliation ledger and asks
Claude (via Bedrock) to write a short risk narrative for it. Deliberately
NOT wired into reconcile.py or run_reconciliation.sh — this must stay a
toggleable extension, not a hard dependency of the core engine.

Usage:
    python3 generate_risk_narrative.py --identity orphan-drift-user
    python3 generate_risk_narrative.py --finding-id <id>
"""
import argparse
import boto3
import json
import os
import sqlite3
import sys

PROJECT_DIR = os.environ.get("PROJECT_DIR") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER_PATH = os.path.join(PROJECT_DIR, "db", "mcig_ledger.db")
BEDROCK_MODEL_ID = os.environ.get("MCIG_BEDROCK_MODEL_ID", "us.anthropic.claude-sonnet-4-5-20250929-v1:0")
AWS_REGION = "us-east-1"


def lookup_finding(finding_id=None, identity=None, finding_type=None):
    conn = sqlite3.connect(LEDGER_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    if finding_id:
        cur.execute("SELECT * FROM findings WHERE finding_id = ? ORDER BY run_timestamp DESC LIMIT 1", (finding_id,))
    elif identity:
        if finding_type:
            cur.execute(
                "SELECT * FROM findings WHERE identity = ? AND finding_type = ? ORDER BY run_timestamp DESC LIMIT 1",
                (identity, finding_type),
            )
        else:
            cur.execute(
                "SELECT * FROM findings WHERE identity = ? ORDER BY run_timestamp DESC LIMIT 1",
                (identity,),
            )
    else:
        raise ValueError("Must supply --finding-id or --identity")

    row = cur.fetchone()
    conn.close()
    if row is None:
        raise LookupError("No matching finding found in local ledger")
    return dict(row)


def build_prompt(finding):
    return f"""You are a cloud security analyst writing a brief risk narrative for a
finding surfaced by an automated cross-cloud identity reconciliation engine.

Finding details:
- Type: {finding['finding_type']}
- Identity: {finding['identity']}
- Detected: {finding['run_timestamp']}
- Remediated: {'Yes' if finding['remediated'] else 'No'}
- Detail: {finding['detail']}

Write a 3-4 sentence risk narrative explaining: (1) why this finding matters
from a security/compliance perspective, (2) the realistic worst-case impact
if left unaddressed, and (3) the recommended next action. Write for an
audience of security engineers and hiring managers reviewing this as a
portfolio artifact — clear, specific, no filler."""


def main():
    parser = argparse.ArgumentParser(description="Generate an AI risk narrative for a single finding")
    parser.add_argument("--finding-id", help="Exact finding ID to look up")
    parser.add_argument("--identity", help="Identity to look up (most recent finding)")
    parser.add_argument("--finding-type", help="Optional filter when using --identity")
    args = parser.parse_args()

    if not args.finding_id and not args.identity:
        parser.error("Must supply --finding-id or --identity")

    print(f"Looking up finding (finding_id={args.finding_id}, identity={args.identity}, finding_type={args.finding_type})...")
    finding = lookup_finding(args.finding_id, args.identity, args.finding_type)
    print(f"Found: {finding['finding_type']} — {finding['identity']} — {finding['run_timestamp']}\n")

    prompt = build_prompt(finding)
    print("=" * 70)
    print("PROMPT SENT TO CLAUDE:")
    print("=" * 70)
    print(prompt)
    print()

    client = boto3.client("bedrock-runtime", region_name=AWS_REGION)
    response = client.converse(
        modelId=BEDROCK_MODEL_ID,
        messages=[{"role": "user", "content": [{"text": prompt}]}],
        inferenceConfig={"maxTokens": 400, "temperature": 0.4},
    )

    narrative = response["output"]["message"]["content"][0]["text"]

    print("=" * 70)
    print(f"RESPONSE (model: {BEDROCK_MODEL_ID}):")
    print("=" * 70)
    print(narrative)
    print()
    print("(Standalone extension — not written to ledger, not wired into")
    print(" reconcile.py. Optional and toggleable by design, per ADR/6.5.3.)")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
