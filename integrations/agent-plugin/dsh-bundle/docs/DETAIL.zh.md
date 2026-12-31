# SolidWorks 2019 MCP 插件能力总览

本插件把本机 **SOLIDWORKS 2019/2024 适配版 MCP**（`solidworks-mcp 0.24.0+sw2019.2024.2`，共 **110 个工具**）以 `@deepseek-ai/dsh-mcp-manager/server` 托管服务器行的方式接入 DeepSeek Harness。启用后可在 **插件 → 连接器 → 自定义 MCP 服务器** 中看到 `solidworks` 一行，并可查看其启动状态、启停与连接探测。

## 在对话中使用

| 命令 | 作用 |
|---|---|
| `/solidworks` | 向当前会话发送提醒，让模型先加载并选择 SolidWorks MCP 工具 |
| `/solidworks <需求>` | 同上，并把需求作为本轮用户消息一并交给模型，例如 `/solidworks 检查当前装配体的干涉` |
| `/solidworks status` | 查看本机插件版本、MCP 版本、运行时路径与服务器连接状态 |
| `/solidworks check` | 检查 AtomGit 仓库 `summerwindow741/SolidWorks-MCP` 是否有插件或 MCP 更新 |
| `/solidworks upgrade` | 一键下载并升级插件与 MCP 服务，随后重启 MCP 连接 |

由于工具采用 `toolLoading: on-demand`，模型首次使用时应先调用 `mcp__solidworks__load_tools` 加载所需工具，再用 `mcp__solidworks__get_status` 确认已连接到正在运行的 SOLIDWORKS。全部工具都以 `mcp__solidworks__<工具名>` 形式调用。

## 页面内的能力清单与升级

在本插件自身的详情页中，还可以：

- 按分类浏览全部 110 个 MCP 工具的名称、中英文说明与数量；
- 点击 **检查更新** 对比本地版本与上游仓库最新版本；
- 点击 **一键升级** 同时更新插件模板与 MCP 服务运行时（下载源码 → 更新隔离虚拟环境 → 重新生成 DSH Bundle → 重启 MCP 连接）。

上游仓库：<https://atomgit.com/summerwindow741/SolidWorks-MCP>

## MCP 工具分类（110 个）

### 1. 连接与文档管理（15）
`get_status`、`new_part`、`list_documents`、`activate_document`、`close_part`、`save_part`、`open_part`、`rebuild`、`list_configurations`、`add_configuration`、`activate_configuration`、`delete_configuration`、`list_custom_properties`、`set_custom_property`、`delete_custom_property`

检查 SOLIDWORKS 连接与版本、新建/打开/保存/关闭零件，管理配置与自定义属性，强制重建文档。

### 2. 基础实体与草图建模（17）
`add_box`、`add_extruded_profile`、`add_extruded_spline`、`add_disc`、`add_cylinder`、`add_cone`、`add_revolved_profile`、`add_swept_pipe`、`add_swept_profile`、`add_lofted_solid`、`loft_sketches`、`add_plane`、`add_extruded_profile_on_plane`、`add_sketch`、`extrude_sketch`、`cut_sketch`、`add_extruded_slot`

覆盖拉伸、旋转、扫掠、放样、参考平面与完全定义草图；可复用用户已经在 SOLIDWORKS 中画好的命名草图。

### 3. 特征、孔与细节（24）
`add_thread`、`add_rib`、`add_hole`、`add_counterbore_hole`、`add_hole_on_face`、`add_hole_wizard`、`add_boss_on_face`、`add_extruded_profile_on_face`、`add_text_on_face`、`cut_profile`、`cut_profile_on_face`、`cut_offset_pocket`、`cut_slot`、`cut_profile_through_plane`、`add_fillet`、`add_full_round`、`add_chamfer`、`add_linear_pattern`、`add_circular_pattern`、`add_mirror`、`add_shell`、`list_bodies`、`combine_bodies`、`split_body`

在任意平面钻孔、沉头孔、ISO 孔、凸台、雕刻文字、挖槽、螺纹、筋、圆角、倒角、阵列、镜像、抽壳以及实体合并/分割。

### 4. 参数化驱动与特征树（13）
`set_dimension`、`list_dimensions`、`read_sketch`、`list_features`、`delete_feature`、`suppress_feature`、`reorder_feature`、`set_appearance`、`set_material`、`set_equation`、`set_equations`、`list_equations`、`delete_equation`

以命名驱动尺寸和全局变量方程修改模型，而非在特征树末尾堆砌补救特征；支持材料、外观与特征重排/删除。

### 5. 测量、检查与导出（12）
`get_mass_properties`、`get_bounding_box`、`list_faces`、`list_edges`、`check_printability`、`export`、`screenshot`、`make_drawing`、`list_drawing_templates`、`slice_mesh`、`compare_with_mesh`、`get_audit_log`

读取体积/质量/质心/包围盒、面与边、3D 打印检查、STEP/STL/IGES/Parasolid/3MF 导出、截图、工程图与网格切片比对。

### 6. 装配体与组件管理（15）
`new_assembly`、`open_assembly`、`save_assembly`、`insert_component`、`list_components`、`resolve_components`、`set_component_fixed_state`、`replace_component`、`set_component_transform`、`delete_component`、`get_assembly_bounding_box`、`measure_distance`、`check_interference`、`check_motion`、`swept_region`

装配创建、插入/替换组件、固定与浮动、位姿变换、干涉/最小距离/运动与扫掠区域检查。

### 7. 配合与位姿安全规划（11）
`delete_mate`、`suppress_mate`、`list_mates`、`delete_mates`、`restore_deleted_mates`、`get_constraint_status`、`query_mate_candidates`、`plan_mates_for_current_pose`、`apply_mate_plan`、`apply_mate_candidates`、`add_mate`

读取顶层约束状态、只读生成候选配合计划，按位姿保护策略批量添加配合，并支持原子批量撤销与恢复。

### 8. FeatureWorks 特征识别（3）
`recognize_features`、`recognize_feature_interactive`、`create_recognized_features`

对导入实体自动或交互式识别特征并生成可编辑特征树（需要 FeatureWorks 许可，可选）。

## 前置条件与限制

- 仅支持 Windows；SOLIDWORKS 2019 必须已启动并保持运行（MCP 通过 COM 通信）。
- 运行时位于 `%LOCALAPPDATA%\solidworks-mcp\venv`，升级不会修改系统 Python 环境；用户已打开的模型文件不会被自动保存覆盖。
- 首次安装或升级需要能访问 AtomGit 与 Python 包索引；离线状态下仍可查看本地版本与能力清单。
- 一键升级会更新 `%LOCALAPPDATA%\solidworks-mcp\source` 中的托管源码副本及生成的 DSH Bundle，不会覆盖你在原仓库中的本地改动。
