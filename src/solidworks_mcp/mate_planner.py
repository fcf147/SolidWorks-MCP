"""World-coordinate mate candidates, read-only planning and pose-preserving apply.

Mixed into ``SolidWorksSession``.  Everything here is built on the 2019-verified
COM members already used by session.py / assembly_tools.py:

* ``IComponent2.Transform2``, ``IFace2.GetSurface/GetBox/GetArea/Normal``,
  ``ISurface.PlaneParams/CylinderParams``, ``IAssemblyDoc.AddMate5``.
* Candidate faces are addressed by short session references ``"swref:fN"``
  backed by SolidWorks' persistent face reference, so the exact face selected
  by ``query_mate_candidates`` is reused by ``add_mate`` / ``apply_mate_plan``.
  Each candidate also carries a short ``candidate_id`` accepted by
  ``apply_mate_plan`` and ``apply_mate_candidates``.  The raw per-body
  enumeration index is diagnostic only (``native_face_index``) and is never
  used as a selector.

The geometry checks are deliberately conservative and approximate: a positive
overlap is inferred from the expanded world bounding boxes in the tangent
plane, not from an exact polygon intersection.  A candidate is a *plan* item
for human review, never a claim of kinematic correctness.
"""

from __future__ import annotations

import math
import time

from . import binding
from .assembly_tools import _pose_delta
from .errors import SolidWorksError
from .units import m_to_mm

# Candidate types in priority order for a single component's suggested mates.
_PRIORITY = {"coincident": 0, "concentric": 1, "distance": 2, "parallel": 3,
             "perpendicular": 4, "angle": 5}


def _unit(v):
    length = math.hypot(*v)
    if length < 1e-12:
        return None
    return [c / length for c in v]


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0]]


def _frame_point(rotation, shift, point_mm):
    """rotation rows, shift mm, point in part-local mm -> world mm."""
    return [sum(rotation[row][i] * point_mm[i] for i in range(3)) + shift[row]
            for row in range(3)]


def _frame_vector(rotation, vector):
    return [sum(rotation[row][i] * vector[i] for i in range(3)) for row in range(3)]


def _projected_bbox_overlap(center_a, center_b, normal, half_a, half_b, tolerance_mm):
    """Conservative tangent-plane overlap from world axis-aligned half-extents.

    Returns (overlap_area_mm2, widths_a, widths_b) in the two axes tangent to
    normal.  An axis-aligned box is an over-estimate of a rotated face, so
    overlap_area > 0 is a necessary, not sufficient, condition; the caller
    reports `overlap_approximate: true`.
    """
    n = _unit(normal)
    if n is None:
        return 0.0, (0.0, 0.0), (0.0, 0.0)
    ref = [1.0, 0.0, 0.0] if abs(n[0]) < 0.8 else [0.0, 1.0, 0.0]
    u = _unit(_cross(n, ref))
    v = _unit(_cross(n, u))
    # Over-estimate of a box's half-width along u/v: sum of |component| * half-extent.
    def widths(center, half):
        du = sum(abs(u[i]) * half[i] for i in range(3))
        dv = sum(abs(v[i]) * half[i] for i in range(3))
        return du, dv
    du_a, dv_a = widths(center_a, half_a)
    du_b, dv_b = widths(center_b, half_b)
    delta = [b - a for a, b in zip(center_a, center_b)]
    sep_u = abs(_dot(delta, u))
    sep_v = abs(_dot(delta, v))
    width_u = max(0.0, du_a + du_b + tolerance_mm - sep_u)
    width_v = max(0.0, dv_a + dv_b + tolerance_mm - sep_v)
    return width_u * width_v, (du_a, dv_a), (du_b, dv_b)


def _bbox_overlap(a, b, tol):
    """Whether two world AABBs (min_mm,max_mm) intersect after expanding by tol."""
    return all(a["min_mm"][i] - tol <= b["max_mm"][i] and
               b["min_mm"][i] - tol <= a["max_mm"][i] for i in range(3))


class MatePlannerMixin:
    """FR-05 (candidates), FR-06 (plan), FR-07 (pose-preserving apply)."""

    _CANDIDATE_CACHE_LIMIT = 2000

    def _candidate_registry(self) -> dict:
        registry = getattr(self, "_mate_candidate_cache", None)
        if registry is None:
            registry = self._mate_candidate_cache = {"next": 0, "by_id": {}}
        return registry

    @staticmethod
    def _candidate_mate_spec(candidate: dict) -> dict:
        """Convert one query candidate into an explicit_mates specification."""
        spec = {
            "comp_a": candidate["components"][0],
            "face_a": candidate["faces"][0]["face"],
            "comp_b": candidate["components"][1],
            "face_b": candidate["faces"][1]["face"],
            "mate_type": candidate["type"],
        }
        for key in ("distance_mm", "angle_deg"):
            if key in candidate:
                spec[key] = candidate[key]
        if "flip" in candidate:
            spec["flip"] = bool(candidate["flip"])
        return spec

    def _resolve_mate_spec(self, raw_spec) -> dict:
        """Expand a candidate_id item into an explicit mate specification."""
        if not isinstance(raw_spec, dict):
            raise SolidWorksError("Each mate specification must be an object.")
        spec = dict(raw_spec)
        candidate_id = spec.pop("candidate_id", None)
        if candidate_id is None:
            return spec
        cached = self._candidate_registry()["by_id"].get(str(candidate_id))
        if cached is None:
            raise SolidWorksError(
                f"Unknown candidate_id '{candidate_id}'. Run query_mate_candidates again; "
                "candidate ids are scoped to the current MCP session."
            )
        resolved = dict(cached)
        overridable = {"mate_type", "distance_mm", "angle_deg", "flip"}
        for key, value in spec.items():
            if key in ("comp_a", "face_a", "comp_b", "face_b") and value != resolved.get(key):
                raise SolidWorksError(
                    f"candidate_id '{candidate_id}' fixes {key}={resolved.get(key)!r}; "
                    f"passing a different {key} is refused."
                )
            if key not in overridable:
                if key in ("comp_a", "face_a", "comp_b", "face_b"):
                    continue
                raise SolidWorksError(f"Unsupported override '{key}' for candidate_id '{candidate_id}'.")
            resolved[key] = value
        resolved["candidate_id"] = str(candidate_id)
        return resolved

    def _world_face_entry(self, comp, part, index, face, include_persistent_id=True, frame=None):
        """World-coordinate geometry of one face of a leaf part in `comp`.

        The selector is a short session reference ('swref:...') backed by
        SolidWorks' persistent face reference.  `native_face_index` is the raw
        per-body enumeration index and is informational only; if no persistent
        reference can be obtained, fall back to the canonical list_faces index
        ('#idx'), never to that raw index.
        """
        rotation, shift_m, _scale = frame if frame is not None else self._frame(part)
        shift = [m_to_mm(s) for s in shift_m]
        surface = binding.wrap(face.GetSurface(), self._mod.ISurface)
        box = face.GetBox()
        entry = {
            "component": comp.Name2,
            "leaf_part": part.Name2,
            "part": part.Name2,
            "part_path": (comp.Name2 + "/" + part.Name2) if part.Name2 != comp.Name2 else comp.Name2,
            "native_face_index": index,
            "part_transform": {
                "rotation": [[round(v, 9) for v in row] for row in rotation],
                "translation_mm": [round(m_to_mm(v), 4) for v in shift_m],
                "scale": _scale,
                "frame": "top_assembly_world",
            },
            "area_mm2": round(face.GetArea() * 1e6, 3),
            "surface_type": ("planar" if surface is not None and surface.IsPlane() else
                             "cylindrical" if surface is not None and surface.IsCylinder() else "other"),
        }
        try:
            selector, persistent_b64 = self._register_short_face_ref(comp, part, face)
            entry["face_selector"] = selector
            entry["selector_kind"] = "swref"
            if include_persistent_id:
                entry["persistent_id"] = persistent_b64
        except Exception as exc:  # noqa: BLE001 - fall back to a canonical list index
            try:
                canonical_index = self._component_face_index(comp, part, face)
                entry["face_selector"] = f"#{canonical_index}"
                entry["selector_kind"] = "list_index"
                entry["list_face_index"] = canonical_index
                entry["selector_note"] = (
                    "persistent reference unavailable; using canonical list_faces(component=...) index"
                )
            except Exception as exc2:  # noqa: BLE001 - never emit a native index as a selector
                entry["face_selector"] = None
                entry["selector_kind"] = "unavailable"
                entry["selector_error"] = f"{exc}; {exc2}"
        if box and len(box) >= 6:
            corners = [[box[x], box[y], box[z]] for x in (0, 3) for y in (1, 4) for z in (2, 5)]
            world = [_frame_point(rotation, shift, [m_to_mm(c) for c in corner]) for corner in corners]
            low = [min(p[i] for p in world) for i in range(3)]
            high = [max(p[i] for p in world) for i in range(3)]
            entry["world_bbox_mm"] = {
                "min_mm": [round(v, 4) for v in low],
                "max_mm": [round(v, 4) for v in high],
                "half_mm": [round((h - l) / 2.0, 4) for l, h in zip(low, high)],
            }
            entry["world_center_mm"] = [round((l + h) / 2.0, 4) for l, h in zip(low, high)]
        if entry["surface_type"] == "planar":
            # ISurface.PlaneParams = [normal xyz, root point xyz (metres)]
            params = list(surface.PlaneParams)
            entry["normal"] = [round(v, 6) for v in _frame_vector(rotation, list(face.Normal))]
            entry["point_mm"] = [round(v, 4) for v in _frame_point(rotation, shift, [m_to_mm(c) for c in params[3:6]])]
        elif entry["surface_type"] == "cylindrical":
            params = list(surface.CylinderParams)
            point, axis = self._axis_in_assembly(part, face)
            entry["axis"] = [round(v, 6) for v in axis]
            entry["axis_point_mm"] = [round(m_to_mm(v), 4) for v in point]
            entry["radius_mm"] = round(m_to_mm(params[6]), 4)
        return entry

    def _collect_world_faces(self, comps, include_hidden=False, min_area_mm2=10.0,
                             max_faces_per_component=200, diagnostics=None,
                             include_subassemblies=False, include_persistent_ids=True,
                             deadline=None):
        """Index world faces of top-level components, including nested leaf parts.

        Deliberately does NOT call the full `_component_faces` sort for normal
        candidates (it makes four COM calls for every face of a large assembly):
        faces are filtered by area and capped as they are read, then identified
        by short references backed by SolidWorks persistent references.  The
        raw per-body enumeration index is retained only as `native_face_index`.
        """
        out = {}
        for comp in comps:
            if deadline is not None and time.time() > deadline:
                (diagnostics if diagnostics is not None else []).append(
                    {"reason": "time_budget_reached", "stage": "face_collection"})
                break
            name = comp.Name2
            state, _, hidden = self._component_state_of(comp)
            if not include_hidden and hidden:
                (diagnostics if diagnostics is not None else []).append(
                    {"component": name, "reason": "hidden"})
                continue
            if state != "resolved":
                (diagnostics if diagnostics is not None else []).append(
                    {"component": name, "reason": f"state={state}; geometry not loaded"})
                continue
            if not include_subassemblies and str(comp.GetPathName() or "").lower().endswith(".sldasm"):
                (diagnostics if diagnostics is not None else []).append(
                    {"component": name, "reason": "subassembly skipped; pass include_subassemblies=True"})
                continue
            try:
                parts = sorted(self._solid_parts(comp), key=lambda p: p.Name2)
            except Exception as exc:  # noqa: BLE001
                (diagnostics if diagnostics is not None else []).append(
                    {"component": name, "reason": f"parts unreadable: {exc}"})
                continue
            kept, truncated = [], False
            for part in parts:
                part_frame = self._frame(part)
                for body in self._solid_bodies(part):
                    for idx, face_dispatch in enumerate(body.GetFaces() or ()):
                        if deadline is not None and time.time() > deadline:
                            truncated = True
                            break
                        face = binding.wrap(face_dispatch, self._mod.IFace2)
                        if face.GetArea() * 1e6 < min_area_mm2:
                            continue
                        if len(kept) >= max_faces_per_component:
                            truncated = True
                            break
                        e = self._world_face_entry(comp, part, idx, face,
                                                   include_persistent_id=bool(include_persistent_ids),
                                                   frame=part_frame)
                        if "world_bbox_mm" not in e or not e.get("face_selector"):
                            continue
                        kept.append(e)
                    if truncated:
                        break
                if truncated:
                    break
            out[name] = {"comp": comp, "faces": kept, "truncated": truncated}
            if truncated:
                (diagnostics if diagnostics is not None else []).append(
                    {"component": name, "reason": f"face list truncated at {max_faces_per_component}"})
        return out

    def query_mate_candidates(self, scope: str = "top_level",
                              modes: list | tuple = ("coincident_faces", "concentric_cylinders",
                                                     "parallel_planes", "distance_faces"),
                              tolerance_mm: float = 0.02, parallel_angle_deg: float = 0.1,
                              concentric_axis_deg: float = 0.1, max_distance_mm: float = 100.0,
                              include_hidden: bool = False, min_area_mm2: float = 100.0,
                              min_radius_mm: float = 0.5, max_faces_per_component: int = 16,
                              max_pairs_per_component: int = 6,
                              include_subassemblies: bool = False,
                              include_persistent_ids: bool = True,
                              components: list | None = None,
                              time_budget_s: float = 60.0,
                              region_mm: list | None = None) -> dict:
        """Read-only cross-component mate candidates in ASSEMBLY world coordinates.

        Only cross-top-level-component pairs are reported (internal faces of a
        sub-assembly are never mated to each other by this planner).  Overlap is
        estimated from expanded world bounding boxes in the tangent plane, not
        exact polygon intersection; every candidate carries residual metrics and
        an explicit `overlap_approximate` flag for human review.
        """
        if scope != "top_level":
            raise SolidWorksError("query_mate_candidates supports scope='top_level' only.")
        modes = set(modes or ("coincident_faces", "concentric_cylinders", "parallel_planes", "distance_faces"))
        unknown = modes - {"coincident_faces", "concentric_cylinders", "parallel_planes", "distance_faces"}
        if unknown:
            raise SolidWorksError(f"Unknown modes: {sorted(unknown)}.")
        asm = self._require_assembly()
        comps = self._components(asm)
        if components is not None:
            wanted = set(components)
            unknown = wanted - {c.Name2 for c in comps}
            if unknown:
                return {"ok": False, "error": f"Unknown top-level component names: {sorted(unknown)}"}
            comps = [c for c in comps if c.Name2 in wanted]
        started = time.time()
        deadline = (started + float(time_budget_s)) if time_budget_s else None
        diagnostics = []
        indexed = self._collect_world_faces(comps, include_hidden=include_hidden,
                                            min_area_mm2=min_area_mm2,
                                            max_faces_per_component=int(max_faces_per_component),
                                            diagnostics=diagnostics,
                                            include_subassemblies=bool(include_subassemblies),
                                            include_persistent_ids=bool(include_persistent_ids),
                                            deadline=deadline)
        names = sorted(indexed)
        box = None
        if region_mm is not None:
            try:
                a, b = region_mm
                box = ([min(float(x), float(y)) for x, y in zip(a, b)],
                       [max(float(x), float(y)) for x, y in zip(a, b)])
            except Exception:  # noqa: BLE001
                raise SolidWorksError("region_mm takes [[x1,y1,z1],[x2,y2,z2]].") from None
        candidates = []
        cos_parallel = math.cos(math.radians(parallel_angle_deg))
        cos_axis = math.cos(math.radians(concentric_axis_deg))
        max_pairs = max(1, int(max_pairs_per_component))
        counts = {}
        timed_out = False
        for i, na in enumerate(names):
            if timed_out:
                break
            fa = indexed[na]["faces"]
            for nb in names[i + 1:]:
                if deadline is not None and time.time() > deadline:
                    timed_out = True
                    diagnostics.append({"reason": "time_budget_reached", "budget_s": time_budget_s})
                    break
                fb = indexed[nb]["faces"]
                per_pair = 0
                for ea in fa:
                    for eb in fb:
                        if per_pair >= max_pairs * 2:
                            break
                        if not ea.get("face_selector") or not eb.get("face_selector"):
                            continue  # never propose a face that cannot be selected reliably
                        if not _bbox_overlap(ea["world_bbox_mm"], eb["world_bbox_mm"], tolerance_mm + max_distance_mm):
                            continue
                        if box is not None:
                            ca, cb = ea["world_center_mm"], eb["world_center_mm"]
                            if not all(box[0][k] <= c <= box[1][k] for k in range(3) for c in (ca[k], cb[k])):
                                continue
                        cand = None
                        if (ea["surface_type"] == "planar" and eb["surface_type"] == "planar"):
                            na_vec, nb_vec = ea["normal"], eb["normal"]
                            dot = _dot(na_vec, nb_vec)
                            gap = abs(_dot([b - a for a, b in zip(ea["point_mm"], eb["point_mm"])], na_vec))
                            angle = math.degrees(math.acos(max(-1.0, min(1.0, abs(dot)))))
                            overlap, _, _ = _projected_bbox_overlap(
                                ea["world_center_mm"], eb["world_center_mm"], na_vec,
                                ea["world_bbox_mm"]["half_mm"], eb["world_bbox_mm"]["half_mm"],
                                tolerance_mm)
                            if "coincident_faces" in modes and gap <= tolerance_mm and angle <= parallel_angle_deg and overlap > 0:
                                cand = {"type": "coincident", "residual_mm": round(gap, 6),
                                        "overlap_approximate": True, "overlap_area_mm2": round(overlap, 3),
                                        "confidence": round(min(1.0, overlap / 400.0), 3)}
                            elif "distance_faces" in modes and tolerance_mm < gap <= max_distance_mm \
                                    and angle <= parallel_angle_deg and overlap > 0:
                                cand = {"type": "distance", "distance_mm": round(gap, 6),
                                        "residual_mm": round(gap, 6), "overlap_approximate": True,
                                        "overlap_area_mm2": round(overlap, 3),
                                        "confidence": round(min(1.0, overlap / 400.0) * 0.7, 3)}
                            elif "parallel_planes" in modes and angle <= parallel_angle_deg and gap > tolerance_mm:
                                cand = {"type": "parallel", "residual_deg": round(angle, 6),
                                        "gap_mm": round(gap, 6), "confidence": 0.3}
                        elif ("concentric_cylinders" in modes and
                              ea["surface_type"] == "cylindrical" and eb["surface_type"] == "cylindrical" and
                              ea["radius_mm"] >= min_radius_mm and eb["radius_mm"] >= min_radius_mm):
                            dr = abs(ea["radius_mm"] - eb["radius_mm"])
                            axis_dot = abs(_dot(ea["axis"], eb["axis"]))
                            angle = math.degrees(math.acos(max(-1.0, min(1.0, axis_dot))))
                            delta = [b - a for a, b in zip(ea["axis_point_mm"], eb["axis_point_mm"])]
                            along = _dot(delta, ea["axis"])
                            across = math.dist(delta, [along * v for v in ea["axis"]])
                            if dr <= tolerance_mm and angle <= concentric_axis_deg and across <= tolerance_mm:
                                cand = {"type": "concentric", "residual_mm": round(across, 6),
                                        "radius_delta_mm": round(dr, 6), "angle_deg": round(angle, 6),
                                        "confidence": round(min(1.0, 1.0 - across / max(tolerance_mm, 1e-6)), 3)}
                        if cand is None:
                            continue
                        per_pair += 1
                        counts[cand["type"]] = counts.get(cand["type"], 0) + 1
                        candidates.append({
                            "type": cand.pop("type"),
                            "components": [na, nb],
                            "faces": [
                                {"component": na, "face": ea["face_selector"], "part_path": ea["part_path"],
                                 "face_selector": ea["face_selector"], "selector_kind": ea.get("selector_kind"),
                                 "leaf_part": ea["part"], "part_transform": ea.get("part_transform"),
                                 "list_face_index": ea.get("list_face_index"),
                                 "native_face_index": ea["native_face_index"],
                                 **({"persistent_id": ea["persistent_id"]} if ea.get("persistent_id") else {}),
                                 "area_mm2": ea["area_mm2"], "normal": ea.get("normal"),
                                 "point_mm": ea.get("point_mm"), "center_mm": ea.get("world_center_mm"),
                                 "radius_mm": ea.get("radius_mm"), "axis": ea.get("axis"),
                                 "axis_point_mm": ea.get("axis_point_mm")},
                                {"component": nb, "face": eb["face_selector"], "part_path": eb["part_path"],
                                 "face_selector": eb["face_selector"], "selector_kind": eb.get("selector_kind"),
                                 "leaf_part": eb["part"], "part_transform": eb.get("part_transform"),
                                 "list_face_index": eb.get("list_face_index"),
                                 "native_face_index": eb["native_face_index"],
                                 **({"persistent_id": eb["persistent_id"]} if eb.get("persistent_id") else {}),
                                 "area_mm2": eb["area_mm2"], "normal": eb.get("normal"),
                                 "point_mm": eb.get("point_mm"), "center_mm": eb.get("world_center_mm"),
                                 "radius_mm": eb.get("radius_mm"), "axis": eb.get("axis"),
                                 "axis_point_mm": eb.get("axis_point_mm")},
                            ],
                            **cand,
                        })
        candidates.sort(key=lambda c: (_PRIORITY.get(c["type"], 9), -(c.get("confidence") or 0),
                                       -(c.get("overlap_area_mm2") or 0)))
        registry = self._candidate_registry()
        for candidate in candidates:
            registry["next"] += 1
            candidate_id = f"mc-{registry['next']}"
            candidate["candidate_id"] = candidate_id
            spec = self._candidate_mate_spec(candidate)
            spec["candidate_id"] = candidate_id
            registry["by_id"][candidate_id] = spec
        while len(registry["by_id"]) > self._CANDIDATE_CACHE_LIMIT:
            registry["by_id"].pop(next(iter(registry["by_id"])))
        return {"ok": True, "scope": scope, "modes": sorted(modes), "component_count": len(comps),
                "face_count": sum(len(indexed[n]["faces"]) for n in names),
                "count": len(candidates), "counts_by_type": counts,
                "timed_out": timed_out, "elapsed_s": round(time.time() - started, 2),
                "candidates": candidates, "candidate_ids": [c["candidate_id"] for c in candidates],
                "diagnostics": diagnostics,
                "note": ("Read-only candidates in assembly world coordinates. Overlap is a conservative "
                         "bounding-box estimate (overlap_approximate=true); review before applying. "
                         "Each face has a short session selector 'swref:fN' (valid for add_mate / "
                         "apply_mate_plan in this MCP session) and each candidate has candidate_id "
                         "(valid for apply_mate_plan / apply_mate_candidates). native_face_index is "
                         "raw per-body enumeration order and must NOT be passed as '#n'.")}

    def plan_mates_for_current_pose(self, anchor: str | None = None,
                                    constrain: list | None = None,
                                    exclude_from_auto_mates: list | None = None,
                                    tolerances_mm: dict | None = None,
                                    max_candidates_per_component: int = 12) -> dict:
        """Read-only candidate plan for the current pose; never writes to the model.

        Returns per-component suggested mates and explicit coverage/gaps.  A
        component with no reliable candidate is marked `unsupported`, never
        silently skipped or hard-mated to a decorative face.
        """
        asm = self._require_assembly()
        top = [c.Name2 for c in self._components(asm)]
        anchor = anchor or (top[0] if top else None)
        exclude = set(exclude_from_auto_mates or ())
        if anchor:
            exclude.add(anchor)
        tolerances = dict(tolerances_mm or {})
        tol = float(tolerances.get("coincident", 0.02))
        c = self.query_mate_candidates(tolerance_mm=tol,
                                       parallel_angle_deg=float(tolerances.get("parallel_angle_deg", 0.1)),
                                       concentric_axis_deg=float(tolerances.get("concentric_axis_deg", 0.1)))
        wanted = list(constrain) if constrain is not None else [n for n in top if n not in exclude]
        unknown = [n for n in wanted if n not in top] + [n for n in exclude if n not in top]
        if unknown:
            return {"ok": False, "error": f"Unknown top-level component names: {sorted(set(unknown))}"}
        by_component = {}
        for cand in c["candidates"]:
            for name in cand["components"]:
                by_component.setdefault(name, []).append(cand)
        rows = []
        for name in wanted:
            if name in exclude:
                continue
            pool = by_component.get(name, [])
            # Prefer candidates connecting to an already-constrained neighbour
            # (anchor first) and take up to max_candidates_per_component.
            pool = sorted(pool, key=lambda x: (
                0 if anchor in x["components"] else 1,
                _PRIORITY.get(x["type"], 9), -(x.get("confidence") or 0)))
            chosen = pool[:max(1, int(max_candidates_per_component))]
            status = ("candidates_found" if chosen else "unsupported")
            rows.append({"name": name, "status": status, "candidate_count": len(pool),
                         "candidates": chosen,
                         "suggested_mates": [
                             {"comp_a": x["components"][0], "face_a": x["faces"][0]["face"],
                              "comp_b": x["components"][1], "face_b": x["faces"][1]["face"],
                              "mate_type": x["type"], "candidate_id": x.get("candidate_id"),
                              **({"distance_mm": x["distance_mm"]} if "distance_mm" in x else {})}
                             for x in chosen]})
        found = [r["name"] for r in rows if r["status"] == "candidates_found"]
        missing = [r["name"] for r in rows if r["status"] == "unsupported"]
        plan_id = f"plan-{int(time.time())}-{len(getattr(self, '_mate_plans', {})) + 1}"
        plans = getattr(self, "_mate_plans", None)
        if plans is None:
            plans = self._mate_plans = {}
        plans[plan_id] = {"suggested_mates": [m for r in rows for m in r["suggested_mates"]],
                          "anchor": anchor, "exclude_from_auto_mates": sorted(exclude),
                          "created": time.time()}
        return {"ok": True, "plan_id": plan_id, "assembly": self._model.GetTitle(),
                "anchor": anchor, "exclude_from_auto_mates": sorted(exclude),
                "candidate_query": {"count": c["count"], "counts_by_type": c["counts_by_type"],
                                    "diagnostics": c["diagnostics"]},
                "components": rows,
                "coverage": {"requested": len(rows), "candidates_found": len(found),
                             "unsupported": len(missing), "unsupported_names": missing},
                "mode": "dry_run",
                "note": ("This is a read-only plan for human review. Candidate count is not a proof of "
                         "full constraint; verify with get_constraint_status after applying.")}

    def apply_mate_plan(self, explicit_mates: list | None = None,
                        prune: bool = False, stop_on_error: bool = True,
                        preserve_pose: bool = True, atomic: bool = False,
                        save: bool = False,
                        pose_tolerance_mm: float = 0.01,
                        pose_tolerance_deg: float = 0.01,
                        plan_id: str | None = None) -> dict:
        """Apply an explicit reviewed list of mates with pose preservation.

        Each item: {"comp_a","face_a","comp_b","face_b","mate_type"?,
        "distance_mm"?, "angle_deg"?, "flip"?}; face selectors may be short
        'swref:fN' handles from query_mate_candidates, persistent 'pid:...'
        references, or canonical '#idx' list_faces(component=...) indices.
        An item may alternatively be {"candidate_id": "mc-N", ...overrides?}
        using the id returned by query_mate_candidates; mate_type, distance_mm,
        angle_deg and flip may be overridden, component/face selectors are fixed.
        preserve_pose=True checks world transforms before/after each mate and
        rolls back that mate if the solver moved a component beyond tolerance.
        atomic=True rolls back all mates added by this call on the first error.
        Default: no save, per-item checkpoints (not atomic).
        """
        if save:
            raise SolidWorksError("apply_mate_plan never writes the document; save explicitly "
                                  "with save_assembly after reviewing the result.")
        asm = self._require_assembly()
        plans = getattr(self, "_mate_plans", None)
        if plans is None:
            plans = self._mate_plans = {}
        excluded = set()
        if plan_id is not None:
            plan = plans.get(str(plan_id))
            if plan is None:
                raise SolidWorksError(f"Unknown plan_id '{plan_id}'; run plan_mates_for_current_pose first.")
            explicit_mates = plan.get("suggested_mates", [])
            excluded = set(plan.get("exclude_from_auto_mates", []))
        items = explicit_mates or []
        if not isinstance(items, list):
            raise SolidWorksError("explicit_mates must be a list of mate specifications.")
        if prune:
            raise SolidWorksError("prune=True is not supported: delete old top-level mates explicitly "
                                  "with delete_mates(selector='all_top_level') first.")
        before_poses = {c.Name2: self._safe_transform_data(c) for c in self._components(asm)}
        before_mates = {m.Name for m in self._mates()}
        added = []
        results = []
        failed = []
        for i, raw_spec in enumerate(items):
            spec = raw_spec
            try:
                spec = self._resolve_mate_spec(raw_spec)
                for key in ("comp_a", "face_a", "comp_b", "face_b"):
                    if key not in spec:
                        raise SolidWorksError(f"missing '{key}'")
                if excluded and (spec["comp_a"] in excluded or spec["comp_b"] in excluded):
                    raise SolidWorksError(f"mate involves excluded component(s): {spec['comp_a']}, {spec['comp_b']}")
                # Snapshot affected components' poses for this item.
                pair = {str(spec["comp_a"]), str(spec["comp_b"])}
                local_before = {c.Name2: self._safe_transform_data(c)
                                for c in self._components(asm) if c.Name2 in pair}
                mates_before = {m.Name for m in self._mates()}
                res = self.add_mate(str(spec["comp_a"]), str(spec["face_a"]),
                                    str(spec["comp_b"]), str(spec["face_b"]),
                                    mate_type=str(spec.get("mate_type", "coincident")),
                                    distance_mm=float(spec.get("distance_mm", 0.0)),
                                    angle_deg=float(spec.get("angle_deg", 0.0)),
                                    flip=bool(spec.get("flip", False)))
                name = res.get("mate")
                drift = []
                if preserve_pose:
                    for comp in self._components(asm):
                        if comp.Name2 not in local_before:
                            continue
                        dm, ddeg = _pose_delta(local_before[comp.Name2], self._safe_transform_data(comp))
                        if dm is None:
                            continue
                        if dm > pose_tolerance_mm + 1e-6 or ddeg > pose_tolerance_deg + 1e-6:
                            drift.append({"name": comp.Name2, "delta_mm": dm, "delta_deg": ddeg})
                    if drift:
                        # Undo just this mate (add_mate succeeded geometrically but moved the part).
                        self._undo_mate(asm, mates_before, [(self._exact_top_component(asm, n),
                                                            local_before[n]) for n in local_before])
                        raise SolidWorksError(f"pose preservation failed; component(s) moved {drift}; "
                                              "this candidate is incompatible with the current geometry")
                added.append(name)
                results.append({"index": i, "ok": True, "mate": name,
                                "candidate_id": spec.get("candidate_id"),
                                "mate_type": spec.get("mate_type", "coincident"),
                                "components": [spec["comp_a"], spec["comp_b"]],
                                "faces": [spec["face_a"], spec["face_b"]],
                                "distance_mm": res.get("distance_mm"),
                                "angle_deg": res.get("angle_deg"),
                                "residual_mm": (res.get("axis_offset_mm")
                                                if res.get("mate_type") == "concentric" else None),
                                "pose_drift": drift})
            except Exception as exc:  # noqa: BLE001
                item = {"index": i, "ok": False, "spec": raw_spec, "reason": str(exc),
                        "stage": "apply", "rollback_ok": None, "document_modified": bool(self._model.GetSaveFlag())}
                results.append(item)
                failed.append(item)
                if stop_on_error or atomic:
                    break
        rollback = None
        if atomic and failed and added:
            self._undo_mate(asm, before_mates, [(self._exact_top_component(asm, n), d)
                                                for n, d in before_poses.items() if d is not None])
            rollback = {"ok": True, "removed": [n for n in added if n not in {m.Name for m in self._mates()}],
                        "note": "all mates added by this call were removed"}
            added = []
        drift_all = []
        for comp in self._components(asm):
            old = before_poses.get(comp.Name2)
            dm, ddeg = _pose_delta(old, self._safe_transform_data(comp))
            if dm is not None and (dm > 1e-6 or ddeg > 1e-6):
                drift_all.append({"name": comp.Name2, "delta_mm": dm, "delta_deg": ddeg})
        return {"ok": not failed, "dry_run": False, "requested": len(items),
                "applied": len(added), "added_mates": added, "results": results,
                "failed": failed, "rollback": rollback,
                "max_drift_mm": max([d["delta_mm"] for d in drift_all] + [0.0]),
                "max_drift_deg": max([d["delta_deg"] for d in drift_all] + [0.0]),
                "drift": drift_all,
                "mate_errors": [{"name": m.Name, "error": t} for m in self._mates()
                                if (t := self._safe_trouble(m))],
                "modified_flag": bool(self._model.GetSaveFlag())}

    def apply_mate_candidates(self, candidate_ids: list | None = None,
                              overrides: dict | None = None,
                              preserve_pose: bool = True,
                              atomic: bool = True,
                              stop_on_error: bool = True,
                              pose_tolerance_mm: float = 0.01,
                              pose_tolerance_deg: float = 0.01,
                              dry_run: bool = False) -> dict:
        """Apply candidates returned by query_mate_candidates, by candidate_id.

        Each id (for example "mc-12") resolves to the exact faces captured by
        that query; no '#idx' mapping is involved.  overrides is an optional
        mapping candidate_id -> {"mate_type"?, "distance_mm"?, "angle_deg"?,
        "flip"?}.  preserve_pose=True refuses and rolls back any mate that moves
        a component; atomic=True rolls back all mates added by this call on the
        first failure.  dry_run=True returns the resolved explicit_mates without
        writing to the model.  Candidate ids and short face references are scoped
        to the current MCP session; rerun query_mate_candidates after a restart.
        """
        if not isinstance(candidate_ids, list) or not candidate_ids:
            raise SolidWorksError("candidate_ids must be a non-empty list of ids from query_mate_candidates.")
        if overrides is not None and not isinstance(overrides, dict):
            raise SolidWorksError("overrides must be an object mapping candidate_id to mate fields.")
        allowed_overrides = {"mate_type", "distance_mm", "angle_deg", "flip"}
        registry = self._candidate_registry()["by_id"]
        specs = []
        for raw_id in candidate_ids:
            candidate_id = str(raw_id)
            cached = registry.get(candidate_id)
            if cached is None:
                raise SolidWorksError(
                    f"Unknown candidate_id '{candidate_id}'. Run query_mate_candidates again; "
                    "candidate ids are scoped to the current MCP session."
                )
            spec = dict(cached)
            spec.pop("candidate_id", None)
            override = None if overrides is None else overrides.get(candidate_id)
            if override is not None:
                if not isinstance(override, dict):
                    raise SolidWorksError(f"Override for '{candidate_id}' must be an object.")
                unknown = set(override) - allowed_overrides
                if unknown:
                    raise SolidWorksError(
                        f"Unsupported override field(s) for '{candidate_id}': {sorted(unknown)}. "
                        f"Allowed: {sorted(allowed_overrides)}."
                    )
                spec.update(override)
            specs.append({**spec, "candidate_id": candidate_id})
        if dry_run:
            return {"ok": True, "dry_run": True, "requested": len(specs),
                    "candidate_ids": [s["candidate_id"] for s in specs],
                    "resolved_mates": specs,
                    "note": "No mate was added; pass dry_run=False to apply these resolved mates."}
        result = self.apply_mate_plan(explicit_mates=specs, prune=False,
                                      stop_on_error=stop_on_error, preserve_pose=preserve_pose,
                                      atomic=atomic, save=False,
                                      pose_tolerance_mm=pose_tolerance_mm,
                                      pose_tolerance_deg=pose_tolerance_deg,
                                      plan_id=None)
        result["candidate_ids"] = [s["candidate_id"] for s in specs]
        return result
