"""
test_identity_map_drift.py — Validates check_identity_map_drift(), the
detection for identity_map.json going stale relative to live Okta state.
"""

import os
import pytest

from scripts.diff import check_identity_map_drift
from scripts.identity_map import IdentityMap

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture
def identity_map():
    return IdentityMap(map_path=os.path.join(FIXTURES_DIR, "identity_map_fixture.json"))


def test_no_drift_when_map_matches_live_state(identity_map):
    # user-a is the only mapped okta_username in the fixture; if it's
    # exactly the live set too, nothing should be flagged
    findings = check_identity_map_drift({"usera@example.com"}, identity_map)
    assert findings == []


def test_stale_mapping_flagged_when_mapped_user_no_longer_live(identity_map):
    findings = check_identity_map_drift(set(), identity_map)
    stale = [f for f in findings if f["detail"]["drift_type"] == "STALE_MAPPING"]
    assert len(stale) == 1
    assert stale[0]["identity"] == "user-a"
    assert stale[0]["detail"]["mapped_okta_username"] == "usera@example.com"


def test_unmapped_live_user_flagged(identity_map):
    findings = check_identity_map_drift({"usera@example.com", "newhire@example.com"}, identity_map)
    unmapped = [f for f in findings if f["detail"]["drift_type"] == "UNMAPPED_LIVE_USER"]
    assert len(unmapped) == 1
    assert unmapped[0]["identity"] == "newhire@example.com"


def test_both_directions_can_fire_in_same_run(identity_map):
    # usera@example.com deactivated (stale mapping) AND a new unmapped
    # user shows up live, in the same run
    findings = check_identity_map_drift({"newhire@example.com"}, identity_map)
    drift_types = {f["detail"]["drift_type"] for f in findings}
    assert drift_types == {"STALE_MAPPING", "UNMAPPED_LIVE_USER"}


def test_finding_type_is_identity_map_drift(identity_map):
    findings = check_identity_map_drift(set(), identity_map)
    assert all(f["finding_type"] == "IDENTITY_MAP_DRIFT" for f in findings)


def test_finding_id_deterministic_across_calls(identity_map):
    findings_1 = check_identity_map_drift(set(), identity_map)
    findings_2 = check_identity_map_drift(set(), identity_map)
    ids_1 = {f["finding_id"] for f in findings_1}
    ids_2 = {f["finding_id"] for f in findings_2}
    assert ids_1 == ids_2
