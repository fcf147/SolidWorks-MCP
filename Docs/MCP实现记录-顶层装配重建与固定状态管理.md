# MCP 实现记录：顶层装配重建、固定状态与轻量化处理

- 日期：2026-12-24
- 对应需求：[MCP需求-顶层装配重建与固定状态管理.md](MCP需求-顶层装配重建与固定状态管理.md)
- 对应评审：[MCP需求评审-顶层装配重建与固定状态管理.md](MCP需求评审-顶层装配重建与固定状态管理.md)
- 适用插件：`SolidWorks-MCP-2019` `0.22.0+sw2019.3`，实测 SOLIDWORKS 2019 SP5（27.5.0，中文界面）
- 实测副本：`D:\Desktop\朱雀_改装升高\朱雀改装升高.SLDASM`（35 个顶层组件，36 个健康顶层配合；**所有测试均在内存中进行，未保存写回磁盘**）

## 1. 本次已实现

新增模块 `src/solidworks_mcp/assembly_tools.py`（FR-01～FR-04、FR-08、FR-09）与 `src/solidworks_mcp/mate_planner.py`（FR-05～FR-07），混入 `SolidWorksSession`；`server.py` 暴露以下 MCP 工具：

| 工具 | 对应需求 | 说明 |
|---|---|---|
| `list_components(include_bounding_box=True)` | FR-01 | 轻量化/压缩/隐藏/损坏件不再让整个清单失败；返回 `state`、`fixed`/`floating`、`position_mm`、`rotation_deg`、`has_problem`、`diagnostics`、`summary`；包围盒默认保留向后兼容（大型子装配很慢，传 `include_bounding_box=False` 可快速清单），不可测时为 `null` 而非 0 |
| `resolve_components(names="all", include_subassemblies=False)` | FR-01 | 调用 2019 的 `ResolveAllLightWeightComponents(False)` 或逐件 `SetSuppression2(2)`；返回前后状态、resolved/already_resolved/failed；不改位姿、fixed、配合、可见性 |
| `set_component_fixed_state(names, state, only_if_current, dry_run=True, resolve_lightweight=True, exclude=None)` | FR-02 | 仅按精确顶层 `Name2`（无模糊匹配）；用 `FixComponent`/`UnfixComponent`，不删除/重插零件；逐项前后 `fixed`、位姿变化、告警；默认 `dry_run=True`、不保存 |
| `list_mates(detail="summary"\|"full", include_broken=True, page_size=100, cursor=None, validate_references=False)` | FR-03 | 仅顶层 MateGroup 子特征；`full` 含参与组件/叶路径、持久引用 ID、实体类型、世界几何摘要、实测残差、对齐/翻转、错误；分页避免大对象淹没上下文；`validate_references=True` 才做持久化引用回读校验 |
| `delete_mates(names=None, selector=None, dry_run=True, atomic=True, component=None, rebuild=False)` | FR-04 | 选择器 `all_top_level`/`broken`/`healthy`/`by_component`；默认 dry-run、不 ForceRebuild、不保存；正式删除先快照配合定义+位姿+fixed，失败时重加等价配合恢复；返回 `rollback_token`、位姿漂移、`mate_errors_before/after` |
| `restore_deleted_mates(rollback_token)` | FR-04/09 | 同一服务会话内按快照恢复等价配合与位姿；恢复的配合名称/树序可能与原名称不同（如实报告） |
| `get_constraint_status(assembly=None, anchor=None, exclude=None)` | FR-08 | 逐件 `fixed`/`floating`、`GetConstrainedStatus()`（2019 返回 `swConstrainedStatus_e`）、`GetRemainingDOFs()`、参与配合数/健康状态、孤立件/欠约束/过约束汇总、`anchor_only_fixed`、例外件状态 |
| `get_audit_log(limit=100)` | FR-09 | 内存中的写操作审计（时间、文档、操作、变更摘要、告警、回滚点） |
| `query_mate_candidates(...)` | FR-05 | 装配世界坐标的跨顶层组件候选：贴合面重合、同轴圆柱、平行平面、距离；支持 `components=[...]` 范围过滤、`min_area_mm2`/`max_faces_per_component`/`max_pairs_per_component`/`region_mm`/`time_budget_s`；每个候选带 `pid:<base64>` 稳定面引用与实测残差 |
| `plan_mates_for_current_pose(anchor, constrain, exclude_from_auto_mates, tolerances_mm, max_candidates_per_component)` | FR-06 | 纯只读候选计划，按组件给出建议配合与覆盖缺口；`unsupported` 如实列出，不硬配装饰面 |
| `apply_mate_plan(explicit_mates=None, plan_id=None, prune=False, stop_on_error=True, preserve_pose=True, atomic=False, save=False, ...)` | FR-07 | 接受 `plan_id`（来自只读计划）或 `explicit_mates`，并按计划的 `exclude_from_auto_mates` 拒绝例外件；逐条提交已审阅候选；`preserve_pose=True` 加配合前后比较位姿，超差则回滚该候选；`atomic=True` 则整批回滚；`save=True` 明确拒绝，必须另行 `save_assembly` |

同时 `rebuild(top_only=False)` 增加了 `pose_drift` 报告；`_component_face` 支持新的 `pid:<base64>` 面选择器，用于精确选中候选面（含子装配叶零件）。

## 2. 实测验证（副本 `D:\Desktop\朱雀_改装升高`）

| 项目 | 结果 |
|---|---|
| `list_components()` | 35 件，`fixed=1`（`框架组件-1`）、`floating=34`、全部 `resolved`、`problems=0` |
| `resolve_components("all")` | 35 件 `already_resolved`，`resolved=[]`，`failed=[]` |
| `set_component_fixed_state` | dry-run 与正式切换 `加高脚垫-2` fixed→float 均成功，`pose_delta_mm=0.0`；`only_if_current`、`exclude`、未知名称拒绝均通过 |
| `list_mates(detail="full", page_size=2)` | 36 条顶层配合；端点组件、持久引用 ID、平面法向/面积、实测距离/角度均正确（`距离13`=3 mm、`距离14`=45 mm） |
| `delete_mates(all_top_level, dry_run=False)` | 删除 36/36 条，剩余 0，`mate_errors_after=[]`，`drift.max_mm=0.0`，未保存 |
| `restore_deleted_mates(token)` | 36/36 条等价配合恢复成功，`failed=[]`，`pose_restore_failed=[]` |
| `rebuild(False)` | `rebuild_ok=true`，`mate_errors=[]`，最大位姿漂移 `2e-6°` |
| `get_constraint_status(anchor="框架组件-1")` | `anchor_only_fixed=true`，30 件 `underconstrained`、5 件 `fully_constrained`、`mate_errors=0`（与当前模型真实状态一致） |
| `query_mate_candidates(components=["加高脚垫-2","四角稳定件-6"])` | 找到 3 条 `coincident`（残差 0.0 mm，与两者现存 3 个重合配合一致）及 17 条 distance 候选 |
| 单元测试与回归 | `pytest -m "not solidworks"`：**458 passed**；新增集成测试 `tests/test_assembly_state.py` + `tests/test_mate_planner.py`：**12 passed**；原有 `tests/test_assembly.py`：**44 passed** |
| 2019 COM 类型库静态检查 | `session.py` 210 个方法 0 缺失/0 参数错误；`assembly_tools.py` 33 个 0/0；`mate_planner.py` 8 个 0/0 |

## 3. 已知边界与注意事项

1. **真实模型基线是 36 个配合，不是需求文档中的 24 个**：该副本当前为 36 个健康顶层配合（34 重合 + 2 距离），删除前务必重新 dry-run 确认。
2. **DOF 接口在 2019 上返回 Unavailable**：`GetRemainingDOFs()` 在类型库中存在，但本机实测返回 `swRemainingDofs_Unavailable (2)`；`remaining_dofs.available=false`，以 `GetConstrainedStatus()` 为可验证结论，不虚报自由度数值。
3. **候选查询的性能与精度**：本机同时打开 131 个文档，逐面 COM 调用较慢；默认跳过子装配内部面、`max_faces_per_component=16`、`time_budget_s=60`。对大型装配请使用 `components=[...]` 分批查询。重叠面积由世界包围盒在切平面上的投影保守估算（`overlap_approximate=true`），不是精确多边形求交；候选只是计划，必须人工审阅。
4. **回滚保真度**：SolidWorks 没有原生批量事务；`restore_deleted_mates` 重建等价配合并检查持久面引用与位姿，但恢复后的特征名称/树序可能与原文件不同。
5. **保存权**：所有写操作只改内存，默认 `dry_run=True` 或 `save=False`，`apply_mate_plan(save=True)` 直接拒绝；只有用户确认后才用 `save_assembly` 写入正式文件。
6. **工具热加载**：新增的 3 个规划工具需重启 MCP 服务进程后才会出现在 DSH 的工具列表中；本轮验证通过直接调用 `SolidWorksSession` 完成。

## 4. 建议下一步

1. 重启 MCP 服务以加载新增工具，先在副本上按 `components=[...]` 分批审阅候选计划，确认贴合/同轴/定向是否符合结构设计。
2. 对已确认的候选逐件 `apply_mate_plan(preserve_pose=True, atomic=False)`，并在每批后用 `get_constraint_status` 与 `rebuild` 复核；覆盖不到的件保持 `unsupported` 缺口，交人工定位或补配合。
3. 全部通过且经用户明确确认后，另存副本再写回正式 `.SLDASM`。
