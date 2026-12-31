"""Configurations and custom properties (SOLIDWORKS 2019+).

Pure tests cover value normalisation; the integration tests drive a running
SolidWorks and are skipped when it is not reachable.
"""

import pytest

from solidworks_mcp.errors import SolidWorksError
from solidworks_mcp.session import SolidWorksSession


def test_property_type_and_text_normalisation():
    assert SolidWorksSession._property_type("text") == ("text", 30)
    assert SolidWorksSession._property_type("NUMBER") == ("number", 3)
    assert SolidWorksSession._property_type("bool") == ("yesno", 11)
    assert SolidWorksSession._property_text(True, "yesno", 11) == "Yes"
    assert SolidWorksSession._property_text("false", "yesno", 11) == "No"
    assert SolidWorksSession._property_text(7.0, "number", 3) == "7"
    assert SolidWorksSession._property_text(1.25, "double", 5) == "1.25"
    with pytest.raises(SolidWorksError, match="Unknown custom property type"):
        SolidWorksSession._property_type("blob")
    with pytest.raises(SolidWorksError, match="whole number"):
        SolidWorksSession._property_text(1.5, "number", 3)
    with pytest.raises(SolidWorksError, match="yes/no"):
        SolidWorksSession._property_text("maybe", "yesno", 11)


def test_name_matching_is_case_insensitive_and_lists_choices():
    assert SolidWorksSession._match_name("tall", ["Default", "Tall"], "configuration") == "Tall"
    with pytest.raises(SolidWorksError, match="Default, Tall"):
        SolidWorksSession._match_name("Short", ["Default", "Tall"], "configuration")


@pytest.mark.solidworks
def test_configuration_variants_keep_their_own_dimensions(part):
    block = part.add_box(40, 20, 10)
    [default] = part.list_configurations()["configurations"]
    assert default["active"] and part.list_configurations()["active"] == default["name"]

    added = part.add_configuration("Tall", "tall variant", description="25 mm deep")
    assert added["added"] == "Tall" and added["active"] == default["name"]
    tall = next(c for c in added["configurations"] if c["name"] == "Tall")
    assert tall["comment"] == "tall variant" and tall["description"] == "25 mm deep"

    switched = part.activate_configuration("tall")  # matched case-insensitively
    assert switched["active"] == "Tall"
    assert part.get_status()["active_configuration"] == "Tall"
    assert switched["mass_properties"]["volume_mm3"] == pytest.approx(8000)

    part.set_dimension(block["dimensions"]["depth"], 25)
    assert part.get_mass_properties()["mass_properties"]["volume_mm3"] == pytest.approx(20000)
    back = part.activate_configuration(default["name"])
    assert back["mass_properties"]["volume_mm3"] == pytest.approx(8000)
    again = part.activate_configuration("Tall")
    assert again["mass_properties"]["volume_mm3"] == pytest.approx(20000)

    with pytest.raises(SolidWorksError, match="active configuration"):
        part.delete_configuration("Tall")
    part.activate_configuration(default["name"])
    gone = part.delete_configuration("Tall")
    assert gone["deleted"] == "Tall" and [c["name"] for c in gone["configurations"]] == [default["name"]]
    with pytest.raises(SolidWorksError, match="already exists"):
        part.add_configuration(default["name"].upper())


@pytest.mark.solidworks
def test_a_derived_configuration_inherits_but_can_override(part):
    block = part.add_box(40, 20, 10)
    part.add_configuration("Base", comment="base")
    derived = part.add_configuration("Short", parent="Base")
    short = next(c for c in derived["configurations"] if c["name"] == "Short")
    assert short["derived"] is True

    part.activate_configuration("Short")
    assert part.get_mass_properties()["mass_properties"]["volume_mm3"] == pytest.approx(8000)
    part.set_dimension(block["dimensions"]["depth"], 5)
    assert part.get_mass_properties()["mass_properties"]["volume_mm3"] == pytest.approx(4000)

    part.activate_configuration("Base")
    assert part.get_mass_properties()["mass_properties"]["volume_mm3"] == pytest.approx(8000)
    with pytest.raises(SolidWorksError, match="No configuration 'Nope'"):
        part.add_configuration("Other", parent="Nope")


@pytest.mark.solidworks
def test_custom_properties_at_document_and_configuration_scope(part):
    part.add_box(40, 20, 10)
    part.add_configuration("Tall")
    assert part.list_custom_properties()["count"] == 0

    text = part.set_custom_property("PartNumber", "PN-001")
    assert text["scope"] == "document" and text["property"]["value"] == "PN-001"
    part.set_custom_property("Rev", 7, "number")
    part.set_custom_property("Weight", 1.25, "double")
    part.set_custom_property("Approved", True, "yesno")
    part.set_custom_property("Checked", "2026-12-18", "date")

    listed = part.list_custom_properties()
    assert listed["scope"] == "document" and listed["count"] == 5
    props = {p["name"]: p for p in listed["properties"]}
    assert props["PartNumber"] == {"name": "PartNumber", "type": "text", "value": "PN-001", "resolved": "PN-001"}
    assert (props["Rev"]["type"], props["Rev"]["value"]) == ("number", "7")
    assert props["Weight"]["type"] in ("number", "double") and float(props["Weight"]["resolved"]) == 1.25
    assert (props["Approved"]["type"], props["Approved"]["value"]) == ("yesno", "Yes")
    assert props["Checked"]["type"] == "date"

    with pytest.raises(SolidWorksError, match="already exists"):
        part.set_custom_property("PartNumber", "PN-999", overwrite=False)
    replaced = part.set_custom_property("partnumber", "PN-002")
    assert replaced["replaced"] is True and replaced["property"]["name"] == "PartNumber"
    assert replaced["property"]["value"] == "PN-002"

    config = part.set_custom_property("Finish", "Anodized", configuration="Tall")
    assert config["scope"] == "configuration" and config["configuration"] == "Tall"
    # A localized default template can carry its own configuration property
    # (2024's GB template has an empty 说明); assert on the one written here.
    config_props = {p["name"]: p for p in part.list_custom_properties("Tall")["properties"]}
    assert config_props["Finish"] == {"name": "Finish", "type": "text", "value": "Anodized", "resolved": "Anodized"}
    assert all(name == "Finish" or prop["value"] == "" for name, prop in config_props.items())
    assert part.list_custom_properties()["count"] == 5, "configuration properties stay separate"

    deleted = part.delete_custom_property("Rev")
    assert deleted["deleted"] == "Rev" and deleted["count"] == 4
    with pytest.raises(SolidWorksError, match="No custom property 'Rev'"):
        part.delete_custom_property("Rev")
    with pytest.raises(SolidWorksError, match="No configuration 'Nope'"):
        part.list_custom_properties("Nope")
    with pytest.raises(SolidWorksError, match="Unknown custom property type"):
        part.set_custom_property("Bad", "x", "blob")


@pytest.mark.solidworks
def test_insert_component_can_choose_a_configuration(sw, tmp_path):
    path = str(tmp_path / "variants.sldprt")
    sw.new_part()
    try:
        block = sw.add_box(40, 20, 10)
        [default] = sw.list_configurations()["configurations"]
        sw.add_configuration("Tall")
        sw.activate_configuration("Tall")
        sw.set_dimension(block["dimensions"]["depth"], 25)
        sw.save_part(path)
        sw.close_part()

        sw.new_assembly()
        assembly = sw._model.GetTitle()
        tall = sw.insert_component(path, 0, 0, 0, configuration="Tall")
        plain = sw.insert_component(path, 60, 0, 0, configuration=default["name"])
        assert tall["component"]["configuration"] == "Tall"
        assert tall["component"]["bounding_box_mm"]["size_mm"] == pytest.approx([40, 20, 25])
        assert plain["component"]["configuration"] == default["name"]
        assert plain["component"]["bounding_box_mm"]["size_mm"] == pytest.approx([40, 20, 10])
        listed = {c["name"]: c for c in sw.list_components()["components"]}
        assert listed[tall["component"]["name"]]["configuration"] == "Tall"
        with pytest.raises(SolidWorksError, match="No configuration 'Nope'"):
            sw.insert_component(path, 120, 0, 0, configuration="Nope")
    finally:
        try:
            sw.close_part()
        except SolidWorksError:
            pass
        sw._sw.CloseDoc(path)
