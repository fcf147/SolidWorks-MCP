# SolidWorks MCP (SOLIDWORKS 2019 / 2024 compatible fork)

**English** | [简体中文](README.zh-CN.md)

[![GitHub stars](https://img.shields.io/github/stars/fcf147/SolidWorks-MCP?style=social)](https://github.com/fcf147/SolidWorks-MCP/stargazers)
[![GitHub release](https://img.shields.io/github/v/release/fcf147/SolidWorks-MCP?label=release)](https://github.com/fcf147/SolidWorks-MCP/releases/latest)
[![GitHub downloads](https://img.shields.io/github/downloads/fcf147/SolidWorks-MCP/total)](https://github.com/fcf147/SolidWorks-MCP/releases)
[![Glama MCP server](https://glama.ai/mcp/servers/fcf147/SolidWorks-MCP/badges/score.svg)](https://glama.ai/mcp/servers/fcf147/SolidWorks-MCP)
[![Listed in Awesome MCP Servers](https://sagargupta.online/awesome-mcp-servers/badge.svg)](https://github.com/Sagargupta16/awesome-mcp-servers)
[![License: MIT](https://img.shields.io/github/license/fcf147/SolidWorks-MCP)](https://github.com/fcf147/SolidWorks-MCP/blob/main/LICENSE)

<!-- mcp-name: io.github.fcf147/solidworks-mcp -->
[![MCP](https://img.shields.io/badge/MCP-110%20tools-6f42c1)](https://github.com/fcf147/SolidWorks-MCP)
[![SOLIDWORKS](https://img.shields.io/badge/SOLIDWORKS-2019%20%7C%202024-e4393a)](https://github.com/fcf147/SolidWorks-MCP)
[![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078d4)](https://github.com/fcf147/SolidWorks-MCP/releases/latest)
[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-fcf147-solidworks-mcp-e4778009/badge.svg)](https://www.tensorblock.co/mcp/servers/github-fcf147-solidworks-mcp-e4778009)


> This repository is a downstream fork of [hjbaard/SolidWorks-MCP](https://github.com/hjbaard/SolidWorks-MCP). It is **compatible with and live-verified on both SOLIDWORKS 2019 SP5 (major 27 / type library v27.0) and SOLIDWORKS 2024 SP5 (major 32 / type library v32.0)**, while retaining compatibility paths for newer upstream versions. GitHub release repository: [fcf147/SolidWorks-MCP](https://github.com/fcf147/SolidWorks-MCP); AtomGit mirror: [summerwindow741/SolidWorks-MCP](https://atomgit.com/summerwindow741/SolidWorks-MCP).

SolidWorks MCP is a Model Context Protocol (MCP) server that drives **the copy of SOLIDWORKS already running on your machine** through COM. AI clients such as Claude, Cursor, Cherry Studio or any other MCP-capable client can create parametric parts and assemblies, change dimensions, measure volume/mass/bounding boxes, export STEP/STL/3MF files or screenshots, and self-check each step against the measured result.

Current version: `0.24.0+sw2019.2024.2` with **110 MCP tools**.

## 🚀 Windows quick start

**[⬇️ Download the portable Windows ZIP](https://github.com/fcf147/SolidWorks-MCP/releases/latest)** — no Python installation needed, all dependencies bundled, verified on SOLIDWORKS 2019 SP5 / 2024 SP5.

1. Extract to a normal folder such as `D:\Desktop\solidworks-mcp` or `C:\Tools\solidworks-mcp`.
2. Start SOLIDWORKS first, then connect your agent in either mode:
   - **Local command (stdio):** command `<extract-dir>\solidworks-mcp.exe`, no arguments.
   - **Local URL:** run `start-http.cmd`, URL `http://127.0.0.1:8765/mcp`, no auth.
   - **LAN URL:** run `start-http-lan.cmd` and use the displayed URL with its random Bearer token.
3. Full quickstart, config examples and troubleshooting: [Windows README](packaging/windows/README.txt).

If this project saves you time modelling, measuring or writing SolidWorks API scripts, please **Star ⭐** the repo and share feedback in [Issues](https://github.com/fcf147/SolidWorks-MCP/issues).

---

## 1. What this fork adds over upstream

Full details are in [FORK_NOTES.md](FORK_NOTES.md) and [Docs/SW2019.md](Docs/SW2019.md). Highlights:

- **SOLIDWORKS 2019 API compatibility:** reads the installed version's type library; adapts the 2019 signatures for `GetErrorCode2` and `GetObjectByPersistReference3`, mate error code 51, and 2019-specific material-query and equation interfaces.
- **SOLIDWORKS 2024 SP5 compatibility:** loads the matching type library per running version (v27/v32); fixes stale default template paths after a 2024 upgrade that made STEP/IGES/Parasolid `LoadFile4` return generic error 1 (temporarily substitutes the real templates and restores user settings); ignores folder features (`ConfigTableFolder`) in imported bodies; normalizes 2024 mate lost-reference native code 51 to `MateBroken(48)`; automatically finds a valid drawing template (including GB A0–A4) and supports paper size, projection angle and scale; reports version as `2024 SP5`.
- **Unattended-operation fixes:** turns off the "input dimension value" dialog on connect and restores the original preference on clean exit; fixes COM cleanup for already-closed documents; retries failed drawing annotation imports.
- **Configurations and custom properties:** 7 new tools for independent/derived configurations, activate/delete configuration, and document-level or configuration-level custom properties; `insert_component` can select a configuration; status reports the active configuration.
- **FeatureWorks recognition:** adds `recognize_features`, `recognize_feature_interactive` and `create_recognized_features` for automatic/interactive recognition and creation on imported bodies (`BaseBody`); handles 2019 first-call warm-up, late-binding type mismatches and internal feature names.
- **STEP/IGES import:** temporarily disables 3D Interconnect for neutral-format imports so the result is a `BaseBody` that FeatureWorks can recognize (the trade-off is no associative 3D Interconnect import).
- **Tests and documentation:** adds FeatureWorks unit/live tests, 2019 compatibility tests and investigation reports, plus a portable Windows release pipeline and HTTP MCP transport.

---

## 2. Requirements

| Item | Requirement |
|---|---|
| Operating system | Windows 10/11 (COM is Windows-only) |
| SOLIDWORKS | Live-verified on **SOLIDWORKS Premium 2019 SP5 Chinese** and **SOLIDWORKS 2024 SP5 (32.5.0) Chinese**; must be installed, licensed and **already running** |
| Python | 3.11 or newer (recommended: install [uv](https://docs.astral.sh/uv/getting-started/installation/)) |
| Templates | Part template must be **Y-up** (SOLIDWORKS 2019 has no Z-up template); make the Y-up part template the default |
| MCP client | Claude Code / Claude Desktop / Cursor / Cherry Studio or any client supporting stdio MCP (URL clients can use Streamable HTTP) |
| FeatureWorks | Optional. Requires SOLIDWORKS Professional/Premium with the FeatureWorks add-in installed and licensed |
| Thread modelling | Optional. Requires the Thread Profiles library to be installed and configured; tests skip if absent |

> The server only connects to an **already-running** SOLIDWORKS; it never starts SOLIDWORKS for you. Start SOLIDWORKS before using any tool and make sure no modal dialog is blocking it.

### 2.1 Windows portable release (no Python installation)

GitHub Releases provide `solidworks-mcp-<major.minor.patch>-win64.zip`: extract it and run `solidworks-mcp.exe` (with `_internal/` beside it). Python and all dependencies are bundled.

- **Local command (stdio, default):** in the agent's MCP settings choose "local command", set the command to the absolute path of `solidworks-mcp.exe`, and leave arguments empty.
- **Unified URL (Streamable HTTP):** double-click `start-http.cmd`, then in a URL-capable agent choose URL and enter `http://127.0.0.1:8765/mcp` with no authentication. Manually:
  `solidworks-mcp.exe --transport streamable-http --host 127.0.0.1 --port 8765`
- **LAN access:** double-click `start-http-lan.cmd`; the script generates a random Bearer token and displays the URL. In the agent enter `http://<this-PC-IP>:8765/mcp` and choose Bearer token auth. A fixed token is also supported through `SOLIDWORKS_MCP_HTTP_TOKEN` or `--token`. Non-loopback binds without a token are refused; `/healthz` is a public health check.
- Legacy clients can use `--transport sse` (default `/sse`); HTTPS can be provided by a reverse proxy or with `--ssl-certfile` / `--ssl-keyfile`.
- The ZIP contains `README.txt` (Chinese quickstart) and `examples/` with per-mode configuration samples. Rebuild with `python scripts/build_windows_release.py` (creates the EXE folder, ZIP and `SHA256SUMS.txt`).

> Extract to a normal user directory such as `C:\Tools\solidworks-mcp` or `D:\Desktop\solidworks-mcp`; do not run the EXE directly from inside DSH's restricted workspace, whose ACL may block local COM activation by pywin32.

---

## 3. Get the source and build artifacts

This is a pure Python package. Its Python build artifacts are a **wheel (`.whl`) and source distribution (`.tar.gz`)**; the standalone Windows portable EXE is built separately (see section 2.1).

### 3.1 Clone the GitHub main branch

```powershell
git clone https://github.com/fcf147/SolidWorks-MCP.git
cd SolidWorks-MCP
git checkout main
```

AtomGit mirror: `https://atomgit.com/summerwindow741/SolidWorks-MCP.git`. If you already have a local checkout, just enter that directory.

### 3.2 Set up the environment and install development dependencies

```powershell
cd C:\path\to\SolidWorks-MCP
uv venv .venv --python 3.11
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
```

Notes:

- Windows dependencies in `pyproject.toml` are `pywin32`, `comtypes` (needed for FeatureWorks early binding) and `mcp>=1.26,<2`. On Linux you can run the unit tests, but COM calls fail.
- You can also use plain `python -m venv .venv`, then `.\.venv\Scripts\python.exe -m pip install -e ".[dev]"`.
- If downloads are slow or need a proxy, set `HTTP_PROXY` / `HTTPS_PROXY`, for example `$env:HTTPS_PROXY = "http://127.0.0.1:7897"` (adjust the port).

### 3.3 Build the wheel and sdist

```powershell
uv build --out-dir dist
```

On success, `dist\` contains files such as:

```text
dist\solidworks_mcp-0.24.0+sw2019.2024.2-py3-none-any.whl
dist\solidworks_mcp-0.24.0+sw2019.2024.2.tar.gz
```

- The wheel is a pure-Python `py3-none-any` package; installing it on Windows pulls `pywin32`, `comtypes` and `mcp`.
- `dist/` is ignored by `.gitignore`, so build artifacts are not committed by accident.
- `python -m build` works too (install `build` first).

### 3.4 Install the built artifacts

Option A (recommended, install into the project venv):

```powershell
uv pip install --python .venv\Scripts\python.exe --reinstall "dist\solidworks_mcp-0.24.0+sw2019.2024.2-py3-none-any.whl"
```

Option B (plain pip):

```powershell
.\.venv\Scripts\python.exe -m pip install --force-reinstall "dist\solidworks_mcp-0.24.0+sw2019.2024.2-py3-none-any.whl"
```

Verify the version and command:

```powershell
.\.venv\Scripts\python.exe -c "import solidworks_mcp; print(solidworks_mcp.__version__)"
.\.venv\Scripts\solidworks-mcp.exe --help
```

Expected version: `0.24.0+sw2019.2024.2`.

> **Note:** do not run `uvx solidworks-mcp` expecting this fork — that downloads the upstream PyPI package and does not include the 2019/FeatureWorks changes here. Use this repository's source or wheel.

### 3.5 Version synchronization rules (for future releases)

Keep these locations in sync (`tests/test_packaging.py` checks them):

1. `[project] version` in `pyproject.toml`
2. `__version__` in `src/solidworks_mcp/__init__.py`
3. `version` and `packages[0].version` in `server.json`

Then run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_packaging.py -q
uv build --out-dir dist
```

### 3.6 One-click cross-client installation: Agent plugin (DSH / WorkBuddy / CodeBuddy / OpenCode etc.)

The repository ships a cross-client installer and reusable Agent Skill under [`integrations/agent-plugin/`](integrations/agent-plugin/README.md). It can:

- Create an isolated runtime at `%LOCALAPPDATA%\solidworks-mcp\venv` and install this repository's 2019/2024-compatible MCP (not the upstream PyPI package);
- Generate a DSH MCP Connection Bundle loadable through **Plugins → Add plugin** (110 tools, loaded on demand instead of filling the context at once);
- Write MCP config for **WorkBuddy / CodeBuddy / OpenCode / Claude Desktop / Cursor**: keeps other servers, backs up before editing, is idempotent and does not overwrite conflicting entries by default;
- With optional `--with-skills`, copy the Agent installation skill into the WorkBuddy/CodeBuddy/OpenCode global skill directories so an agent can install and troubleshoot it.

Inspect status and preview before installing:

```powershell
python integrations\agent-plugin\install.py status
python integrations\agent-plugin\install.py install --client auto --dry-run
python integrations\agent-plugin\install.py install --client auto
```

`--client auto` registers detected clients and always generates the DSH bundle (default `%LOCALAPPDATA%\solidworks-mcp\dsh-solidworks-mcp`). In DSH, load that folder via **Plugins → Add plugin**, or let the DSH agent install it with `plugin_manager` `install_bundle`. Then call `mcp__solidworks__load_tools`, followed by `mcp__solidworks__get_status` to verify.

For all options (project scope `--scope project`, `--wheel`, `--force`, `--no-install`, `unregister --remove-runtime`, etc.) and per-client paths, see the [Agent plugin README](integrations/agent-plugin/README.md).

---

## 4. Use in MCP clients

### 4.1 Run directly from source (recommended for development/debugging)

No wheel build is needed; install editable and register:

```powershell
uv venv .venv --python 3.11
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
```

MCP client JSON config (replace paths with your own):

```json
{
  "mcpServers": {
    "solidworks": {
      "command": "D:\\path\\to\\SolidWorks-MCP\\.venv\\Scripts\\python.exe",
      "args": ["-m", "solidworks_mcp.server"],
      "env": {
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

Or use the venv console script (either form works):

```json
{
  "mcpServers": {
    "solidworks": {
      "command": "D:\\path\\to\\SolidWorks-MCP\\.venv\\Scripts\\solidworks-mcp.exe",
      "args": []
    }
  }
}
```

### 4.2 Register with different clients

**Claude Code:**

```powershell
claude mcp add solidworks -- "D:\path\to\SolidWorks-MCP\.venv\Scripts\python.exe" -m solidworks_mcp.server
```

**Claude Desktop:** edit `%APPDATA%\Claude\claude_desktop_config.json`, add the `mcpServers` entry above, then fully quit and reopen Claude Desktop.

**Cursor / Cherry Studio / other clients:** add a **stdio** server in MCP settings, command = the venv `python.exe`, arguments = `-m solidworks_mcp.server`, optional working directory = repository root. For URL-capable clients, use the Streamable HTTP endpoint from [2.1](#21-windows-portable-release-no-python-installation) instead.

After configuration:

1. Start SOLIDWORKS and keep its main window running with no modal dialog;
2. Start or restart the MCP client (it reads MCP config only at startup);
3. Confirm the `solidworks` server is connected and call `get_status` first.

### 4.3 Self-test and verification

With SOLIDWORKS running:

```powershell
.\.venv\Scripts\python.exe -m solidworks_mcp.server --selftest
```

The self-test creates a few small parts, compares measured volumes with hand calculations and closes the documents. Expected:

- SOLIDWORKS 2019 SP5 Chinese: `14 of 14 checks passed, 1 skipped` (thread check skipped without optional Thread Profiles), exit code 0;
- If FeatureWorks is missing or unlicensed, FeatureWorks tools are unavailable or their integration tests are skipped;
- `get_status` reports the SOLIDWORKS version, server version and active document.

You can also run the static API check on a development machine (no new SOLIDWORKS session needed):

```powershell
.\.venv\Scripts\python.exe scripts\check_sw2019_api.py --sw-dir "D:\Program Files\SOLIDWORKS Corp\SOLIDWORKS"
```

Historical 2019 SP5 result: `210 methods called, 0 missing, 0 bad arity` (checks both `sldworks.tlb` and `fworks\FWorks.tlb`).

---

## 5. Using the MCP server

### 5.1 Conventions

- **Length units:** all linear dimensions are **millimetres (mm)**; angles are degrees. The server converts to/from SOLIDWORKS internal units.
- **Part templates:** must be Y-up; Z-up parts are rejected explicitly (2019 has no Z-up template).
- **Every modelling call returns measurements:** volume, mass, bounding box, etc. Check each result against a hand calculation or target dimensions before continuing.
- **Closing does not save:** `close_part` does not save; `export`, `save_part` or `save_assembly` first if you need to keep the result.
- **Errors fail explicitly:** tools return `{ok: false, error: ...}` explaining the cause instead of silently producing wrong geometry.
- **MCP transport:** stdio (client launches the process) or Streamable HTTP (`solidworks-mcp.exe --transport streamable-http`, default `http://127.0.0.1:8765/mcp`, optional Bearer token). Legacy clients can use SSE.

### 5.2 Natural-language examples

Just tell the AI:

> Design a 100 × 80 × 8 mm mounting plate with a Ø16 mm central through hole, four M5 counterbored holes 12 mm from the edges and R5 corner fillets. Verify the volume against your hand calculation after every step, finally export a high-quality STL and save an editable SLDPRT file.

The AI should model, measure/verify, adjust, export and save in sequence.

### 5.3 Example tool call sequences

**Create and export a simple part:**

```text
get_status()
new_part()
add_box(width_mm=100, height_mm=80, depth_mm=8)
add_fillet(radius_mm=5, edges="all")
add_hole(diameter_mm=16, x_mm=0, y_mm=0)
get_mass_properties()
export("D:/exports/mounting_plate.step")
export("D:/exports/mounting_plate.stl", quality="fine")
save_part("D:/exports/mounting_plate.sldprt")
```

**Parametric edit:**

```text
list_dimensions()
set_dimension("D1@BlockExtrude", 120)
get_mass_properties()
list_features()
```

**Configurations and custom properties:**

```text
add_configuration("Tall", parent="Default")
activate_configuration("Tall")
set_dimension("D1@BlockExtrude", 150)
set_custom_property("PartNumber", "PN-2019-001")
set_custom_property("MaterialNote", "6061-T6", configuration="Tall")
list_configurations()
list_custom_properties(configuration="Tall")
```

**Assembly:**

```text
new_assembly()
insert_component("D:/exports/part_a.sldprt", x_mm=0, y_mm=0, z_mm=0)
insert_component("D:/exports/part_b.sldprt", x_mm=50, y_mm=0, z_mm=0, configuration="Tall")
add_mate(...)
check_interference()
get_assembly_bounding_box()
save_assembly("D:/exports/assembly.sldasm")
```

### 5.4 FeatureWorks recognition workflow

FeatureWorks tools recognize features only on **imported history-free bodies (BaseBody)**, not on parametric feature trees created by `add_box`. Typical flow:

1. Import a neutral-format file (STEP/IGES/Parasolid); the server temporarily disables 3D Interconnect so the import becomes a `BaseBody`:

   ```text
   open_part("D:/models/supplier_part.step")
   list_features()        # should show BaseBody/Imported
   ```

2. Recognize and create automatically (defaults to extrudes, volumes, revolves, holes, fillets/chamfers and ribs):

   ```text
   recognize_features()
   ```

   You can restrict types or add options:

   ```text
   recognize_features(options=["extrudes", "holes", "fillets_chamfers"])
   recognize_features(options="sheet_metal")
   recognize_features(options="all", creation_options=["add_constraints", "allow_failed"])
   ```

   The result includes `recognized`, `new_features`, `feature_count`, `dimension_count`, pre/post volumes and `volume_preserved` (boolean). Check `volume_preserved`, then inspect the rebuilt tree with `list_features` / `list_dimensions` / `set_dimension`.

3. If automatic recognition misses something or is unsatisfactory, inspect face indices and use interactive recognition:

   ```text
   list_faces()
   recognize_feature_interactive("Fillet", [6])      # recognize Fillet from a cylindrical fillet face
   recognize_feature_interactive("Chamfer", [5])     # recognize Chamfer from a chamfer face
   recognize_feature_interactive("HoleWzd", [6])     # recognize a hole from a cylindrical hole face
   recognize_feature_interactive("Boss", [4])        # recognize an extruded boss from a planar face
   ```

   Optional `options=["chain"]` follows tangent edge chains; `options=["normal_to_sketch"]` sets direction. Live-verified on 2019 SP5: `Fillet`, `Chamfer`, `HoleWzd`, `Boss`; test other mapped types (`Cut`, `Revolution`, `RevCut`, `Draft`, `Shell`, `Sweep`, etc.) against your actual imports.

4. To inspect an intermediate state first, use staged recognition and create later:

   ```text
   recognize_features(create=False)
   create_recognized_features()
   ```

   Keeping the default `create=True` is recommended. FeatureWorks consumes/hides the imported body after recognition; abandoning midway or closing the document may leave an intermediate state — reopen/reimport the part or restart SOLIDWORKS.

5. Advanced options (optional): `advanced_options=["wizard_holes"]` recognizes holes as Hole Wizard holes; `add_constraints` and `allow_failed` are also supported. Performance options: `performance_options=["skip_body_check"]` / `["skip_intrusion_check"]`. On 2019 the boolean return values of `SetAdvancedOptions` / `SetPerformanceOptions` are unreliable; the result's `settings` records `returned_true` truthfully without blocking recognition.

**Notes:**

- FeatureWorks requires an installed and licensed SOLIDWORKS Professional/Premium; missing files produce a clear installation hint.
- With 3D Interconnect disabled for parsing, imported parts no longer retain associative updates to the original STEP.
- The FeatureWorks COM API does not support the UI's merge/re-recognize, pattern recognition, local recognition, Recognize Similar or sheet-metal fixed-face clues.
- On 2019, the first recognition after FeatureWorks is loaded may return 0/False; the tool internally retries once (a handled warm-up behavior).
- **Batch field notes:** 105 parts of FeatureWorks auto-recognition, timeouts/restarts, volume verification, rollback strategy and grouping trade-offs are documented (in Chinese) in [Docs/MCP使用经验-FeatureWorks批量识别-2019SP5.md](Docs/MCP使用经验-FeatureWorks批量识别-2019SP5.md).

---

## 6. Environment variables and dialog behavior

| Variable | Effect |
|---|---|
| (default) | `connect()` turns off SOLIDWORKS' "input dimension value" dialog (`swInputDimValOnCreate`) and keeps it off until the server exits; clean `shutdown()` restores the user's original setting |
| `SOLIDWORKS_MCP_KEEP_DIM_INPUT_OFF=1` | Keep the dialog off even after the server exits (useful when several MCP servers share one SOLIDWORKS instance) |
| `SOLIDWORKS_MCP_RESTORE_DIM_INPUT=1` | Restore the old per-call behavior |

Set it in the MCP client's `env`, for example:

```json
"env": {
  "PYTHONIOENCODING": "utf-8",
  "SOLIDWORKS_MCP_KEEP_DIM_INPUT_OFF": "1"
}
```

---

## 7. MCP tool overview (110 tools)

> Full parameters, return values and per-tool descriptions are available through MCP `tools/list`; the AI can also read the modelling guide via the `solidworks://guide` resource. All tools are listed by category below.

### 7.1 Status, documents and base modelling (28)

- `get_status`: check SOLIDWORKS version, server version and active document
- `new_part`: create a new part
- `add_box`: create a box
- `add_extruded_profile`: extrude a 2D polygon
- `add_extruded_spline`: extrude a closed spline
- `add_disc`: create a disc/cylindrical flange
- `add_cylinder`: create a cylinder by revolve
- `add_cone`: create a cone/frustum by revolve
- `add_revolved_profile`: revolve a closed profile
- `add_swept_pipe`: sweep a round pipe along a path
- `add_swept_profile`: sweep an arbitrary profile along a path
- `add_lofted_solid`: loft through several closed profiles
- `loft_sketches`: loft existing sketches
- `cut_profile_through_plane`: cut a polygon on a reference plane
- `add_plane`: create an offset or rotated reference plane
- `add_extruded_profile_on_plane`: extrude a polygon on a reference plane
- `list_bodies`: list solid bodies, volumes and bounding boxes
- `combine_bodies`: combine solid bodies
- `split_body`: split a body by a plane
- `add_thread`: cut a real, printable ISO metric thread
- `add_rib`: add a straight rib/gusset
- `add_hole`: cut a round through hole along +Z
- `add_counterbore_hole`: create a counterbored hole
- `add_hole_on_face`: drill a hole on any planar face
- `add_hole_wizard`: create an ISO hole with Hole Wizard
- `add_boss_on_face`: create a round boss on any planar face
- `add_extruded_profile_on_face`: create a polygonal boss on any planar face
- `add_text_on_face`: engrave or emboss text on a face

### 7.2 Sketches, detail features and editing (16)

- `cut_profile`: cut a polygonal slot/pocket from the +Z face
- `cut_profile_on_face`: cut a polygonal slot on any planar face
- `cut_offset_pocket`: pocket with a rim left along the outline
- `cut_slot`: cut a straight slot (obround)
- `add_extruded_slot`: extrude a stadium lug/link
- `extrude_sketch`: extrude an existing sketch by name
- `add_sketch`: draw a fully defined sketch of lines, arcs and splines
- `cut_sketch`: cut an existing sketch by name
- `add_fillet`: round edges
- `add_full_round`: full-round fillet
- `add_chamfer`: chamfer edges
- `add_linear_pattern`: linear pattern
- `add_circular_pattern`: circular pattern
- `add_mirror`: mirror features or bodies
- `add_shell`: hollow the part
- `set_dimension`: set a driving dimension, rebuild and remeasure

### 7.3 Measurement, inspection, appearance and file operations (29)

- `slice_mesh`: slice an STL/3MF mesh
- `compare_with_mesh`: compare cross-sections with a reference mesh
- `list_dimensions`: list all driving dimensions
- `read_sketch`: read sketch geometry
- `list_features`: list the feature tree
- `delete_feature`: delete a feature and its sketch
- `suppress_feature`: suppress/unsuppress a feature
- `reorder_feature`: reorder features
- `set_appearance`: set colour/transparency
- `set_material`: set material
- `set_equation` / `set_equations`: add or replace equations
- `list_equations` / `delete_equation`: inspect/delete equations
- `list_documents` / `activate_document`: list/activate open documents
- `rebuild`: force a rebuild and report errors
- `get_mass_properties`: volume, mass, surface area, centre of mass, bounding box
- `get_bounding_box`: tight bounding box
- `list_faces` / `list_edges`: list faces/edges (for selection and interactive recognition)
- `check_printability`: 3D-printability check
- `export`: export STEP/STL/IGES/Parasolid/3MF
- `screenshot`: save a PNG/JPG/TIF screenshot
- `make_drawing`: create a PDF or editable `.slddrw` drawing
- `list_drawing_templates`: list installed drawing templates (including paper sizes)
- `close_part` / `save_part` / `open_part`: close/save/open or import a part

### 7.4 Configurations and custom properties (7)

- `list_configurations`: list configurations
- `add_configuration`: create an independent configuration or derive from a parent
- `activate_configuration`: activate a configuration
- `delete_configuration`: delete a non-active configuration
- `list_custom_properties`: list document-level or configuration-level custom properties
- `set_custom_property`: set a custom property (text/number/double/yesno/date)
- `delete_custom_property`: delete a custom property

### 7.5 Assemblies (27)

- `new_assembly`: create a new assembly
- `open_assembly`: open an assembly or import a STEP/IGES/Parasolid assembly
- `save_assembly`: save as `.sldasm`
- `insert_component`: insert a part or subassembly (optionally with a configuration)
- `list_components`: list components, transforms and mates
- `resolve_components`: load geometry of lightweight components (without changing pose/fixed state/mates)
- `set_component_fixed_state`: batch fix/float top-level components by exact `Name2` (dry-run by default)
- `list_mates`: structured, paginated top-level mate list (including endpoint components, persistent references and measured residuals)
- `delete_mates` / `restore_deleted_mates`: safe batch deletion of top-level mates with in-memory snapshot rollback
- `get_constraint_status`: per-component constraint status/remaining DOF, isolated components and under-constraint summary
- `get_audit_log`: inspect the in-memory audit log of write operations
- `query_mate_candidates`: world-space coincidence/concentric/orientation/distance candidates across components (read-only)
- `plan_mates_for_current_pose`: read-only candidate plan and coverage gaps
- `apply_mate_plan`: commit a reviewed plan or explicit mates while preserving pose (not saved by default)
- `apply_mate_candidates`: apply reviewed mate candidates from `query_mate_candidates`
- `replace_component`: replace a component
- `set_component_transform`: move/rotate a component
- `add_mate`: add a mate
- `check_interference`: interference check
- `measure_distance`: measure minimum distance between components
- `check_motion`: step a joint through its range and check at each step
- `swept_region`: compute the swept region of a moving component on a plane
- `get_assembly_bounding_box`: assembly bounding box
- `delete_mate` / `suppress_mate`: delete/suppress a mate
- `delete_component`: delete a component and its mates

### 7.6 FeatureWorks recognition (3)

- `recognize_features`: automatically recognize and create features on an imported body
- `recognize_feature_interactive`: interactively recognize one feature from selected faces
- `create_recognized_features`: create staged recognized features

---

## 8. Troubleshooting

- **"No running SolidWorks found" / connection failure:** start SOLIDWORKS first and make sure you are logged in; the server does not start SOLIDWORKS. COM requires Windows.
- **"Modify / input dimension value" dialog during sketching:** by default it is turned off on connect. If it still appears, check whether SOLIDWORKS options were changed manually, or set `SOLIDWORKS_MCP_KEEP_DIM_INPUT_OFF=1` in the client env and restart the MCP server.
- **FeatureWorks returns 0 or asks for an imported body:** make sure the document is a STEP/IGES/Parasolid import whose tree contains `BaseBody`, not a parametric model created by `add_box`; reopen with `open_part` (which disables 3D Interconnect). If a previous recognition was interrupted, restart SOLIDWORKS or reopen the document.
- **FeatureWorks says not installed / no license:** confirm in SOLIDWORKS Installation Manager that FeatureWorks is installed and licensed; this fork only talks to COM and cannot bypass licensing.
- **"InsertSketch gave no active sketch" / cannot model after import:** fixed for the 2019 hidden-import-document issue; update to this repository's latest `main` and reinstall the build artifact.
- **Drawing generation is slow or has no dimensions:** in SOLIDWORKS System Options → Performance, try turning off enhanced graphics performance, restart SOLIDWORKS and retry; this fork also retries failed annotation imports.
- **Thread tool reports missing Thread Profiles:** install the optional Thread Profiles library and configure it under Options → File Locations → Thread Profiles; without it the related tests/selftest SKIP rather than fail the build.
- **`uv build` / `uv pip install` download failure:** check network/proxy; set `HTTP_PROXY` / `HTTPS_PROXY` in PowerShell, or download the wheel and install offline.
- **Code changed but the MCP client still runs an old version:** reinstall with `uv pip install ... --reinstall` (or rebuild the wheel and install it), then restart the MCP client; clients cache the subprocess.
- **New assembly tools do not appear in the tool list:** this repo is installed editable; restart the MCP server process so the client refreshes its tool list — re-installing dependencies is not required.
- **High SOLIDWORKS memory use after a long session:** save your work and restart SOLIDWORKS, never during a tool call (the COM connection would drop).

---

## 9. Tests and development

```powershell
# Fast unit layer: no SOLIDWORKS needed
.\.venv\Scripts\python.exe -m pytest -m "not solidworks" -q

# Selected live tests (need running SOLIDWORKS)
.\.venv\Scripts\python.exe -m pytest -m solidworks tests\test_featureworks.py -q
.\.venv\Scripts\python.exe -m pytest -m solidworks tests\test_import.py -q

# Static API compatibility check
.\.venv\Scripts\python.exe scripts\check_sw2019_api.py --sw-dir "D:\Program Files\SOLIDWORKS Corp\SOLIDWORKS"
```

Historical 2019 SP5 live verification:

- Fast unit tests: 437 passed (374 deselected)
- FeatureWorks options unit tests: 7 passed
- FeatureWorks live integration: 3 passed (STEP auto recognition, interactive fillet, staged create; all checked volume preservation)
- Import integration tests: 6 passed
- Static API check: 210 calls, 0 missing, 0 bad arity
- Self-test: 14/14 checks passed, 1 skipped (Thread Profiles missing)

Current 2024 SP5 / release verification (details in [Docs/SW2024-test-report.txt](Docs/SW2024-test-report.txt)):

- SOLIDWORKS 2024 SP5 live `--selftest`: 15/15 passed
- Offline regression: 481 passed (`python -m pytest -q -m "not solidworks"`)
- Streamable HTTP / Bearer auth / 110-tool list / live `get_status` verified
- Windows portable ZIP executable: live selftest 15/15, both stdio and HTTP modes passed

The full suite contains many real SOLIDWORKS operations and is slow; for day-to-day changes run the fast unit layer and targeted live tests for the affected module rather than repeatedly running everything. Full historical records: [Docs/SW2019-test-report.txt](Docs/SW2019-test-report.txt).

---

## 10. Contributing and license

- GitHub repository and releases: [fcf147/SolidWorks-MCP](https://github.com/fcf147/SolidWorks-MCP)
- AtomGit mirror: [summerwindow741/SolidWorks-MCP](https://atomgit.com/summerwindow741/SolidWorks-MCP)
- Upstream repository: [hjbaard/SolidWorks-MCP](https://github.com/hjbaard/SolidWorks-MCP)
- Fork changes, verification scope and known limitations: [FORK_NOTES.md](FORK_NOTES.md), [Docs/SW2019.md](Docs/SW2019.md)
- License: MIT (see [LICENSE](LICENSE))

When reporting an issue, include: SOLIDWORKS version and UI language, Python version, release artifact version, exact tool name, full error output and reproduction steps. For FeatureWorks issues, say whether the add-in is installed and licensed.
