# MCP 需求评审：顶层装配重建、固定状态与轻量化处理

- 评审日期：2026-12-24
- 评审对象：[MCP需求-顶层装配重建与固定状态管理.md](MCP需求-顶层装配重建与固定状态管理.md)
- 评审方式：源码静态检查 + 本机 SOLIDWORKS 2019 SP5 类型库检查 + 运行中模型只读查询。**没有修改源码、没有写入模型、没有保存文档。**
- 结论：**技术上能解决，但不能靠现状直接完成，也不是“一键自动把 32 件全部全约束”的现成功能。** 需要按 FR-01～FR-09 补齐工具，其中 FR-06/07/08 是真正的工程难点，必须先在副本上验证，并对自动规划覆盖不到的零件如实报告缺口。

## 1. 现有插件（0.22.0+sw2019.3）能做到什么、缺什么

源码核对（`src/solidworks_mcp/session.py`）：

| 能力 | 现状 | 与需求的差距 |
|---|---|---|
| 组件清单 | `list_components()` 返回名称/路径/配置/fixed/位姿/包围盒（6720 行起） | 无 state、无 floating、无 diagnostics；包围盒经 `_solid_parts()`，遇到 lightweight 直接抛错导致整个清单失败（6563–6574 行） |
| 轻量化 | 仅能识别 `GetSuppression2()` 状态 1/4 并报错 | 无 `resolve_components`，`rebuild()` 只调用 `ForceRebuild3`（5411 行） |
| 固定/浮动 | 仅 `insert_component(fixed=...)` 内部调用 `_fix_component` → `asm.FixComponent()`（6638 行） | 没有对已有组件设 fixed/float 的工具；`set_component_transform` 对固定件不改固定状态 |
| 配合清单 | `_mates()` 仅取顶层 MateGroup 的直接子特征；`_mate_entry` 给名称、类型、尺寸、错误（6723–6752 行） | 没有参与组件/成员路径/面引用/持久 ID/几何摘要/分页 |
| 删除配合 | 只能 `delete_mate(name)` 逐个删（6772 行） | 无批量、无 dry-run、无选择器、无保存点/回滚事务 |
| 新增配合 | `add_mate` 只支持平面 coincident/distance/parallel/perpendicular/angle 和圆柱 concentric，按方向选择器或 `#索引` 选面；失败会撤销本次并恢复位姿（7079–7184 行） | 无候选识别、无整机计划、无逐件检查点、无按持久面引用提交的批量入口 |
| 自由度/约束验收 | 无 | 无 `get_constraint_status`；`rebuild()` 只报告 `mate_errors`，且警告不算错误 |
| 名称匹配 | `_component_by_name` 会接受无后缀短名并做前缀匹配（6474–6505 行） | FR-02 要求精确 `Name2`，不能复用这套模糊匹配 |

结论：FR-01～FR-09 全部是**新增工作**，不是改几个参数；现有 `add_mate` 的几何自检、撤销本次配合和位姿恢复是很好的可复用基础。

## 2. SOLIDWORKS 2019 SP5 接口可行性（本机类型库实测）

直接读取 `D:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\sldworks.tlb`（v27）确认以下成员**在 2019 中真实存在**，不是拿新版 API 设想：

| 需求 | 2019 可用接口 | 评审意见 |
|---|---|---|
| FR-01 轻量化 | `IAssemblyDoc.ResolveAllLightWeightComponents(WarnUser: bool)`、`ResolveAllLightweight()`、`LightweightAllResolved()`、`GetLightWeightComponentCount()`；`IComponent2.GetSuppression2()`（0 压缩 / 1 轻量化 / 2 fully resolved / 3 resolved / 4 fully lightweight / 5 内部 ID 不匹配） | 可行。整体还原有直接 API；按名单只还原部分件需要逐个 `SetSuppression2` 或选择后处理，**必须实测确认不改变 fixed、位姿和配合**。`WarnUser=False` 仍要防超时/弹窗 |
| FR-02 固定/浮动 | `IAssemblyDoc.FixComponent()` / `UnfixComponent()`（作用于当前选择集）；`IComponent2.IsFixed()`；`Transform2` 可读写 | 可行。与现有 `_fix_component` 同路，补充精确名称、状态切换、位姿差报告即可。解浮后若配合欠约束会立刻漂移，只能如实报告/回滚，不能强行写位姿掩盖 |
| FR-03 配合明细 | `IMate2.GetMateEntityCount()` / `MateEntity(i)`；`IMateEntity2.Reference`、`.ReferenceComponent`、`.ReferenceType`、`.EntityParams`；`IModelDocExtension.GetPersistReference3()` | 可行。能取两端组件与实体，再用现有 `_face_entry`/`_cylinder_entry` 生成几何摘要。`EntityParams` 的坐标系与不同 SW 版本差异、子装配成员的 `ReferenceComponent` 路径需用当前模型实测 |
| FR-04 批量删除 | 配合是特征：`Select2` + `DeleteSelection2`；`_mates()` 只遍历顶层 MateGroup 子特征可避免误删子装配内部配合 | 可行，但没有原生事务/批量 API。原子性要用“内存保存点 + 失败后重加等价配合”实现，**恢复后的等价配合名称/树序可能不同**；建议保存点同时记录名称映射，验收以约束等价而非同名 |
| FR-05 候选几何 | `IFace2.GetSurface/GetArea/GetBox/Normal`、`ISurface.CylinderParams`、`IBody2.GetFaces/GetExtremePoint`、`IFace2.GetTessTriangles` 等 | 可行但工作量大：世界坐标变换、平面多边形投影求重叠面积、圆柱有效长度、内外圆柱判断都要自己算；大装配需过滤与分页，否则性能/上下文都不可接受 |
| FR-06 候选推理/计划 | 纯 Python 几何算法，无 API 阻塞 | 候选生成（法向反向+间隙≈0+投影重叠；同轴同半径；方向/距离）可实现。**真正的难点是“给每个件选出一组既充分又不冲突的配合”**：单个 coincident 只去掉部分自由度，多数件需多配合；哪些接触面是结构面、哪些是装饰面程序无法可靠判断。计划器必须能输出 `underconstrained`/`unsupported`/冲突，并保留人工审阅，不能承诺 32 件全覆盖 |
| FR-07 批量提交 | `IAssemblyDoc.AddMate5(...)`（现有 `add_mate` 已用）；`IFeature.GetErrorCode2` 判错 | 可行。在现有单配合自检/回滚上扩展：逐件检查点、每件提交后比较全部受影响件位姿（≤0.01 mm/0.01°）、过定义/冲突回滚该件。默认内存修改不保存，可做到 |
| FR-08 约束验收 | `IComponent2.GetConstrainedStatus()`：返回 `swConstrainedStatus_e`（1 未知 / 2 欠约束 / 3 全约束 / 4 过约束 / 5 无解 / 6 无效解 / 7 自动求解关闭）；`IComponent2.GetRemainingDOFs(12 个 out 参数)`：返回 `swRemainingDofs_e`（0 受限 / 1 不受限 / 2 不可用 / 3 失败 / 4 根组件）并给出各方向状态/向量；`IComponent2.GetMates()` | **这是本次评审最重要的新发现：2019 类型库确实有直接的自由度/约束状态接口，不必只靠小扰动试探。** 但返回语义（各方向向量含义、欠约束时返回成功还是 `Unavailable/Failed`、对子装配顶层实例是否可用）必须用当前模型做只读实测校准，不能仅凭类型库就写成“必得数值”。若不可用再退回扰动试探，并标注不可量得 |
| FR-09 审计/回滚 | Python 侧 JSON 审计；快照 = 位姿 + 固定状态 + 配合定义（类型/实体持久引用/尺寸/反转）。无 SolidWorks 原生跨调用事务 | 可行。进程内回滚可做；跨会话“序列化保存/重放”受持久引用稳定性和文件重开影响，重放失败要显式报错，不能保证与原文件字节级一致 |

## 3. 运行中模型的只读核对（评审时实测）

调用现有 MCP 的 `get_status`、`list_components`（均只读）：

- 版本 `0.22.0+sw2019.3`，SOLIDWORKS `27.5.0` / 2019 SP5，活动文档 `朱雀改装升高.SLDASM`，配置 `默认`。
- `list_components` **本次成功返回**：35 个顶层组件，`框架组件-1` 为唯一 `fixed=true`，其余 34 个 `fixed=false`；所有条目都有包围盒（本次没有轻量化报错）。两个例外件位置与需求文档一致：
  - `电源卡扣-1` ≈ (-154.5183, 105.4752, -225.1183) mm
  - `线槽卡扣-1` ≈ (-146.7604, 161.2077, -235.1033) mm
- **但配合现状与需求文档不一致**：本次返回 **36 个顶层配合**（34 个 `MateCoincident` + 2 个距离配合：`距离13`=3.0 mm、`距离14`=45.0 mm；后 10 个重合为 116、119～123、125～128），不是文档里的“剩余 24 个健康重合”。且模型 `modified=true`（有未保存修改）。
- 结论：①轻量化失败是**状态相关**的（当前已 resolved），不能因为现在成功就不做 FR-01 容错；②需求文档第 2.2/6 节的“24 个”基线**已过期**，正式删除前必须重新 dry-run 取实时清单，由用户确认这 36 个是否全部属于“旧顶层配合、全部清除”。不要按文档写死名称或数量。

## 4. 可行性与风险总评

| 项 | 判断 |
|---|---|
| FR-01 轻量化容错 + 解析 | 可行，优先级最高、风险低 |
| FR-02 固定/浮动 | 可行，风险低；注意精确名称与解浮漂移报告 |
| FR-03 配合结构化清单 | 可行，风险低～中；需真机校准实体解析 |
| FR-04 批量删除 + 回滚 | 可行，风险中；回滚是“等价恢复”，不是原生事务 |
| FR-05 世界坐标候选查询 | 可行，工作量大（几何计算 + 性能） |
| FR-06 候选推理与计划 | 候选推理可行；**全自动使 32 件全部充分约束不保证**，必须人工审阅并允许报告缺口 |
| FR-07 保位批量提交 | 可行，风险中高；依赖 FR-05/06 的引用质量与逐件回滚测试 |
| FR-08 自由度/约束验收 | 接口存在，风险中；需真机确认 `GetRemainingDOFs`/`GetConstrainedStatus` 语义后采用 |
| FR-09 审计/快照 | 可行；跨会话重放有边界 |
| 验收 AT-08“32 件全部 not underdefined” | **不是工具能单方面保证的**。若候选计划显示某件没有足够/可靠的结构接触面，正确行为是如实列缺口交人工补约束或确认设计；用锁死/任意基准面距离等“凑自由度”的做法违反需求第 1.3/8 节“不做假约束”的本意 |

另一个必须由用户确认的点：`Z轴组件-1`、`热床组件-1`、`CoreXY组件-1`、`挤出机组件-1` 等顶层子装配在真实机构中有可动部件（本需求只冻结顶层实例、不递归内部）。把它们在当前位置做到“完全约束”等于把顶层运动副也锁死；这与“静态定位”目标一致，但会改变后续手动拖动行为，建议规划确认阶段明确告知。

## 5. 建议实施顺序（本次未执行）

1. **P0-只读基础**：FR-01 容错字段 + `resolve_components`；FR-03 `list_mates(summary/full)`；FR-08 `get_constraint_status`（只读部分先用 2019 接口实测，记录每个顶层件的 fixed/约束状态/DOF/当前配合数）。先在副本上验证不改变模型。
2. **P0-状态与清理**：FR-02 `set_component_fixed_state`（dry_run 默认、精确 Name2、位姿前后对比）；FR-04 `delete_mates`（all_top_level 选择器、内存快照、失败重加等价配合）。仅在副本验证。
3. **P1-几何与计划**：FR-05 世界坐标候选（平面贴合/同轴/平行垂直/距离）、FR-06 计划器（candidate + suggested + 覆盖缺口 + unsupported），只读输出给人工审阅。
4. **P0/P1-提交与验收**：FR-07 逐件保位提交（检查点、过定义回滚、默认不保存）；FR-08 重建后核验；FR-09 审计 JSON；端到端脚本只跑副本。
5. 全部通过、用户明确确认后才讨论保存到正式 `.SLDASM`。

## 6. 需要用户先决定的事项

1. 是否按上述顺序开始改代码（建议先做第 1、2 步，风险最小且直接解除当前阻塞）？
2. 当前实时 36 个配合是否全部视为待清除的旧配合（以重新 dry-run 结果为准）？
3. 顶层子装配在当前位置被完全锁定是否可以接受？
4. 自动规划覆盖不到的件，是列为缺口由人工处理，还是放宽某类件的约束要求（不能虚报全约束）？
