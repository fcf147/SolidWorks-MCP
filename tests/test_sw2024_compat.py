"""Offline regressions for the SOLIDWORKS 2024 SP5 compatibility layer.

These cover the release facts that differ from 2019 without needing COM:
temporary repair of stale default-template paths during neutral-file import,
imported configuration folders in the feature tree, and the 2024 mate error
code for a lost face reference. 2019 behaviour is pinned in the same tests.
"""

from types import SimpleNamespace

from solidworks_mcp import compat, session as session_module
from solidworks_mcp.constants import (
    SW_DOC_PART,
    SW_PREF_DEFAULT_TEMPLATE_ASSEMBLY,
    SW_PREF_DEFAULT_TEMPLATE_PART,
    SW_TOGGLE_3D_INTERCONNECT,
)
from solidworks_mcp.session import SolidWorksSession


def test_2024_is_a_first_class_live_supported_release():
    assert compat.SUPPORTED_MAJORS[32] == "2024"
    assert compat.release_label("32.5.0") == "SOLIDWORKS 2024 SP5"
    assert compat.release_year("32.5.0") == 2024
    assert compat.is_supported("32.5.0")
    assert compat.legacy_signatures("27.5.0") and not compat.legacy_signatures("32.5.0")
    assert {27, 32} <= compat.LIVE_VERIFIED_MAJORS


class _ImportedPart:
    Visible = True

    def GetType(self):
        return SW_DOC_PART


class _ImportSolidWorks:
    def __init__(self):
        self.toggles = {SW_TOGGLE_3D_INTERCONNECT: True}
        self.strings = {
            SW_PREF_DEFAULT_TEMPLATE_PART: "missing.prtdot",
            SW_PREF_DEFAULT_TEMPLATE_ASSEMBLY: "missing.asmdot",
        }

    def GetUserPreferenceToggle(self, toggle):
        return self.toggles[toggle]

    def SetUserPreferenceToggle(self, toggle, value):
        self.toggles[toggle] = value

    def GetUserPreferenceStringValue(self, preference):
        return self.strings[preference]

    def SetUserPreferenceStringValue(self, preference, value):
        self.strings[preference] = value

    def GetDocuments(self):
        return []


class _ImportModule:
    IModelDoc2 = staticmethod(lambda obj: obj)


def test_import_temporarily_replaces_invalid_default_templates(monkeypatch, tmp_path):
    """2024 LoadFile4 returns generic error 1 for stale template paths."""
    sw = _ImportSolidWorks()
    session = SolidWorksSession()
    session._sw = sw
    session._mod = _ImportModule
    imported = _ImportedPart()
    part_template = tmp_path / "gb_part.prtdot"
    assembly_template = tmp_path / "gb_assembly.asmdot"
    part_template.write_text("template")
    assembly_template.write_text("template")
    templates = {"part": str(part_template), "assembly": str(assembly_template)}
    monkeypatch.setattr(session, "_find_template", lambda kind: templates[kind])
    monkeypatch.setattr(session_module.binding, "wrap", lambda obj, cls: cls(obj) if callable(cls) else obj)
    seen = {}

    def load(active_sw, path):
        seen["part"] = active_sw.GetUserPreferenceStringValue(SW_PREF_DEFAULT_TEMPLATE_PART)
        seen["assembly"] = active_sw.GetUserPreferenceStringValue(SW_PREF_DEFAULT_TEMPLATE_ASSEMBLY)
        return imported, 0

    monkeypatch.setattr(session, "_load_file", load)
    assert session._import_document(sw, "block.step", SW_DOC_PART) is imported
    assert seen == templates
    assert sw.strings[SW_PREF_DEFAULT_TEMPLATE_PART] == "missing.prtdot"
    assert sw.strings[SW_PREF_DEFAULT_TEMPLATE_ASSEMBLY] == "missing.asmdot"
    assert sw.toggles[SW_TOGGLE_3D_INTERCONNECT] is True


def test_import_keeps_valid_default_templates_and_restores_preferences(monkeypatch, tmp_path):
    sw = _ImportSolidWorks()
    session = SolidWorksSession()
    session._sw = sw
    session._mod = _ImportModule
    valid_part = tmp_path / "mine.prtdot"
    valid_part.write_text("template")
    assembly_template = tmp_path / "gb_assembly.asmdot"
    assembly_template.write_text("template")
    sw.strings[SW_PREF_DEFAULT_TEMPLATE_PART] = str(valid_part)
    monkeypatch.setattr(session, "_find_template", lambda kind: str(assembly_template))
    monkeypatch.setattr(session_module.binding, "wrap", lambda obj, cls: cls(obj) if callable(cls) else obj)
    seen = {}

    def load(active_sw, path):
        seen["part"] = active_sw.GetUserPreferenceStringValue(SW_PREF_DEFAULT_TEMPLATE_PART)
        seen["assembly"] = active_sw.GetUserPreferenceStringValue(SW_PREF_DEFAULT_TEMPLATE_ASSEMBLY)
        return _ImportedPart(), 0

    monkeypatch.setattr(session, "_load_file", load)
    assert session._import_document(sw, "block.step", SW_DOC_PART)
    assert seen == {"part": str(valid_part), "assembly": str(assembly_template)}
    assert sw.strings[SW_PREF_DEFAULT_TEMPLATE_PART] == str(valid_part)
    assert sw.strings[SW_PREF_DEFAULT_TEMPLATE_ASSEMBLY] == "missing.asmdot"
    assert sw.toggles[SW_TOGGLE_3D_INTERCONNECT] is True


def test_template_discovery_prefers_gb_files_for_the_requested_size(tmp_path, monkeypatch):
    session = SolidWorksSession()
    session._revision = lambda: "32.5.0"
    for name in ("gb_a0.drwdot", "gb_a4.drwdot", "Part.prtdot", "gb_part.prtdot",
                 "gb_assembly.asmdot", "notes.txt"):
        (tmp_path / name).write_text("x")
    monkeypatch.setattr(session, "_template_roots", lambda: [str(tmp_path)])
    assert session._find_template("part").endswith("gb_part.prtdot")
    assert session._find_template("assembly").endswith("gb_assembly.asmdot")
    assert session._find_template("drawing", "A4").endswith("gb_a4.drwdot")
    assert session._find_template("drawing", "A0").endswith("gb_a0.drwdot")
    assert session._find_template("unknown") is None


class _Feature:
    def __init__(self, name, type_name):
        self.Name = name
        self.type_name = type_name

    def GetTypeName2(self):
        return self.type_name


def test_history_ignores_folders_but_keeps_imported_and_modelled_features(monkeypatch):
    session = SolidWorksSession()
    features = [
        _Feature("Tables", "ConfigTableFolder"),
        _Feature("Origin", "OriginProfileFeature"),
        _Feature("Tables", "ConfigTableFolder"),
        _Feature("block.step<1>", "MBimport"),
        _Feature("Sketch1", "ProfileFeature"),
        _Feature("Extrusion1", "Extrusion"),
        _Feature("Details", "DetailCabinet"),
    ]
    monkeypatch.setattr(session, "_require_part", lambda: None)
    monkeypatch.setattr(session, "_iter_features", lambda: iter(features))
    assert [feature.Name for feature in session._history()] == ["block.step<1>", "Sketch1", "Extrusion1"]


class _Entity:
    def __init__(self, reference):
        self.Reference = reference


class _MateDetails:
    def __init__(self, entities):
        self.entities = entities

    def GetMateEntityCount(self):
        return len(self.entities)

    def MateEntity(self, index):
        return self.entities[index]


class _Mate:
    def __init__(self, code, entities, suppressed=False):
        self.code = code
        self.details = _MateDetails(entities)
        self.suppressed = suppressed

    def GetErrorCode2(self, *args):
        return self.code, False

    def GetSpecificFeature2(self):
        return self.details

    def IsSuppressed(self):
        return self.suppressed


def _mate_session(monkeypatch, revision):
    monkeypatch.setattr(session_module.binding, "wrap", lambda obj, _cls: obj)
    session = SolidWorksSession()
    session._mod = SimpleNamespace(IMate2=object, IMateEntity2=object)
    session._revision = lambda: revision
    return session


def test_2024_missing_reference_with_code_51_is_reported_as_mate_broken(monkeypatch):
    session = _mate_session(monkeypatch, "32.5.0")
    trouble = session._mate_trouble(_Mate(51, [_Entity(None)]))
    assert trouble["code"] == 48 and "gone" in trouble["cause"]
    assert trouble["solidworks_code"] == 51
    assert not trouble["warning"]


def test_2024_missing_reference_without_error_code_is_broken(monkeypatch):
    session = _mate_session(monkeypatch, "32.5.0")
    trouble = session._mate_trouble(_Mate(0, [_Entity(None)]))
    assert trouble["code"] == 48 and "solidworks_code" not in trouble


def test_2024_native_error_with_healthy_references_is_preserved(monkeypatch):
    session = _mate_session(monkeypatch, "32.5.0")
    trouble = session._mate_trouble(_Mate(51, [_Entity(object())]))
    assert trouble["code"] == 51 and "solidworks_code" not in trouble
    trouble = session._mate_trouble(_Mate(46, [_Entity(object())]))
    assert trouble["code"] == 46 and "over-defined" in trouble["cause"]


def test_2024_suppressed_mate_is_not_broken(monkeypatch):
    session = _mate_session(monkeypatch, "32.5.0")
    assert session._mate_trouble(_Mate(0, [_Entity(None)], suppressed=True)) is None


def test_2019_keeps_its_legacy_mate_trouble_mapping(monkeypatch):
    session = _mate_session(monkeypatch, "27.5.0")
    assert session._mate_trouble(_Mate(51, [_Entity(None)]))["code"] == 51
    trouble = session._mate_trouble(_Mate(0, [_Entity(None)]))
    assert trouble["code"] is None and "gone" in trouble["cause"]
