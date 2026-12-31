# SolidWorks MCP（SOLIDWORKS 2019 / 2024 适配版）

[English](README.md) | **简体中文**

[![GitHub stars](https://img.shields.io/github/stars/fcf147/SolidWorks-MCP?style=social)](https://github.com/fcf147/SolidWorks-MCP/stargazers)
[![GitHub release](https://img.shields.io/github/v/release/fcf147/SolidWorks-MCP?label=release)](https://github.com/fcf147/SolidWorks-MCP/releases/latest)
[![GitHub downloads](https://img.shields.io/github/downloads/fcf147/SolidWorks-MCP/total)](https://github.com/fcf147/SolidWorks-MCP/releases)
[![Glama MCP server](https://glama.ai/mcp/servers/fcf147/SolidWorks-MCP/badges/score.svg)](https://glama.ai/mcp/servers/fcf147/SolidWorks-MCP)
[![Listed in Awesome MCP Servers](https://sagargupta.online/awesome-mcp-servers/badge.svg)](https://github.com/Sagargupta16/awesome-mcp-servers)
[![License: MIT](https://img.shields.io/github/license/fcf147/SolidWorks-MCP)](https://github.com/fcf147/SolidWorks-MCP/blob/main/LICENSE)
[![MCP](https://img.shields.io/badge/MCP-110%20tools-6f42c1)](https://github.com/fcf147/SolidWorks-MCP)
[![SOLIDWORKS](https://img.shields.io/badge/SOLIDWORKS-2019%20%7C%202024-e4393a)](https://github.com/fcf147/SolidWorks-MCP)
[![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078d4)](https://github.com/fcf147/SolidWorks-MCP/releases/latest)
[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-fcf147-solidworks-mcp-e4778009/badge.svg)](https://www.tensorblock.co/mcp/servers/github-fcf147-solidworks-mcp-e4778009)


> 本仓库是 [hjbaard/SolidWorks-MCP](https://github.com/hjbaard/SolidWorks-MCP) 的下游适配版本，**同时兼容并实机验证 SOLIDWORKS 2019 SP5（major 27 / 类型库 v27.0）与 SOLIDWORKS 2024 SP5（major 32 / 类型库 v32.0）**，同时保留上游较新版本的兼容分支。GitHub 发布与下载仓库：[fcf147/SolidWorks-MCP](https://github.com/fcf147/SolidWorks-MCP)；AtomGit 同步镜像：[summerwindow741/SolidWorks-MCP](https://atomgit.com/summerwindow741/SolidWorks-MCP)。

SolidWorks MCP 是一个通过 COM 驱动**本机正在运行的 SOLIDWORKS** 的 MCP（Model Context Protocol）服务器。AI 客户端（Claude、Cursor、Cherry Studio 或其他支持 MCP 的客户端）可以调用它创建参数化零件与装配体、修改尺寸、测量体积/质量/包围盒、导出 STEP/STL/3MF 或截图，并在每一步根据测量结果自我校验。

当前版本：`0.24.0+sw2019.2024.2`，共 **110 个 MCP 工具**。

## 🚀 Windows 一键体验

**[⬇️ 下载 Windows 便携版 ZIP](https://github.com/fcf147/SolidWorks-MCP/releases/latest)** — 无需安装 Python，内置全部依赖，支持 SOLIDWORKS 2019 SP5 / 2024 SP5。

1. 解压到普通目录，例如 `D:\Desktop\solidworks-mcp` 或 `C:\Tools\solidworks-mcp`。
2. 先启动 SOLIDWORKS，再任选一种方式接入 Agent：
   - **本地命令（stdio）**：命令填 `<解压目录>\solidworks-mcp.exe`，参数留空。
   - **统一 URL（本机）**：双击 `start-http.cmd`，URL 填 `http://127.0.0.1:8765/mcp`，认证选“无”。
   - **局域网 URL**：双击 `start-http-lan.cmd`，使用带随机 Bearer 令牌的地址。
3. 详细说明、配置示例与常见问题见 [Windows 快速上手](packaging/windows/README.txt)。

> 如果这个项目帮你省下了重复建模、量尺寸或写 API 脚本的时间，欢迎点一个 **Star ⭐**，也欢迎在 [Issues](https://github.com/fcf147/SolidWorks-MCP/issues) 反馈需求和兼容性问题。

---

## 1. 本版本基于上游做了哪些工作

完整说明见 [FORK_NOTES.md](FORK_NOTES.md) 和 [Docs/SW2019.md](Docs/SW2019.md)，这里列出重点：

- **SOLIDWORKS 2019 API 兼容**：读取已安装版本的 typelib；适配 `GetErrorCode2`、`GetObjectByPersistReference3` 的 2019 参数签名、mate 错误码 51、2019 的材料查询和方程接口差异。
- **SOLIDWORKS 2024 SP5 兼容**：按运行版本加载对应类型库（v27/v32）；修复 2024 升级后默认模板路径失效导致 STEP/IGES/Parasolid `LoadFile4` 报 error 1（导入时临时使用真实模板并恢复用户设置）；忽略导入件中的文件夹特征（`ConfigTableFolder`）；2024 配合丢面原生错误码 51 归一为 MateBroken(48)；工程图自动寻找有效模板（含 GB A0-A4）并支持纸张/投影/比例；版本显示为 `2024 SP5`。
- **无人值守运行修复**：连接时关闭“输入尺寸数值”弹窗，并在正常退出时恢复；修复已关闭文档的 COM 清理异常；图纸标注导入失败时重试。
- **配置与自定义属性**：新增 7 个工具，支持独立/派生配置、激活/删除配置、文档级和配置级自定义属性；`insert_component` 可指定配置；状态查询返回当前配置。
- **FeatureWorks 特征识别**：新增 `recognize_features`、`recognize_feature_interactive`、`create_recognized_features`，支持导入体（BaseBody）的自动/交互特征识别与创建；处理了 2019 首次调用预热、晚绑定类型不匹配、内部特征名等差异。
- **STEP/IGES 导入**：中性格式导入时临时关闭 3D Interconnect，得到可被 FeatureWorks 识别的 `BaseBody`（代价是不再提供关联式 3D Interconnect 导入）。
- **测试与文档**：新增 FeatureWorks 单测/实机测试、2019 兼容测试与排查报告。

---

## 2. 环境要求

| 项目 | 要求 |
|---|---|
| 操作系统 | Windows 10/11（COM 仅 Windows） |
| SOLIDWORKS | 本版本实机验证：**SOLIDWORKS Premium 2019 SP5 中文版** 与 **SOLIDWORKS 2024 SP5（32.5.0）中文版**；需已安装、已授权并**保持运行** |
| Python | 3.11 或更高（推荐安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)） |
| 模板 | 零件模板需为 **Y-up**（SOLIDWORKS 2019 没有 Z-up 模板）；请把 Y-up 零件模板设为默认模板 |
| MCP 客户端 | Claude Code / Claude Desktop / Cursor / Cherry Studio 等支持 stdio MCP 的客户端 |
| FeatureWorks | 可选。需要 SOLIDWORKS Professional/Premium 且已安装、已授权 FeatureWorks 插件 |
| 线程建模 | 可选。需要安装并配置 Thread Profiles 库；本仓库测试机未安装，相关测试会 SKIP |

> 服务器只连接到**已经运行的** SOLIDWORKS，不会替你启动 SOLIDWORKS。使用任何工具前请先打开 SOLIDWORKS 并确认没有阻止操作的弹窗。

### 2.1 Windows 便携版（无需安装 Python）

GitHub Releases 提供 `solidworks-mcp-<major.minor.patch>-win64.zip`：解压后运行 `solidworks-mcp.exe`（同目录带 `_internal`），内置 Python 与全部依赖。

- **本地命令（stdio，默认）**：Agent 软件的 MCP 配置选择“本地命令”，命令填 `solidworks-mcp.exe` 的绝对路径，参数留空。
- **统一 URL（Streamable HTTP）**：双击 `start-http.cmd`，在支持远程 MCP 的 Agent 软件中选 URL，填
  `http://127.0.0.1:8765/mcp`，认证选“无”。也可手动：
  `solidworks-mcp.exe --transport streamable-http --host 127.0.0.1 --port 8765`
- **局域网访问**：双击 `start-http-lan.cmd`，脚本生成随机 Bearer 令牌并显示 URL；在 Agent 软件 URL 填
  `http://<本机IP>:8765/mcp`，认证选 Bearer 令牌。也支持固定令牌
  `SOLIDWORKS_MCP_HTTP_TOKEN` 或 `--token`。程序拒绝无令牌的非回环监听；`/healthz` 为公开健康检查。
- Legacy 客户端可用 `--transport sse`（默认 `/sse`）；HTTPS 可用反向代理，或传
  `--ssl-certfile` / `--ssl-keyfile`。
- 发布包内的 `README.txt` 与 `examples/` 给出各模式配置示例；重新构建：
  `python scripts/build_windows_release.py`（生成 EXE 文件夹、ZIP、`SHA256SUMS.txt`）。

> 解压位置请使用普通用户目录（例如 `C:\Tools\solidworks-mcp` 或 `D:\Desktop\solidworks-mcp`），
> 不要放在 DSH 的受限工作区内；受限 ACL 目录可能阻止 pywin32 的本地 COM 激活。

---

## 3. 获取代码并编译产物

本项目是纯 Python 包，Python 包构建产物为 **wheel（`.whl`）和源码包（`.tar.gz`）**；Windows 免安装便携 EXE 由独立脚本打包，见 [2.1 Windows 便携版](#21-windows-便携版无需安装-python)。

### 3.1 克隆 GitHub 主分支

```powershell
git clone https://github.com/fcf147/SolidWorks-MCP.git
cd SolidWorks-MCP
git checkout main
```

AtomGit 同步镜像：`https://atomgit.com/summerwindow741/SolidWorks-MCP.git`。如果已有本地目录，直接进入仓库目录即可。

### 3.2 准备环境并安装开发依赖

```powershell
cd C:\path\to\SolidWorks-MCP
uv venv .venv --python 3.11
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
```

说明：

- `pyproject.toml` 中的 Windows 依赖为 `pywin32`、`comtypes`（FeatureWorks 早绑定需要）和 `mcp>=1.26,<2`；Linux 上可以安装和运行单元测试，但 COM 调用会失败。
- 也可以使用普通 `python -m venv .venv` 后执行 `.\.venv\Scripts\python.exe -m pip install -e ".[dev]"`。
- 若依赖下载慢或需要走公司代理，请先设置 `HTTP_PROXY` / `HTTPS_PROXY`，例如 `$env:HTTPS_PROXY = "http://127.0.0.1:7897"`（按你的代理端口修改）。

### 3.3 构建 wheel 和 sdist

```powershell
uv build --out-dir dist
```

成功后 `dist\` 中会出现类似文件：

```text
dist\solidworks_mcp-0.24.0+sw2019.2024.2-py3-none-any.whl
dist\solidworks_mcp-0.24.0+sw2019.2024.2.tar.gz
```

- wheel 是 `py3-none-any` 纯 Python 包；在 Windows 上安装时会自动拉取 `pywin32`、`comtypes`、`mcp`。
- `dist/` 已被 `.gitignore` 忽略，构建产物不会误提交到仓库。
- 也可以使用 `python -m build`（需要先安装 `build` 包），效果相同。

### 3.4 安装构建产物

方式 A（推荐，安装到项目虚拟环境）：

```powershell
uv pip install --python .venv\Scripts\python.exe --reinstall "dist\solidworks_mcp-0.24.0+sw2019.2024.2-py3-none-any.whl"
```

方式 B（直接用 pip）：

```powershell
.\.venv\Scripts\python.exe -m pip install --force-reinstall "dist\solidworks_mcp-0.24.0+sw2019.2024.2-py3-none-any.whl"
```

安装后检查版本与命令：

```powershell
.\.venv\Scripts\python.exe -c "import solidworks_mcp; print(solidworks_mcp.__version__)"
.\.venv\Scripts\solidworks-mcp.exe --help
```

预期看到版本 `0.24.0+sw2019.2024.2`。

> **注意**：不要直接 `uvx solidworks-mcp` 期待得到本适配版——那会从 PyPI 下载上游官方 `solidworks-mcp`，不包含本仓库的 2019/FeatureWorks 修改。请使用本仓库源码、本仓库构建的 wheel，或将 wheel 放到共享目录使用。

### 3.5 版本号同步规则（以后发版时）

本项目的版本号需要以下位置保持一致（`tests/test_packaging.py` 会检查）：

1. `pyproject.toml` 的 `[project] version`
2. `src/solidworks_mcp/__init__.py` 的 `__version__`
3. `server.json` 的 `version` 和 `packages[0].version`

修改后运行：

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_packaging.py -q
uv build --out-dir dist
```

### 3.6 一键跨客户端安装：Agent 插件（DSH / WorkBuddy / CodeBuddy / OpenCode 等）

仓库自带跨客户端安装器与可复用的 Agent Skill，位于
[`integrations/agent-plugin/`](integrations/agent-plugin/README.md)。它可以：

- 创建独立的运行时环境 `%LOCALAPPDATA%\solidworks-mcp\venv` 并安装本仓库的 2019 适配版 MCP（不需要使用上游 PyPI 包）；
- 为 **DSH** 生成可直接通过 **Plugins → Add plugin** 加载的 MCP Connection Bundle（按需加载 110 个工具，不一次性占满上下文）；
- 为 **WorkBuddy / CodeBuddy / OpenCode / Claude Desktop / Cursor** 写入 MCP 配置：保留其它服务器、修改前自动备份、重复执行幂等、遇到同名冲突默认不覆盖；
- 可选 `--with-skills` 将 Agent 安装技能复制到 WorkBuddy/CodeBuddy/OpenCode 的全局技能目录，让 Agent 自己完成安装和排查。

推荐先查看状态和预览，再正式安装：

```powershell
python integrations\agent-plugin\install.py status
python integrations\agent-plugin\install.py install --client auto --dry-run
python integrations\agent-plugin\install.py install --client auto
```

`--client auto` 注册检测到的客户端，并始终生成 DSH Bundle（默认路径
`%LOCALAPPDATA%\solidworks-mcp\dsh-solidworks-mcp`）。DSH 中通过
**Plugins → Add plugin** 选择该目录，或让 DSH Agent 用 `plugin_manager` 的
`install_bundle` 加载它。之后先调用 `mcp__solidworks__load_tools`，再调用
`mcp__solidworks__get_status` 验证。

详细参数（项目级配置 `--scope project`、`--wheel`、`--force`、`--no-install`、
`unregister --remove-runtime` 等）和各客户端写入位置见
[Agent 插件说明](integrations/agent-plugin/README.md)。

---

## 4. 在 MCP 客户端中使用

### 4.1 先从源码直接运行（开发/调试推荐）

无需先构建 wheel，直接安装可编辑模式后即可注册：

```powershell
uv venv .venv --python 3.11
uv pip install --python .venv\Scripts\python.exe -e ".[dev]"
```

MCP 客户端 JSON 配置（路径换成你的实际目录）：

```json
{
  "mcpServers": {
    "solidworks": {
      "command": "D:\\Desktop\\solidworks-auto\\SolidWorks-MCP-2019\\.venv\\Scripts\\python.exe",
      "args": ["-m", "solidworks_mcp.server"],
      "env": {
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

也可以用 venv 里的控制台脚本（二选一）：

```json
{
  "mcpServers": {
    "solidworks": {
      "command": "D:\\Desktop\\solidworks-auto\\SolidWorks-MCP-2019\\.venv\\Scripts\\solidworks-mcp.exe",
      "args": []
    }
  }
}
```

### 4.2 注册到不同客户端

**Claude Code**：

```powershell
claude mcp add solidworks -- "D:\Desktop\solidworks-auto\SolidWorks-MCP-2019\.venv\Scripts\python.exe" -m solidworks_mcp.server
```

**Claude Desktop**：编辑 `%APPDATA%\Claude\claude_desktop_config.json`，加入上面的 `mcpServers` 配置，然后完全退出并重新打开 Claude Desktop。

**Cursor / Cherry Studio / 其他客户端**：在客户端的 MCP 设置中添加一个 **stdio** 类型的服务器，命令填 venv 的 `python.exe`，参数填 `-m solidworks_mcp.server`，工作目录可选填项目根目录。

配置完成后：

1. 先启动 SOLIDWORKS，保持主界面运行且不要处于模态弹窗中；
2. 启动或重启 MCP 客户端（客户端只会在启动时读取 MCP 配置）；
3. 在客户端中确认 `solidworks` 服务器已连接，并调用 `get_status` 做第一次检查。

### 4.3 自检和验证

在 SolidWorks 已启动的情况下运行：

```powershell
.\.venv\Scripts\python.exe -m solidworks_mcp.server --selftest
```

自检会创建几个小零件、与手算体积对比并关闭文档。预期：

- SolidWorks 2019 SP5 中文版：`14 of 14 checks passed, 1 skipped`（缺少可选 Thread Profiles 库时，螺纹检查为 SKIP），退出码 0；
- 若 FeatureWorks 未安装/未授权，FeatureWorks 相关功能不可用或对应集成测试会跳过；
- `get_status` 返回 SolidWorks 版本、服务器版本、当前文档等信息。

也可以在开发机运行静态 API 检查（不需要启动新的 SOLIDWORKS 会话）：

```powershell
.\.venv\Scripts\python.exe scripts\check_sw2019_api.py --sw-dir "D:\Program Files\SOLIDWORKS Corp\SOLIDWORKS"
```

预期结果（2019 SP5 实测）：`210 methods called, 0 missing, 0 bad arity`（同时检查 `sldworks.tlb` 与 `fworks\FWorks.tlb`）。

---

## 5. MCP 使用方式

### 5.1 基本约定

- **长度单位**：所有线性尺寸为 **毫米（mm）**；角度为度。服务器负责与 SolidWorks 内部单位转换。
- **零件模板**：必须使用 Y-up 模板；Z-up 零件会被明确拒绝（2019 不支持 Z-up 模板）。
- **每次建模都返回测量值**：体积、质量、包围盒等；建议每一步都用手算或目标尺寸校验结果，再继续下一步。
- **关闭文档不会保存**：`close_part` 不保存；需要保留时先 `export` 或 `save_part` / `save_assembly`。
- **报错设计为显式失败**：错误会返回 `{ok: false, error: ...}` 并说明原因，而不是静默生成错误几何。
- **MCP 传输**：支持 stdio（客户端启动子进程）与 Streamable HTTP（`solidworks-mcp.exe --transport streamable-http`，默认 `http://127.0.0.1:8765/mcp`，可选 Bearer 令牌）；Legacy 客户端也可用 SSE。

### 5.2 自然语言使用示例

直接对 AI 说：

> 设计一块 100 × 80 × 8 mm 的安装板，中心有 Ø16 mm 通孔，四角各一个 M5 沉头孔，孔中心距边 12 mm，四角 R5 圆角。每一步用你手算的体积校验，最后导出一份高质量 STL，并保存可编辑的 SLDPRT 文件。

AI 应依次完成建模、测量校验、调整、导出和保存。

### 5.3 工具调用序列示例

**创建并导出简单零件**：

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

**参数化修改**：

```text
list_dimensions()
set_dimension("D1@BlockExtrude", 120)
get_mass_properties()
list_features()
```

**配置与自定义属性**：

```text
add_configuration("Tall", parent="Default")
activate_configuration("Tall")
set_dimension("D1@BlockExtrude", 150)
set_custom_property("PartNumber", "PN-2019-001")
set_custom_property("MaterialNote", "6061-T6", configuration="Tall")
list_configurations()
list_custom_properties(configuration="Tall")
```

**装配体**：

```text
new_assembly()
insert_component("D:/exports/part_a.sldprt", x_mm=0, y_mm=0, z_mm=0)
insert_component("D:/exports/part_b.sldprt", x_mm=50, y_mm=0, z_mm=0, configuration="Tall")
add_mate(...)
check_interference()
get_assembly_bounding_box()
save_assembly("D:/exports/assembly.sldasm")
```

### 5.4 FeatureWorks 特征识别工作流

FeatureWorks 工具只对**导入的无历史实体（BaseBody）**做特征识别，不对 `add_box` 生成的参数化特征树做识别。典型流程：

1. 导入中性格式文件（STEP/IGES/Parasolid），服务器会自动临时关闭 3D Interconnect，使导入体成为 `BaseBody`：

   ```text
   open_part("D:/models/supplier_part.step")
   list_features()        # 应看到 BaseBody/Imported
   ```

2. 自动识别并创建（默认识别拉伸、体积、旋转、孔、圆角/倒角、筋六类）：

   ```text
   recognize_features()
   ```

   也可以限定类型或扩展选项：

   ```text
   recognize_features(options=["extrudes", "holes", "fillets_chamfers"])
   recognize_features(options="sheet_metal")
   recognize_features(options="all", creation_options=["add_constraints", "allow_failed"])
   ```

   返回值包含 `recognized`、`new_features`、`feature_count`、`dimension_count`，以及识别前后的体积和 `volume_preserved`（布尔）。请检查 `volume_preserved`，随后用 `list_features` / `list_dimensions` / `set_dimension` 检查重建后的特征树。

3. 自动识别遗漏或识别不理想时，先查看面索引，再做交互识别：

   ```text
   list_faces()
   recognize_feature_interactive("Fillet", [6])      # 从圆柱圆角面识别 Fillet
   recognize_feature_interactive("Chamfer", [5])     # 从倒角面识别 Chamfer
   recognize_feature_interactive("HoleWzd", [6])     # 从圆柱孔壁识别孔
   recognize_feature_interactive("Boss", [4])        # 从平面识别拉伸凸台
   ```

   可选 `options=["chain"]` 沿相切边链追踪，`options=["normal_to_sketch"]` 指定方向。2019 SP5 实机已验证：`Fillet`、`Chamfer`、`HoleWzd`、`Boss`；其他已映射类型（`Cut`、`Revolution`、`RevCut`、`Draft`、`Shell`、`Sweep` 等）请按实际导入体测试。

4. 如果需要先检查中间状态，可使用暂存模式，之后显式创建：

   ```text
   recognize_features(create=False)
   create_recognized_features()
   ```

   建议平时保持默认 `create=True`（识别后立即创建）。FeatureWorks 在识别后会消耗/隐藏导入体，若中途放弃或关闭文档，可能残留中间状态；这时请重新打开/重新导入零件，或重启 SOLIDWORKS。

5. 高级选项（可选）：`advanced_options=["wizard_holes"]` 将孔识别为 Hole Wizard 孔，也支持 `add_constraints`、`allow_failed`；性能选项 `performance_options=["skip_body_check"]` / `["skip_intrusion_check"]`。2019 上 `SetAdvancedOptions` / `SetPerformanceOptions` 的布尔返回值不可靠，结果里的 `settings` 会如实记录 `returned_true`，不阻断识别。

**注意事项**：

- FeatureWorks 需要安装并授权的 SOLIDWORKS Professional/Premium；缺文件时工具会给出明确安装提示。
- 解析 3D Interconnect 关闭后，导入零件不会保留与原始 STEP 的关联更新能力。
- FeatureWorks 的 COM API 不支持界面中的合并/重新识别、阵列识别、局部识别、Recognize Similar、钣金固定面线索等操作。
- 2019 首次加载 FeatureWorks 后，第一次识别可能返回 0/False；工具内部会重试一次，这是已处理的正常预热行为。
- **批量实战经验**：105 个零件的 FeatureWorks 自动识别实录、超时/重启/体积校验与回滚策略、分组识别取舍，见 [Docs/MCP使用经验-FeatureWorks批量识别-2019SP5.md](Docs/MCP使用经验-FeatureWorks批量识别-2019SP5.md)。

---

## 6. 环境变量与弹窗行为

| 环境变量 | 作用 |
|---|---|
| （默认） | `connect()` 关闭 SOLIDWORKS 的“输入尺寸数值”弹窗（`swInputDimValOnCreate`）并保持到服务器退出；正常 `shutdown()` 时恢复用户原来的设置 |
| `SOLIDWORKS_MCP_KEEP_DIM_INPUT_OFF=1` | 服务器退出后仍保持弹窗关闭（多个 MCP 服务共享同一 SOLIDWORKS 时有用） |
| `SOLIDWORKS_MCP_RESTORE_DIM_INPUT=1` | 恢复旧行为：每次调用后恢复原弹窗设置 |

在 MCP 客户端配置的 `env` 中设置即可，例如：

```json
"env": {
  "PYTHONIOENCODING": "utf-8",
  "SOLIDWORKS_MCP_KEEP_DIM_INPUT_OFF": "1"
}
```

---

## 7. MCP 工具总览（110 个）

> 完整参数、返回值和逐项说明可通过 MCP `tools/list` 查看；AI 通过 `solidworks://guide` 资源还能读取建模指南。下面按类别列出全部工具及用途。

### 7.1 状态、文档与基础建模（28 个）

- `get_status`：检查 SOLIDWORKS 版本、服务器版本、当前文档
- `new_part`：新建零件
- `add_box`：创建长方体
- `add_extruded_profile`：按二维多边形拉伸
- `add_extruded_spline`：按闭合样条拉伸
- `add_disc`：创建圆盘/圆柱凸缘
- `add_cylinder`：旋转生成圆柱
- `add_cone`：旋转生成圆锥/圆台
- `add_revolved_profile`：旋转闭合轮廓
- `add_swept_pipe`：沿路径扫掠圆管
- `add_swept_profile`：沿路径扫掠任意截面
- `add_lofted_solid`：按多个封闭轮廓放样
- `loft_sketches`：按已有草图放样
- `cut_profile_through_plane`：在参考平面上切割多边形
- `add_plane`：创建偏移或旋转参考平面
- `add_extruded_profile_on_plane`：在参考平面上拉伸多边形
- `list_bodies`：列出实体、体积、包围盒
- `combine_bodies`：合并实体
- `split_body`：沿平面拆分实体
- `add_thread`：切割真实可打印 ISO 公制螺纹
- `add_rib`：添加直筋/加强筋
- `add_hole`：在 +Z 方向打圆通孔
- `add_counterbore_hole`：创建沉头孔
- `add_hole_on_face`：在任意平面打孔
- `add_hole_wizard`：使用 Hole Wizard 创建 ISO 孔
- `add_boss_on_face`：在任意平面创建圆柱凸台
- `add_extruded_profile_on_face`：在任意平面创建多边形凸台
- `add_text_on_face`：在面上刻字或浮雕

### 7.2 草图、细节特征与编辑（16 个）

- `cut_profile`：从 +Z 面切多边形槽/型腔
- `cut_profile_on_face`：在任意平面切多边形槽
- `cut_offset_pocket`：带边缘留边的型腔
- `cut_slot`：切直槽（长圆孔）
- `add_extruded_slot`：拉伸长圆形凸耳/连接片
- `extrude_sketch`：按名称拉伸已有草图
- `add_sketch`：完全定义地绘制线、圆弧、样条草图
- `cut_sketch`：按名称切削已有草图
- `add_fillet`：圆角
- `add_full_round`：完全圆角
- `add_chamfer`：倒角
- `add_linear_pattern`：线性阵列
- `add_circular_pattern`：圆周阵列
- `add_mirror`：镜像特征或实体
- `add_shell`：抽壳
- `set_dimension`：修改驱动尺寸后重建并重新测量

### 7.3 测量、检查、外观与文件操作（29 个）

- `slice_mesh`：对 STL/3MF 网格切片
- `compare_with_mesh`：与参考网格对比截面
- `list_dimensions`：列出所有驱动尺寸
- `read_sketch`：读取草图几何
- `list_features`：列出特征树
- `delete_feature`：删除特征及其草图
- `suppress_feature`：抑制/恢复特征
- `reorder_feature`：调整特征顺序
- `set_appearance`：设置颜色/透明度
- `set_material`：设置材料
- `set_equation` / `set_equations`：添加或替换方程
- `list_equations` / `delete_equation`：查看/删除方程
- `list_documents` / `activate_document`：列出/激活打开的文档
- `rebuild`：强制重建并报告错误
- `get_mass_properties`：体积、质量、表面积、质心、包围盒
- `get_bounding_box`：紧包围盒
- `list_faces` / `list_edges`：列出面/边（用于选面选边和交互识别）
- `check_printability`：3D 打印可打印性检查
- `export`：导出 STEP/STL/IGES/Parasolid/3MF
- `screenshot`：保存 PNG/JPG/TIF 截图
- `make_drawing`：生成 PDF 或可编辑 `.slddrw` 工程图
- `list_drawing_templates`：列出本机可用的工程图模板（含纸张规格）
- `close_part` / `save_part` / `open_part`：关闭/保存/打开或导入零件

### 7.4 配置与自定义属性（7 个）

- `list_configurations`：列出配置
- `add_configuration`：新建独立配置或从父配置派生
- `activate_configuration`：激活配置
- `delete_configuration`：删除非活动配置
- `list_custom_properties`：列出文档级或配置级自定义属性
- `set_custom_property`：设置自定义属性（text/number/double/yesno/date）
- `delete_custom_property`：删除自定义属性

### 7.5 装配体（27 个）

- `new_assembly`：新建装配体
- `open_assembly`：打开装配体或导入 STEP/IGES/Parasolid 装配体
- `save_assembly`：保存 `.sldasm`
- `insert_component`：插入零件或子装配体（可指定配置）
- `list_components`：列出组件、位姿、配合
- `resolve_components`：还原轻量化组件几何（不改变位姿/固定状态/配合）
- `set_component_fixed_state`：按精确 `Name2` 批量固定/浮动顶层组件（默认 dry-run）
- `list_mates`：结构化、分页的顶层配合清单（含端点组件、持久引用、实测残差）
- `delete_mates` / `restore_deleted_mates`：安全批量删除顶层配合与内存快照回滚
- `get_constraint_status`：逐组件约束状态/剩余自由度/孤立件与缺口汇总
- `get_audit_log`：查看写操作内存审计
- `query_mate_candidates`：世界坐标跨组件贴合/同轴/定向/距离候选（只读）
- `plan_mates_for_current_pose`：只读候选计划与覆盖缺口
- `apply_mate_plan`：按已审阅计划或显式配合保位提交（默认不保存）
- `apply_mate_candidates`：应用 `query_mate_candidates` 中已审阅的配合候选
- `replace_component`：替换组件
- `set_component_transform`：移动/旋转组件
- `add_mate`：添加配合
- `check_interference`：干涉检查
- `measure_distance`：测量组件间最小距离
- `check_motion`：沿配合运动范围逐步检查
- `swept_region`：计算运动组件在平面上的扫掠区域
- `get_assembly_bounding_box`：装配体包围盒
- `delete_mate` / `suppress_mate`：删除/抑制配合
- `delete_component`：删除组件及其配合

### 7.6 FeatureWorks 特征识别（3 个）

- `recognize_features`：自动识别并创建导入体特征
- `recognize_feature_interactive`：根据面交互识别单个特征
- `create_recognized_features`：创建暂存识别的特征

---

## 8. 常见问题排查

- **“No running SolidWorks found” / 连接失败**：先启动 SOLIDWORKS 并确认已登录；服务器不会自动启动 SOLIDWORKS。COM 只支持 Windows。
- **草图过程中弹出“修改/输入尺寸数值”窗口**：默认连接时会关闭该弹窗；如弹窗仍出现，检查是否手动改动了 SolidWorks 系统选项，或在客户端配置中设置 `SOLIDWORKS_MCP_KEEP_DIM_INPUT_OFF=1` 后重启 MCP 服务器。
- **FeatureWorks 识别返回 0 或报需要导入体**：确保打开的是 STEP/IGES/Parasolid 导入体且特征树包含 `BaseBody`，而不是 `add_box` 生成的参数化模型；用 `open_part` 重新打开文件（会自动关闭 3D Interconnect）。如之前中断过识别，重启 SOLIDWORKS 或重新打开文档。
- **FeatureWorks 提示未安装/无许可**：在 SOLIDWORKS 安装管理程序中确认 FeatureWorks 已安装并授权；本适配版只负责 COM 对接，不能绕过许可。
- **“InsertSketch gave no active sketch” / 导入后无法继续建模**：本版本已修复 2019 隐藏导入文档的问题；请更新到本仓库最新 `main` 并重新安装构建产物。
- **图纸生成慢或没有尺寸**：可在 SOLIDWORKS 系统选项 → 性能中关闭“增强图形性能”，重启 SOLIDWORKS 再试；本版本也增加了标注导入重试。
- **螺纹工具提示缺少 Thread Profiles**：安装可选 Thread Profiles 库并在 选项 → 文件位置 → Thread Profiles 配置路径；未安装时对应测试和自检为 SKIP，而不是构建失败。
- **`uv build` / `uv pip install` 下载失败**：检查网络/代理；可在 PowerShell 设置 `HTTP_PROXY` / `HTTPS_PROXY`，或先下载 wheel 后离线安装。
- **修改了代码但 MCP 客户端仍在跑旧版本**：重新执行 `uv pip install ... --reinstall`（或重新 `uv build` 后安装 wheel），然后重启 MCP 客户端；客户端会缓存子进程。
- **新增的装配工具没有出现在工具列表中**：本仓库是 editable 安装，新增 MCP 工具需重启 MCP 服务器进程（客户端缓存工具清单），不是重新安装依赖。
- **长时间运行后 SolidWorks 内存高**：先保存工作，再重启 SOLIDWORKS，不要在工具调用过程中重启（COM 连接会断开）。

---

## 9. 测试与开发

```powershell
# 快速单元层：不需要 SOLIDWORKS
.\.venv\Scripts\python.exe -m pytest -m "not solidworks" -q

# 指定实机测试（需要运行中的 SOLIDWORKS）
.\.venv\Scripts\python.exe -m pytest -m solidworks tests\test_featureworks.py -q
.\.venv\Scripts\python.exe -m pytest -m solidworks tests\test_import.py -q

# 静态 API 兼容性检查
.\.venv\Scripts\python.exe scripts\check_sw2019_api.py --sw-dir "D:\Program Files\SOLIDWORKS Corp\SOLIDWORKS"
```

2019 SP5 实机验证记录：

- 快速单元测试：437 passed（374 deselected）
- FeatureWorks 选项单测：7 passed
- FeatureWorks 实机集成：3 passed（STEP 自动识别、交互圆角、暂存后创建，均检查体积保持）
- 导入集成测试：6 passed
- 静态 API 检查：210 个调用，0 缺失，0 参数数量错误
- 自检：14/14 checks passed，1 skipped（Thread Profiles 缺失）

完整测试套件包含大量真实 SolidWorks 操作，耗时较长；日常改代码优先跑快速单元测试和对应模块的定向实机测试，不要无意义地反复全量跑。完整历史记录见 [Docs/SW2019-test-report.txt](Docs/SW2019-test-report.txt)。

2024 SP5 / 当前发布版验证记录（详见 [Docs/SW2024-test-report.txt](Docs/SW2024-test-report.txt)）：

- 2024 SP5 真机 `--selftest`：15/15 通过
- 离线回归：481 passed（`python -m pytest -q -m "not solidworks"`）
- Streamable HTTP / Bearer 鉴权 / 110 工具列表 / 真实 `get_status` 已验证
- Windows 便携 ZIP 解压后的 EXE：真机 selftest 15/15、stdio 与 HTTP 模式均通过

---

## 10. 参与贡献与许可证

- GitHub 仓库与发布页：[fcf147/SolidWorks-MCP](https://github.com/fcf147/SolidWorks-MCP)
- AtomGit 同步镜像：[summerwindow741/SolidWorks-MCP](https://atomgit.com/summerwindow741/SolidWorks-MCP)
- 上游仓库：[hjbaard/SolidWorks-MCP](https://github.com/hjbaard/SolidWorks-MCP)
- 基于上游做了什么、验证范围和已知限制：[FORK_NOTES.md](FORK_NOTES.md)、[Docs/SW2019.md](Docs/SW2019.md)
- 许可证：MIT（见 [LICENSE](LICENSE)）

提交问题时请附上：SOLIDWORKS 版本和界面语言、Python 版本、发布产物版本、具体工具名、完整报错信息和复现步骤。若问题是 FeatureWorks，请说明是否已安装/授权插件。
