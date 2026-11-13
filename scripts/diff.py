"""
diff.py — Pure comparison/classification logic. Takes already-fetched data
from Okta, AWS, and GCP (plus the identity mapping table) and produces a
list of findings. No network calls here — this is what makes it fast and
mock-free to unit test, and what lets fixture data cleanly substitute for
live API results (e.g. GCP_SA_KEY_SPRAWL simulation).
"""

import hashlib
from datetime import datetime, timezone

# GCP coverage expansion, finding type 2: GCP_SA_KEY_ROTATION_DRIFT.
# 90 days is a real, citable industry-standard threshold -- the CIS
# Google Cloud Platform Foundation Benchmark's actual documented
# recommendation ("Ensure User-Managed/External Keys for Service
# Accounts are Rotated Every 90 Days or Fewer"), not invented for this
# check. Investigated the real GCP IAM Admin API live before picking
# this: it exposes key creation/expiry timestamps and key_type, but no
# "last used" signal at all for service account keys (confirmed
# empirically against <gcp-project-id>, not assumed) -- so AGE is the only
# real, available proxy, same category of constraint AWS's own
# INACTIVE_CREDENTIAL check documents for its own last_rotated field.
SERVICE_ACCOUNT_KEY_MAX_AGE_DAYS = 90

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
    its own service account, <service-account-name>, was itself ungoverned by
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
    roles and why. Proven live against <gcp-project-id> (2026-09-17): the
    real project IAM policy grants roles/owner to the human account
    owner (user:owner@example.com) — a genuine, currently-live
    example of this finding, not a hypothetical — while
    <service-account-name>'s roles/cloudasset.viewer/roles/iam.securityReviewer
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


def check_service_account_key_rotation_drift(
    gcp_key_metadata: dict, identity_map: "IdentityMap", reference_time: datetime = None
) -> list[dict]:
    """
    GCP_SA_KEY_ROTATION_DRIFT (GCP coverage expansion, finding type 2).
    New capability with no AWS-side mirror to reuse — AWS's own
    INACTIVE_CREDENTIAL check has a genuine last-used signal
    (aws_client.py's credential report); GCP's real IAM Admin API has no
    equivalent for service account keys at all. Investigated live
    against <gcp-project-id> before building this (see BUILD_LOG.md/
    HANDOFF.md): list_service_account_keys() returns key creation/expiry
    timestamps and key_type, never a usage timestamp. So this check is
    honestly scoped to key AGE (creation date vs. now), not usage — the
    only real, available signal, not a stand-in for what usage-based
    drift would show.

    Scoped to USER_MANAGED keys only. SYSTEM_MANAGED keys — Google's
    own, on a real ~2-year Google-managed rotation cycle, confirmed live
    against <gcp-project-id>'s two actual keys (both SYSTEM_MANAGED, created
    2026-07-29, valid until 2028-07-28) — are never flagged: their
    rotation isn't the account holder's responsibility, and flagging one
    would be a false positive against a lifecycle Google itself already
    manages correctly.

    One finding per identity, aggregating every overdue key it holds
    into detail["overdue_keys"] — same aggregation shape
    GCP_SA_KEY_SPRAWL and OVERLY_PERMISSIVE_IAM_BINDING already use for
    an identity's multiple keys/bindings.

    reference_time defaults to real UTC now; overridable so tests are
    deterministic rather than depending on wall-clock time at run time —
    no other check in this module needs real date arithmetic, so this is
    the first (and only) one that takes a time-injection parameter.
    """
    if reference_time is None:
        reference_time = datetime.now(timezone.utc)

    findings = []
    for sa_email, keys in gcp_key_metadata.items():
        overdue_keys = []
        for key in keys:
            if key["key_type"] != "USER_MANAGED":
                continue

            created_at = datetime.fromisoformat(key["created_at"])
            age_days = (reference_time - created_at).days
            if age_days > SERVICE_ACCOUNT_KEY_MAX_AGE_DAYS:
                overdue_keys.append({**key, "age_days": age_days})

        if not overdue_keys:
            continue

        canonical_id = identity_map.find_by_gcp_identity(sa_email)
        if canonical_id is None:
            canonical_id = sa_email

        findings.append({
            "finding_id": _finding_id(canonical_id, "GCP_SA_KEY_ROTATION_DRIFT"),
            "finding_type": "GCP_SA_KEY_ROTATION_DRIFT",
            "identity": canonical_id,
            "detail": {
                "gcp_identity": sa_email,
                "overdue_keys": overdue_keys,
                "max_age_days": SERVICE_ACCOUNT_KEY_MAX_AGE_DAYS,
                "reason": (
                    f"User-managed key(s) older than {SERVICE_ACCOUNT_KEY_MAX_AGE_DAYS} "
                    "days (CIS GCP Foundations Benchmark rotation recommendation)"
                ),
            },
        })

    return findings


def check_gcp_identity_map_drift(
    live_gcp_service_accounts: set[str],
    gcp_iam_bindings: list[dict],
    identity_map: "IdentityMap",
) -> list[dict]:
    """
    GCP_IDENTITY_MAP_DRIFT (GCP coverage expansion, finding type 3).
    Mirrors check_identity_map_drift()'s two-direction shape
    (STALE_MAPPING, UNMAPPED_LIVE_*), but — checked empirically before
    assuming symmetry with the AWS/Okta side, per this session's explicit
    instruction — the two directions need TWO DIFFERENT real GCP data
    sources, not the one okta_valid_usernames set both directions share
    on the Okta side. No new fetch was added for this: both inputs are
    already fetched by existing sources (fetch_gcp_service_accounts,
    fetch_gcp_iam_bindings) for GCP_SA_KEY_SPRAWL/UNGOVERNED_SERVICE_ACCOUNT
    and OVERLY_PERMISSIVE_IAM_BINDING respectively — this is pure new
    diff logic on already-fetched data, no new reconcile.py source, no
    new test_failure_injection.py mock needed (there is no new
    independently-failing fetch to guard).

    STALE_MAPPING: compares identity_map.json's gcp_identity entries
    against live_gcp_service_accounts (list_service_accounts()'s real
    existence set) — an EXISTENCE check, same semantics as the Okta
    side's "no longer live." Investigated whether search_all_iam_policies
    could serve this direction instead, since it was the API this
    session was pointed at first: it can't. <gcp-project-id>'s ONLY currently-
    mapped gcp_identity (orphan-svc) is a real, live, correctly-mapped
    service account that happens to hold zero IAM bindings right now —
    confirmed live 2026-09-17, search_all_iam_policies's real member set
    does not include it at all. A bindings-based comparison would have
    produced a FALSE stale-mapping finding against a real, valid
    mapping; existence (list_service_accounts()) is the correct basis.

    UNMAPPED_LIVE_PRINCIPAL: compares identity_map.json's gcp_identity
    entries against every real, individual principal actively holding an
    IAM binding on the project (user:/serviceAccount: member types only
    — see below), via get_iam_policy_bindings()'s already-proven-live
    search_all_iam_policies data. This IS the direction that API is the
    right source for: two real, live, non-fabricated examples exist on
    <gcp-project-id> today — the human account owner
    (user:owner@example.com, roles/owner) and <service-account-name>
    itself (roles/cloudasset.viewer + roles/iam.securityReviewer) —
    neither has an identity_map.json entry. <service-account-name> surfacing
    here too, alongside UNGOVERNED_SERVICE_ACCOUNT's own separate
    detection of the exact same real gap, is expected overlap, not a
    bug: that check only ever enumerates service accounts
    (list_service_accounts()), so it structurally cannot see a human
    principal like Renee's own account at all — this check's IAM-policy-
    binding basis is the only one of the two that covers every principal
    TYPE holding real project access, human or non-human alike.

    Only user:/serviceAccount: member-type prefixes are treated as
    candidate identities for the unmapped check. principalSet: members
    (this project's real WIF federation binding,
    principalSet://.../workloadIdentityPools/mcig-aws-pool/
    attribute.account_id/123456789012, is a live, real example) describe
    an external trust boundary, not an individual identity
    identity_map.json's schema is designed to represent — flagging one
    would be permanent, unfixable noise every run, not a real, actionable
    gap. group:/domain: member types would get the same treatment if
    they ever appeared in this project's real data; none currently do.
    """
    findings = []
    all_identities = identity_map.all_identities()

    # --- STALE_MAPPING: mapped gcp_identity no longer a live service account ---
    for canonical_id, entry in all_identities.items():
        gcp_identity = entry.get("gcp_identity")
        if gcp_identity and gcp_identity not in live_gcp_service_accounts:
            findings.append({
                "finding_id": _finding_id(canonical_id, "GCP_IDENTITY_MAP_DRIFT"),
                "finding_type": "GCP_IDENTITY_MAP_DRIFT",
                "identity": canonical_id,
                "detail": {
                    "drift_type": "STALE_MAPPING",
                    "mapped_gcp_identity": gcp_identity,
                    "reason": "gcp_identity recorded in identity_map.json is not a live GCP service account",
                },
            })

    # --- UNMAPPED_LIVE_PRINCIPAL: real IAM-binding-holding identity, no map entry ---
    mapped_gcp_identities = {
        entry.get("gcp_identity")
        for entry in all_identities.values()
        if entry.get("gcp_identity")
    }

    live_principal_identities = set()
    for binding in gcp_iam_bindings:
        prefix, sep, raw_identity = binding["member"].partition(":")
        if not sep or prefix not in ("user", "serviceAccount"):
            continue
        live_principal_identities.add(raw_identity)

    for live_identity in live_principal_identities:
        if live_identity not in mapped_gcp_identities:
            findings.append({
                "finding_id": _finding_id(live_identity, "GCP_IDENTITY_MAP_DRIFT"),
                "finding_type": "GCP_IDENTITY_MAP_DRIFT",
                "identity": live_identity,
                "detail": {
                    "drift_type": "UNMAPPED_LIVE_PRINCIPAL",
                    "reason": "Live GCP principal holds a real IAM binding but has no entry in identity_map.json",
                },
            })

    return findings


# GCP coverage expansion, finding type 4 (the last of the 4 locked-in
# finding types): PUBLIC_GCS_BUCKET. allUsers/allAuthenticatedUsers are
# GCP's own real, documented special IAM member identifiers -- literal
# strings, no "type:" prefix, unlike user:/serviceAccount:/group:/domain:
# -- meaning "anyone on the internet" / "any Google account holder"
# respectively. Not invented vocabulary.
PUBLIC_GCS_MEMBERS = frozenset({"allUsers", "allAuthenticatedUsers"})


def check_public_gcs_buckets(gcp_iam_bindings: list[dict]) -> list[dict]:
    """
    PUBLIC_GCS_BUCKET (GCP coverage expansion, finding type 4 -- the
    last of the 4 locked-in finding types for this effort). Mirrors
    AWS's S3-public-access concept using GCP's own real "public member"
    identifiers.

    ## No real bucket exists to validate this against -- confirmed, not assumed

    <gcp-project-id> has ZERO GCS buckets today, confirmed three independent
    ways before writing any code: `gcloud storage buckets list`, `gsutil
    ls`, and Cloud Asset Inventory's own `search_all_resources` for
    `storage.googleapis.com/Bucket` all returned empty, with the Storage
    API confirmed `ENABLED` on the project (so this is a genuine "nothing
    here" result, not a permission/API-not-enabled gap). This is the
    first finding type in this effort with no real resource to validate
    ANY branch against, positive or negative -- unlike finding type 2
    (no real USER_MANAGED key, but two real SYSTEM_MANAGED keys proved
    the negative path) or finding type 3 (both directions had real
    examples). Explicit decision (see HANDOFF.md): build the real,
    correct logic and test it entirely via clearly-labeled synthetic
    fixture data rather than create a real public bucket just to have
    something to point this at -- this repo's own BUILD_LOG.md documents
    a real incident from public-bucket exposure before; deliberately not
    repeating that for a test fixture.

    ## No new fetch, no new dependency -- reuses get_iam_policy_bindings()

    Cloud Asset Inventory's search_all_iam_policies (get_iam_policy_bindings(),
    finding type 1) is scoped to the whole project with no per-resource-
    type filtering, and already proven live to surface IAM policies for
    multiple real resource types uniformly with no special configuration
    (a project-level policy and a service-account resource-level policy,
    both returned by the exact same call). GCS buckets are a documented
    Cloud Asset Inventory-supported resource type for this same API.
    google-cloud-storage (the direct GCS client library) is not an
    existing dependency of this project -- adding it just for this one
    check, when the already-proven, already-installed CAI call plausibly
    covers it for free, was rejected in favor of reusing what's already
    proven, consistent with "stay in Cloud Asset Inventory/IAM API
    free-tier territory." Flagged honestly: this reuse is inferred from
    CAI's documented resource-type coverage and this session's own
    established multi-resource-type precedent, NOT independently live-
    verified against a real bucket's IAM policy on this project, since
    none exists to verify against.

    ## Deliberately distinct from OVERLY_PERMISSIVE_IAM_BINDING (finding type 1)

    That check flags WHICH role is granted (roles/owner, roles/editor,
    service-account impersonation roles), regardless of WHO holds it.
    This check flags WHO holds a binding (allUsers/allAuthenticatedUsers),
    regardless of WHICH role -- even a narrow, read-only role
    (roles/storage.objectViewer) granted to allUsers is a real public-
    exposure risk that OVERLY_PERMISSIVE_IAM_BINDING's role-based
    classification would never catch, since that role was never in
    OVERLY_PERMISSIVE_ROLES to begin with. The two checks would only
    both ever fire on the same binding in the (not currently observed,
    since no bucket exists) extreme case of an admin-level role granted
    to allUsers -- expected, complementary overlap if it ever happened,
    same category already documented for UNGOVERNED_SERVICE_ACCOUNT/
    GCP_IDENTITY_MAP_DRIFT's overlap on <service-account-name>.

    No identity_map parameter, unlike every other GCP check here --
    identity_map.json's schema has no concept of a GCS bucket at all
    (its gcp_identity field is only ever used for service account
    emails across every real entry this effort has seen), so there is
    nothing to resolve through it; the bucket name itself is the
    identity this finding is about.

    Only resources that look like GCS buckets (name containing
    "storage.googleapis.com" and "/buckets/", matching GCS's real
    resource-name convention, "//storage.googleapis.com/projects/_/
    buckets/<name>") are considered -- the same project-scoped search
    also returns non-bucket resources (the project itself, service
    accounts), which must never be misread as bucket findings.
    """
    findings = []
    for binding in gcp_iam_bindings:
        resource = binding["resource"]
        if "storage.googleapis.com" not in resource or "/buckets/" not in resource:
            continue

        member = binding["member"]
        if member not in PUBLIC_GCS_MEMBERS:
            continue

        bucket_name = resource.rsplit("/buckets/", 1)[-1]
        role = binding["role"]

        findings.append({
            "finding_id": _finding_id(f"{bucket_name}:{role}:{member}", "PUBLIC_GCS_BUCKET"),
            "finding_type": "PUBLIC_GCS_BUCKET",
            "identity": bucket_name,
            "detail": {
                "bucket": bucket_name,
                "resource": resource,
                "member": member,
                "role": role,
                "reason": f"Bucket IAM policy grants {role} to {member} -- publicly/broadly exposed",
            },
        })

    return findings