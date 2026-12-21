"""Static compatibility check for the SOLIDWORKS 2019 fork.

Parses the session module for COM method calls and checks them against the
installed SolidWorks type library, without starting SolidWorks. It reports:

* methods called by the server that do not exist in the installed typelib;
* calls whose explicit argument count falls outside the signature.

Calls using ``*args`` expansion are skipped for the argument-count check
(the expansion makes the static count meaningless, but the method name is
still checked).

Usage:
    python scripts/check_sw2019_api.py
    python scripts/check_sw2019_api.py --sw-dir "D:\\Program Files\\SOLIDWORKS Corp\\SOLIDWORKS"
"""

import argparse
import ast
import glob
import os
import sys

import pythoncom

# Windows GDI / pywin32 / comtypes helpers that happen to be PascalCase but
# are not SolidWorks COM methods.
NON_COM_NAMES = {"EnumFontFamilies", "GetDC", "ReleaseDC", "VARIANT",
                 "GetActiveObject", "GetModule", "QueryInterface"}

SEARCH_GLOBS = [
    r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS",
    r"C:\Program Files\Dassault Systemes\SOLIDWORKS *",
    r"D:\Program Files\SOLIDWORKS Corp\SOLIDWORKS",
    r"D:\Program Files\Dassault Systemes\SOLIDWORKS *",
]


def discover(explicit=None):
    candidates = [explicit] if explicit else []
    for pattern in SEARCH_GLOBS:
        candidates.extend(sorted(glob.glob(pattern)))
    for path in candidates:
        if path and os.path.isfile(os.path.join(path, "sldworks.tlb")):
            return os.path.normpath(path)
    raise SystemExit("Could not find sldworks.tlb; pass --sw-dir explicitly.")


def collect_calls(session_path):
    calls = {}
    tree = ast.parse(open(session_path, encoding="utf-8").read())
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        name = node.func.attr
        if not name[:1].isupper() or name in NON_COM_NAMES:
            continue
        starred = any(isinstance(a, ast.Starred) for a in node.args)
        calls.setdefault(name, set()).add((len(node.args) + len(node.keywords), starred))
    return calls


def signatures(tlb_path):
    tlb = pythoncom.LoadTypeLib(tlb_path)
    sigs = {}
    for index in range(tlb.GetTypeInfoCount()):
        info = tlb.GetTypeInfo(index)
        attr = info.GetTypeAttr()
        for func_index in range(getattr(attr, "cFuncs", 0)):
            desc = info.GetFuncDesc(func_index)
            names = info.GetNames(desc.memid)
            if not names or not names[0]:
                continue
            # Each arg is (VT, PARAMFLAG_*, default). PARAMFLAG_FIN=1,
            # PARAMFLAG_FOUT=2: [out] parameters may be left to pywin32's
            # generated wrapper (which allocates them and returns them as a
            # tuple). Check how many arguments the caller must pass.
            args = desc.args or ()
            inputs = sum(1 for arg in args
                         if isinstance(arg, tuple) and len(arg) >= 2 and (arg[1] & 1))
            required = max(0, inputs - desc.cParamsOpt)
            sigs.setdefault(names[0], set()).add((required, len(args)))
    return sigs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sw-dir", help="SolidWorks install directory")
    parser.add_argument("--session", help="path to session.py")
    args = parser.parse_args(argv)

    sw_dir = discover(args.sw_dir)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    session = args.session or os.path.join(root, "src", "solidworks_mcp", "session.py")
    calls = collect_calls(session)
    typelibs = [os.path.join(sw_dir, "sldworks.tlb")]
    fworks_tlb = os.path.join(sw_dir, "fworks", "FWorks.tlb")
    if os.path.isfile(fworks_tlb):
        typelibs.append(fworks_tlb)
    sigs = {}
    for typelib in typelibs:
        for name, shapes in signatures(typelib).items():
            sigs.setdefault(name, set()).update(shapes)

    missing = sorted(name for name in calls if name not in sigs)
    bad = []
    for name, usages in sorted(calls.items()):
        if name not in sigs:
            continue
        for count, starred in usages:
            if starred:
                continue
            if not any(required <= count <= total for required, total in sigs[name]):
                bad.append((name, count, sorted(sigs[name])))

    print(f"typelibs: {', '.join(typelibs)}")
    print(f"COM methods called: {len(calls)}; missing: {len(missing)}; bad arity: {len(bad)}")
    for name in missing:
        print("MISSING", name)
    for name, count, allowed in bad:
        print("BAD_ARITY", name, count, allowed)
    return 1 if missing or bad else 0


if __name__ == "__main__":
    sys.exit(main())
