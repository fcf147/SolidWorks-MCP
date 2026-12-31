"""SolidWorks release compatibility helpers (SW2019 / SW2024 fork).

The upstream server targets SOLIDWORKS 2020+.  This fork adds explicit
SOLIDWORKS 2019 (major revision 27) support and is live-verified against
SOLIDWORKS 2024 SP5 (major revision 32), while keeping the newer-release paths.
A release is identified from ``ISldWorks.RevisionNumber``, e.g. ``"27.5.0"`` is
SOLIDWORKS 2019 SP5 and ``"32.5.0"`` is SOLIDWORKS 2024 SP5.

Only put *release facts* here.  Runtime capability detection that can be done
by asking the installed type library should be done by asking it, not by
guessing a version number.
"""

from .errors import SolidWorksError

# SolidWorks major revision = release year - 1992 (27 -> 2019, 34 -> 2026).
YEAR_OFFSET = 1992

SUPPORTED_MAJORS = {
    27: "2019", 28: "2020", 29: "2021", 30: "2022", 31: "2023",
    32: "2024", 33: "2025", 34: "2026", 35: "2027",
}
# Releases exercised live with this fork. 2019 (legacy COM signatures) and
# 2024 (modern signatures) are the two maintained targets; other releases keep
# the upstream paths and are accepted best-effort.
LIVE_VERIFIED_MAJORS = {27, 32}
MIN_MAJOR = 27

# SOLIDWORKS 2019 (v27) declares a few methods differently from the newer
# typelibs the upstream project was developed against. These are handled by
# small wrappers in session.py; newer releases keep the upstream call shape.
LEGACY_SIGNATURE_MAX_MAJOR = 27

# Features whose availability genuinely changed between releases.
FEATURE_MIN_MAJOR = {
    "z_up_templates": 33,       # Z-up part templates were added in 2025
    "modeled_thread": 27,       # swFmSweepThread (87) is present in 2019
    "add_mate5": 27,            # verified present in the 2019 type library
    "hole_wizard5": 27,         # verified present in the 2019 type library
}


def release_major(revision: str) -> int:
    """Return the major revision from a SolidWorks revision string."""
    head = str(revision).split(".")[0]
    if not head.isdigit():
        raise SolidWorksError(f"Unexpected SolidWorks revision number: {revision!r}.")
    return int(head)


def release_year(revision: str) -> int:
    """Return the release year from a SolidWorks revision string."""
    return release_major(revision) + YEAR_OFFSET


def release_label(revision: str) -> str:
    """Human-readable release, e.g. ``"SOLIDWORKS 2019 SP5"``."""
    major = release_major(revision)
    parts = str(revision).split(".")
    sp = parts[1] if len(parts) > 1 else "0"
    return f"SOLIDWORKS {SUPPORTED_MAJORS.get(major, major + YEAR_OFFSET)} SP{sp}"


def is_supported(revision: str) -> bool:
    """Whether this fork claims support for the attached release."""
    return release_major(revision) >= MIN_MAJOR


def require_supported(revision: str) -> int:
    """Raise a readable error for releases this fork does not support."""
    major = release_major(revision)
    if major < MIN_MAJOR:
        raise SolidWorksError(
            f"SOLIDWORKS {major + YEAR_OFFSET} (major {major}) is older than the minimum "
            f"supported release (2019, major {MIN_MAJOR}). Modelling may use APIs that "
            "do not exist in that release."
        )
    return major


def legacy_signatures(revision: str) -> bool:
    """Whether the attached release uses the older COM signatures.

    Only used for the handful of methods whose parameter list changed, so the
    newer upstream call shape stays untouched on newer SolidWorks.
    """
    return release_major(revision) <= LEGACY_SIGNATURE_MAX_MAJOR


def require_feature(revision: str, feature: str) -> None:
    """Raise when a feature is known to be absent from this release."""
    minimum = FEATURE_MIN_MAJOR.get(feature)
    if minimum is None:
        return
    major = release_major(revision)
    if major < minimum:
        raise SolidWorksError(
            f"{feature!r} needs SOLIDWORKS {minimum + YEAR_OFFSET} or newer; "
            f"the attached release is {major + YEAR_OFFSET}."
        )
