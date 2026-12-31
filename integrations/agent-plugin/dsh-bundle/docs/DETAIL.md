# SolidWorks 2019 MCP plugin capabilities

This plugin registers the local **SOLIDWORKS 2019/2024 MCP** server (`solidworks-mcp 0.24.0+sw2019.2024.2`, **110 tools**) as a managed `@deepseek-ai/dsh-mcp-manager/server` row. After activation, **Plugins → Connectors → Custom MCP servers** lists a `solidworks` server whose status, switch, and connection probe are managed by DSH.

## Slash commands

| Command | Effect |
|---|---|
| `/solidworks` | Sends a reminder to the current session to load and use the SolidWorks MCP tools |
| `/solidworks <request>` | Same, and submits your request as this turn's user message, e.g. `/solidworks check interference in the active assembly` |
| `/solidworks status` | Shows local plugin/MCP versions, runtime path, and live server status |
| `/solidworks check` | Checks `summerwindow741/SolidWorks-MCP` on AtomGit for plugin or MCP updates |
| `/solidworks upgrade` | Downloads and upgrades both plugin and MCP service in one step, then restarts the MCP connection |

Tools use `toolLoading: on-demand`: ask the model to call `mcp__solidworks__load_tools` first, then `mcp__solidworks__get_status` to verify the running SOLIDWORKS connection. Every tool is invoked as `mcp__solidworks__<tool>`.

## Capability browser and updates on the plugin page

The plugin's own page provides:

- A searchable, grouped catalog of all 110 MCP tools with Chinese and English descriptions;
- **Check for updates** comparing local versions against the upstream AtomGit repository;
- **Upgrade now** updating the plugin bundle and the MCP service runtime together (fetch source → reinstall isolated venv → regenerate DSH bundle → restart MCP connection).

Upstream repository: <https://atomgit.com/summerwindow741/SolidWorks-MCP>

## MCP tool categories (110)

### 1. Connection and documents (15)
`get_status`, `new_part`, `list_documents`, `activate_document`, `close_part`, `save_part`, `open_part`, `rebuild`, `list_configurations`, `add_configuration`, `activate_configuration`, `delete_configuration`, `list_custom_properties`, `set_custom_property`, `delete_custom_property`

### 2. Primitives and sketches (17)
`add_box`, `add_extruded_profile`, `add_extruded_spline`, `add_disc`, `add_cylinder`, `add_cone`, `add_revolved_profile`, `add_swept_pipe`, `add_swept_profile`, `add_lofted_solid`, `loft_sketches`, `add_plane`, `add_extruded_profile_on_plane`, `add_sketch`, `extrude_sketch`, `cut_sketch`, `add_extruded_slot`

### 3. Features, holes and detail (24)
`add_thread`, `add_rib`, `add_hole`, `add_counterbore_hole`, `add_hole_on_face`, `add_hole_wizard`, `add_boss_on_face`, `add_extruded_profile_on_face`, `add_text_on_face`, `cut_profile`, `cut_profile_on_face`, `cut_offset_pocket`, `cut_slot`, `cut_profile_through_plane`, `add_fillet`, `add_full_round`, `add_chamfer`, `add_linear_pattern`, `add_circular_pattern`, `add_mirror`, `add_shell`, `list_bodies`, `combine_bodies`, `split_body`

### 4. Parametric control and feature tree (13)
`set_dimension`, `list_dimensions`, `read_sketch`, `list_features`, `delete_feature`, `suppress_feature`, `reorder_feature`, `set_appearance`, `set_material`, `set_equation`, `set_equations`, `list_equations`, `delete_equation`

### 5. Measurement, verification and export (12)
`get_mass_properties`, `get_bounding_box`, `list_faces`, `list_edges`, `check_printability`, `export`, `screenshot`, `make_drawing`, `list_drawing_templates`, `slice_mesh`, `compare_with_mesh`, `get_audit_log`

### 6. Assemblies and components (15)
`new_assembly`, `open_assembly`, `save_assembly`, `insert_component`, `list_components`, `resolve_components`, `set_component_fixed_state`, `replace_component`, `set_component_transform`, `delete_component`, `get_assembly_bounding_box`, `measure_distance`, `check_interference`, `check_motion`, `swept_region`

### 7. Mates and pose-safe planning (11)
`delete_mate`, `suppress_mate`, `list_mates`, `delete_mates`, `restore_deleted_mates`, `get_constraint_status`, `query_mate_candidates`, `plan_mates_for_current_pose`, `apply_mate_plan`, `apply_mate_candidates`, `add_mate`

### 8. FeatureWorks recognition (3)
`recognize_features`, `recognize_feature_interactive`, `create_recognized_features`

## Requirements and limits

- Windows only; SOLIDWORKS 2019 must be running (MCP communicates over COM).
- The managed runtime lives in `%LOCALAPPDATA%\solidworks-mcp\venv`; upgrades do not modify the system Python, and open model files are never saved over automatically.
- Checking and upgrading require access to AtomGit and the Python package index; offline mode still shows local versions and the capability catalog.
- One-click upgrade updates the managed source copy at `%LOCALAPPDATA%\solidworks-mcp\source` and the generated DSH bundle; it does not overwrite your local edits in the original checkout.
