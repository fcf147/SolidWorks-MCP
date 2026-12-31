"""Tests for world-coordinate mate candidate queries and pose-preserving apply."""

import math
import base64
import types

import pytest

from solidworks_mcp import binding
from solidworks_mcp.mate_planner import (
    _bbox_overlap,
    _frame_point,
    _frame_vector,
    _projected_bbox_overlap,
)
from solidworks_mcp.errors import SolidWorksError
from solidworks_mcp.session import SolidWorksSession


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


def test_short_face_reference_resolves_to_the_registered_persistent_id(monkeypatch):
    """Candidate faces use short swref tokens backed by SolidWorks persistent IDs."""
    s = SolidWorksSession()
    raw = b"opaque-persistent-face-reference"

    class _Extension:
        def GetPersistReference3(self, face):
            return raw

    class _Model:
        Extension = _Extension()

        def GetTitle(self):
            return "ZhuQue.SLDASM"

    s._model = _Model()
    s._mod = types.SimpleNamespace(IModelDocExtension=object)
    monkeypatch.setattr(binding, "wrap", lambda obj, iface: obj)
    comp = types.SimpleNamespace(Name2="ZAxis-1")
    part = types.SimpleNamespace(Name2="Shaft-1")
    selector, persistent_b64 = s._register_short_face_ref(comp, part, object())
    assert selector == "swref:f1"
    assert persistent_b64 == base64.b64encode(raw).decode("ascii")
    assert s._register_short_face_ref(comp, part, object())[0] == "swref:f1"  # deduped

    resolved = {}

    def _fake_from_persistent(component, ref_bytes, display):
        resolved.update(component=component.Name2, raw=ref_bytes, display=display)
        return "FACE", part

    monkeypatch.setattr(s, "_face_from_persistent", _fake_from_persistent)
    face, owner = s._component_face(comp, selector)
    assert face == "FACE" and owner is part
    assert resolved == {"component": "ZAxis-1", "raw": raw, "display": "swref:f1"}

    with pytest.raises(SolidWorksError, match="belongs to component"):
        s._component_face(types.SimpleNamespace(Name2="Other-1"), selector)
    s._model.GetTitle = lambda: "Another.SLDASM"
    with pytest.raises(SolidWorksError, match="registered for document"):
        s._component_face(comp, selector)
    with pytest.raises(SolidWorksError, match="Unknown or expired"):
        s._component_face(comp, "swref:f999")


def _candidate_for_test():
    return {
        "candidate_id": "mc-8",
        "type": "distance",
        "components": ["A-1", "B-1"],
        "faces": [{"face": "swref:f1"}, {"face": "swref:f2"}],
        "distance_mm": 15.0,
    }


def test_candidate_id_resolution_overrides_and_dry_run():
    s = SolidWorksSession()
    registry = s._candidate_registry()
    spec = s._candidate_mate_spec(_candidate_for_test())
    registry["by_id"]["mc-8"] = {**spec, "candidate_id": "mc-8"}
    cache_size = len(registry["by_id"])

    dry = s.apply_mate_candidates(["mc-8"], dry_run=True)
    assert dry["ok"] and dry["dry_run"]
    assert dry["resolved_mates"][0]["comp_a"] == "A-1"
    assert dry["resolved_mates"][0]["face_a"] == "swref:f1"
    assert dry["resolved_mates"][0]["mate_type"] == "distance"
    assert dry["resolved_mates"][0]["distance_mm"] == 15.0
    assert len(registry["by_id"]) == cache_size

    overridden = s.apply_mate_candidates(["mc-8"], overrides={"mc-8": {"mate_type": "coincident"}}, dry_run=True)
    assert overridden["resolved_mates"][0]["mate_type"] == "coincident"
    with pytest.raises(SolidWorksError, match="Unsupported override field"):
        s.apply_mate_candidates(["mc-8"], overrides={"mc-8": {"comp_a": "C-1"}}, dry_run=True)
    with pytest.raises(SolidWorksError, match="Unknown candidate_id"):
        s.apply_mate_candidates(["mc-missing"], dry_run=True)
    with pytest.raises(SolidWorksError, match="non-empty list"):
        s.apply_mate_candidates([], dry_run=True)

    resolved = s._resolve_mate_spec({"candidate_id": "mc-8", "flip": True})
    assert resolved["face_b"] == "swref:f2" and resolved["flip"] is True
    with pytest.raises(SolidWorksError, match="fixes face_a"):
        s._resolve_mate_spec({"candidate_id": "mc-8", "face_a": "swref:f9"})


def test_apply_mate_candidates_delegates_exact_resolved_specs(monkeypatch):
    s = SolidWorksSession()
    registry = s._candidate_registry()
    registry["by_id"]["mc-8"] = {**s._candidate_mate_spec(_candidate_for_test()), "candidate_id": "mc-8"}
    captured = {}

    def fake_apply_plan(**kwargs):
        captured.update(kwargs)
        return {"ok": True, "applied": len(kwargs["explicit_mates"]), "results": [], "failed": []}

    monkeypatch.setattr(s, "apply_mate_plan", fake_apply_plan)
    out = s.apply_mate_candidates(["mc-8"], overrides={"mc-8": {"mate_type": "coincident"}}, atomic=True)
    assert out["ok"] and out["applied"] == 1 and out["candidate_ids"] == ["mc-8"]
    passed = captured["explicit_mates"][0]
    assert passed == {"comp_a": "A-1", "face_a": "swref:f1", "comp_b": "B-1", "face_b": "swref:f2",
                      "mate_type": "coincident", "distance_mm": 15.0, "candidate_id": "mc-8"}
    assert captured["preserve_pose"] is True and captured["atomic"] is True and captured["save"] is False


def test_query_candidates_expose_short_ids_and_world_transforms():
    s = SolidWorksSession()
    frame = {"rotation": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
             "translation_mm": [10.0, 20.0, 30.0], "scale": 1.0, "frame": "top_assembly_world"}

    def face_entry(component, selector, z, part):
        return {
            "component": component, "leaf_part": part, "part": part,
            "part_path": component if part == component else f"{component}/{part}",
            "native_face_index": 7, "face_selector": selector, "selector_kind": "swref",
            "part_transform": frame, "area_mm2": 400.0, "surface_type": "planar",
            "world_bbox_mm": {"min_mm": [10.0, 20.0, z], "max_mm": [30.0, 40.0, z], "half_mm": [10.0, 10.0, 0.0]},
            "world_center_mm": [20.0, 30.0, z], "normal": [0.0, 0.0, 1.0],
            "point_mm": [20.0, 30.0, z], "persistent_id": None,
        }

    indexed = {
        "A-1": {"comp": object(), "faces": [face_entry("A-1", "swref:f1", 0.0, "A-1")], "truncated": False},
        "Frame-1": {"comp": object(), "faces": [face_entry("Frame-1", "swref:f2", 15.0, "Profile-1")], "truncated": False},
    }
    s._require_assembly = lambda: object()
    s._components = lambda asm: [types.SimpleNamespace(Name2="A-1"), types.SimpleNamespace(Name2="Frame-1")]
    s._collect_world_faces = lambda comps, **kwargs: indexed
    result = s.query_mate_candidates(modes=["distance_faces"], min_area_mm2=1.0, max_distance_mm=50.0,
                                     time_budget_s=0.0, include_subassemblies=True, include_persistent_ids=False)
    assert result["ok"] and result["count"] == 1
    cand = result["candidates"][0]
    assert cand["candidate_id"] == "mc-1" and result["candidate_ids"] == ["mc-1"]
    assert cand["type"] == "distance" and cand["distance_mm"] == pytest.approx(15.0)
    assert cand["faces"][0]["face"] == "swref:f1" and cand["faces"][0]["selector_kind"] == "swref"
    assert "persistent_id" not in cand["faces"][0]
    assert cand["faces"][1]["leaf_part"] == "Profile-1"
    assert cand["faces"][1]["part_transform"]["translation_mm"] == [10.0, 20.0, 30.0]
    dry = s.apply_mate_candidates(["mc-1"], dry_run=True)
    assert dry["resolved_mates"][0]["face_b"] == "swref:f2"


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
    assert cand["faces"][0]["face"].startswith("swref:") and cand["faces"][0]["selector_kind"] == "swref"
    assert cand["faces"][0]["persistent_id"]
    assert cand["candidate_id"] in c["candidate_ids"]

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
