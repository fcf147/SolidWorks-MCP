"""Integration tests for FeatureWorks feature recognition on an imported body.

FeatureWorks ships with SOLIDWORKS Professional/Premium; on an installation
without it these tests skip with a readable reason. Volumes in mm^3.
"""

import math

import pytest

from solidworks_mcp.errors import SolidWorksError


BLOCK_WITH_HOLE = 8000 - math.pi * 3 ** 2 * 10


def _close(part):
    try:
        part.close_part()
    except SolidWorksError:
        pass


@pytest.mark.solidworks
def test_featureworks_recognizes_an_imported_step_automatically(part, tmp_path):
    part.add_box(40, 20, 10)
    part.add_hole(6, 10, 10)
    exported = part.export(str(tmp_path / "block.step"))["path"]
    part.close_part()
    try:
        part.open_part(exported)
        imported = part.list_features()["features"]
        assert len(imported) == 1 and imported[0]["type"] == "BaseBody", (
            "a STEP part should arrive as a FeatureWorks-recognisable BaseBody, not MBimport"
        )
        try:
            result = part.run_guarded(part.recognize_features)
        except SolidWorksError as exc:
            if "FeatureWorks is not installed" in str(exc) or "FeatureWorks is installed" in str(exc):
                pytest.skip(f"FeatureWorks unavailable: {exc}")
            raise
        assert result["ok"] and result["created"] and not result["pending"], result
        assert result["recognized"] >= 1
        assert result["volume_preserved"] is True, result
        assert abs(result["volume_after_mm3"] - BLOCK_WITH_HOLE) < 0.01
        assert any(f["type"] == "Extrusion" for f in result["new_features"]), result
        assert result["dimension_count"] >= 1
    finally:
        _close(part)


@pytest.mark.solidworks
def test_featureworks_recognizes_a_fillet_interactively_from_a_face(part, tmp_path):
    part.add_box(40, 20, 10)
    part.add_fillet(3, "z")
    exported = part.export(str(tmp_path / "filleted.x_t"))["path"]
    part.close_part()
    try:
        part.open_part(exported)
        fillet_faces = [
            face["index"] for face in part.list_faces()["faces"]
            if face["type"] == "curved"
            and face.get("cylinder", {}).get("radius_mm") == 3.0
        ]
        assert len(fillet_faces) == 4, fillet_faces
        try:
            result = part.run_guarded(part.recognize_feature_interactive, "Fillet", [fillet_faces[0]])
        except SolidWorksError as exc:
            if "FeatureWorks is not installed" in str(exc) or "FeatureWorks is installed" in str(exc):
                pytest.skip(f"FeatureWorks unavailable: {exc}")
            raise
        assert result["ok"] and result["created"] and not result["pending"], result
        assert result["feature_type"] == "Fillet"
        assert result["faces"] == [fillet_faces[0]]
        assert result["volume_preserved"] is True, result
        assert abs(result["volume_after_mm3"] - result["volume_before_mm3"]) < 0.01
        features = part.list_features()["features"]
        assert any(f["type"] == "Fillet" for f in features), features
    finally:
        _close(part)


@pytest.mark.solidworks
def test_featureworks_can_be_staged_and_then_created(part, tmp_path):
    part.add_box(40, 20, 10)
    exported = part.export(str(tmp_path / "plain.x_t"))["path"]
    part.close_part()
    try:
        part.open_part(exported)
        try:
            pending = part.run_guarded(part.recognize_features, create=False)
        except SolidWorksError as exc:
            if "FeatureWorks is not installed" in str(exc) or "FeatureWorks is installed" in str(exc):
                pytest.skip(f"FeatureWorks unavailable: {exc}")
            raise
        assert pending["ok"] and pending["pending"] and not pending["created"], pending
        assert pending["recognized"] >= 1
        assert pending["new_features"] == []
        created = part.run_guarded(part.create_recognized_features)
        assert created["ok"] and created["created"] and not created["pending"], created
        assert created["volume_preserved"] is True, created
        assert abs(created["volume_after_mm3"] - 8000.0) < 0.01
        assert any(f["type"] == "Extrusion" for f in part.list_features()["features"])
    finally:
        _close(part)
