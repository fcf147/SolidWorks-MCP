# MCP 实战经验：SolidWorks 2019 SP5 + FeatureWorks 批量特征识别

> 本文记录 2026-12-21～23 在 `@local/solidworks-mcp-2019`（服务端 `0.22.0+sw2019.3`、SOLIDWORKS Premium 2019 SP5 中文界面）上的真实使用经验。
> 实战对象是“朱雀 V1.0 3D 打印机”Parasolid 装配体：导入后 12 个顶层零部件，保存展开为 105 个零件、21 个装配体；随后对 105 个零件逐个做 FeatureWorks 自动识别，用户再对自动识别不理想的部分做人工特征识别、重建、拆分，最终完成复核。
> 工具参数与实现细节以仓库 [README.zh-CN.md](../README.zh-CN.md) 和 [SW2019.md](SW2019.md) 为准；本文侧重“怎么把一批零件安全跑完、怎么判断结果能不能信”。

---

## 1. 先看结论：10 条最有用的经验

1. **备份必须在第一次识别之前做，并且保留到用户验收之后。** FeatureWorks 会改特征树；`save_part` 直接覆盖原文件。实战中先把 126 个原生文件完整备份，再用 SHA-256 验证“恰好 95 个变化、10 个未变”。
2. **结构件先用核心三组，回转件按需加组。** 大多数板件/支架/盖板用 `["extrudes","holes","fillets_chamfers"]` 就够；螺钉、轴、轴承、螺母、喷嘴等用 `["extrudes","volume","revolves","holes","fillets_chamfers","ribs"]` 往往能多识别“旋转1”等基体。
3. **每次识别后必须看体积，但不要只看布尔值。** `volume_preserved=true` 不等于零误差；实战中判为 `true` 的保存项最大到 **+0.441%**，判为 `false` 的是 **−0.638%**。建议自己再算 `abs(after-before)/before`，超过约 0.25%～0.3% 就列为重点复核。
4. **`allow_failed` 能救回“已识别但创建返回 False”的零件，但必须检查失败特征。** 实战中 `36圆形步进电机` 第一次 `created=false,pending=true`，关闭不保存重新打开后加 `creation_options=["allow_failed"]` 成功。复杂件 `挤出机_02` 的返回里也有重建后断链的 `圆角5`、`倒角1`、`倒角3`（`error.code=51`），逐个删除后 `rebuild_ok` 才变回 `true`。
5. **MCP 超时不等于 SolidWorks 识别失败。** 复杂零件识别可能超过 MCP 单次请求时限；这时 SolidWorks 往往还在后台算。**不要立刻重发同一个调用**，先等待并确认进程恢复响应，再查 `list_features`、`get_mass_properties` 和磁盘修改时间，判断应该保存还是丢弃。
6. **分特征组识别能减小单次压力，但不保证更准确。** `挤出机_02` 上只识别 `extrudes` 报出 28 个特征但体积从 7142.0 涨到 7871.99 mm³（`volume_preserved=false`）；只识别 `holes` 体积变成 923.51 mm³，也无效。最终保留了不含拉伸组的部分结果并通过体积比对。**任何分组结果都要独立校验，无效就丢弃。**
7. **复杂回转/自由曲面/齿轮/弹簧/同步带/多实体零件是自动识别失败高发区。** 本次自动识别完全无结果的典型：50 齿齿轮、热床弹簧、同步带、多体 XY 连接件、有机形状的 5015 风道；这些最终靠人工特征识别、重建或拆分解决。
8. **部分转化是正常结果，不一定算失败。** 很多件会留下 BaseBody 仅识别出孔/圆角/倒角；复杂件 `挤出机_02` 首次自动只拿到少量特征，人工重建为完全原生。是否接受残留 BaseBody，应由用户按用途决定。
9. **FeatureWorks 崩溃/异常后，仅重新打开零件不够，通常要重启整个 SolidWorks。** 本次遇到 `-2147417851 服务器出现意外情况` 后，后续所有零件都失败；关闭文档重开仍失败。退出 SolidWorks 重新启动，MCP 自动重连，原报错的两个零件立刻识别成功。
10. **MCP 看到的不一定是用户面前那个 SolidWorks 实例。** 实战中出现过两个 `SLDWORKS.exe`：一个用户 GUI，一个 MCP 的独立实例。`get_status/list_documents` 可能返回空，但用户窗口里明明有装配体；MCP 对锁定的文件可能以只读打开，大模型读取可能长时间无响应。要结合进程、窗口、锁文件和磁盘时间综合判断。

---

## 2. 推荐工作流（可直接照做）

### 2.1 导入和原生保存

```text
get_status()
# connected / release=SOLIDWORKS 2019 SP5 / supported=true

open_part("D:/.../模型.x_t")
# 若该文件实际是装配体，会明确报错：
# "holds an assembly, not a part: open it with open_assembly."

open_assembly("D:/.../模型.x_t", allow_large=true)
# 返回 imported=true、components=12；标题变成 .sldasm 但 PathName 仍是 .x_t

save_assembly("D:/.../输出目录/主装配体.sldasm")
```

经验：

- `.x_t` 可能是装配体而不是单个零件；直接按工具报错提示切换 `open_assembly`。
- 保存装配体后目录里会同时出现主装配体和所有子装配 `.sldasm`、零件 `.sldprt`。不要只看 `list_documents` 的顶层文档数（当时只看到 23 个文档，磁盘实际有 126 个原生文件）。
- `save_part` / `save_assembly` 报存成功后再用文件大小、修改时间和后续 `open_*` 验证。
- 2026-12-22 的用户工作阶段还出现过大小写 `.SLDPRT` 文件，Windows 下 SolidWorks 正常打开；跨平台脚本应统一大小写不敏感匹配。

### 2.2 做不可逆操作前的备份

```powershell
$src = 'D:\Desktop\solidworks-auto\3D打印机_朱雀 V1.0'
$dst = 'D:\Desktop\solidworks-auto\_备份_特征识别前_原始原生文件'
New-Item -ItemType Directory -Path $dst | Out-Null
Get-ChildItem -LiteralPath $src -File |
  Where-Object { $_.Name -notlike '~$*' } |
  Copy-Item -Destination $dst
```

- 实战备份 126 个文件、共 14,083,731 字节。备份目录放在项目外，避免 SolidWorks 把它当关联引用。
- 完成后按文件逐一比较 SHA-256，并统计修改数量。识别完成后“变化文件数应等于成功保存数”。
- 用户后来删除了备份，所以最终阶段只能依据历史日志与 MCP 读取结果复核，无法再做原始几何对比。**若要长期对照，最好保留只读基线或纳入版本管理。**
- `~$xxx.sldprt` 是 SolidWorks 的临时锁定文件（本次均为 7 字节），不是损坏模型。关闭对应文档后会自动消失；不要把它们复制进备份或提交到仓库。

### 2.3 第一次打开时可能弹出的 FeatureWorks 向导

当时重新打开已保存的原生零件时，SolidWorks 弹出了 “FeatureWorks / 您想进行特征识别吗？”。直接点击进入交互向导会阻塞 MCP 的自动调用，导致工具调用 `aborted`。

处理（桌面有 CUA 工具时）：

1. `cua.getCapabilities()` 确认桌面未锁、可操作。
2. `cua.listApps()` → `cua.getApp(<SLDWORKS id>)` → `getWindows()` 定位标题为 `FeatureWorks` 的对话框。
3. 读取对话框可访问性树，勾选 “请不要再问(D)”，再点 “否(N)” 关闭，让文档正常打开、由 MCP 后续调用自动识别。
4. 实战中勾过一次后，后续 `open_part` 不再弹窗。

> 该对话框是本地 SolidWorks 的界面行为，不同版本/设置可能不同。若没有桌面工具，需先由用户关闭弹窗并勾选不再询问。

### 2.4 单件自动识别调用模板

结构件/板件（核心三组）：

```json
recognize_features({
  "options": ["extrudes", "holes", "fillets_chamfers"],
  "create": true,
  "creation_options": ["allow_failed"]
})
```

回转件/紧固件（按需扩展）：

```json
recognize_features({
  "options": ["extrudes", "volume", "revolves", "holes", "fillets_chamfers", "ribs"],
  "create": true,
  "creation_options": ["allow_failed"]
})
```

说明：

- 文档里也常把六组称为 `options="all"`；2019 的 `options="all"` 实际还含钣金组（base_flange、sketched_bend、auto_edge_flange、auto_hem_flange 等）。普通零件用六组显式列表即可，无需钣金组。
- `creation_options=["allow_failed"]` 与 `advanced_options` 不同：前者对应 `CreateFeatures` 的 `allow-failed` 掩码，实测最有用；`add_constraints`、`wizard_holes`、`skip_body_check` 等按需再试，工具结果里的 `settings` 会记录真实生效情况。
- 保持默认 `create=true`（识别后立即创建）。`create=false` 是给分步调试用的；中间态残留比多等几秒更麻烦。

### 2.5 每件保存前的四道检查

1. **识别返回**：`ok:true`、`created:true`、`pending:false`。`recognized=0` 或 `ok:false` → 不保存，看错误类型。
2. **体积**：`volume_preserved` 必须为 `true`；同时人工计算相对偏差。`false` 一律不保存，`close_part` 不保存即回退到磁盘原版。
3. **特征树**：`list_features()` 检查每个特征是否有 `error` 字段；重点看 `broken: a face or edge it used is gone`（2019 code 51）。再用 `list_bodies()` 看实体数量、体积、包围盒是否符合预期。
4. **保存与复读**：`save_part` → 检查返回的字节数 → `get_status` 或 `list_documents` 确认当前文档 `modified=false` → `close_part` 释放内存。必要时 `get_mass_properties` 复测，或重新 `open_part` 确认能正常打开。

---

## 3. 本次 105 个零件的真实数据（便于校准预期）

### 3.1 自动阶段总览

| 指标 | 数值 |
|---|---:|
| 零件总数 | 105 |
| `recognize_features` 成功创建并保存 | 95 |
| 自动识别 0 特征，保持原始 | 9 |
| 识别结果 `volume_preserved=false`，主动回退 | 1 |
| 保存文件识别的几何特征数合计（`recognized`） | 631 |
| 保存文件 `feature_count` 合计（含 BaseBody、草图、基准面等） | 1,076 |
| 返回了尺寸数的记录合计（`dimension_count`） | 691（4 个超时件 + 1 个部分件未返回） |

注意：`recognized` 才是大概的几何特征数；`feature_count` 是特征树条目数，包含 `ProfileFeature`（草图）、`RefPlane` 等辅助项。不要把 `feature_count` 当“识别出的实体特征数”汇报。

### 3.2 哪些件适合纯核心三组，哪些需要扩展

| 零件类型 | 代表件 | 推荐选项 | 实际效果 |
|---|---|---|---|
| 板件、支架、盖板、安装座 | 过线槽_前、DC母头安装座、热床支架 | 核心三组 | 前者 10 个特征，后者 21 个特征，体积精确或几乎精确 |
| 型材、薄板、简单块 | 欧标1515型材 X/Y、PEI板、软磁贴 | 核心三组即可 | 1 个基础“凸台-拉伸”就是全部或大部分 |
| 螺钉、销、轴、轴承、隔离柱、热熔螺母 | 内六角平圆头螺钉系列、圆柱销、轴承、四氟管 | 扩展六组 | 常见为“旋转1 + 拉伸凸台/切除 + 圆角/倒角”；只核心组常漏掉回转基体 |
| 回转体但短/特殊 | 内六角平圆头螺钉M3×6、M4×8 | 核心三组反而更好 | 短螺钉用扩展六组时体积 69.859→58.376（`false`）；核心三组 69.859→69.859，识别 4 项另加圆角/倒角 |
| 中等复杂注塑/打印件 | 4020风道_朱雀、红米手机外壳、线路盖板、热床支架 | 核心三组 | 能抓到多数拉伸、孔、圆角，但有近似偏差；红米手机外壳 +0.441% 需复核 |
| 齿轮、弹簧、同步带、复杂多体 | 50齿_齿轮、热床弹簧、同步带、XY连接件 | 自动均 0 | 需人工 FeatureWorks、手工重建或拆分后再处理 |

### 3.3 识别数量较高的案例

| 零件 | 选项 | 结果 |
|---|---|---:|
| 料架NEW | 核心三组（超时后完成） | 31 个几何特征，44 条树记录 |
| 同步带卡齿 | 核心三组（约 3 分钟） | 29 个几何特征，56 条记录（大量凸台/切除拉伸） |
| 挤出机_01 | 扩展六组（超时后完成） | 27 个几何特征，40 条记录（含旋转、旋转切除、12 个孔） |
| DC母头安装座 | 核心三组 | 21 个几何特征，39 条记录，28 个尺寸 |
| 4020风道_朱雀 | 核心三组 | 20 个几何特征，25 条记录，含多个圆角/倒角 |
| 散热翅片_拓竹 | 核心三组 | 17 个几何特征，32 条记录 |
| 挤出机_02（自动部分结果） | 扩展但不含拉伸组 | 15 个几何特征，19 条记录，体积 +9.064 mm³（+0.127%） |

极简零件也很常见：光轴、轴销、轴承、热熔螺母、四氟管等只有 1 个“旋转1”或“凸台-拉伸1”，`recognized=1`、`feature_count=2~3`，这是正常结果而非失败。

---

## 4. 超时、卡顿与复杂模型

### 4.1 MCP 超时背后的真实行为

实战中多次出现 `MCP tool "recognize_features" failed: REQUEST_TIMEOUT: Request timed out`（以及识别期间 `get_status` 也超时）。观察到的规律：

- 超时后 SolidWorks 进程 CPU 仍上涨、窗口标题带 `*` 表示文档已修改，说明识别仍在进行，不是失败。
- 通常再等 20 秒～3 分钟（复杂件如 076 同步带卡齿约 3 分钟）进程恢复 `Responding=True`。随后 `get_status`、`list_features`、`get_mass_properties` 可恢复响应，结果已经在文档里。
- **超时后先观察，不要重发。** 重发可能叠加一次识别，导致真正卡死或状态错乱。
- 恢复后可能丢失 `recognize_features` 的结构化返回（`volume_preserved`、`dimension_count` 等），需要自己重建验证数据：
  - `get_mass_properties()` 得重建后体积；
  - `list_features()` 统计/检查错误；
  - 原始体积通过备份原件在另一个时间点打开后读取，或由之前返回记录得到；
  - 自行计算 `diff=after-before`、`relative=diff/before*100%`。
- 这种情况下保存前要格外确认：文档可正常响应、特征树无错误、体积相对原备份偏差可接受。

实战四个“超时后完成并验证保存”的零件：

| 零件 | 选项 | 超时后核验结果 |
|---|---|---:|
| 挤出机_01 | 扩展六组 | 27 个几何特征，40 条树记录；对比备份原件 −11.194 mm³（−0.080%） |
| 料架NEW | 核心三组 | 31 个几何特征，44 条记录；对比备份原件 +1.851 mm³（+0.007%） |
| 同步带卡齿 | 核心三组 | 29 个几何特征，56 条记录；对比备份原件 +0.000973 mm³，几乎精确 |
| BMG送料齿轮 | 核心三组 | 3 个几何特征（孔、倒角、圆角），体积 −0.0797 mm³（−0.018%） |

恢复后如何统计超时件：`list_features` 中 `BaseBody/RefPlane/ProfileFeature` 不是新建几何；`Extrusion/ICE`、`HoleWzd`、`Fillet/VarFillet`、`Chamfer`、`Revolution/RevCut` 等计入。以上数量是根据特征树类型计数得到的折算值，和正常返回的 `recognized` 口径一致。

### 4.2 “一次只识别一种特征”值不值得？

`options` 确实可以只传一组，如 `["extrudes"]`、`["holes"]`、`["revolves"]`、`["fillets_chamfers"]`。对简单零件或只缺个别特征的零件可减少工作量；但在复杂的 `挤出机_02` 上实测：

| 调用 | 返回 | 体积结果 |
|---|---|---:|
| 核心三组 + `allow_failed` | `ok:true`，部分成功 | 质量下降 / 留下多个失败特征；整体 ~7151，近原件但特征残缺 |
| 扩展六组 | `ok:true`，但含 3 个断链失败特征 | 7151.063 vs 原 7141.999，+0.127% |
| 仅 `["extrudes"]` | `recognized:28, created:true` | 7871.993，`volume_preserved:false`，差 +729.994（+10.2%） |
| 仅 `["holes"]` + `allow_failed` | `recognized:4, created:true` | 923.506，`volume_preserved:false`，差 −6218.493（−87.1%） |
| `["volume","revolves","holes","fillets_chamfers"]` | 超时后完成，15 个有效几何 | 7151.063 vs 原 7141.999，+0.127%，最终删 3 个断链特征后保存 |

结论：

- 分步适合**降低单次计算量、排查哪组不稳定、定位问题特征**；不应当默认“分得越细越准”。
- 若拆成单组，必须有独立体积基线和回滚原版；一旦 `volume_preserved=false` 就不要合并保存。
- 对复杂件，更实用的策略是：先小范围试，记录哪些组导致体积异常；最终选用能保持体积的部分组合，其余留 BaseBody 或转人工。
- 单独 `holes` 只得到 4 个锥形沉头孔，远少于多组一起识别出的 7 个孔；FeatureWorks 各组之间存在上下文依赖，拆组会改变识别结果。

### 4.3 中间态/失败特征处理

- `ok:false, created:false, pending:true`（例如“识别出 5 个但 CreateFeatures 返回 False”）：零件留在 FeatureWorks 中间态。正确做法是 `close_part` 不保存 → 重新 `open_part` 原文件 → 再试（可加 `allow_failed`），不要在同一中间态上盲目重调。
- `allow_failed` 不是“自动修复”。它只是让能创建的特征先创建；必须 `list_features` 检查 `error`。实战删除 `挤出机_02` 的 `圆角5`、`倒角1`、`倒角3` 时：
  - 删除第一个后 `rebuild_ok:false`（其余失败特征仍在）；
  - 删除第二个后仍 `false`；
  - 删除最后一个后 `rebuild_ok:true`，体积与删除前完全一致。
- 删除后再保存，最终树 `count=19` 无 `error` 字段。若不检查直接保存，会得到带失败特征的树。

---

## 5. 体积校验：比 `volume_preserved` 更细一层

实战保存的 95 件全部返回 `volume_preserved=true`，但偏差分布值得警惕：

| 零件 | 体积差 mm³ | 相对变化 | 后续结论 |
|---|---:|---:|---|
| 红米手机外壳 | +103.146667 | +0.441% | 自动保存；建议复核关键配合 |
| 直线轴承支架 | −162.439589 | −0.400% | 自动保存；偏差较大 |
| 4020风道_朱雀 | −25.608528 | −0.296% | 自动保存；接近阈值 |
| 过线槽_上 | +38.978646 | +0.278% | 自动保存 |
| 线路盖板 | +10.358321 | +0.175% | 仅识别出孔/圆角/倒角的部分结果 |
| 挤出机_02（最终部分结果） | +9.063684 | +0.127% | 自动部分结果，人工后来重建 |
| 过线槽_前 | +6.832073 | +0.116% | 正常 |
| 热端线束盖板（被拒） | −38.747454 | −0.638% | `volume_preserved=false`，自动阶段回退；用户后来人工保存同一近似，认为装饰件可接受 |

其它保存件偏差均小于 0.1%，大量为精确 0。经验：

- `volume_preserved` 是工具给的布尔门槛，不等价于“与原几何完全一致”；从实际分布看门槛大约在 0.5% 量级。**必须自己算相对偏差并记入日志。**
- 同一重建体积可能被不同路径得到：热端线束盖板人工保存后的体积 **6031.478490 mm³** 与我们自动识别被拒的体积完全一致，说明那套原生重建方案本身就会丢掉约 38.75 mm³；是否接受是工程判断（装饰件可接受，配合面不可）。
- 体积守恒也可能掩盖局部形状差异（例如圆角/倒角近似造成体积抵消），关键配合件建议再抽查包围盒、质心、关键面/孔，必要时用对比截图或原始 CAD 重叠检查。
- 体积几乎相等但包围盒轻微变化也要记录：BMG送料齿轮重建前后 bbox 细节有 0.003 mm 级变化，体积差 −0.018%，可接受但值得知道。

---

## 6. 自动识别的局限：何时别再硬跑 MCP

结合实战和手册，FeatureWorks 自动识别比较擅长的：规则拉伸体、带明显平面/圆柱面的机加工件、常见螺钉/轴/轴承/法兰类回转体、适度复杂的注塑结构件。

自动识别容易失败或只能部分的：

- **齿轮/齿形同步轮**：复杂齿廓曲线，`extrudes/holes/fillets_chamfers` 甚至 `all` 都返回 0；人工 FeatureWorks 抓到的是旋转基体+若干拉伸、2 个实体。
- **螺旋弹簧**：扫描+螺旋线，自动 0；用户最终从头用螺旋线/扫描重建。
- **同步带**：复杂环形/多体，自动 0；用户人工识别为两个拉伸实体。
- **有机自由曲面风道**（5015辅助散热风道）：自动 0；人工后来保存为 171 条记录、大量拉伸/切除/圆角/倒角，但仍剩 1 个 `输入3` BaseBody。
- **多实体单文件**：XY电机支架、XY惰轮支架、XY连接件自动 0。用户把它们按零件拆成左右件（以及一个盖板的两个实例），拆分件仍是 BaseBody，未做识别。多实体零件往往应先拆分或逐实体识别，不要期待自动一次搞定。
- **复杂装饰/手机外壳**：能识别大量特征但体积偏差偏大，可能需要人工校正。

因此建议对批量任务设置止损规则：

- 同一零件核心三组 + 扩展六组均返回 0 → 标记 `not_recognized`，保留原件，不到处尝试 `all`/变体浪费时间；转人工或交互识别。
- 返回 `ok:true` 但体积 `false` → 不保存，记原因后尝试备选组或人工。
- 允许部分结果：如果零件价值主要在孔位/倒角等局部特征，拥有少量原生特征+BaseBody 也可能有用；但报告里必须写清“部分识别”。
- `recognized`/`feature_count` 高不等于质量好，始终与体积、错误特征、实体数量一起看。

关于交互识别：仓库 [SW2019.md](SW2019.md) 已验证 `Fillet`、`Chamfer`、`HoleWzd`、`Boss`；调用前先 `list_faces()`，一次指定一个或一组面索引。自动化批量中本轮几乎全部用自动识别，人工后续也主要用 SolidWorks GUI 完成；若要在 MCP 内补漏，可先处理简单局部圆角/倒角/孔，复杂轮廓仍可能不如手工建模。

---

## 7. 环境与进程排障

### 7.1 FeatureWorks 异常后重启整个 SolidWorks

本次识别到 `热床加强筋_右` 时，`recognize_features` 返回：

```text
FeatureWorks could not run automatic recognition:
(-2147417851, '服务器出现意外情况。', ...)
```

随后 `热床加强筋_左`、`热床线束固定块` 甚至备份里的简单风扇件也全部同一错误；关闭重开当前零件无效。处理：

1. 关闭当前文档（不保存任何中间错误状态），确认没有自己的改动未保存。
2. 通过 CUA 对主窗口执行 `Window.Close`，确认 SLDWORKS 进程消失；必要时由用户确认/保存其手动打开的工作。
3. `cua.getApp("C:\\Program Files\\SOLIDWORKS Corp\\SOLIDWORKS\\SLDWORKS.exe")` 重新启动，等进程出现且可访问性树可读。
4. MCP 服务端会自动重连新实例；`get_status` 返回 `connected:true`。
5. 重新对之前报错的件执行识别：`热床加强筋_右/左` 各得到 8 个几何特征、12 条记录、体积偏差仅 +0.000468/+0.00025 mm³，正常保存。

经验：异常是 FeatureWorks 引擎级的，不是单个零件坏，也不是 MCP 服务挂了。重启 SOLIDWORKS 比反复重试更快。

### 7.2 CUA 观测 SolidWorks 的注意点

- `cua.getCapabilities()` → 确认 `sessionLocked:false`、`systemInput:true` 等；后台窗口操作优先，尽量不抢占用户焦点。
- 读取界面优先 `getAccessibilityTree`/`invoke`；截图只作辅助。SolidWorks 忙或窗口尺寸变化时会报 `WINDOW_CHANGED`，稍等重试，不要当作识别失败。
- 桌面自动化进程本身可能报 `NATIVE_CLEANUP: Windows pipe ended...` 或 `APP_ACCESS_REQUIRED`，重新 `getCapabilities/listApps/getApp` 建立句柄通常能恢复。
- 关闭 SolidWorks 前确保你正在关的是哪个实例；不要误关用户正在操作的实例。优先用 CUA 观察，不用 shell 合成输入去控制 GUI。读取文件和进程信息可以用普通文件工具/PowerShell；CUA 的 Node REPL 中可用 `child_process.execFileSync('powershell.exe',...)` 做只读进程检查。

### 7.3 多实例、只读打开、缓存/权限

- 实战中出现过：`Get-Process SLDWORKS` 有两个 PID；CUA 同时看到用户主装配体窗口和 MCP 的隐藏/空白窗口；MCP `get_status.active_document=null`、`list_documents=[]`，而用户明明打开着模型。此时 MCP `open_part` 可能在新实例里以只读方式打开，锁文件仍属于用户实例。
- 有一次 MCP 打开 9.2 MB、171 个特征的 5015 风道后，`get_bounding_box` 很快返回，但 `get_mass_properties`、`list_bodies` 等超时，随后 MCP 长时间无响应；用户建议重启软件，CUA 启动新 SolidWorks 后同一文件全部正常读出。大件首次载入/缓存/权限确有影响。
- 判据：用 `Get-Process SLDWORKS | Select Id,Responding,CPU,WorkingSet64,MainWindowTitle` 查看是否仍有多个 PID、窗口标题属于谁；超时后不要连续堆叠 `get_mass_properties/list_bodies/list_features`，否则 MCP COM 队列可能都卡住。先等恢复响应或重启为单一实例再读。
- 只读复核不会改模型：读取 `list_features/list_bodies/get_mass_properties` 后 `close_part` 即可；用户已打开的文档/未保存内容不在磁盘复核范围内，报告中要明确这一点。

---

## 8. 实战日志和报告怎么写

建议每件至少记以下字段（本次 CSV 列名可直接复用）：

```text
index,name,status,options,recognized,feature_count,dimension_count,
volume_diff_mm3,volume_diff_percent,volume_preserved
```

状态建议枚举：

- `saved`：正常识别、校验、保存。
- `saved_after_timeout`：MCP 超时但后台完成，事后经特征树/体积校验保存。
- `saved_partial`：只识别了部分特征，基体保留。
- `not_recognized`：自动返回 0，文件未改。
- `rolled_back_volume_not_preserved`：结果体积不守，关闭不保存。
- `saved_after_FW_restart`：FeatureWorks 引擎异常，重启后成功。

报告经验：

- 明确区分**自动阶段数据**和**人工后续修改**。人工修正后旧日志过时，但不要直接覆盖历史；另写“人工处理复核/最终记录”，并在旧报告顶部标注被取代。
- 人工复核不能只看用户说“搞定了”：本次用 MCP 逐个读取发现过保存错位置（5015 文件大小/时间未变）、仍有 BaseBody 残留（送料齿轮 `输入4`、5015 `输入3`）、体积恰好等于自动阶段被拒近似值（热端线束盖板）、左右件体积差 40.5%（用户确认设计如此）等；澄清后更新结论为无遗留。**事实与工程接受度分开记。**
- 报告里用相对体积差排序异常项；保存的零件太多时可用脚本从 CSV 汇总数量、总识别数、异常清单。
- 特征名本地化：中文界面会叫 `凸台-拉伸1`、`切除-拉伸1`、`圆角1`、`倒角1`、`Ø3.3 (3.3) 直径孔1` 等；代码用返回名称，不要硬编码英文名。特征类型字段 `Extrusion`、`ICE`、`HoleWzd`、`Fillet`、`Chamfer`、`Revolution`、`RevCut`、`VarFillet`、`ProfileFeature`、`RefPlane`、`BaseBody` 等更适合分类统计。
- 没有 `error` 字段不代表草图完全定义：FeatureWorks 生成的草图很多是 `under defined`，`list_features.under_defined_sketches` 会列出。静态几何、质量属性可用；若要做后续参数化修改，应补约束或接受其局限。
- 对用户手工重建/修正过的零件，记录其真实特征状态：例如 `热床弹簧` 无 BaseBody 但有一个欠定义草图；`挤出机_02` 104 条记录、无 BaseBody、无欠定义草图，但体积比原导入体大 4.18%（包围盒相同）——是否合理由用户判断。MCP 工具是事实采集器，不是工程验收替身。

---

## 9. 一页检查清单

**开始前**

- [ ] `get_status`：connected/release/supported 正常。
- [ ] 备份全目录原生文件 + 保留原始 `.x_t`，不要动 `~$` 锁文件之外的任何原件。
- [ ] 确认 SolidWorks 实例：只有一个、窗口/文档和你以为的一致。
- [ ] 知道当前每个件是否为原导入 BaseBody；若不是，先判断是继续识别还是已完成。

**每件识别**

- [ ] 选核心三组或扩展六组；回转件优先扩展，短螺钉等异常时回退核心。
- [ ] 处理弹窗/预热/中间态；`created=false,pending=true` → 关闭不保存重开；必要时 `allow_failed`。
- [ ] 超时 → 等待并看进程；不要盲目重发；恢复后读质量属性和特征树。
- [ ] `volume_preserved=false` → 丢弃；`true` 但相对 >0.25%～0.3% → 标记重点复核。
- [ ] `list_features` 逐个查 `error`，删除断链失败特征直到 `rebuild_ok=true`。
- [ ] `list_bodies` 看实体个数与体积和是否等于总质量；`under_defined_sketches` 记账。
- [ ] 保存→读回字节数→关闭→必要时重新打开/重算体积。
- [ ] 写日志/报告，不夸大解析数量，不隐藏部分结果和偏差。

**收尾**

- [ ] 比较备份与目标目录哈希，改动数量与日志一致。
- [ ] 重新打开主装配体，确认可加载；必要时截图给用户看。
- [ ] 若做人工阶段复核，另行记录并保留历史报告，不悄悄覆盖旧结论。
- [ ] 保留只读备份直到用户验收；不要删除用户原始输入或他们的手动版本。

---

## 10. 本次案例的最终去向（供参考）

- **自动阶段**：105 件中 95 件保存，9 件自动无结果，1 件体积不守恒回退。
- **人工阶段（用户完成，MCP 复核）**：
  - 人工 FeatureWorks 补齐：50齿_齿轮、框架加强件、同步带、热端线束盖板、送料齿轮组件_从动、5015辅助散热风道（其中后两者仍有 BaseBody 残留，用户接受）。
  - 从头重建：热床弹簧、挤出机_02。
  - 多体拆分为单实体：XY电机支架左/右、XY惰轮支架左/右、XY连接件左/右、XY连接件直线轴承盖（一个文件两个装配实例）。
  - 另 6 个自动阶段零件由用户后续再次修正确认：从动齿轮摆臂、挤出机_03、36圆形步进电机、线路盖板、红米手机外壳、直线轴承支架。
- **最终复核**：用户确认全部人工处理有效、无遗留异常；主装配体可正常打开。经验文档仅记录 MCP 使用与验证方法，最终模型以磁盘当前版本为准。
