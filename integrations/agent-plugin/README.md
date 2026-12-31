# SolidWorks MCP Agent Plugin（跨客户端安装器）

这个目录提供一个面向 Agent 的安装插件：**一个安装器 + 一个可复用的 Agent Skill + 一个 DSH 原生 MCP Bundle**，用来把本仓库的 **SOLIDWORKS 2019/2024 适配版 MCP** 装好并注册到 DSH、WorkBuddy/CodeBuddy、OpenCode、Claude Desktop、Cursor 等客户端。

> 它不是另一个 MCP Server，也不会把 MCP 代码发布到 PyPI。它做三件事：
>
> 1. 在本机创建一个隔离的 Python 运行环境并安装本仓库的 MCP；
> 2. 把“运行这个 MCP 的绝对命令”写入各客户端配置，或生成 DSH 可直接安装的 MCP + UI Bundle；
> 3. 检查 AtomGit 上游更新并一键升级插件与 MCP 服务。
>
> **DSH 插件新能力**（`dsh-bundle/`）：
>
> - 以 `@deepseek-ai/dsh-mcp-manager/server` 托管服务器行注册 `solidworks`，自动出现在 **插件 → 连接器 → 自定义 MCP 服务器**（`@deepseek-ai/dsh-client-ui-connectors`）页面，并保持连接器页签开启；
> - 对话中提供 `/solidworks [需求]` 提醒会话加载并调用 MCP 工具，以及 `/solidworks status`、`/solidworks check`、`/solidworks upgrade` 子命令；
> - 插件自己的详情页含 110 个 MCP 工具的分类能力总览（`docs/DETAIL.zh.md` / `DETAIL.md`）和可交互的能力检索、更新检查、一键升级面板；
> - 一键升级从 `https://atomgit.com/summerwindow741/SolidWorks-MCP` 拉取源码到 `%LOCALAPPDATA%\solidworks-mcp\source`，重装隔离 venv 中的 MCP 并重新生成 DSH Bundle，随后重启 MCP 连接；不会覆盖原仓库检出中的本地改动。
>
> 为保证连接器页签可见，Bundle 的 patch 会对 `@deepseek-ai/dsh-client-ui-connectors` 写入 `disabled: false`；若需关闭该页签，请先停用本 Bundle 再在插件列表中关闭 Connectors。

## 1. 前置条件

- Windows（SOLIDWORKS COM 仅支持 Windows）
- Python 3.11 或更高版本
- 推荐安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)（没有 uv 时会回退到 `python -m venv` + `pip`）
- 本仓库（默认自动使用本安装器所在仓库作为安装源；也可以用 `--source` 或 `--wheel` 指定）
- 使用 MCP 时 SOLIDWORKS 必须已启动并保持运行

## 2. 一键安装

在仓库根目录 `D:\Desktop\solidworks-auto\SolidWorks-MCP-2019` 打开 PowerShell：

```powershell
# 1) 先查看当前检测到哪些客户端、配置在哪里
python integrations\agent-plugin\install.py status

# 2) 预览，不会写入任何文件
python integrations\agent-plugin\install.py install --client auto --dry-run

# 3) 正式安装（自动创建 %LOCALAPPDATA%\solidworks-mcp\venv 并注册检测到的客户端，同时生成 DSH Bundle）
python integrations\agent-plugin\install.py install --client auto
```

默认行为：

- 运行时目录：`%LOCALAPPDATA%\solidworks-mcp`，MCP 虚拟环境在其中 `venv\`
- 安装命令：`<运行时>\venv\Scripts\python.exe -m solidworks_mcp.server`
- `auto` 会检测本机的 WorkBuddy、CodeBuddy、OpenCode、DSH、Claude Desktop、Cursor；无论是否检测到 DSH，都会生成 DSH Bundle
- 修改已有配置文件前会先生成 `<文件名>.bak-<时间戳>` 备份
- 同一配置重复运行是幂等的（显示 `up to date`）

如果已经构建了 wheel，也可以安装构建产物而不是 editable 源码：

```powershell
python integrations\agent-plugin\install.py install --client auto `
  --wheel "dist\solidworks_mcp-0.24.0+sw2019.2024.2-py3-none-any.whl"
```

指定客户端示例：

```powershell
# 只注册 DSH 和 WorkBuddy
python integrations\agent-plugin\install.py install --client dsh --client workbuddy

# 为某个项目写项目级配置（WorkBuddy / CodeBuddy / OpenCode / Cursor）
python integrations\agent-plugin\install.py install --client opencode --scope project --project D:\my-project

# 复用已有 Python 环境（不再创建 venv）
python integrations\agent-plugin\install.py install --client opencode --no-install --python D:\envs\sw\Scripts\python.exe

# 把 agent 安装技能一并放进 WorkBuddy / CodeBuddy / OpenCode 的全局 skills 目录
python integrations\agent-plugin\install.py install --client auto --with-skills
```

## 3. 各客户端实际写入哪里

| 客户端 | 目标 | 写入内容 |
|---|---|---|
| **DSH** | `%LOCALAPPDATA%\solidworks-mcp\dsh-solidworks-mcp` | 生成一个配置型 Bundle：`package.json`、`cordis.patch.yml`、`locale\en.json`、`locale\zh.json`、`README.md`、`icon.svg`，通过 `@deepseek-ai/dsh-mcp-client` 连接 `solidworks`（stdio，`toolLoading: on-demand`） |
| **DSH 更新检查 / 升级** | `install.py check-update` / `install.py upgrade` | 对比 AtomGit 仓库的插件与 MCP 版本；一键下载变更文件到托管源码目录，重装修复隔离 venv 并重新生成 DSH Bundle |
| **WorkBuddy** | `%USERPROFILE%\.workbuddy\mcp.json`；项目级 `<project>\.workbuddy\mcp.json` | `mcpServers.solidworks`（`command`、`args`、`env`） |
| **CodeBuddy** | 已有配置优先（`%USERPROFILE%\.codebuddy\.mcp.json` → `%USERPROFILE%\.codebuddy\mcp.json` → `%USERPROFILE%\.codebuddy.json`），否则创建 `%USERPROFILE%\.codebuddy\.mcp.json`；项目级 `<project>\.mcp.json` | `mcpServers.solidworks`（含 `"type": "stdio"`） |
| **OpenCode V2** | 已有 `opencode.jsonc`/`opencode.json`（全局 `%USERPROFILE%\.config\opencode\` 或项目目录）；都无则创建全局 `opencode.jsonc` | `mcp.servers.solidworks`，`"type": "local"`、`"command": ["<python>", "-m", "solidworks_mcp.server"]`、`"environment"`、`"protocol": "legacy"` |
| **OpenCode V1 兼容** | 仅当现有 `mcp` 是直接的服务器映射（无 `servers`）时 | `mcp.solidworks`（`type: local`、`command`、`environment`、`enabled: true`） |
| **Claude Desktop** | `%APPDATA%\Claude\claude_desktop_config.json` | `mcpServers.solidworks` |
| **Cursor** | `%USERPROFILE%\.cursor\mcp.json`；项目级 `<project>\.cursor\mcp.json` | `mcpServers.solidworks` |
| **其他 JSON MCP 客户端** | `--client generic --config <路径>` | `mcpServers.solidworks` |

> OpenCode 的 JSONC 文件如果包含注释或尾随逗号，回退写入时会先备份原文件，然后规范化为普通 JSON（注释不会保留）；已有配置中的其它字段和服务器不会被删除。

## 4. DSH：如何加载生成的 Bundle

安装器会生成 Bundle 目录（默认在 `%LOCALAPPDATA%\solidworks-mcp\dsh-solidworks-mcp`）。在 DSH 中有两种加载方式：

1. **界面加载**：打开 **Plugins → Add plugin**，选择该绝对目录（本机目录安装）。
2. **Agent 加载**（DSH 会话中有 `plugin_manager` 工具时）：调用 `install_bundle`，把生成目录的绝对路径作为 `target`。

加载后，`@deepseek-ai/dsh-client-ui-connectors` 的 **插件 → 连接器 → 自定义 MCP 服务器** 中会出现 `solidworks`（由 `mcp-server-solidworks` 托管服务器行注册），新会话里会看到 `solidworks` MCP 的工具命名空间：

```text
mcp__solidworks__load_tools     # 先按需加载需要的工具
mcp__solidworks__get_status     # 检查与 SOLIDWORKS 的连接
mcp__solidworks__add_box        # 例：建模工具（加载后可用）
```

对话中可输入 `/solidworks <需求>` 提醒会话调用上述 MCP 能力；`/solidworks status`、`/solidworks check`、`/solidworks upgrade` 分别用于查看状态、检查更新和一键升级。插件详情页同时提供 110 个工具的分类能力清单与更新/升级按钮。

Bundle 使用 `toolLoading: on-demand`，因为 SolidWorks MCP 有 110 个工具，直接全量注入会占用大量上下文。启用 Bundle 不会自动启动 SOLIDWORKS，也不会修改 FeatureWorks 许可。

## 5. WorkBuddy / CodeBuddy / OpenCode 使用说明

- 写入配置后，重启客户端或打开新会话。
- WorkBuddy 的 MCP 面板通常位于 **插件 → MCP 服务器**（不同版本菜单名可能略有差异）；确认 `solidworks` 显示绿色/已连接。
- 在 WorkBuddy 中首次添加 MCP 时可能弹出信任确认；WorkBuddy 默认工具超时为 30 秒，长时间建模/识别/图纸操作可能需要在 MCP 设置中调大超时。
- OpenCode V2 工具默认通过 Code Mode 暴露，工具名按 `solidworks_*` 方式分组；按 OpenCode 当前版本提示加载/使用即可。
- CodeBuddy/WorkBuddy/OpenCode 的 MCP 工具最终都是在连接成功后才可用；**先启动 SOLIDWORKS**。

## 6. Agent Skill（让 Agent 自己帮你安装）

`skills\solidworks-mcp-install\SKILL.md` 是一个跨客户端的 Agent Skill：它告诉 Agent 如何先 `status`、再 `--dry-run`、再执行安装、如何加载 DSH Bundle、如何验证连接，以及在配置冲突时不要盲目覆盖。

使用方式：

- **WorkBuddy**：复制到 `%USERPROFILE%\.workbuddy\skills\solidworks-mcp-install\`（运行安装器加 `--with-skills` 会自动复制）。
- **OpenCode**：复制到 `%USERPROFILE%\.config\opencode\skills\solidworks-mcp-install\`（或项目 `.opencode\skills\`；`--with-skills` 会复制到全局目录）。
- **CodeBuddy**：复制到 `%USERPROFILE%\.codebuddy\skills\solidworks-mcp-install\`（`--with-skills` 会复制；具体加载方式以所装 CodeBuddy/WorkBuddy 版本为准）。
- **DSH**：DSH 直接使用上面的原生 MCP Bundle，不需要单独复制 skill。

复制后可以直接对 Agent 说：**“使用 solidworks-mcp-install 技能，帮我把本仓库的 SolidWorks MCP 安装到当前客户端。”**

如果想把安装器本身打包成 WorkBuddy/CodeBuddy 的插件，可以把本目录作为插件源，按 CodeBuddy 插件规范补一个 `.codebuddy-plugin\plugin.json`（插件可以包含 `skills\` 和 `mcp.json`）。当前版本优先提供“安装器 + Skill + DSH 原生 Bundle”，因为 WorkBuddy/CodeBuddy 的 MCP 配置可以直接写入且不依赖插件市场发布。

## 7. 更新、冲突与卸载

```powershell
# 再次运行即可：运行时保持/更新，配置相同则 up to date
python integrations\agent-plugin\install.py install --client auto

# 检查插件与 MCP 是否有更新（对比 AtomGit 仓库 main 分支）
python integrations\agent-plugin\install.py check-update --json

# 一键升级：下载上游变更到托管源码目录，重装 MCP 服务并重新生成 DSH Bundle
python integrations\agent-plugin\install.py upgrade --client auto

# 如果同名 solidworks 条目已存在但命令不同，安装器默认拒绝覆盖；确认后加 --force（会先备份）
python integrations\agent-plugin\install.py install --client auto --force

# 卸载客户端注册
python integrations\agent-plugin\install.py unregister --client auto

# 同时删除安装器创建的运行时目录（谨慎：会删除 %LOCALAPPDATA%\solidworks-mcp）
python integrations\agent-plugin\install.py unregister --client auto --remove-runtime

# 检查当前状态
python integrations\agent-plugin\install.py status
```

## 8. 已验证范围与限制（如实说明）

- 安装器的配置合并、DSH Bundle 生成、幂等/冲突/卸载逻辑由自动化单元测试覆盖（不需要 SOLIDWORKS，也不修改真实用户配置）。
- 生成的 DSH Bundle 已在本机 DSH profile 中加载并验证：`include:mcp-server-solidworks`（`@deepseek-ai/dsh-mcp-manager/server`）与 `include:solidworks-plugin` 均为 `active`，`mcp__solidworks__get_status` 返回 `connected: true`、`server_version: 0.24.0+sw2019.2024.2`，插件页 `plugins.bundle.config` 槽位出现 `@local/solidworks-mcp-2019`，`/solidworks` 系列命令与更新检查 RPC 已在模拟上下文中逐项执行。
- 浏览器端真实渲染（连接器页签、插件详情页的按钮与能力清单）受当前会话未登录 Web GUI 的限制，未做截图级视觉核验；可通过 `cordis_inspect` 的实时槽位与服务端激活状态确认注册无误。
- WorkBuddy 的 `%USERPROFILE%\.workbuddy\mcp.json`、`mcpServers` 格式与 Windows 路径来自官方/第三方 WorkBuddy MCP 文档；OpenCode 使用当前 V2 文档的 `mcp.servers` 格式。安装器会生成配置，但本机未同时运行这些客户端进行端到端连接验证。
- 实际使用 MCP 仍需要本机 SOLIDWORKS 2019 已安装、已授权并正在运行；FeatureWorks 是可选许可。
- 如果 `uv` 不存在，会回退到 `python -m venv` 和 `pip`；需要 Python 3.11+ 和可用的包索引/网络。
- 默认安装源是当前仓库（editable）；如果打包分发，请使用 `--wheel` 指向构建产物，或确保 `--source` 指向完整仓库。
- 运行时使用独立的 `%LOCALAPPDATA%\solidworks-mcp\venv`，不会修改系统的全局 Python 环境。
- 更新检查与一键升级通过 AtomGit v5 API（匿名或 `ATOMGIT_TOKEN`）读取 `summerwindow741/SolidWorks-MCP@main`；若本地插件版本高于上游（例如尚未推送本地新功能），`upgrade` 默认拒绝降级，需显式加 `--force`。

更多使用说明见仓库主文档：[README.zh-CN.md](../../README.zh-CN.md) 和 [FORK_NOTES.md](../../FORK_NOTES.md)。
