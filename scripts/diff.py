"""
diff.py — Pure comparison/classification logic. Takes already-fetched data
from Okta, AWS, and GCP (plus the identity mapping table) and produces a
list of findings. No network calls here — this is what makes it fast and
mock-free to unit test, and what lets fixture data cleanly substitute for
live API results (e.g. GCP_SA_KEY_SPRAWL simulation).
"""

import hashlib


def _finding_id(identity: str, finding_type: str) -> str:
    """
    Deterministic hash of (identity, finding_type) — per ADR-002, this is
    the stable half of the idempotency key. The same underlying drift
    condition produces the same finding_id across multiple runs, while
    ledger.py pairs it with run_timestamp to preserve run history.
    """
    raw = f"{identity}:{finding_type}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def run_diff(
    okta_valid_usernames: set[str],
    aws_findings_data: dict,
    gcp_service_accounts_with_keys: dict,
    identity_map: "IdentityMap",
) -> list[dict]:
    """
    Returns a list of finding dicts:
    [{
        "finding_id": str,
        "finding_type": str,
        "identity": str,        # canonical_id from identity_map
        "detail": dict,         # finding-specific context
    }, ...]
    """
    findings = []
    all_identities = identity_map.all_identities()

    # --- ORPHANED_ACCOUNT: cloud presence, no Okta presence ---
    for canonical_id in all_identities:
        if identity_map.is_orphaned(canonical_id):
            entry = identity_map.get(canonical_id)
            findings.append({
                "finding_id": _finding_id(canonical_id, "ORPHANED_ACCOUNT"),
                "finding_type": "ORPHANED_ACCOUNT",
                "identity": canonical_id,
                "detail": {
                    "aws_iam_user": entry.get("aws_iam_user"),
                    "gcp_identity": entry.get("gcp_identity"),
                },
            })

    # --- AWS-sourced findings: MISSING_MFA, INACTIVE_CREDENTIAL ---
    for aws_username, info in aws_findings_data.items():
        canonical_id = identity_map.find_by_aws_iam_user(aws_username)
        if canonical_id is None:
            # AWS identity with no mapping entry at all — treat the raw
            # username as the identity, since we have nothing better
            canonical_id = aws_username

        if not info.get("mfa_active", False):
            findings.append({
                "finding_id": _finding_id(canonical_id, "MISSING_MFA"),
                "finding_type": "MISSING_MFA",
                "identity": canonical_id,
                "detail": {"aws_iam_user": aws_username},
            })

        if info.get("has_any_key") and not info.get("access_key_1_active", True):
            # access_key_1_active=False but the key still exists (not
            # deleted) — that's the INACTIVE_CREDENTIAL condition
            findings.append({
                "finding_id": _finding_id(canonical_id, "INACTIVE_CREDENTIAL"),
                "finding_type": "INACTIVE_CREDENTIAL",
                "identity": canonical_id,
                "detail": {
                    "aws_iam_user": aws_username,
                    "access_key_1_last_rotated": info.get("access_key_1_last_rotated"),
                },
            })

    # --- GCP_SA_KEY_SPRAWL: service accounts with USER_MANAGED keys ---
    for sa_email, keys in gcp_service_accounts_with_keys.items():
        canonical_id = identity_map.find_by_gcp_identity(sa_email)
        if canonical_id is None:
            canonical_id = sa_email

        user_managed_keys = [k for k in keys if k["key_type"] == "USER_MANAGED"]
        if user_managed_keys:
            findings.append({
                "finding_id": _finding_id(canonical_id, "GCP_SA_KEY_SPRAWL"),
                "finding_type": "GCP_SA_KEY_SPRAWL",
                "identity": canonical_id,
                "detail": {
                    "gcp_identity": sa_email,
                    "key_ids": [k["key_id"] for k in user_managed_keys],
                },
            })

    return findings