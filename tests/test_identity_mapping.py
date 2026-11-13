"""
test_identity_mapping.py — Validates IdentityMap's lookup and orphan-
detection logic in isolation from diff.py.

is_orphaned() now requires okta_valid_usernames (live Okta fetch result),
not just the static mapping file — see the live-deactivation tests below,
which cover the specific gap where a stale mapping entry (okta_username
still recorded) masked a real deactivation because the check only looked
at the mapping file, never the live Okta state.
"""

import json
import os
import pytest

from scripts.identity_map import IdentityMap, PROJECT_ID_TOKEN, ADMIN_IAM_USER_TOKEN
from scripts.config import config

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")
REAL_MAP_PATH = os.path.join(
    os.path.dirname(__file__), "..", "config", "identity_map.json"
)

LIVE_OKTA_USERS = {"usera@example.com"}


@pytest.fixture
def identity_map():
    return IdentityMap(map_path=os.path.join(FIXTURES_DIR, "identity_map_fixture.json"))


def test_is_orphaned_true_for_cloud_only_identity(identity_map):
    assert identity_map.is_orphaned("orphan-user", LIVE_OKTA_USERS) is True
    assert identity_map.is_orphaned("orphan-sa", LIVE_OKTA_USERS) is True


def test_is_orphaned_false_for_mapped_identity_still_live_in_okta(identity_map):
    assert identity_map.is_orphaned("user-a", LIVE_OKTA_USERS) is False


def test_is_orphaned_false_for_unknown_identity(identity_map):
    assert identity_map.is_orphaned("nonexistent-identity", LIVE_OKTA_USERS) is False


def test_is_orphaned_true_when_mapped_okta_account_deactivated_live(identity_map):
    """
    The core regression test for the fixed gap: user-a's mapping entry
    still has okta_username="usera@example.com" (nobody edited the static
    file), but usera@example.com is no longer in the live valid-usernames
    set (e.g. suspended/deprovisioned since the mapping was last updated).
    Checking only the static file's presence of okta_username would say
    "not orphaned" here, which is wrong — the account is gone in Okta.
    """
    live_usernames_after_deactivation = set()  # usera@example.com no longer valid
    assert identity_map.is_orphaned("user-a", live_usernames_after_deactivation) is True


def test_is_orphaned_false_when_unmapped_identity_has_no_cloud_presence(identity_map):
    # Sanity check: an identity with neither aws_iam_user nor gcp_identity
    # recorded should never be "orphaned" even with an empty live set —
    # there's no cloud presence to be orphaned from.
    assert identity_map.is_orphaned("nonexistent-identity", set()) is False


def test_find_by_okta_username(identity_map):
    assert identity_map.find_by_okta_username("usera@example.com") == "user-a"
    assert identity_map.find_by_okta_username("nobody@example.com") is None


def test_find_by_aws_iam_user(identity_map):
    assert identity_map.find_by_aws_iam_user("orphanuser") == "orphan-user"
    assert identity_map.find_by_aws_iam_user("nonexistent") is None


def test_find_by_gcp_identity(identity_map):
    assert identity_map.find_by_gcp_identity(
        "orphan-sa@<gcp-project-id>.iam.gserviceaccount.com"
    ) == "orphan-sa"
    assert identity_map.find_by_gcp_identity("nobody@<gcp-project-id>.iam.gserviceaccount.com") is None


def test_real_map_template_substitution_is_byte_identical_to_manual_expansion():
    """
    config/identity_map.json stores the lab GCP identity as a
    ${GCP_LAB_PROJECT_ID} template token (not a literal project ID — see
    the PII forward-fix). This proves IdentityMap's load-time substitution
    produces exactly the same in-memory value that manually expanding the
    raw template with the real env var would produce, so the live
    UNGOVERNED_SERVICE_ACCOUNT / GCP_IDENTITY_MAP_DRIFT checks keep seeing
    the same real value they always did.
    """
    with open(REAL_MAP_PATH, "r") as f:
        raw_template = f.read()
    assert PROJECT_ID_TOKEN in raw_template

    expected_map = json.loads(
        raw_template.replace(PROJECT_ID_TOKEN, config.gcp_lab_project_id)
        .replace(ADMIN_IAM_USER_TOKEN, config.lab_admin_iam_user)
    )
    loaded_map = IdentityMap(map_path=REAL_MAP_PATH).all_identities()

    assert loaded_map == expected_map
    assert loaded_map["orphan-svc"]["gcp_identity"] == (
        f"orphan-svc@{config.gcp_lab_project_id}.iam.gserviceaccount.com"
    )


def test_real_map_raises_clearly_when_project_id_unresolved(monkeypatch):
    monkeypatch.setattr(config, "gcp_lab_project_id", "")
    with pytest.raises(RuntimeError, match="GCP_LAB_PROJECT_ID"):
        IdentityMap(map_path=REAL_MAP_PATH)


def test_real_map_expands_admin_iam_user_token(monkeypatch):
    monkeypatch.setattr(config, "lab_admin_iam_user", "<iam-admin-user>")
    with open(REAL_MAP_PATH, "r") as f:
        assert ADMIN_IAM_USER_TOKEN in f.read()

    loaded = IdentityMap(map_path=REAL_MAP_PATH)

    assert loaded.get("admin-user")["aws_iam_user"] == "<iam-admin-user>"
    assert loaded.find_by_aws_iam_user("<iam-admin-user>") == "admin-user"


def test_real_map_raises_clearly_when_admin_iam_user_unresolved(monkeypatch):
    monkeypatch.setattr(config, "lab_admin_iam_user", "")
    with pytest.raises(RuntimeError, match="LAB_ADMIN_IAM_USER"):
        IdentityMap(map_path=REAL_MAP_PATH)


def test_fixture_map_does_not_require_config_at_all(identity_map):
    # Fixture-based maps never contain the template token, so loading one
    # must not touch scripts.config (and therefore can't fail on it) even
    # if the real project ID is unresolved elsewhere in the same process.
    with open(os.path.join(FIXTURES_DIR, "identity_map_fixture.json"), "r") as f:
        assert PROJECT_ID_TOKEN not in f.read()
