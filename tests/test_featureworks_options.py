"""Unit tests for the pure-Python FeatureWorks option/name mapping."""

import pytest

from solidworks_mcp import featureworks as fw
from solidworks_mcp.errors import SolidWorksError


def test_default_automatic_groups_are_the_six_standard_ones():
    mask = fw.parse_automatic_options()
    assert mask == 63
    assert fw.options_text(mask, fw.AUTOMATIC_OPTIONS) == list(fw.STANDARD_AUTOMATIC)


def test_all_and_sheet_metal_automatic_groups():
    assert fw.parse_automatic_options("all") == 1023
    assert fw.parse_automatic_options("sheet_metal") == 960
    assert set(fw.options_text(960, fw.AUTOMATIC_OPTIONS)) == set(fw.SHEET_METAL_AUTOMATIC)


def test_automatic_aliases_and_lists():
    assert fw.parse_automatic_options(["extrude", "Hole"]) == 9
    assert fw.parse_automatic_options("fillets, chamfers + ribs") == 48
    assert fw.parse_automatic_options("fillets_chamfers") == 16
    assert fw.parse_automatic_options("auto-edge-flange") == 256
    assert fw.parse_automatic_options(8) == 8
    with pytest.raises(SolidWorksError, match="At least one"):
        fw.parse_automatic_options([])
    with pytest.raises(SolidWorksError, match="At least one"):
        fw.parse_automatic_options("none")


def test_invalid_options_are_refused_readably():
    with pytest.raises(SolidWorksError, match="Unknown automatic recognition option 'bogus'"):
        fw.parse_automatic_options("bogus")
    with pytest.raises(SolidWorksError, match="unknown bits"):
        fw.parse_automatic_options(1024)
    with pytest.raises(SolidWorksError, match="integer bit mask"):
        fw.parse_automatic_options(True)


def test_interactive_options():
    assert fw.parse_interactive_options() == 0
    assert fw.parse_interactive_options("chain") == 1
    assert fw.parse_interactive_options(["chain", "normal_to_sketch"]) == 3
    assert fw.parse_interactive_options("chaining, normal") == 3
    assert fw.parse_interactive_options("recognize_similar") == 4
    assert fw.options_text(3, fw.INTERACTIVE_OPTIONS) == ["chain", "normal_to_sketch"]


def test_creation_advanced_and_performance_options():
    assert fw.parse_creation_options() == 0
    assert fw.parse_creation_options("add constraints, allow failed") == 3
    assert fw.parse_creation_options("allow_failed_features") == 2
    assert fw.parse_advanced_options() is None
    assert fw.parse_advanced_options("wizard_holes") == 4
    assert fw.parse_advanced_options("add_constraints, allow_failed, recognize holes as wizard holes") == 7
    assert fw.parse_performance_options() is None
    assert fw.parse_performance_options("skip_body_check, skip_intrusion_check") == 3
    assert fw.parse_performance_options("do_not_perform_body_check") == 1


def test_feature_type_aliases_map_to_featureworks_identifiers():
    assert fw.resolve_feature_type("fillet") == "Fillet"
    assert fw.resolve_feature_type("Chamfer") == "Chamfer"
    assert fw.resolve_feature_type("Extrude") == "Boss"
    assert fw.resolve_feature_type("Boss-Extrude") == "Boss"
    assert fw.resolve_feature_type("cut extrude") == "Cut"
    assert fw.resolve_feature_type("hole") == "HoleWzd"
    assert fw.resolve_feature_type("hole_wizard") == "HoleWzd"
    assert fw.resolve_feature_type("simple hole") == "SketchHole"
    assert fw.resolve_feature_type("圆角") == "Fillet"
    assert fw.resolve_feature_type("倒角") == "Chamfer"
    # An unknown identifier is passed through for FeatureWorks itself to judge.
    assert fw.resolve_feature_type("SomeFutureType") == "SomeFutureType"
    with pytest.raises(SolidWorksError, match="feature type"):
        fw.resolve_feature_type("  ")
