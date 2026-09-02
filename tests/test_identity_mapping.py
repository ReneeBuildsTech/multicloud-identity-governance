"""
test_identity_mapping.py — Validates IdentityMap's lookup and orphan-
detection logic in isolation from diff.py.

is_orphaned() now requires okta_valid_usernames (live Okta fetch result),
not just the static mapping file — see the live-deactivation tests below,
which cover the specific gap where a stale mapping entry (okta_username
still recorded) masked a real deactivation because the check only looked
at the mapping file, never the live Okta state.
"""

import os
import pytest

from scripts.identity_map import IdentityMap

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")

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
        "orphan-sa@DENYLIST_ENTRY_28.iam.gserviceaccount.com"
    ) == "orphan-sa"
    assert identity_map.find_by_gcp_identity("nobody@DENYLIST_ENTRY_28.iam.gserviceaccount.com") is None
