"""Introspect the *installed* SolidWorks type libraries (no registry needed).

Reads the .tlb files shipped with this SolidWorks install directly with
pythoncom.LoadTypeLib. This is version-exact ground truth for the attached
release (v27 for SOLIDWORKS 2019) -- better than web docs, which may describe
a different release. Read real signatures here before calling fragile
multi-arg methods like FeatureExtrusion3 (23 params).

Usage:
    python scripts/introspect_api.py
    python scripts/introspect_api.py --sw-dir "D:\\Program Files\\SOLIDWORKS Corp\\SOLIDWORKS"
    python scripts/introspect_api.py --year 2019
"""

import argparse
import glob
import os
import sys

import pythoncom

# Common layouts: standard install and 3DEXPERIENCE installs.
SEARCH_GLOBS = [
    r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS",
    r"C:\Program Files\Dassault Systemes\SOLIDWORKS *",
    r"C:\Program Files\Dassault Systemes\SOLIDWORKS 3DEXPERIENCE R*",
    r"D:\Program Files\SOLIDWORKS Corp\SOLIDWORKS",
    r"D:\Program Files\Dassault Systemes\SOLIDWORKS *",
]

TLB_NAMES = ["swconst.tlb", "swpublished.tlb", "sldworks.tlb"]

WANTED_CONSTANTS = [
    "swDocPART",
    "swDocASSEMBLY",
    "swDocDRAWING",
    "swEndCondBlind",
    "swStartSketchPlane",
    "swDefaultTemplatePart",
    "swDefaultTemplateAssembly",
    "swDefaultTemplateDrawing",
    "swThisConfiguration",
    "swSelDATUMPLANES",
]


def discover_sw_dir(explicit=None, year=None):
    """Find the install directory that owns the three type libraries."""
    candidates = []
    if explicit:
        candidates.append(explicit)
    for pattern in SEARCH_GLOBS:
        candidates.extend(sorted(glob.glob(pattern)))
    seen = set()
    for path in candidates:
        path = os.path.normpath(path)
        if path in seen:
            continue
        seen.add(path)
        if all(os.path.isfile(os.path.join(path, name)) for name in TLB_NAMES):
            if year is not None and str(year) not in path:
                continue
            return path
    raise SystemExit(
        "Could not find a SolidWorks install directory containing "
        + ", ".join(TLB_NAMES)
        + ". Pass --sw-dir explicitly."
    )


def enum_values(tlb):
    """Return {enum member name: (value, enum type name)} from a type library."""
    out = {}
    for index in range(tlb.GetTypeInfoCount()):
        info = tlb.GetTypeInfo(index)
        attr = info.GetTypeAttr()
        if getattr(attr, "typekind", None) != 0:  # TKIND_ENUM
            continue
        enum_name = tlb.GetDocumentation(index)[0]
        for var_index in range(attr.cVars):
            desc = info.GetVarDesc(var_index)
            name = info.GetNames(desc.memid)[0]
            if name:
                out[name] = (desc.value, enum_name)
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sw-dir", help="SolidWorks install directory (contains sldworks.tlb)")
    parser.add_argument("--year", help="prefer an install path containing this year, e.g. 2019")
    args = parser.parse_args(argv)

    sw_dir = discover_sw_dir(args.sw_dir, args.year)
    print(f"SolidWorks directory: {sw_dir}")

    constants = {}
    for name in TLB_NAMES:
        path = os.path.join(sw_dir, name)
        tlb = pythoncom.LoadTypeLib(path)
        attr = tlb.GetLibAttr()  # (guid, lcid, syskind, major, minor, flags)
        guid, lcid, major, minor = attr[0], attr[1], attr[3], attr[4]
        print(f"OK {path}")
        print(f"   guid={guid} ver={major}.{minor}")
        if name == "swconst.tlb":
            constants = enum_values(tlb)

    for name in WANTED_CONSTANTS:
        hit = constants.get(name)
        if hit is None:
            print(f"  const {name} -> NOT FOUND")
        else:
            print(f"  const {name} = {hit[0]}  ({hit[1]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
