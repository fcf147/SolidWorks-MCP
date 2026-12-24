"""Tests for the top-level assembly state, mate audit and safe batch tools.

Pure helpers are always run; the integration tests use the `assembly`/`blocks`
fixtures and are marked `solidworks` (auto-skipped without a running instance).
"""

import math

import pytest

from solidworks_mcp.assembly_tools import (
    _COMPONENT_STATES,
    _CONSTRAINT_STATUS,
    _DOF_DIRECTION_STATUS,
    _REMAINING_DOF_STATUS,
    _matrix_angle_deg,
    _pose_delta,
)
from solidworks_mcp.errors import SolidWorksError


def _name(assembly, prefix):
    hits = [c["name"] for c in assembly.list_components()["components"] if c["name"].lower().startswith(prefix)]
    assert len(hits) == 1, hits
    return hits[0]


def _identity():
    return [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0]


def _rotation_z(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return [c, s, 0.0, -s, c, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0]


def test_pose_delta_of_identical_transforms_is_zero():
    assert _pose_delta(_identity(), _identity()) == (0.0, 0.0)


def test_pose_delta_detects_translation_and_rotation():
    t = list(_identity())
    t[10] = 0.01  # 10 mm in Z (assembly coordinates are metres)
    dm, ddeg = _pose_delta(_identity(), t)
    assert dm == pytest.approx(10.0, abs=1e-6)
    assert ddeg == pytest.approx(0.0, abs=1e-6)

    dm, ddeg = _pose_delta(_identity(), _rotation_z(90.0))
    assert dm == pytest.approx(0.0, abs=1e-6)
    assert ddeg == pytest.approx(90.0, abs=1e-6)

    assert _matrix_angle_deg(_identity()[:9], _rotation_z(180.0)[:9]) == pytest.approx(180.0, abs=1e-6)
    assert _pose_delta(None, _identity()) == (None, None)


def test_2019_enums_cover_observed_codes():
    assert _COMPONENT_STATES[1] == "lightweight"
    assert _COMPONENT_STATES[2] == "resolved"
    assert _COMPONENT_STATES[4] == "lightweight"
    assert _CONSTRAINT_STATUS[2] == "underconstrained"
    assert _CONSTRAINT_STATUS[3] == "fully_constrained"
    assert _REMAINING_DOF_STATUS[2] == "unavailable"
    assert _DOF_DIRECTION_STATUS[0] == "unused"


@pytest.mark.solidworks
def test_list_components_reports_state_fields(assembly, blocks):
    assembly.insert_component(blocks["block_a"], 0, 0, 0)
    assembly.insert_component(blocks["block_b"], 100, 0, 0)
    listed = assembly.list_components()
    assert listed["ok"] and listed["count"] == 2
    assert listed["summary"]["fixed"] == 1 and listed["summary"]["floating"] == 1
    for entry in listed["components"]:
        assert entry["state"] in ("resolved", "lightweight", "suppressed", "hidden", "unknown")
        assert isinstance(entry["fixed"], bool)
        assert entry["floating"] is (not entry["fixed"])
        assert isinstance(entry["has_problem"], bool)
        assert isinstance(entry["diagnostics"], list)
        assert entry["position_mm"] is not None
        assert "bounding_box_mm" in entry


@pytest.mark.solidworks
def test_set_component_fixed_state_exact_names_dry_run_and_toggle(assembly, blocks):
    assembly.insert_component(blocks["block_a"], 0, 0, 0)
    assembly.insert_component(blocks["block_b"], 100, 0, 0)
    a = _name(assembly, "block_a")
    b = _name(assembly, "block_b")

    preview = assembly.set_component_fixed_state([b], "float", dry_run=True)
    assert preview["dry_run"] and preview["would_change"] == []

    preview = assembly.set_component_fixed_state([b], "fixed", dry_run=True)
    assert preview["would_change"][0]["name"] == b
    assert next(c["fixed"] for c in assembly.list_components()["components"] if c["name"] == b) is False  # unchanged by dry-run

    done = assembly.set_component_fixed_state([b], "fixed", dry_run=False)
    assert done["ok"] and done["changed"][0]["name"] == b
    assert done["changed"][0]["after"]["fixed"] is True
    assert done["changed"][0]["pose_delta_mm"] == pytest.approx(0.0, abs=1e-6)
    assert next(c["fixed"] for c in assembly.list_components()["components"] if c["name"] == b) is True

    back = assembly.set_component_fixed_state([b], "float", dry_run=False)
    assert back["ok"] and back["changed"][0]["after"]["fixed"] is False
    assert back["changed"][0]["pose_delta_mm"] == pytest.approx(0.0, abs=1e-6)

    bad = assembly.set_component_fixed_state([a[:-2]], "fixed", dry_run=True)
    assert bad["failed"] and bad["failed"][0]["reason"].startswith("unknown_name")


@pytest.mark.solidworks
def test_set_component_fixed_state_whitelist_and_only_if_current(assembly, blocks):
    assembly.insert_component(blocks["block_a"], 0, 0, 0)
    assembly.insert_component(blocks["block_b"], 100, 0, 0)
    a = _name(assembly, "block_a")
    b = _name(assembly, "block_b")
    res = assembly.set_component_fixed_state("all_top_level", "float", only_if_current="fixed",
                                             exclude=[a], dry_run=False)
    assert res["ok"]
    assert [x["name"] for x in res["unchanged"]] == [b]
    assert a not in [x["name"] for x in res["changed"]]


@pytest.mark.solidworks
def test_list_mates_and_safe_batch_delete_with_rollback(assembly, blocks):
    assembly.insert_component(blocks["block_a"], 0, 0, 0)
    assembly.insert_component(blocks["block_b"], 100, 0, 0)
    assembly.add_mate("block_b", "-x", "block_a", "+x", mate_type="coincident")
    before = assembly.list_components()["components"]
    before_poses = {c["name"]: c["position_mm"] for c in before}
    listed = assembly.list_mates(detail="full", page_size=10)
    assert listed["total"] >= 1 and listed["count"] == listed["total"]
    mate = listed["mates"][0]
    assert mate["status"] == "healthy"
    assert len(mate["entities"]) == 2
    assert all(e["component"] for e in mate["entities"])
    assert all(e["persistent_id"] for e in mate["entities"])

    summary = assembly.list_mates(detail="summary", page_size=1)
    assert summary["total"] == 1 and summary["next_cursor"] is None

    preview = assembly.delete_mates(selector="all_top_level", dry_run=True)
    assert preview["count"] == 1 and preview["would_delete"][0]["name"] == mate["name"]
    assert assembly.list_mates()["total"] == 1  # dry-run did not delete

    done = assembly.delete_mates(selector="all_top_level", dry_run=False)
    assert done["ok"] and done["count"] == 1 and done["remaining_count"] == 0
    assert done["rollback_token"]
    assert assembly.list_mates()["total"] == 0

    restored = assembly.restore_deleted_mates(done["rollback_token"])
    assert restored["ok"] and len(restored["restored"]) == 1 and not restored["failed"]
    assert assembly.list_mates()["total"] == 1
    assert assembly.rebuild()["mate_errors"] == []
    after_poses = {c["name"]: c["position_mm"] for c in assembly.list_components()["components"]}
    for name, pos in before_poses.items():
        assert after_poses[name] == pytest.approx(pos, abs=1e-4)


@pytest.mark.solidworks
def test_get_constraint_status_reports_anchor_and_gaps(assembly, blocks):
    assembly.insert_component(blocks["block_a"], 0, 0, 0)
    assembly.insert_component(blocks["block_b"], 100, 0, 0)
    a = _name(assembly, "block_a")
    cs = assembly.get_constraint_status(anchor=a, exclude=["电源卡扣-1"])
    assert cs["ok"] and cs["count"] == 2
    assert cs["anchor_only_fixed"] is True
    assert cs["summary"]["fixed"] == 1 and cs["summary"]["floating"] == 1
    assert a not in cs["summary"]["underconstrained"]
    assert cs["excluded_state"][0]["name"] == "电源卡扣-1"
    # The undriven second block must be reported as an actual gap.
    assert len(cs["summary"]["underconstrained"]) == 1
    assert cs["components"][1]["remaining_dofs"]["available"] is False or \
        cs["components"][1]["remaining_dofs"]["status"] in ("restricted", "unrestricted")
