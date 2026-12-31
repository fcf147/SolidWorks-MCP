"""Assembly state, mate audit, batch delete and constraint status tools.

This module is mixed into ``SolidWorksSession``.  It only uses the SOLIDWORKS
2019-compatible late/early-bound members already used by session.py plus a few
2019 typelib-verified additions (ResolveAllLightWeightComponents, FixComponent /
UnfixComponent, GetMates, GetConstrainedStatus, GetRemainingDOFs).

All write operations default to dry_run / no save.  SolidWorks has no native
transaction for mate edits, so rollback is implemented as an in-memory snapshot:
deleted mates are re-created from their type/alignment/flip/parameters and the
persistent references of their entities, and component transforms are restored.
The restored mates are equivalent constraints; their feature names and tree
order may differ from the originals, which is reported by the result.
"""

from __future__ import annotations

import base64
import contextlib
import functools
import math
import os
import time

import pythoncom

from . import binding
from .constants import (
    SW_ADD_MATE_NO_ERROR,
    SW_COMPONENT_LIGHTWEIGHT_STATES,
    SW_COMPONENT_SUPPRESSED,
    SW_DELETE_ABSORBED,
)
from .errors import SolidWorksError
from .units import m_to_mm, mm_to_m


def _read_only(method):
    """Same contract as session._reads_only: do not activate the document."""
    @functools.wraps(method)
    def tool(self, *args, **kwargs):
        self._reading += 1
        try:
            return method(self, *args, **kwargs)
        finally:
            self._reading -= 1
    return tool


# swComponentSuppressionState_e (IComponent2.GetSuppression2)
_COMPONENT_STATES = {
    0: "suppressed",
    1: "lightweight",
    2: "resolved",       # swComponentFullyResolved
    3: "resolved",       # swComponentResolved
    4: "lightweight",    # swComponentFullyLightweight
    5: "unknown",        # swComponentInternalIdMismatch
}

# swConstrainedStatus_e (IComponent2.GetConstrainedStatus)
_CONSTRAINT_STATUS = {
    1: "unknown",
    2: "underconstrained",
    3: "fully_constrained",
    4: "overconstrained",
    5: "no_solution",
    6: "invalid_solution",
    7: "autosolve_off",
}

# swRemainingDofs_e (return value of IComponent2.GetRemainingDOFs)
_REMAINING_DOF_STATUS = {
    0: "restricted",
    1: "unrestricted",
    2: "unavailable",
    3: "failed",
    4: "root_component",
}

# swDofStatus_e (status of each of the six remaining-DOF candidates)
_DOF_DIRECTION_STATUS = {
    0: "unused",
    1: "static",
    2: "static_normal",
    3: "free",
    4: "free_normal",
    5: "instantaneous",
    6: "instantaneous_normal",
}

# swMateType_e (IMate2.Type)
_MATE_TYPE_NAMES = {
    0: "coincident", 1: "concentric", 2: "perpendicular", 3: "parallel",
    4: "tangent", 5: "distance", 6: "angle", 7: "unknown", 8: "symmetric",
    9: "cam_follower", 10: "gear", 11: "width", 12: "lock_to_sketch",
    13: "rack_pinion", 14: "max_mates", 15: "path", 16: "lock", 17: "screw",
    18: "linear_coupler", 19: "universal_joint", 20: "coordinate", 21: "slot",
    22: "hinge", 23: "slider", 24: "profile_center", 25: "magnetic",
}

_DOF_PARTS = (
    "rotation_point_1", "rotation_direction_1", "rotation_point_2",
    "rotation_direction_2", "translation_direction_1", "translation_direction_2",
)


def _matrix_angle_deg(before, after) -> float:
    """Angle (deg) of the relative rotation between two column-major 3x3 matrices."""
    r = [[0.0] * 3 for _ in range(3)]
    # R = A^T * B ; A[row][col] = data[col*3+row]
    for row in range(3):
        for col in range(3):
            r[row][col] = sum(before[k * 3 + row] * after[k * 3 + col] for k in range(3))
    trace = r[0][0] + r[1][1] + r[2][2]
    cos_angle = max(-1.0, min(1.0, (trace - 1.0) / 2.0))
    return math.degrees(math.acos(cos_angle))


def _pose_delta(before, after) -> tuple:
    """(position change mm, rotation change deg) between two 16-float transforms."""
    if before is None or after is None:
        return None, None
    dist = math.dist([m_to_mm(v) for v in before[9:12]], [m_to_mm(v) for v in after[9:12]])
    angle = _matrix_angle_deg(before[:9], after[:9])
    return round(dist, 6), round(angle, 6)


class AssemblyToolsMixin:
    """FR-01..FR-04, FR-08 and minimal FR-09 for top-level assemblies."""

    # --- shared helpers -------------------------------------------------------

    def _exact_top_component(self, asm, name: str):
        """Resolve a TOP-LEVEL component by exact Name2 only (no prefix/short-name guessing)."""
        comps = self._components(asm)
        hits = [c for c in comps if c.Name2 == name]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            raise SolidWorksError(f"Component name '{name}' is ambiguous among top-level components.")
        raise SolidWorksError(
            f"Top-level component '{name}' not found. Present: {[c.Name2 for c in comps]}."
        )

    @staticmethod
    def _component_state_of(comp) -> tuple:
        """(state, raw suppression code, hidden flag or None)."""
        try:
            code = int(comp.GetSuppression2())
        except Exception:  # noqa: BLE001 - a broken component must not kill the whole listing
            code = None
        state = _COMPONENT_STATES.get(code, "unknown")
        hidden = None
        try:
            hidden = bool(comp.IsHidden(False))
        except Exception:  # noqa: BLE001
            pass
        if state == "resolved" and hidden:
            state = "hidden"
        return state, code, hidden

    def _safe_placement(self, comp):
        try:
            return self._placement(comp)
        except Exception:  # noqa: BLE001
            return None

    def _safe_transform_data(self, comp):
        try:
            return self._transform_data(comp)
        except Exception:  # noqa: BLE001
            return None

    def _component_entry_tolerant(self, comp, include_bounding_box: bool = True) -> dict:
        """One list_components entry that never lets one component break the listing."""
        diagnostics = []
        state, code, hidden = self._component_state_of(comp)
        fixed = None
        try:
            fixed = bool(comp.IsFixed())
        except Exception as exc:  # noqa: BLE001
            diagnostics.append(f"fixed_unreadable: {exc}")
        path = ""
        try:
            path = comp.GetPathName()
        except Exception as exc:  # noqa: BLE001
            diagnostics.append(f"path_unreadable: {exc}")
        configuration = None
        try:
            configuration = str(comp.ReferencedConfiguration)
        except Exception as exc:  # noqa: BLE001
            diagnostics.append(f"configuration_unreadable: {exc}")
        placement = self._safe_placement(comp)
        if placement is None:
            diagnostics.append("placement_unavailable")
        bbox = None
        if state == "lightweight":
            diagnostics.append("requires_resolve: component is lightweight; geometry was not loaded")
        elif state == "suppressed":
            diagnostics.append("suppressed: component holds no geometry")
        elif include_bounding_box and state in ("resolved", "hidden"):
            try:
                bbox = self._component_box(comp)
            except SolidWorksError as exc:
                diagnostics.append(str(exc))
            except Exception as exc:  # noqa: BLE001
                diagnostics.append(f"bounding_box_unreadable: {exc}")
            if bbox is None:
                diagnostics.append("no_solid_geometry")
        entry = {
            "name": str(comp.Name2),
            "path": path,
            "configuration": configuration,
            "referenced_configuration": configuration,
            "state": state,
            "suppression_state_code": code,
            "hidden": hidden,
            "is_subassembly": str(path).lower().endswith(".sldasm"),
            "fixed": fixed,
            "floating": None if fixed is None else (not fixed),
            "has_problem": bool(diagnostics),
            "diagnostics": diagnostics,
            **(placement or {"position_mm": None, "rotation_deg": None}),
            "bounding_box_mm": bbox,
        }
        if include_bounding_box and state in ("resolved", "hidden") and bbox is None:
            entry["problem"] = ("shows no geometry: its file may be missing or made anew under the same name; "
                                "replace_component puts the file back in its place")
        return entry

    def _read_placement_map(self, asm) -> dict:
        """{name: (16-float transform or None, fixed bool or None)}."""
        out = {}
        for comp in self._components(asm):
            out[comp.Name2] = (self._safe_transform_data(comp), self._safe_fixed(comp))
        return out

    @staticmethod
    def _safe_fixed(comp):
        try:
            return bool(comp.IsFixed())
        except Exception:  # noqa: BLE001
            return None

    def _drift_from_map(self, asm, before: dict, only: set | None = None) -> list:
        """Per-component pose change since before; returns only entries that moved."""
        moved = []
        for comp in self._components(asm):
            if only is not None and comp.Name2 not in only:
                continue
            if comp.Name2 not in before:
                continue
            old = before[comp.Name2][0]
            new = self._safe_transform_data(comp)
            dm, ddeg = _pose_delta(old, new)
            if dm is not None and (dm > 1e-4 or ddeg > 1e-4):
                moved.append({"name": comp.Name2, "delta_mm": dm, "delta_deg": ddeg})
        return moved

    def _audit(self, operation: str, **details) -> dict:
        entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "operation": operation}
        try:
            model = self._current_model()
            entry.update({"document": model.GetTitle(), "path": model.GetPathName(),
                          "modified_flag": bool(model.GetSaveFlag())})
        except Exception:  # noqa: BLE001
            entry.update({"document": None, "path": None, "modified_flag": None})
        entry.update(details)
        log = getattr(self, "_audit_log", None)
        if log is None:
            log = self._audit_log = []
        log.append(entry)
        if len(log) > 500:
            del log[: len(log) - 500]
        return entry

    def get_audit_log(self, limit: int = 100) -> dict:
        """Return the most recent in-memory audit entries (no model change)."""
        log = getattr(self, "_audit_log", []) or []
        limit = max(1, int(limit))
        return {"ok": True, "count": len(log[-limit:]), "total": len(log), "entries": log[-limit:]}

    # --- FR-01: tolerant listing and lightweight resolution --------------------

    @_read_only
    def list_components(self, include_bounding_box: bool = True) -> dict:
        """List top-level components and mates; a lightweight/suppressed/broken
        component never hides the rest of the listing.

        Each component reports state (resolved/lightweight/suppressed/hidden/
        unknown), fixed/floating, placement when readable, bounding_box_mm
        (null with diagnostics, never 0, when unmeasurable) and has_problem.
        Tight bounding boxes on large sub-assemblies are slow; pass
        include_bounding_box=False for a fast listing.
        """
        asm = self._require_assembly()
        comps = [self._component_entry_tolerant(c, include_bounding_box=bool(include_bounding_box))
                 for c in self._components(asm)]
        mates = []
        for mate in self._mates():
            try:
                # Fast legacy shape: error code + dimension only; full broken-
                # reference checks belong to list_mates(detail="full") and
                # rebuild(), which checks every mate's entity references.
                code, warning = self._error_code(mate)
                entry = {"name": mate.Name, "type": mate.GetTypeName2()}
                dims = self._dimension_entries(mate)
                if dims:
                    entry["dimensions"] = [{k: d[k] for k in ("name", "value", "unit")} for d in dims]
                if code == 51 and not self._legacy_signatures():
                    # 2024 can report a lost face reference as native 51; inspect
                    # the entities so it is normalized to MateBroken (48).
                    entry["error"] = self._safe_trouble(mate) or self._error_entry(code, warning)
                elif code:
                    entry["error"] = self._error_entry(code, warning)
                mates.append(entry)
            except Exception as exc:  # noqa: BLE001
                mates.append({"name": getattr(mate, "Name", "?"), "error": {"cause": f"unreadable: {exc}"}})
        states = {}
        for c in comps:
            states[c["state"]] = states.get(c["state"], 0) + 1
        summary = {
            "fixed": sum(1 for c in comps if c.get("fixed") is True),
            "floating": sum(1 for c in comps if c.get("floating") is True),
            "problems": sum(1 for c in comps if c.get("has_problem")),
            **states,
        }
        return {"ok": True, "count": len(comps), "summary": summary, "components": comps, "mates": mates}

    def resolve_components(self, names="all", include_subassemblies: bool = False) -> dict:
        """Resolve lightweight geometry without changing placement, fixed state,
        mates, visibility or suppression.

        names: "all" or an exact list of component Name2 values. With
        include_subassemblies=True, also attempts the parts nested in the named
        (or all) components.
        """
        asm = self._require_assembly()
        top = self._components(asm)
        by_name = {}
        for c in top:
            by_name.setdefault(c.Name2, []).append(c)
        failed = []
        if isinstance(names, str):
            if names != "all":
                names = [names]
        if names == "all" or names is None:
            targets = list(top)
        else:
            targets = []
            for name in names:
                hits = by_name.get(str(name), [])
                if len(hits) == 1:
                    targets.append(hits[0])
                elif len(hits) > 1:
                    failed.append({"name": str(name), "reason": "ambiguous_name", "stage": "resolve"})
                else:
                    failed.append({"name": str(name), "reason": "unknown_name", "stage": "resolve"})
        before = {c.Name2: self._component_state_of(c)[0] for c in targets}
        nested = []
        if include_subassemblies:
            for c in targets:
                children = c.GetChildren() or ()
                if children:
                    # _part_components returns top part for a plain part; skip that duplicate
                    for p in self._part_components(c):
                        if p.Name2 != c.Name2:
                            nested.append(p)
            for p in nested:
                before.setdefault(p.Name2, self._component_state_of(p)[0])
        already, resolved, changed_doc = [], [], False
        jobs = list(targets) + nested
        # Whole-assembly fast path: use the documented 2019 API once.
        if names == "all" and any(before.get(k) == "lightweight" for k in before):
            try:
                asm.ResolveAllLightWeightComponents(False)
                changed_doc = True
            except Exception as exc:  # noqa: BLE001
                failed.append({"name": "all", "reason": f"ResolveAllLightWeightComponents failed: {exc}", "stage": "resolve"})
        done = set()
        for comp in jobs:
            if comp.Name2 in done:
                continue
            done.add(comp.Name2)
            state, code, _ = self._component_state_of(comp)
            if state not in ("lightweight",):
                if state == "resolved" or state == "hidden":
                    already.append(comp.Name2)
                elif state == "suppressed":
                    failed.append({"name": comp.Name2, "reason": "suppressed: not resolved by design", "stage": "resolve"})
                else:
                    failed.append({"name": comp.Name2, "reason": f"state {state} (code {code}) cannot be resolved", "stage": "resolve"})
                continue
            # Per-component path (and fallback when the whole-assembly call did not resolve it).
            err = None
            try:
                model = self._model
                model.ClearSelection2(True)
                selmgr = binding.wrap(model.SelectionManager, self._mod.ISelectionMgr)
                if comp.Select4(False, selmgr.CreateSelectData(), False):
                    try:
                        asm.SetComponentSuppression(2)  # swComponentFullyResolved
                    except Exception:  # noqa: BLE001
                        pass
                model.ClearSelection2(True)
                state2, code2, _ = self._component_state_of(comp)
                if state2 in ("lightweight", "unknown"):
                    try:
                        comp.SetSuppression2(2)
                    except Exception as exc:  # noqa: BLE001
                        err = str(exc)
                state2, code2, _ = self._component_state_of(comp)
                if state2 in ("resolved", "hidden"):
                    resolved.append(comp.Name2)
                    changed_doc = True
                else:
                    failed.append({"name": comp.Name2, "reason": err or f"still {state2} (code {code2})", "stage": "resolve"})
            except Exception as exc:  # noqa: BLE001
                failed.append({"name": comp.Name2, "reason": str(exc), "stage": "resolve"})
        after = {}
        for comp in jobs:
            after[comp.Name2] = self._component_state_of(comp)[0]
        result = {
            "ok": not failed,
            "requested": names if isinstance(names, str) else list(names),
            "before": before,
            "after": after,
            "resolved": resolved,
            "already_resolved": already,
            "failed": failed,
            "modified_flag": bool(self._model.GetSaveFlag()),
            "document_modified": bool(self._model.GetSaveFlag()),
        }
        if failed:
            result["error"] = f"{len(failed)} component(s) were not resolved; see failed."
        self._audit("resolve_components", requested=result["requested"], resolved=resolved,
                    failed=[f["name"] for f in failed])
        return result

    # --- FR-02: fixed / float --------------------------------------------------

    def _select_component(self, comp) -> bool:
        model = self._model
        model.ClearSelection2(True)
        selmgr = binding.wrap(model.SelectionManager, self._mod.ISelectionMgr)
        return bool(comp.Select4(False, selmgr.CreateSelectData(), False))

    def set_component_fixed_state(self, names="all_top_level", state: str = "fixed",
                                  only_if_current: str | None = None, dry_run: bool = True,
                                  resolve_lightweight: bool = True, exclude: list | None = None) -> dict:
        """Set existing TOP-LEVEL components fixed or floating by exact Name2.

        Does not insert/delete/replace components or simulate float with
        set_component_transform.  Defaults to dry_run=True; never saves.
        names: "all_top_level" or a list of exact Name2 values; exclude may remove
        exact names from an all_top_level request.
        """
        asm = self._require_assembly()
        state = (state or "").strip().lower()
        if state not in ("fixed", "float", "floating"):
            raise SolidWorksError("state must be 'fixed' or 'float'.")
        desired = state == "fixed"
        if only_if_current is not None:
            only_if_current = str(only_if_current).strip().lower()
            if only_if_current not in ("fixed", "float", "floating"):
                raise SolidWorksError("only_if_current must be 'fixed' or 'float'.")
        exclude = [str(n) for n in (exclude or [])]
        top = self._components(asm)
        by_name = {c.Name2: c for c in top}
        failed, warnings = [], []
        if isinstance(names, str):
            if names == "all_top_level":
                requested_names = [c.Name2 for c in top if c.Name2 not in set(exclude)]
                missing_ex = [n for n in exclude if n not in by_name]
                if missing_ex:
                    warnings.append(f"exclude names not present among top-level components: {missing_ex}")
            else:
                requested_names = [names]
        elif names is None:
            requested_names = [c.Name2 for c in top if c.Name2 not in set(exclude)]
        else:
            requested_names = [str(n) for n in names]
            for n in exclude:
                if n in requested_names:
                    requested_names.remove(n)
        # dedupe preserving order; unknown names fail item by item
        seen = set()
        ordered = []
        for n in requested_names:
            if n not in seen:
                seen.add(n)
                ordered.append(n)
        changed, unchanged, would_change = [], [], []
        modified_before = bool(self._model.GetSaveFlag())
        for name in ordered:
            comp = by_name.get(name)
            if comp is None:
                failed.append({"name": name, "reason": "unknown_name: exact top-level Name2 not found",
                               "stage": "select", "rollback_ok": None})
                continue
            before_fixed = self._safe_fixed(comp)
            before_state, _, _ = self._component_state_of(comp)
            before_data = self._safe_transform_data(comp)
            if before_fixed is None:
                failed.append({"name": name, "reason": "fixed state unreadable", "stage": "read",
                               "before": {"fixed": None, "state": before_state}})
                continue
            if before_state in ("suppressed", "unknown"):
                failed.append({"name": name, "reason": f"component is {before_state}; not toggled",
                               "stage": "select", "before": {"fixed": before_fixed, "state": before_state}})
                continue
            if only_if_current is not None:
                want_true = only_if_current == "fixed"
                if before_fixed != want_true:
                    unchanged.append({"name": name, "reason": "only_if_current not met",
                                      "before": {"fixed": before_fixed, "state": before_state},
                                      "after": {"fixed": before_fixed, "state": before_state}})
                    continue
            if before_fixed == desired:
                unchanged.append({"name": name, "before": {"fixed": before_fixed, "state": before_state},
                                  "after": {"fixed": before_fixed, "state": before_state},
                                  "pose_delta_mm": 0.0, "pose_delta_deg": 0.0})
                continue
            if dry_run:
                would_change.append({"name": name, "before": {"fixed": before_fixed, "state": before_state},
                                     "after": {"fixed": desired, "state": before_state},
                                     "requires_resolve": before_state == "lightweight"})
                continue
            # Formal write: resolve target when lightweight.
            if before_state == "lightweight":
                if not resolve_lightweight:
                    failed.append({"name": name, "reason": "component is lightweight and resolve_lightweight=False",
                                   "stage": "resolve", "before": {"fixed": before_fixed, "state": before_state}})
                    continue
                rr = self.resolve_components([name], include_subassemblies=False)
                state_after_resolve, _, _ = self._component_state_of(comp)
                if state_after_resolve == "lightweight":
                    failed.append({"name": name, "reason": "lightweight component could not be resolved",
                                   "stage": "resolve", "before": {"fixed": before_fixed, "state": before_state},
                                   "after": {"fixed": self._safe_fixed(comp), "state": state_after_resolve},
                                   "details": rr.get("failed", [])})
                    continue
                before_data = before_data if before_data is not None else self._safe_transform_data(comp)
                before_state = state_after_resolve
            # Re-read just before toggling (another call or solver may have changed it).
            cur_fixed = self._safe_fixed(comp)
            if cur_fixed == desired:
                unchanged.append({"name": name, "before": {"fixed": cur_fixed, "state": before_state},
                                  "after": {"fixed": cur_fixed, "state": before_state}})
                continue
            err = None
            rolled_back = None
            try:
                if not self._select_component(comp):
                    raise SolidWorksError(f"could not select component '{name}'")
                if desired:
                    asm.FixComponent()
                else:
                    asm.UnfixComponent()
                self._model.ClearSelection2(True)
                after_fixed = self._safe_fixed(comp)
                if after_fixed != desired:
                    raise SolidWorksError(f"SolidWorks did not change fixed state (still {after_fixed})")
            except Exception as exc:  # noqa: BLE001
                err = str(exc)
                try:
                    self._model.ClearSelection2(True)
                except Exception:  # noqa: BLE001
                    pass
                # Attempt to put the item back to its original fixed state and transform.
                try:
                    if self._safe_fixed(comp) != before_fixed and self._select_component(comp):
                        (asm.FixComponent if before_fixed else asm.UnfixComponent)()
                        self._model.ClearSelection2(True)
                    if before_data is not None:
                        comp.Transform2 = self._transform_from_data(before_data)
                    rolled_back = self._safe_fixed(comp) == before_fixed
                except Exception:  # noqa: BLE001
                    rolled_back = False
            if err is not None:
                after_fixed2 = self._safe_fixed(comp)
                after_state2, _, _ = self._component_state_of(comp)
                after_data2 = self._safe_transform_data(comp)
                dm, ddeg = _pose_delta(before_data, after_data2)
                failed.append({"name": name, "reason": err, "stage": "toggle",
                               "before": {"fixed": before_fixed, "state": before_state},
                               "after": {"fixed": after_fixed2, "state": after_state2},
                               "pose_delta_mm": dm, "pose_delta_deg": ddeg,
                               "rollback_ok": rolled_back, "document_modified": bool(self._model.GetSaveFlag())})
                continue
            after_data = self._safe_transform_data(comp)
            after_state, _, _ = self._component_state_of(comp)
            dm, ddeg = _pose_delta(before_data, after_data)
            if dm is None or ddeg is None:
                warnings.append(f"{name}: pose after change could not be read; displacement unknown")
            elif dm > 1e-4 or ddeg > 0.01:
                warnings.append(f"{name}: pose moved while toggling fixed state: {dm} mm / {ddeg} deg "
                                "(constraints may be incomplete)")
            changed.append({"name": name, "before": {"fixed": before_fixed, "state": before_state},
                            "after": {"fixed": desired, "state": after_state},
                            "pose_delta_mm": dm, "pose_delta_deg": ddeg})
        modified_after = bool(self._model.GetSaveFlag())
        result = {
            "ok": not failed,
            "dry_run": bool(dry_run),
            "requested": names if isinstance(names, str) else list(requested_names),
            "resolved_names": ordered,
            "state": "fixed" if desired else "float",
            "changed": changed,
            "unchanged": unchanged,
            "failed": failed,
            "warnings": warnings,
            "modified_flag": modified_after,
            "modified_flag_before": modified_before,
        }
        if dry_run:
            result["would_change"] = would_change
        else:
            self._audit("set_component_fixed_state", state=result["state"], changed=[c["name"] for c in changed],
                        unchanged=[c["name"] for c in unchanged], failed=[f["name"] for f in failed],
                        warnings=warnings)
        return result

    # --- FR-03: structured mate listing ---------------------------------------

    def _safe_suppressed(self, feature):
        try:
            return bool(feature.IsSuppressed())
        except Exception:  # noqa: BLE001
            return None

    def _mate_entities(self, mate, details, extension=None, with_geometry: bool = True,
                       validate_references: bool = False) -> list:
        """Structured IMateEntity2 list; never raises for one unreadable entity."""
        if extension is None:
            try:
                extension = binding.wrap(self._model.Extension, self._mod.IModelDocExtension)
            except Exception:  # noqa: BLE001
                extension = None
        out = []
        try:
            count = int(details.GetMateEntityCount())
        except Exception:  # noqa: BLE001
            count = 0
        for i in range(count):
            ent = {"index": i}
            try:
                e = binding.wrap(details.MateEntity(i), self._mod.IMateEntity2)
            except Exception as exc:  # noqa: BLE001
                out.append({**ent, "error": str(exc), "persistent_reference_valid": False})
                continue
            comp = None
            try:
                rc = e.ReferenceComponent
                comp = binding.wrap(rc, self._mod.IComponent2) if rc is not None else None
                ent["component"] = str(comp.Name2) if comp is not None else None
            except Exception as exc:  # noqa: BLE001
                ent["component"] = None
                ent["component_error"] = str(exc)
            for attr in ("ReferenceType", "ReferenceType2"):
                try:
                    ent["reference_type" if attr == "ReferenceType" else "reference_type2"] = int(getattr(e, attr))
                except Exception:  # noqa: BLE001
                    pass
            ref = None
            raw = None
            try:
                ref = e.Reference
            except Exception as exc:  # noqa: BLE001
                ent["reference_error"] = str(exc)
            ent["reference_present"] = ref is not None
            ent["entity_type"] = "unknown"
            ref_bytes = None
            if ref is not None and extension is not None:
                try:
                    raw = extension.GetPersistReference3(ref)
                    ref_bytes = bytes(raw)
                    ent["persistent_id"] = base64.b64encode(ref_bytes).decode("ascii")
                    ent["persistent_id_length"] = len(ref_bytes)
                except Exception as exc:  # noqa: BLE001
                    ent["persistent_id_error"] = str(exc)
                if validate_references:
                    try:
                        resolved = self._persist_object(extension, ref_bytes if ref_bytes is not None else raw)
                        ent["persistent_reference_valid"] = resolved is not None
                    except Exception:  # noqa: BLE001
                        ent["persistent_reference_valid"] = ref_bytes is not None
                else:
                    # Validate only the live reference and the presence of a
                    # persistent ID by default: the COM round-trip through
                    # GetObjectByPersistReference3 is comparatively slow.
                    ent["persistent_reference_valid"] = ref_bytes is not None
            else:
                ent["persistent_reference_valid"] = False
            # Entity type + world geometry summary.
            if ref is not None:
                face = None
                try:
                    face = binding.wrap(ref, self._mod.IFace2)
                    surface = binding.wrap(face.GetSurface(), self._mod.ISurface)
                except Exception:  # noqa: BLE001
                    face = None
                    surface = None
                if face is not None and surface is not None:
                    ent["entity_type"] = "face"
                    ent["surface_type"] = ("planar" if surface.IsPlane() else
                                           "cylindrical" if surface.IsCylinder() else "other")
                    if with_geometry and comp is not None:
                        try:
                            rotation, shift, _scale = self._frame(comp)
                            frame = (rotation, [m_to_mm(s) for s in shift])
                            geo = self._face_entry(i, face, frame)
                            geo.pop("index", None)
                            ent["geometry"] = geo
                        except Exception as exc:  # noqa: BLE001
                            ent["geometry_error"] = str(exc)
                    if with_geometry:
                        ent["world_mate_params"] = self._entity_params_mm(e)
                else:
                    try:
                        edge = binding.wrap(ref, self._mod.IEdge)
                        if edge.GetCurve() is not None:
                            ent["entity_type"] = "edge"
                    except Exception:  # noqa: BLE001
                        pass
                if ent["entity_type"] == "unknown":
                    # Origin/axis/reference entities are valid mates even when not faces/edges.
                    ent["entity_type"] = "origin_axis_or_other"
            out.append(ent)
        return out

    def _entity_params_mm(self, e):
        try:
            p = list(e.EntityParams)
        except Exception:  # noqa: BLE001
            return None
        vals = []
        for v in p:
            try:
                vals.append(round(float(v), 6))
            except Exception:  # noqa: BLE001
                vals.append(None)
        out = {"raw": vals}
        if len(vals) >= 6 and all(v is not None for v in vals[:6]):
            out["point_mm"] = [round(m_to_mm(v), 6) for v in vals[:3]]
            out["direction"] = [round(v, 6) for v in vals[3:6]]
        return out

    def _mate_details(self, mate, detail: str = "full", with_geometry: bool = True,
                      validate_references: bool = False) -> dict:
        """Full structured description of one top-level mate feature."""
        entry = {"name": str(mate.Name), "type": str(mate.GetTypeName2())}
        trouble = None
        try:
            trouble = self._mate_trouble(mate)
        except Exception as exc:  # noqa: BLE001
            trouble = {"code": None, "warning": None, "cause": f"read problem: {exc}"}
        if trouble and trouble.get("code") is not None:
            entry["error_code"] = int(trouble["code"])
            entry["warning_flag"] = bool(trouble.get("warning"))
        suppressed = self._safe_suppressed(mate)
        entry["suppressed"] = suppressed
        if trouble:
            entry["error"] = trouble
            entry["status"] = "broken" if not trouble.get("warning") else "warning"
        elif suppressed:
            entry["status"] = "suppressed"
        else:
            entry["status"] = "healthy"
        try:
            dims = self._dimension_entries(mate)
        except Exception:  # noqa: BLE001
            dims = []
        if dims:
            entry["dimensions"] = [{k: d.get(k) for k in ("name", "value", "unit", "driving")} for d in dims]
        if detail == "summary":
            if entry["type"].startswith("Mate"):
                entry["mate_type"] = entry["type"][4:].lower().removesuffix("dim")
            # Cheap component names from IMateEntity2.ReferenceComponent only:
            # no geometry/persistent-ID/residual computation for a summary page.
            comps = []
            try:
                d0 = binding.wrap(mate.GetSpecificFeature2(), self._mod.IMate2)
                if d0 is not None:
                    for i in range(int(d0.GetMateEntityCount())):
                        e = binding.wrap(d0.MateEntity(i), self._mod.IMateEntity2)
                        rc = e.ReferenceComponent
                        if rc is not None:
                            comps.append(str(binding.wrap(rc, self._mod.IComponent2).Name2))
            except Exception:  # noqa: BLE001
                pass
            entry["components"] = comps
            return entry
        try:
            details = binding.wrap(mate.GetSpecificFeature2(), self._mod.IMate2)
        except Exception:  # noqa: BLE001
            details = None
        if details is None:
            entry["entities"] = []
            entry["mate_type"] = entry["type"]
            return entry
        try:
            entry["mate_type_code"] = int(details.Type)
            entry["mate_type"] = _MATE_TYPE_NAMES.get(int(details.Type), f"type_{int(details.Type)}")
        except Exception:  # noqa: BLE001
            entry["mate_type"] = entry["type"]
        for attr, key in (("Alignment", "alignment"), ("Flipped", "flipped")):
            try:
                v = getattr(details, attr)
                entry[key] = bool(v) if key == "flipped" else int(v)
            except Exception:  # noqa: BLE001
                pass
        for attr, key in (("MaximumVariation", "maximum_variation"), ("MinimumVariation", "minimum_variation")):
            try:
                entry[key] = float(getattr(details, attr))
            except Exception:  # noqa: BLE001
                pass
        entry["lock_rotation"] = None      # not exposed by IMate2 in the 2019 typelib
        entry["for_positioning_only"] = None
        # Mate entities and optional measured residual.
        entities = self._mate_entities(mate, details, with_geometry=with_geometry,
                                       validate_references=validate_references)
        entry["entities"] = entities
        entry["components"] = [x.get("component") for x in entities if x.get("component")]
        # measured residual for two-face planar/cylindrical mates
        try:
            faces = []
            for x in entities:
                comp_name = x.get("component")
                if not comp_name:
                    continue
                rc = None
                # Re-read the entity's ReferenceComponent; geometry is needed only here.
                e = binding.wrap(details.MateEntity(x["index"]), self._mod.IMateEntity2)
                rc_raw = e.ReferenceComponent
                rc = binding.wrap(rc_raw, self._mod.IComponent2) if rc_raw is not None else None
                ref = e.Reference
                if rc is not None and ref is not None:
                    faces.append((rc, binding.wrap(ref, self._mod.IFace2)))
            if with_geometry and len(faces) == 2 and all(str(x.get("entity_type")) == "face" for x in entities):
                (ca, fa), (cb, fb) = faces
                if entry.get("mate_type") == "concentric":
                    across, tilt = self._axes_apart(ca, fa, cb, fb)
                    entry["measured"] = {"axis_offset_mm": round(across, 6), "axis_angle_deg": round(tilt, 6)}
                else:
                    sa = binding.wrap(fa.GetSurface(), self._mod.ISurface)
                    sb = binding.wrap(fb.GetSurface(), self._mod.ISurface)
                    if sa is not None and sb is not None and sa.IsPlane() and sb.IsPlane():
                        pa, na = self._face_plane_in_assembly(ca, fa)
                        pb, nb = self._face_plane_in_assembly(cb, fb)
                        gap = abs(sum((pb[i] - pa[i]) * na[i] for i in range(3)))
                        dot = max(-1.0, min(1.0, sum(na[i] * nb[i] for i in range(3))))
                        entry["measured"] = {"distance_mm": round(m_to_mm(gap), 6),
                                             "angle_deg": round(math.degrees(math.acos(dot)), 6)}
        except Exception as exc:  # noqa: BLE001 - measurement is best-effort and never hides the mate
            entry["measured_error"] = str(exc)
        return entry

    @_read_only
    def list_mates(self, detail: str = "summary", include_broken: bool = True,
                   page_size: int = 100, cursor: str | int | None = None,
                   validate_references: bool = False) -> dict:
        """Structured top-level mate inventory with pagination.

        detail="summary" gives name/type/components/status/dimensions/error;
        detail="full" adds every mate entity (component, persistent ID and
        validity, type), world geometry summary, alignment/flip and measured
        residual. Only direct children of the assembly's top-level MateGroup are
        listed; sub-assembly internal mates are not touched.
        """
        detail = (detail or "summary").strip().lower()
        if detail not in ("summary", "full"):
            raise SolidWorksError("detail must be 'summary' or 'full'.")
        try:
            page_size = int(page_size)
        except Exception:  # noqa: BLE001
            raise SolidWorksError("page_size must be a positive integer.") from None
        if page_size < 1:
            raise SolidWorksError("page_size must be >= 1.")
        try:
            offset = int(cursor) if cursor not in (None, "") else 0
        except Exception:  # noqa: BLE001
            raise SolidWorksError(f"Invalid cursor {cursor!r}.") from None
        if offset < 0:
            raise SolidWorksError("cursor must be >= 0.")
        self._require_assembly()
        mates = self._mates()
        if not include_broken:
            # Only a cheap error-code scan is needed to filter broken mates.
            healthy = []
            for mate in mates:
                code, warning = self._error_code(mate)
                if not code or warning:
                    healthy.append(mate)
            pool = healthy
        else:
            pool = mates
        total = len(pool)
        page = []
        for mate in pool[offset: offset + page_size]:
            try:
                e = self._mate_details(mate, detail=detail, with_geometry=(detail == "full"),
                                       validate_references=bool(validate_references))
            except Exception as exc:  # noqa: BLE001
                e = {"name": str(getattr(mate, "Name", "?")), "status": "unknown", "error": {"cause": str(exc)},
                     "entities": []}
            if detail == "summary":
                e = {k: e[k] for k in ("name", "type", "mate_type", "status", "suppressed", "error", "dimensions",
                                       "components") if k in e}
            page.append(e)
        next_cursor = str(offset + page_size) if offset + page_size < total else None
        return {"ok": True, "detail": detail, "total": total, "count": len(page), "offset": offset,
                "page_size": page_size, "next_cursor": next_cursor, "mates": page}

    # --- FR-04: safe batch deletion with snapshot/rollback --------------------

    def _mate_definition(self, mate) -> dict:
        """Serializable-enough definition used for exact-name audit and best-effort restore."""
        name = str(mate.Name)
        raw_type = str(mate.GetTypeName2())
        details = binding.wrap(mate.GetSpecificFeature2(), self._mod.IMate2)
        defn = {"name": name, "type": raw_type}
        try:
            defn["mate_type_code"] = int(details.Type)
            defn["mate_type"] = _MATE_TYPE_NAMES.get(int(details.Type), f"type_{int(details.Type)}")
        except Exception:  # noqa: BLE001
            pass
        try:
            defn["alignment"] = int(details.Alignment)
        except Exception:  # noqa: BLE001
            pass
        try:
            defn["flipped"] = bool(details.Flipped)
        except Exception:  # noqa: BLE001
            pass
        try:
            dims = self._dimension_entries(mate)
        except Exception:  # noqa: BLE001
            dims = []
        defn["dimensions"] = [{k: d.get(k) for k in ("name", "value", "unit")} for d in dims]
        defn["distance_mm"] = 0.0
        defn["angle_deg"] = 0.0
        for d in dims:
            if d.get("unit") == "mm":
                defn["distance_mm"] = float(d.get("value") or 0.0)
            elif d.get("unit") == "deg":
                defn["angle_deg"] = float(d.get("value") or 0.0)
        extension = binding.wrap(self._model.Extension, self._mod.IModelDocExtension)
        ents = []
        try:
            count = int(details.GetMateEntityCount())
        except Exception:  # noqa: BLE001
            count = 0
        for i in range(count):
            item = {"index": i}
            try:
                e = binding.wrap(details.MateEntity(i), self._mod.IMateEntity2)
                rc = e.ReferenceComponent
                comp = binding.wrap(rc, self._mod.IComponent2) if rc is not None else None
                item["component"] = str(comp.Name2) if comp is not None else None
                try:
                    item["reference_type"] = int(e.ReferenceType)
                except Exception:  # noqa: BLE001
                    pass
                ref = e.Reference
                item["reference_present"] = ref is not None
                if ref is not None:
                    raw = bytes(extension.GetPersistReference3(ref))
                    item["persistent_id"] = base64.b64encode(raw).decode("ascii")
                    item["_reference_live"] = ref  # in-memory only, for immediate rollback selection
            except Exception as exc:  # noqa: BLE001
                item["error"] = str(exc)
            ents.append(item)
        defn["entities"] = ents
        return defn

    def _snapshot_transforms(self, asm) -> dict:
        snap = {}
        for comp in self._components(asm):
            snap[comp.Name2] = {"transform": self._safe_transform_data(comp), "fixed": self._safe_fixed(comp)}
        return snap

    def _restore_mates_from_definition(self, asm, defn: dict) -> tuple:
        """Re-create one mate from a snapshot; returns (new_name or None, error or None)."""
        model = self._model
        try:
            code = defn.get("mate_type_code")
            if code is None:
                raise SolidWorksError(f"no mate type code recorded for '{defn.get('name')}'")
            ext = binding.wrap(model.Extension, self._mod.IModelDocExtension)
            model.ClearSelection2(True)
            selmgr = binding.wrap(model.SelectionManager, self._mod.ISelectionMgr)
            sd = selmgr.CreateSelectData()
            sd.Mark = 1
            for item in defn.get("entities", []):
                ref = item.get("_reference_live")
                if ref is None and item.get("persistent_id"):
                    raw = base64.b64decode(item["persistent_id"])
                    ref = self._persist_object(ext, raw)
                if ref is None:
                    raise SolidWorksError(f"entity {item.get('index')} of '{defn.get('name')}' is no longer resolvable")
                if not binding.wrap(ref, self._mod.IEntity).Select4(True, sd):
                    raise SolidWorksError(f"could not select entity {item.get('index')} of '{defn.get('name')}'")
            before = {m.Name for m in self._mates()}
            distance_m = mm_to_m(float(defn.get("distance_mm") or 0.0))
            angle_rad = math.radians(float(defn.get("angle_deg") or 0.0))
            alignment = int(defn.get("alignment", 2))
            result = asm.AddMate5(int(code), alignment, bool(defn.get("flipped", False)),
                                  distance_m, distance_m, distance_m, 1.0, 1.0,
                                  angle_rad, angle_rad, angle_rad, False, False, 0, 0)
            model.ClearSelection2(True)
            mate, status = (result[0], result[-1]) if isinstance(result, tuple) else (result, None)
            if mate is None or (status is not None and int(status) != SW_ADD_MATE_NO_ERROR):
                return None, f"AddMate5 status {status}"
            asm.EditRebuild()
            new_name = next((m.Name for m in self._mates() if m.Name not in before), None)
            return new_name, None
        except Exception as exc:  # noqa: BLE001
            try:
                model.ClearSelection2(True)
            except Exception:  # noqa: BLE001
                pass
            return None, str(exc)

    def _rollback_delete(self, asm, deleted_defs: list, transforms: dict, restore_pose: bool = True) -> dict:
        restored, failed = [], []
        for defn in reversed(deleted_defs):
            new_name, err = self._restore_mates_from_definition(asm, defn)
            if err:
                failed.append({"original": defn.get("name"), "reason": err})
            else:
                restored.append({"original": defn.get("name"), "restored_as": new_name})
        # Put transforms back for components that moved.
        pose_restore_failed = []
        for comp in (self._components(asm) if restore_pose else []):
            snap = transforms.get(comp.Name2)
            if not snap or snap.get("transform") is None:
                continue
            old, new = snap["transform"], self._safe_transform_data(comp)
            dm, ddeg = _pose_delta(old, new)
            if dm is not None and (dm > 1e-6 or ddeg > 1e-6):
                try:
                    comp.Transform2 = self._transform_from_data(old)
                except Exception as exc:  # noqa: BLE001
                    pose_restore_failed.append({"name": comp.Name2, "reason": str(exc)})
        try:
            asm.EditRebuild()
        except Exception:  # noqa: BLE001
            pass
        return {"ok": not failed and not pose_restore_failed, "restored": restored, "failed": failed,
                "pose_restore_failed": pose_restore_failed}

    def delete_mates(self, names=None, selector: str | None = None, dry_run: bool = True,
                     atomic: bool = True, component: str | None = None,
                     rebuild: bool = False) -> dict:
        """Delete top-level mates by exact names or selector, with dry-run and rollback.

        selector: "all_top_level" | "broken" | "healthy" | "by_component" (with
        component= exact Name2).  Defaults to dry_run=True and never saves.
        Deletion does not call ForceRebuild unless rebuild=True, so under-
        constrained floating components are not deliberately re-solved here;
        any pose change SolidWorks makes during deletion is reported.
        """
        asm = self._require_assembly()
        selector = None if selector in (None, "") else str(selector).strip()
        names = [str(n) for n in names] if isinstance(names, (list, tuple)) else ([str(names)] if names not in (None, "") else None)
        if names is None and selector is None:
            raise SolidWorksError("Give names=[...] or selector='all_top_level'|'broken'|'healthy'|'by_component'.")
        mates = self._mates()
        by_name = {m.Name: m for m in mates}
        info = {}
        for m in mates:
            try:
                info[m.Name] = self._mate_details(m, detail="summary", with_geometry=False)
            except Exception as exc:  # noqa: BLE001
                info[m.Name] = {"name": m.Name, "type": str(m.GetTypeName2()), "status": "unknown",
                                "error": {"cause": str(exc)}, "entities": [], "components": []}
        if names is not None:
            unknown = [n for n in names if n not in by_name]
            if unknown:
                return {"ok": False, "dry_run": bool(dry_run), "error": f"Unknown top-level mate name(s): {unknown}",
                        "failed": [{"name": n, "reason": "unknown_name"} for n in unknown],
                        "stage": "select", "deleted": [], "document_modified": bool(self._model.GetSaveFlag())}
            targets = [by_name[n] for n in dict.fromkeys(names)]
        elif selector == "all_top_level":
            targets = list(mates)
        elif selector == "broken":
            targets = [m for m in mates if info[m.Name].get("status") in ("broken", "error", "unknown")]
        elif selector == "healthy":
            targets = [m for m in mates if info[m.Name].get("status") == "healthy"]
        elif selector == "by_component":
            if not component:
                raise SolidWorksError("selector='by_component' needs component=<exact top-level Name2>.")
            comp = self._exact_top_component(asm, component)
            try:
                linked = {str(binding.wrap(f, self._mod.IFeature).Name) for f in (comp.GetMates() or ())}
            except Exception:  # noqa: BLE001
                linked = {m.Name for m in mates if component in info[m.Name].get("components", [])}
            targets = [m for m in mates if m.Name in linked]
        else:
            raise SolidWorksError("selector must be 'all_top_level', 'broken', 'healthy' or 'by_component'.")
        target_names = [m.Name for m in targets]
        summary = [{"name": info[n].get("name", n), "type": info[n].get("type"),
                    "mate_type": info[n].get("mate_type"), "status": info[n].get("status"),
                    "components": info[n].get("components", [])} for n in target_names]
        if dry_run:
            return {"ok": True, "dry_run": True, "count": len(summary), "would_delete": summary,
                    "remaining_count": len(mates) - len(summary), "document_modified": bool(self._model.GetSaveFlag())}
        modified_before = bool(self._model.GetSaveFlag())
        transforms_before = self._snapshot_transforms(asm)
        definitions = []
        for m in targets:
            try:
                definitions.append(self._mate_definition(m))
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "dry_run": False, "stage": "snapshot", "error": str(exc),
                        "deleted": [], "document_modified": bool(self._model.GetSaveFlag())}
        mate_errors_before = [{"name": m.Name, "error": t} for m in mates if (t := self._safe_trouble(m))]
        ext = binding.wrap(self._model.Extension, self._mod.IModelDocExtension)
        deleted, error = [], None
        for m in targets:
            try:
                self._model.ClearSelection2(True)
                if not m.Select2(False, 0):
                    raise SolidWorksError(f"could not select mate '{m.Name}'")
                if not ext.DeleteSelection2(SW_DELETE_ABSORBED):
                    raise SolidWorksError(f"SolidWorks refused to delete mate '{m.Name}'")
                self._model.ClearSelection2(True)
                deleted.append(m.Name)
            except Exception as exc:  # noqa: BLE001
                error = str(exc)
                try:
                    self._model.ClearSelection2(True)
                except Exception:  # noqa: BLE001
                    pass
                break
        if error is not None and atomic:
            deleted_defs = [d for d in definitions if d.get("name") in set(deleted)]
            rb = self._rollback_delete(asm, deleted_defs, transforms_before)
            remaining = [m.Name for m in self._mates()]
            self._audit("delete_mates", selector=selector, requested=names, failed_at=error,
                        rollback=rb.get("ok"), deleted_before_rollback=deleted)
            return {"ok": False, "dry_run": False, "stage": "delete", "error": error,
                    "deleted_before_rollback": deleted, "rollback": rb, "rollback_ok": rb.get("ok"),
                    "remaining_mates": remaining, "modified_flag": bool(self._model.GetSaveFlag()),
                    "document_modified": bool(self._model.GetSaveFlag())}
        if rebuild:
            try:
                self._model.ForceRebuild3(False)
            except Exception:  # noqa: BLE001
                pass
        remaining_mates = self._mates()
        mate_errors_after = [{"name": m.Name, "error": t} for m in remaining_mates if (t := self._safe_trouble(m))]
        moved = self._drift_from_map(asm, {k: (v["transform"], v["fixed"]) for k, v in transforms_before.items()})
        max_mm = max([m["delta_mm"] for m in moved] + [0.0])
        max_deg = max([m["delta_deg"] for m in moved] + [0.0])
        token = f"del-{int(time.time())}-{len(getattr(self, '_deleted_mate_tokens', {})) + 1}"
        tokens = getattr(self, "_deleted_mate_tokens", None)
        if tokens is None:
            tokens = self._deleted_mate_tokens = {}
        tokens[token] = {"document": self._model.GetTitle(), "path": self._model.GetPathName(),
                         "time": time.time(), "definitions": definitions, "transforms": transforms_before}
        modified_after = bool(self._model.GetSaveFlag())
        result = {"ok": error is None, "dry_run": False, "count": len(deleted), "deleted": summary,
                  "deleted_names": deleted, "remaining_count": len(remaining_mates),
                  "remaining_mates": [m.Name for m in remaining_mates],
                  "mate_errors_before": mate_errors_before, "mate_errors_after": mate_errors_after,
                  "drift": {"max_mm": max_mm, "max_deg": max_deg, "moved": moved},
                  "rollback_token": token, "rollback_fidelity": "equivalent_mates_not_same_feature_names",
                  "modified_flag": modified_after, "modified_flag_before": modified_before,
                  "document_modified": modified_after, "rebuilt": bool(rebuild)}
        if error is not None:
            result["error"] = error
            result["stage"] = "delete"
        self._audit("delete_mates", selector=selector, requested=names, deleted=deleted,
                    remaining_count=len(remaining_mates), drift_max_mm=max_mm, drift_max_deg=max_deg,
                    rollback_token=token, error=error)
        return result

    def restore_deleted_mates(self, rollback_token: str, restore_transforms: bool = True) -> dict:
        """Best-effort restore of mates deleted by delete_mates (same server session).

        SolidWorks has no native transaction; restored mates are equivalent
        constraints rebuilt from the snapshot and may get different feature names.
        """
        tokens = getattr(self, "_deleted_mate_tokens", {}) or {}
        snap = tokens.get(rollback_token)
        if snap is None:
            raise SolidWorksError(f"Unknown or expired rollback_token '{rollback_token}'.")
        self._require_assembly()
        if os.path.normcase(snap.get("path") or "") != os.path.normcase(self._model.GetPathName() or ""):
            raise SolidWorksError("rollback_token belongs to a different document.")
        for defn in snap["definitions"]:
            for item in defn.get("entities", []):
                item["_reference_live"] = None  # resolve through persistent IDs on a later call
        result = self._rollback_delete(self._require_assembly(), snap["definitions"], snap["transforms"],
                                       restore_pose=bool(restore_transforms))
        self._audit("restore_deleted_mates", rollback_token=rollback_token,
                    restored=[r["restored_as"] for r in result["restored"]], failed=result["failed"])
        return {"ok": result["ok"], "rollback_token": rollback_token, **result,
                "mates": [m.Name for m in self._mates()],
                "modified_flag": bool(self._model.GetSaveFlag())}

    def _safe_trouble(self, mate) -> dict | None:
        try:
            return self._mate_trouble(mate)
        except Exception as exc:  # noqa: BLE001
            return {"code": None, "warning": False, "cause": f"read problem: {exc}"}

    # --- FR-08: constraint / DOF status ---------------------------------------

    def _remaining_dofs(self, comp) -> dict:
        try:
            result = comp.GetRemainingDOFs()
        except Exception as exc:  # noqa: BLE001
            return {"status": "error", "status_code": None, "available": False, "message": str(exc), "details": []}
        if not isinstance(result, (tuple, list)) or len(result) < 1:
            return {"status": "error", "status_code": None, "available": False, "message": "no result", "details": []}
        code = int(result[0])
        status = _REMAINING_DOF_STATUS.get(code, f"code_{code}")
        details = []
        vals = list(result[1:])
        for i, part in enumerate(_DOF_PARTS):
            pair_index = i * 2
            if pair_index + 1 >= len(vals):
                break
            st_code = vals[pair_index]
            vector = vals[pair_index + 1]
            try:
                st_code = int(st_code)
            except Exception:  # noqa: BLE001
                pass
            d = {"part": part, "state_code": st_code,
                 "state": _DOF_DIRECTION_STATUS.get(st_code, f"code_{st_code}") if isinstance(st_code, int) else None}
            if vector is not None:
                try:
                    d["value"] = [round(float(v), 6) for v in vector.ArrayData]
                except Exception:  # noqa: BLE001
                    d["value"] = str(vector)[:120]
            details.append(d)
        available = code in (0, 1)
        result = {"status": status, "status_code": code, "available": available,
                  "message": None if available else
                  ("GetRemainingDOFs returned unavailable/failed on this model; use constrained_status "
                   "which is populated" if code in (2, 3) else "reported by SolidWorks")}
        if available:
            result["details"] = details
        return result

    @_read_only
    def get_constraint_status(self, assembly: str | None = None, anchor: str | None = None,
                              exclude: list | None = None) -> dict:
        """Read-only fixed/floating, mate participation, constrained status and
        remaining-DOF report for top-level components.

        SOLIDWORKS 2019 GetConstrainedStatus() returns swConstrainedStatus_e.
        GetRemainingDOFs() exists in the 2019 typelib but was observed returning
        swRemainingDofs_Unavailable (2) on this assembly; in that case
        remaining_dofs.available is false and no numeric DOF count is invented.
        """
        asm = self._require_assembly()
        title = self._model.GetTitle()
        if assembly not in (None, "") and str(assembly) not in (title, os.path.splitext(title)[0]):
            raise SolidWorksError(f"Current assembly is '{title}', not '{assembly}'. Activate it first.")
        comps = self._components(asm)
        names = [c.Name2 for c in comps]
        if anchor is not None and anchor not in names:
            raise SolidWorksError(f"Anchor '{anchor}' is not a top-level component. Present: {names}.")
        exclude = [str(n) for n in (exclude or [])]
        mates = self._mates()
        mate_info = {}
        by_component = {}
        for m in mates:
            code, warning = self._error_code(m)
            suppressed = self._safe_suppressed(m)
            try:
                details = binding.wrap(m.GetSpecificFeature2(), self._mod.IMate2)
                e_names = []
                for i in range(int(details.GetMateEntityCount())):
                    e = binding.wrap(details.MateEntity(i), self._mod.IMateEntity2)
                    rc = e.ReferenceComponent
                    c = binding.wrap(rc, self._mod.IComponent2) if rc is not None else None
                    if c is not None:
                        e_names.append(str(c.Name2))
            except Exception:  # noqa: BLE001
                e_names = []
            if code == 51 and not self._legacy_signatures():
                trouble = self._mate_trouble(m) or self._error_entry(code, warning)
            else:
                trouble = self._error_entry(code, warning) if code else None
            mate_info[m.Name] = {"type": str(m.GetTypeName2()), "healthy": trouble is None,
                                 "error": trouble, "suppressed": suppressed, "components": e_names}
            for cn in e_names:
                by_component.setdefault(cn, []).append(m.Name)
        rows = []
        mate_names = [m.Name for m in mates]
        for c in comps:
            state, code, hidden = self._component_state_of(c)
            fixed = self._safe_fixed(c)
            constrained_code = None
            try:
                constrained_code = int(c.GetConstrainedStatus())
            except Exception:  # noqa: BLE001
                pass
            attached = [n for n in by_component.get(c.Name2, []) if n in mate_info]
            healthy = [n for n in attached if mate_info[n]["healthy"] and not mate_info[n]["suppressed"]]
            broken = [n for n in attached if not mate_info[n]["healthy"]]
            row = {
                "name": c.Name2,
                "is_subassembly": str(self._safe_path(c)).lower().endswith(".sldasm"),
                "state": state,
                "fixed": fixed,
                "floating": None if fixed is None else (not fixed),
                "placement": self._safe_placement(c),
                "mate_count": len(attached),
                "healthy_mate_count": len(healthy),
                "mates": [{"name": n, "type": mate_info.get(n, {}).get("type")} for n in attached],
                "broken_mates": broken,
                "constrained_status_code": constrained_code,
                "constrained_status": _CONSTRAINT_STATUS.get(constrained_code, f"code_{constrained_code}" if constrained_code is not None else "unavailable"),
                "fully_constrained": constrained_code == 3,
                "underconstrained": constrained_code == 2,
                "overconstrained": constrained_code == 4,
                "remaining_dofs": self._remaining_dofs(c),
                "last_rebuild_pose_drift_mm": None,
                "last_rebuild_pose_drift_deg": None,
            }
            last = getattr(self, "_last_rebuild_drift", None)
            if last and last.get("document") == title and c.Name2 in last.get("moved", {}):
                row["last_rebuild_pose_drift_mm"] = last["moved"][c.Name2][0]
                row["last_rebuild_pose_drift_deg"] = last["moved"][c.Name2][1]
            rows.append(row)
        fixed_names = [r["name"] for r in rows if r["fixed"] is True]
        counts = {}
        for r in rows:
            counts[r["constrained_status"]] = counts.get(r["constrained_status"], 0) + 1
        under = [r["name"] for r in rows if r["underconstrained"]]
        over = [r["name"] for r in rows if r["overconstrained"]]
        isolated = [r["name"] for r in rows if r["floating"] and r["mate_count"] == 0]
        errors = [{"name": n, "error": info["error"]} for n, info in mate_info.items() if info["error"] is not None]
        suppressed_mates = [n for n, info in mate_info.items() if info["suppressed"]]
        result = {
            "ok": True,
            "assembly": title,
            "anchor": anchor,
            "count": len(rows),
            "summary": {
                "fixed": len(fixed_names), "floating": len(rows) - len(fixed_names),
                "constrained_status": counts,
                "underconstrained": under, "overconstrained": over,
                "isolated": isolated, "mate_count": len(mates),
                "mate_errors": len(errors), "suppressed_mates": len(suppressed_mates),
                "fully_constrained": counts.get("fully_constrained", 0),
            },
            "components": rows,
            "mates": {name: {"name": name, "type": info.get("type"), "healthy": info.get("healthy"),
                             "suppressed": info.get("suppressed"), "components": info.get("components", [])}
                      for name, info in mate_info.items()},
            "anchor_only_fixed": (fixed_names == [anchor]) if anchor is not None else None,
            "exclude_from_auto_mates": exclude,
            "excluded_state": [{"name": n, "fixed": next((r["fixed"] for r in rows if r["name"] == n), None),
                                "mate_count": next((r["mate_count"] for r in rows if r["name"] == n), None)}
                               for n in exclude],
            "mate_errors": errors,
            "suppressed_mates": suppressed_mates,
            "dof_api_note": ("GetRemainingDOFs is exposed by the 2019 type library; when its return is "
                             "unavailable/failed, remaining_dofs.available=false and constrained_status is the "
                             "verifiable conclusion. 'No mate error' is not treated as fully constrained."),
        }
        if under or over or errors:
            result["gaps"] = {"underconstrained": under, "overconstrained": over, "mate_errors": errors}
        return result

    @staticmethod
    def _safe_path(comp):
        try:
            return comp.GetPathName()
        except Exception:  # noqa: BLE001
            return ""
