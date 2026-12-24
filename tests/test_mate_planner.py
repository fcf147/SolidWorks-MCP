"""Tests for world-coordinate mate candidate queries and pose-preserving apply."""

import math

import pytest

from solidworks_mcp.mate_planner import (
    _bbox_overlap,
    _frame_point,
    _frame_vector,
    _projected_bbox_overlap,
)
from solidworks_mcp.errors import SolidWorksError


def test_frame_point_and_vector():
    rot = [[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]]
    shift = [10.0, 20.0, 30.0]
    assert _frame_point(rot, shift, [1.0, 0.0, 0.0]) == pytest.approx([10.0, 21.0, 30.0])
    assert _frame_vector(rot, [1.0, 0.0, 0.0]) == pytest.approx([0.0, 1.0, 0.0])


def test_bbox_overlap_and_projected_overlap():
    a = {"min_mm": [0.0, 0.0, 0.0], "max_mm": [10.0, 10.0, 1.0]}
    b = {"min_mm": [5.0, -5.0, 1.0], "max_mm": [15.0, 5.0, 2.0]}
    assert _bbox_overlap(a, b, 0.02)
    assert not _bbox_overlap(a, {"min_mm": [20.0, 0.0, 0.0], "max_mm": [30.0, 10.0, 1.0]}, 0.02)
    area, wa, wb = _projected_bbox_overlap([5.0, 5.0, 0.5], [10.0, 0.0, 1.5],
                                           [0.0, 0.0, 1.0], [5.0, 5.0, 0.5], [5.0, 5.0, 0.5], 0.02)
    assert area > 0 and wa == pytest.approx((5.0, 5.0))


@pytest.mark.solidworks
def test_query_plan_and_apply_distance_candidate(assembly, blocks):
    assembly.insert_component(blocks["block_a"], 0, 0, 0)
    assembly.insert_component(blocks["block_b"], 100, 0, 0)
    a = next(c["name"] for c in assembly.list_components()["components"] if c["name"].startswith("block_a"))
    b = next(c["name"] for c in assembly.list_components()["components"] if c["name"].startswith("block_b"))
    before = {c["name"]: c["position_mm"] for c in assembly.list_components()["components"]}

    c = assembly.query_mate_candidates(modes=["distance_faces"], tolerance_mm=0.02,
                                       max_distance_mm=100.0, min_area_mm2=1.0)
    assert c["ok"] and c["count"] > 0
    hits = [x for x in c["candidates"] if set(x["components"]) == {a, b}
            and abs(x.get("distance_mm", -1) - 60.0) < 0.02]
    assert hits, f"expected a 60 mm distance candidate, got {c['candidates'][:3]}"
    cand = hits[0]
    assert cand["overlap_approximate"] is True
    assert cand["faces"][0]["face"].startswith("pid:") and cand["faces"][0]["persistent_id"]

    plan = assembly.plan_mates_for_current_pose(anchor=a, exclude_from_auto_mates=["不存在的件"])
    assert plan["ok"] is False  # unknown component names are refused

    plan = assembly.plan_mates_for_current_pose(anchor=a)
    assert plan["ok"] and plan["mode"] == "dry_run"

    with pytest.raises(SolidWorksError, match="never writes"):
        assembly.apply_mate_plan([], save=True)
    with pytest.raises(SolidWorksError, match="prune=True"):
        assembly.apply_mate_plan([], prune=True)
    with pytest.raises(SolidWorksError, match="Unknown plan_id"):
        assembly.apply_mate_plan(plan_id="plan-does-not-exist")
    plan_excl = assembly.plan_mates_for_current_pose(anchor=a, exclude_from_auto_mates=[b])
    assert plan_excl["ok"] and plan_excl["plan_id"]
    assert plan_excl["coverage"]["requested"] == 0  # anchor and excluded b leave nothing to auto-mate
    excluded_res = assembly.apply_mate_plan(plan_id=plan_excl["plan_id"])
    assert excluded_res["ok"] and excluded_res["applied"] == 0
    assert assembly.list_mates()["total"] == 0
    # Even if a stored plan contains a mate touching an excluded component, apply refuses it.
    assembly._mate_plans[plan_excl["plan_id"]]["exclude_from_auto_mates"] = [a]
    assembly._mate_plans[plan_excl["plan_id"]]["suggested_mates"] = [
        {"comp_a": a, "face_a": "#0", "comp_b": b, "face_b": "#0", "mate_type": "coincident"}]
    blocked = assembly.apply_mate_plan(plan_id=plan_excl["plan_id"])
    assert blocked["failed"] and "excluded" in blocked["failed"][0]["reason"]

    spec = {"comp_a": cand["components"][0], "face_a": cand["faces"][0]["face"],
            "comp_b": cand["components"][1], "face_b": cand["faces"][1]["face"],
            "mate_type": "distance", "distance_mm": cand["distance_mm"]}
    res = assembly.apply_mate_plan([spec], preserve_pose=True, atomic=True)
    assert res["ok"] and res["applied"] == 1 and not res["failed"], res
    assert res["max_drift_mm"] == pytest.approx(0.0, abs=0.01)
    assert res["mate_errors"] == []
    after = {x["name"]: x["position_mm"] for x in assembly.list_components()["components"]}
    for name, pos in before.items():
        assert after[name] == pytest.approx(pos, abs=0.01)


@pytest.mark.solidworks
def test_apply_mate_plan_rolls_back_pose_violation(assembly, blocks):
    """A coincident mate that would move a block is refused and rolled back."""
    assembly.insert_component(blocks["block_a"], 0, 0, 0)
    assembly.insert_component(blocks["block_b"], 100, 0, 0)
    a = next(c["name"] for c in assembly.list_components()["components"] if c["name"].startswith("block_a"))
    b = next(c["name"] for c in assembly.list_components()["components"] if c["name"].startswith("block_b"))
    before = {c["name"]: c["position_mm"] for c in assembly.list_components()["components"]}
    c = assembly.query_mate_candidates(modes=["distance_faces"], tolerance_mm=0.02,
                                       max_distance_mm=100.0, min_area_mm2=1.0)
    hits = [x for x in c["candidates"] if set(x["components"]) == {a, b}]
    assert hits
    cand = hits[0]
    spec = {"comp_a": cand["components"][0], "face_a": cand["faces"][0]["face"],
            "comp_b": cand["components"][1], "face_b": cand["faces"][1]["face"],
            "mate_type": "coincident"}  # would move block_b from x=100 to x=40
    # With preserve_pose=False the coincident mate can solve by moving the block;
    # with preserve_pose=True it must refuse and leave geometry/mates unchanged.
    res = assembly.apply_mate_plan([spec], preserve_pose=True, atomic=True)
    assert not res["ok"] and res["applied"] == 0 and res["failed"][0]["rollback_ok"] is None
    assert assembly.list_mates()["total"] == 0
    after = {x["name"]: x["position_mm"] for x in assembly.list_components()["components"]}
    for name, pos in before.items():
        assert after[name] == pytest.approx(pos, abs=0.01)
