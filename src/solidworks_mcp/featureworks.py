"""Option masks and feature-type names for the FeatureWorks COM API.

The FeatureWorks 2019 type library (``fworks/FWorks.tlb``, library
``7CF8CA03-1DCE-11D1-A89B-0020AF351FA9``) exposes a small API on
``IFeatureWorksApp``:

* ``RecognizeFeatureAutomatic(options)`` recognises a body with feature-type
  bits from ``fwAutomaticRecognitionOptions_e``.
* ``RecognizeFeatureInteractive(FeatureType, options)`` recognises one
  feature from the current face/edge selection.
* ``CreateFeatures(CreationOptions)`` creates every feature recognised since
  the last call.

The COM calls themselves live in :mod:`solidworks_mcp.session`; this module is
GUI-free and pure Python so the mapping and validation can be unit tested.
"""

from __future__ import annotations

import re

from .errors import SolidWorksError


# fwAutomaticRecognitionOptions_e (v27)
AUTOMATIC_OPTIONS = {
    "extrudes": 1,
    "volume": 2,
    "revolves": 4,
    "holes": 8,
    "fillets_chamfers": 16,
    "ribs": 32,
    "base_flange": 64,
    "sketched_bend": 128,
    "auto_edge_flange": 256,
    "auto_hem_flange": 512,
}
STANDARD_AUTOMATIC = ("extrudes", "volume", "revolves", "holes", "fillets_chamfers", "ribs")
SHEET_METAL_AUTOMATIC = ("base_flange", "sketched_bend", "auto_edge_flange", "auto_hem_flange")

# fwInteractiveRecognitionOptions_e (v27). FeatureWorks documents that
# "Recognize Similar" is not supported by the API; the bit is still mapped so
# a caller copying a UI option is not left wondering what an unknown name is,
# but add a warning when it is requested.
INTERACTIVE_OPTIONS = {
    "chain": 1,
    "normal_to_sketch": 2,
    "recognize_similar": 4,
}

# fwFeatureCreationOptions_e (v27)
CREATION_OPTIONS = {
    "add_constraints": 1,
    "allow_failed": 2,
}

# fwAdvancedOptions_e (v27)
ADVANCED_OPTIONS = {
    "add_constraints": 1,
    "allow_failed": 2,
    "wizard_holes": 4,
}

# fwPerformanceOptions_e (v27)
PERFORMANCE_OPTIONS = {
    "skip_body_check": 1,
    "skip_intrusion_check": 2,
}


_AUTOMATIC_ALIASES = {
    "extrude": "extrudes", "extrudes": "extrudes", "extrusion": "extrudes",
    "volume": "volume", "volumes": "volume", "volumetric": "volume",
    "revolve": "revolves", "revolves": "revolves", "revolution": "revolves",
    "hole": "holes", "holes": "holes",
    "fillet": "fillets_chamfers", "fillets": "fillets_chamfers",
    "chamfer": "fillets_chamfers", "chamfers": "fillets_chamfers",
    "chamfils": "fillets_chamfers", "fillet_chamfer": "fillets_chamfers",
    "fillets_chamfers": "fillets_chamfers", "fillets_and_chamfers": "fillets_chamfers",
    "rib": "ribs", "ribs": "ribs",
    "base_flange": "base_flange", "baseflanges": "base_flange",
    "sketched_bend": "sketched_bend", "sketched_bends": "sketched_bend",
    "auto_edge_flange": "auto_edge_flange", "edge_flange": "auto_edge_flange",
    "auto_hem_flange": "auto_hem_flange", "hem_flange": "auto_hem_flange",
    "hem": "auto_hem_flange",
}
_INTERACTIVE_ALIASES = {
    "chain": "chain", "chaining": "chain", "chain_features": "chain",
    "normal_to_sketch": "normal_to_sketch", "normal": "normal_to_sketch",
    "recognize_similar": "recognize_similar", "similar": "recognize_similar",
    "recognize_similar_features": "recognize_similar",
}
_CREATION_ALIASES = {
    "add_constraints": "add_constraints", "constraints": "add_constraints",
    "add_constraints_to_sketch": "add_constraints",
    "allow_failed": "allow_failed", "allow_failed_features": "allow_failed",
    "allow_fail": "allow_failed", "allow_failure": "allow_failed",
    "allow_fail_feature_creation": "allow_failed",
}
_ADVANCED_ALIASES = dict(_CREATION_ALIASES, **{
    "wizard_holes": "wizard_holes", "wizard_hole": "wizard_holes",
    "holes_as_wizard": "wizard_holes", "recognize_wizard_holes": "wizard_holes",
    "allow_wizard_hole_recognition": "wizard_holes",
    "recognize_holes_as_wizard_holes": "wizard_holes",
})
_PERFORMANCE_ALIASES = {
    "skip_body_check": "skip_body_check", "skip_body_checking": "skip_body_check",
    "do_not_perform_body_check": "skip_body_check",
    "skip_intrusion_check": "skip_intrusion_check",
    "skip_intrusion_checking": "skip_intrusion_check",
    "do_not_perform_intrusion_check": "skip_intrusion_check",
}


# IFeatureWorksApp::RecognizeFeatureInteractive uses FeatureWorks' short
# internal feature names, not always the captions shown in the UI. On 2019 SP5
# the names Fillet, Chamfer, Boss and HoleWzd were verified live; the rest are
# the identifiers found in fworks.dll/FWorksFunc.dll and are passed through for
# FeatureWorks to accept or report that the selection is not valid.
FEATURE_TYPE_ALIASES = {
    "boss": "Boss", "bossexclude": "Boss", "bosses": "Boss", "bossextrude": "Boss",
    "extrude": "Boss", "extrudedboss": "Boss", "extrusion": "Boss",
    "cut": "Cut", "cutextrude": "Cut", "extrudedcut": "Cut",
    "revolution": "Revolution", "bossrevolve": "Revolution", "revolve": "Revolution",
    "revcut": "RevCut", "cutrevolve": "RevCut",
    "fillet": "Fillet", "filletround": "Fillet", "round": "Fillet",
    "varfillet": "VarFillet", "variableradiusfillet": "VarFillet", "variablefillet": "VarFillet",
    "chamfer": "Chamfer",
    "hole": "HoleWzd", "holewzd": "HoleWzd", "holewizard": "HoleWzd",
    "wizardhole": "HoleWzd", "wizardholes": "HoleWzd",
    "sketchhole": "SketchHole", "simplehole": "SketchHole",
    "draft": "Draft", "shell": "Shell", "sweep": "Sweep", "sweepcut": "SweepCut",
    "blend": "Blend", "blendcut": "BlendCut", "thicken": "Thicken",
    "thickencut": "ThickenCut", "stock": "Stock", "surfcut": "SurfCut",
    "cavity": "Cavity", "mirrorsolid": "MirrorSolid", "refcurve": "RefCurve",
    "cirpattern": "CirPattern", "lpattern": "LPattern", "mirrorpattern": "MirrorPattern",
    # common Chinese feature names
    "圆角": "Fillet", "倒角": "Chamfer", "孔": "HoleWzd", "异型孔向导": "HoleWzd",
    "凸台": "Boss", "拉伸": "Boss", "切除": "Cut", "切除拉伸": "Cut",
    "旋转": "Revolution", "切除旋转": "RevCut", "抽壳": "Shell", "拔模": "Draft",
}

# Names that are accepted in addition to canonical keys; only `Boss`, `Cut`,
# `Revolution` etc. are emitted in results.
KNOWN_FEATURE_TYPES = sorted(set(FEATURE_TYPE_ALIASES.values()))


def _normalise(text: str) -> str:
    # Keep non-ASCII (Chinese aliases are in FEATURE_TYPE_ALIASES); punctuation,
    # spaces and underscores are only separators between words.
    return re.sub(r"[\W_]+", "", str(text).strip().lower())


def _split(value) -> list:
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if _normalise(text) in ("none", "null"):
            return []
        # Commas, semicolons, plus and pipes separate options. Spaces are kept
        # inside a piece so "add constraints" can match its alias; the alias
        # resolver ignores spaces and underscores.
        return [part for part in re.split(r"[,;+|]+", text) if part.strip()]
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return [value]


def _resolve_token(token, table, aliases, what):
    """A canonical option name for a user token, or an integer bit value."""
    if isinstance(token, bool):
        raise SolidWorksError(f"Invalid {what} option {token!r}: give option names or an integer bit mask.")
    if isinstance(token, int):
        return token
    raw = str(token).strip()
    if not raw:
        return None
    key = _normalise(raw)
    aliases_by_key = {_normalise(name): canonical for name, canonical in aliases.items()}
    if key in aliases_by_key:
        canonical = aliases_by_key[key]
        return table[canonical]
    table_by_key = {_normalise(name): value for name, value in table.items()}
    if key in table_by_key:
        return table_by_key[key]
    raise SolidWorksError(
        f"Unknown {what} option '{raw}'. Use one of: {', '.join(table)} "
        "(or an integer bit mask)."
    )


def _parse_mask(value, table, aliases, what, *, default: int, special: dict | None = None) -> int:
    if value is None:
        return default
    if isinstance(value, bool):
        raise SolidWorksError(f"Invalid {what} options {value!r}: give option names or an integer bit mask.")
    if isinstance(value, int):
        mask = value
    else:
        if special:
            special = {_normalise(name): bits for name, bits in special.items()}
        mask = 0
        for token in _split(value):
            if isinstance(token, bool):
                raise SolidWorksError(f"Invalid {what} option {token!r}: give option names or an integer bit mask.")
            if isinstance(token, int):
                mask |= token
                continue
            key = _normalise(str(token))
            if special and key in special:
                mask |= special[key]
                continue
            resolved = _resolve_token(token, table, aliases, what)
            if resolved is not None:
                mask |= resolved
    allowed = 0
    for bit in table.values():
        allowed |= bit
    if special:
        for bit in special.values():
            allowed |= bit
    unknown = mask & ~allowed
    if mask < 0 or unknown:
        raise SolidWorksError(
            f"Invalid {what} option bit mask {mask}: unknown bits {hex(unknown)}. "
            f"Allowed names: {', '.join(table)}."
        )
    return mask


def parse_automatic_options(value=None) -> int:
    """Mask for ``RecognizeFeatureAutomatic``.

    None/``"standard"`` = the six standard feature groups (bits 1..32).
    ``"all"`` = all ten documented feature groups. ``"sheet_metal"`` = the four
    sheet-metal groups. A string/list of names or an integer mask is accepted.
    """
    all_mask = sum(AUTOMATIC_OPTIONS.values())
    standard_mask = sum(AUTOMATIC_OPTIONS[name] for name in STANDARD_AUTOMATIC)
    sheet_mask = sum(AUTOMATIC_OPTIONS[name] for name in SHEET_METAL_AUTOMATIC)
    special = {"all": all_mask, "everything": all_mask, "standard": standard_mask,
               "default": standard_mask, "sheet_metal": sheet_mask, "sheetmetal": sheet_mask}
    mask = _parse_mask(value, AUTOMATIC_OPTIONS, _AUTOMATIC_ALIASES, "automatic recognition",
                       default=standard_mask, special=special)
    if mask == 0:
        raise SolidWorksError(
            "At least one automatic feature type is needed: " + ", ".join(AUTOMATIC_OPTIONS) + "."
        )
    return mask


def parse_interactive_options(value=None) -> int:
    """Mask for ``RecognizeFeatureInteractive``. Default 0 (no extra options)."""
    return _parse_mask(value, INTERACTIVE_OPTIONS, _INTERACTIVE_ALIASES, "interactive recognition",
                       default=0, special={"all": sum(INTERACTIVE_OPTIONS.values())})


def parse_creation_options(value=None) -> int:
    """Mask for ``CreateFeatures``. Default 0."""
    return _parse_mask(value, CREATION_OPTIONS, _CREATION_ALIASES, "feature creation", default=0)


def parse_advanced_options(value=None) -> int | None:
    """Mask for ``SetAdvancedOptions``; None when the caller did not ask to change them."""
    if value is None:
        return None
    return _parse_mask(value, ADVANCED_OPTIONS, _ADVANCED_ALIASES, "advanced", default=0)


def parse_performance_options(value=None) -> int | None:
    """Mask for ``SetPerformanceOptions``; None when the caller did not ask to change them."""
    if value is None:
        return None
    return _parse_mask(value, PERFORMANCE_OPTIONS, _PERFORMANCE_ALIASES, "performance", default=0)


def options_text(mask: int, table: dict) -> list[str]:
    """Canonical names of all bits set in ``mask``."""
    return [name for name, bit in table.items() if bit and (mask & bit) == bit]


def resolve_feature_type(feature_type: str) -> str:
    """Map a friendly feature name to the identifier FeatureWorks expects."""
    if feature_type is None:
        raise SolidWorksError(
            "Give the FeatureWorks feature type, e.g. 'Fillet', 'Chamfer', 'HoleWzd', 'Boss' or 'Cut'."
        )
    text = str(feature_type).strip()
    if not text:
        raise SolidWorksError(
            "Give the FeatureWorks feature type, e.g. 'Fillet', 'Chamfer', 'HoleWzd', 'Boss' or 'Cut'."
        )
    key = _normalise(text)
    return FEATURE_TYPE_ALIASES.get(key, text)
