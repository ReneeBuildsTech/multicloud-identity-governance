"""
diff.py — Pure comparison/classification logic. Takes already-fetched data
from Okta, AWS, and GCP (plus the identity mapping table) and produces a
list of findings. No network calls here — this is what makes it fast and
mock-free to unit test, and what lets fixture data cleanly substitute for
live API results (e.g. GCP_SA_KEY_SPRAWL simulation).
"""

import hashlib

# GCP coverage expansion, finding type 1: OVERLY_PERMISSIVE_IAM_BINDING.
# A static, curated set of real GCP role names, not an invented
# "riskiness score" -- same modeling choice ciem-engine's
# ADMIN_POLICY_NAMES/is_admin_level() already made for the identical
# real-world problem on the AWS side.
#
# roles/owner and roles/editor are GCP's real basic/primitive roles --
# the AWS-AdministratorAccess-equivalent "wildcard" analog Google's own
# IAM documentation explicitly recommends against granting, in favor of
# predefined/custom least-privilege roles. roles/viewer is deliberately
# NOT included -- it's read-only, not an overly-permissive write/admin
# risk.
#
# roles/iam.serviceAccountUser and roles/iam.serviceAccountTokenCreator
# are the GCP analog of AWS's PassRole risk: either lets the holder act
# as -- or mint OAuth tokens for -- a service account, a real privilege-
# escalation path when granted too broadly (project-wide rather than
# scoped to one specific service account resource).
OVERLY_PERMISSIVE_ROLES = frozenset({
    "roles/owner",
    "roles/editor",
    "roles/iam.serviceAccountUser",
    "roles/iam.serviceAccountTokenCreator",
})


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

    # --- ORPHANED_ACCOUNT: cloud presence, no *live* Okta presence ---
    for canonical_id in all_identities:
        if identity_map.is_orphaned(canonical_id, okta_valid_usernames):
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
                    # Occurrence-time proxy for this finding type (ITDR
                    # Wave Sub-wave 2) — last_rotated is creation/rotation
                    # time, not when the key went inactive; last_used_date
                    # is the closer real signal. ledger.py has no genuine
                    # occurrence column, only a detection/write timestamp,
                    # so this is threaded through explicitly rather than
                    # left for the detection-latency metric to fall back
                    # to first-detected-in-ledger for this one type too.
                    "access_key_1_last_used_date": info.get("access_key_1_last_used_date"),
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


def check_identity_map_drift(
    okta_valid_usernames: set[str], identity_map: "IdentityMap"
) -> list[dict]:
    """
    Detects drift between config/identity_map.json and live Okta state —
    independent of run_diff()'s findings, since drift can exist even for
    identities with no cloud presence (and therefore no ORPHANED_ACCOUNT
    finding to piggyback on).

    Two directions, both real risks:

      STALE_MAPPING: an okta_username is recorded in the map, but it's no
      longer in the live valid-usernames set. This is the same live-vs-
      static gap that made is_orphaned() wrong before it took
      okta_valid_usernames — this check surfaces it explicitly as its own
      finding so someone corrects the map, rather than relying on it only
      showing up indirectly through ORPHANED_ACCOUNT for identities that
      happen to also have cloud presence.

      UNMAPPED_LIVE_USER: a live, valid Okta user has no entry anywhere in
      the map. Not dangerous by itself, but it means if this person is
      ever granted AWS/GCP access, find_by_aws_iam_user() /
      find_by_gcp_identity() won't resolve them to a canonical identity —
      orphan detection silently won't cover them until someone adds the
      mapping.

    Returns findings in the same shape as run_diff(), finding_type
    "IDENTITY_MAP_DRIFT", so they flow through the same ledger/alert path.
    """
    findings = []
    all_identities = identity_map.all_identities()

    # --- STALE_MAPPING: mapped okta_username no longer live ---
    for canonical_id, entry in all_identities.items():
        okta_username = entry.get("okta_username")
        if okta_username and okta_username not in okta_valid_usernames:
            findings.append({
                "finding_id": _finding_id(canonical_id, "IDENTITY_MAP_DRIFT"),
                "finding_type": "IDENTITY_MAP_DRIFT",
                "identity": canonical_id,
                "detail": {
                    "drift_type": "STALE_MAPPING",
                    "mapped_okta_username": okta_username,
                    "reason": "okta_username recorded in identity_map.json is no longer a valid live Okta user",
                },
            })

    # --- UNMAPPED_LIVE_USER: live Okta user with no mapping entry ---
    mapped_okta_usernames = {
        entry.get("okta_username")
        for entry in all_identities.values()
        if entry.get("okta_username")
    }
    for live_username in okta_valid_usernames:
        if live_username not in mapped_okta_usernames:
            findings.append({
                "finding_id": _finding_id(live_username, "IDENTITY_MAP_DRIFT"),
                "finding_type": "IDENTITY_MAP_DRIFT",
                "identity": live_username,
                "detail": {
                    "drift_type": "UNMAPPED_LIVE_USER",
                    "reason": "Live, valid Okta user has no entry in identity_map.json",
                },
            })

    return findings


def check_ungoverned_service_accounts(
    live_gcp_service_accounts: set[str], identity_map: "IdentityMap"
) -> list[dict]:
    """
    ITDR Wave Sub-wave 4 (NHI governance). Deliberately narrow scope, not
    a general non-human-identity framework — see ITDR_WAVE_BUILD_LOG.md
    for the investigation that led here and everything explicitly ruled
    out (AWS IAM role governance, redefining ORPHANED_ACCOUNT for service
    accounts, an MFA-equivalent for NHIs, extending INACTIVE_CREDENTIAL to
    roles).

    Reuses check_identity_map_drift()'s UNMAPPED_LIVE_USER pattern exactly
    — live source of truth vs. static map, one direction only — pointed
    at GCP service accounts instead of Okta users. Does NOT reuse
    is_orphaned()/ORPHANED_ACCOUNT: that check's "no Okta presence = risk"
    model doesn't generalize to service accounts, which have no Okta
    presence by design, not as an anomaly (investigated and confirmed
    before building this, not assumed).

    UNGOVERNED_SERVICE_ACCOUNT: a live, real, enabled GCP service account
    exists in the project but has no entry anywhere in identity_map.json.
    This is the reconciliation engine's own blind spot made concrete —
    its own service account, DENYLIST_ENTRY_29, was itself ungoverned by
    this exact definition until this check existed to say so.
    """
    findings = []
    all_identities = identity_map.all_identities()

    mapped_gcp_identities = {
        entry.get("gcp_identity")
        for entry in all_identities.values()
        if entry.get("gcp_identity")
    }

    for sa_email in live_gcp_service_accounts:
        if sa_email not in mapped_gcp_identities:
            findings.append({
                "finding_id": _finding_id(sa_email, "UNGOVERNED_SERVICE_ACCOUNT"),
                "finding_type": "UNGOVERNED_SERVICE_ACCOUNT",
                "identity": sa_email,
                "detail": {
                    "gcp_identity": sa_email,
                    "reason": "Live, enabled GCP service account has no entry in identity_map.json",
                },
            })

    return findings


def check_overly_permissive_iam_bindings(
    gcp_iam_bindings: list[dict], identity_map: "IdentityMap"
) -> list[dict]:
    """
    OVERLY_PERMISSIVE_IAM_BINDING (GCP coverage expansion, finding type
    1). Mirrors AWS's wildcard/PassRole-style risk using GCP's own real
    role names — see OVERLY_PERMISSIVE_ROLES above for exactly which
    roles and why. Proven live against DENYLIST_ENTRY_28 (2026-09-17): the
    real project IAM policy grants roles/owner to the human account
    owner (user:owner@example.com) — a genuine, currently-live
    example of this finding, not a hypothetical — while
    DENYLIST_ENTRY_29's roles/cloudasset.viewer/roles/iam.securityReviewer
    and its own roles/iam.workloadIdentityUser binding are correctly NOT
    flagged (none are in OVERLY_PERMISSIVE_ROLES).

    One finding per identity, aggregating every overly-permissive
    binding that identity holds into `detail["bindings"]` — same
    aggregation shape run_diff()'s GCP_SA_KEY_SPRAWL check already uses
    for an identity's multiple user-managed keys, rather than one
    finding per binding.

    gcp_iam_bindings' `member` strings carry a type prefix
    (`serviceAccount:`, `user:`, `principalSet://...`, etc., per Cloud
    Asset Inventory's own format) — stripped before resolving against
    identity_map.json's bare identity strings via find_by_gcp_identity(),
    same prefix the real member strings this session's investigation
    observed actually carry. Falls back to the raw member string when no
    mapping entry resolves it (e.g. the project owner's own human
    account, which identity_map.json has no entry for at all — a real,
    expected outcome for this project, not a bug), same fallback pattern
    run_diff()'s GCP_SA_KEY_SPRAWL check already uses.
    """
    by_identity: dict[str, list[dict]] = {}

    for binding in gcp_iam_bindings:
        if binding["role"] not in OVERLY_PERMISSIVE_ROLES:
            continue

        member = binding["member"]
        _, _, raw_identity = member.partition(":")
        raw_identity = raw_identity or member

        canonical_id = identity_map.find_by_gcp_identity(raw_identity)
        if canonical_id is None:
            canonical_id = raw_identity

        by_identity.setdefault(canonical_id, []).append({
            "resource": binding["resource"],
            "role": binding["role"],
            "gcp_identity": raw_identity,
        })

    findings = []
    for canonical_id, bindings in by_identity.items():
        findings.append({
            "finding_id": _finding_id(canonical_id, "OVERLY_PERMISSIVE_IAM_BINDING"),
            "finding_type": "OVERLY_PERMISSIVE_IAM_BINDING",
            "identity": canonical_id,
            "detail": {
                "bindings": bindings,
                "reason": "Holds one or more broad/overly-permissive GCP IAM roles (roles/owner, roles/editor, or service-account impersonation roles)",
            },
        })

    return findings