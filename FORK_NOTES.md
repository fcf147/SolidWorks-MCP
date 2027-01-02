# Downstream notes: SOLIDWORKS 2019 and 2024 support

This branch is based on upstream `hjbaard/SolidWorks-MCP` `main` at
`ae04021213833a4c66c5922ae630507a9a6c9e8d` (`chore: release 0.22.0`,
2026-12-06). It adds a SOLIDWORKS 2019 (major revision 27, type-library version
27.0) compatibility layer while keeping the existing newer-release paths. All
2019 findings below were verified live against **SOLIDWORKS Premium 2019 SP5,
Chinese UI**; see `Docs/SW2019.md` for the full matrix and
`Docs/SW2019-test-report.txt` for the test log. SOLIDWORKS 2024 SP5
compatibility (major revision 32, type-library version 32.0) is documented in
`Docs/SW2024.md`; the same code paths keep both releases live-supported.

## What was added / changed on top of upstream

### 0. SOLIDWORKS 2024 SP5 compatibility (dual-release upgrade)

- `compat.py`: 2024 (major 32) and the full 2019-2027 year map; `LIVE_VERIFIED_MAJORS`
  records 2019 and 2024, while 2019-only COM signature variants stay gated by
  `LEGACY_SIGNATURE_MAX_MAJOR = 27`. The binding already generates/loads wrappers
  by the revision of the running instance (v27 for 2019, v32 for 2024).
- `session.py`: invalid stored default part/assembly templates are temporarily
  replaced with real templates for `LoadFile4` and restored afterwards. This
  fixes generic import error 1 on 2024 installations upgraded from 2019 (their
  preferences still point at missing localized template names).
- `session.py`: feature-tree walking ignores folders (including the
  `ConfigTableFolder` that 2024 can place after the origin of an imported part).
- `session.py` / `assembly_tools.py`: on modern releases, native mate error 51
  with a missing entity reference is normalized to `code=48` (MateBroken) with
  `solidworks_code=51`; genuine 51 with intact references is preserved. 2019
  keeps its legacy mapping.
- Drawings: `make_drawing` accepts optional template, paper size A0-A4/A4V,
  first/third-angle projection and scale; it falls back to a real installed
  template (GB set when present) when the preference is empty/invalid.
  `list_drawing_templates` reports what is installed.
- Version: MCP `0.24.2`, 110 tools. PyPI distribution:
  `solidworks-mcp-fcf147` (the upstream project owns `solidworks-mcp`).

### 1. SOLIDWORKS 2019 API compatibility

- `binding.py` / `session.py`: release detection from `RevisionNumber`, version
  gates, and both signatures for `IFeature.GetErrorCode2` (2019 takes an `[out]`
  warning argument) and `IModelDocExtension.GetObjectByPersistReference3`
  (2019 takes a second error-code argument). The 2019 mate-with-missing-face
  code **51** (`swSketchErrorExtRefFail`) is mapped to `broken: a face or edge
  it used is gone`.
- Equations use `IEquationMgr.SetEquationAndConfigurationOption` when
  `SetEquation` is absent in the v27 library. Material lookup passes the 2019
  two-argument form of `IPartDoc.GetMaterialPropertyName2`.
- `scripts/introspect_api.py` and `scripts/check_sw2019_api.py` read the
  installed release's type libraries instead of assuming a newer install.
  The static check now loads both `sldworks.tlb` and FeatureWorks
  `fworks/FWorks.tlb`: **210 methods called, 0 missing, 0 bad arity**.
- 2019 import quirk: `LoadFile4` returns a newly imported STEP/IGES/Parasolid
  document hidden and inactive (`Visible=False`, `ActiveDoc=None`). The import
  path now makes it visible (which also activates it), fixing
  `InsertSketch gave no active sketch` when building on an imported body.

### 2. Reliable unattended SOLIDWORKS sessions

- The "Modify / input dimension value" popup is switched off by `connect()`
  before any sketch call and kept off for the server's lifetime; a clean
  `shutdown()` restores the user's original setting.
  `SOLIDWORKS_MCP_KEEP_DIM_INPUT_OFF=1` keeps it off, and
  `SOLIDWORKS_MCP_RESTORE_DIM_INPUT=1` restores the old per-call behaviour.
  This fixes the modal "√" prompt that otherwise blocked unattended calls.
- The `_wake_all` UI restore skips COM model objects for documents that were
  closed during a call; touching those stale objects produced
  `RPC_E_SERVERFAULT` (`0x80010105`) cleanup noise.
- Drawing annotation import on 2019 can briefly return an empty set; the
  drawing path retries after rebuild/redraw and reports a clear error if no
  dimensions can be placed.

### 3. Configurations, custom properties, component configurations

- New MCP tools (on parts and assemblies where applicable):
  `list_configurations`, `add_configuration` (independent or derived from a
  parent, with comment/description), `activate_configuration`,
  `delete_configuration`, `list_custom_properties`, `set_custom_property`
  (text/number/double/yesno/date, overwrite guard), `delete_custom_property`.
- `insert_component(..., configuration=...)` inserts a component in a chosen
  configuration and reports it; `list_components` includes the referenced
  configuration. `get_status` adds `active_configuration`;
  `describe_installation` adds `release` and `supported`.
- 2019 quirks handled: `IConfigurationManager.AddConfiguration` activates the
  new configuration even when `DontActivate` is passed (the tool switches the
  previous configuration back and verifies it); `ShowConfiguration2` has an
  unreliable return value (verification reads the active configuration name);
  `Get4` returns `True` even for a missing custom property (existence is read
  from `GetNames`); 2019 stores `double` properties as `number`.

### 4. FeatureWorks (feature recognition) COM integration

- New MCP tools: `recognize_features` (automatic recognition + creation;
  options for extrudes, volume, revolves, holes, fillets/chamfers, ribs, base
  flange, sketched bend, auto edge/hem flange, `all`, `sheet_metal`),
  `recognize_feature_interactive` (face-driven recognition, friendly aliases
  mapped to FeatureWorks identifiers such as `Boss`, `Cut`, `Fillet`, `Chamfer`,
  `HoleWzd`, `VarFillet`, `Draft`, `Shell`, `Sweep`), and
  `create_recognized_features` (finish a staged `create=False` recognition).
- Loads `fworks/FWorksFunc.dll` and `fworks/fworks.dll` lazily via
  `ISldWorks.LoadAddIn` and binds `IFeatureWorksApp` early-bound through
  `comtypes` (new Windows dependency). This is required because 2019's
  `RecognizeFeatureInteractive` returns `DISP_E_TYPEMISMATCH` through
  late-bound IDispatch (also reproduced from VBScript).
- Handles 2019's first-call warm-up (first recognition can return 0/False on a
  valid body; the second succeeds) and uses FeatureWorks' short internal
  feature identifiers (`Hole` -> `HoleWzd`, `Extrude` -> `Boss`, etc.).
  Default recognition is atomic (recognise then `CreateFeatures`); staged mode
  saves the pre-recognition feature/volume snapshot so creation can verify that
  geometry was preserved. Live-verified on 2019 SP5: automatic recognition on
  STEP/Parasolid and interactive `Fillet`, `Chamfer`, `HoleWzd`, `Boss`.
- Neutral imports always run with **3D Interconnect off** for the call (then
  the user's setting is restored): on 2019 an `MBimport` STEP feature is not
  recognisable by FeatureWorks, while the `BaseBody` produced with Interconnect
  off is. This also keeps assemblies arriving as editable components.

### 5. Tests, validation and documentation

- Added `tests/test_featureworks_options.py` (7 pure unit tests) and
  `tests/test_featureworks.py` (3 live integration tests: automatic STEP
  recognition/creation with preserved volume, interactive `Fillet` from a
  face with preserved volume, and staged recognition + `create_recognized_features`).
- Existing tests were made locale- and 2019-robust: Chinese feature names come
  from the API, extension case is ignored, selftest accepts 2019 and reports a
  missing optional Thread Profiles library as **SKIP**, and subprocess tests use
  UTF-8 pipes on Chinese Windows.
- `README.md`, `CHANGELOG.md`, `Docs/SW2019.md`, `src/solidworks_mcp/guide.md`
  and `Docs/SW2019-test-report.txt` document the changes, usage and limits.
- Distribution: the former cross-client agent installer and DSH plugin bundle
  were retired. Supported delivery is the portable Windows ZIP/EXE plus
  standard MCP client configuration (stdio or Streamable HTTP).

## Verification status on 2019 SP5 (Chinese UI)

- Fast unit suite: **437 passed, 374 deselected**.
- Static type-library check: **210 methods called, 0 missing, 0 bad arity**
  (SolidWorks + FeatureWorks libraries).
- Selftest: **14 of 14 checks passed, 1 skipped** (modelled thread; this machine
  has no optional Thread Profiles library), exit code 0.
- FeatureWorks option unit tests: **7 passed**; FeatureWorks live integration
  tests: **3 passed** (35.5 s; no fatal-exception log entries).
- Existing import integration tests after the 3D Interconnect change:
  **6 passed, 4 deselected**.
- Earlier full integration runs before FeatureWorks (371 tests): two complete
  runs each finished 365 passed, 5 skipped, 1 failed. The failures were two
  different 2019-specific issues, both fixed and re-tested in isolation:
  `tests/test_import.py` 6/6 (hidden imported document) and
  `tests/test_drawing.py` 5/5 twice (empty annotation import). A further full
  run was stopped at the user's request; after adding the three FeatureWorks
  integration tests the full 374-test suite has not been re-run end-to-end.

## Known limits

- Modelled threads need the optional Thread Profiles library and configured
  file location; without it thread tools refuse with a readable message and
  related tests/selftest report SKIP. This machine does not have it installed.
- 2019 has no Z-up part templates (a 2025+ feature).
- FeatureWorks is optional/licensed. Its COM API supports automatic and
  interactive recognition and `CreateFeatures`; UI operations such as combining
  or re-recognising features, pattern recognition, Local Recognition, Recognize
  Similar and sheet-metal fixed-face clues are not exposed by `IFeatureWorksApp`.
  Interactive names beyond the four live-verified ones are mapped from
  FeatureWorks' identifiers but not individually verified on 2019.
- 3D Interconnect is now disabled for all neutral imports so STEP/IGES arrive as
  editable `BaseBody`; associative 3D Interconnect import is not offered.
