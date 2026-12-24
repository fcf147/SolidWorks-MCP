---
name: solidworks-mcp-install
description: Install and register the SOLIDWORKS 2019 MCP server for DeepSeek Harness (DSH), WorkBuddy/CodeBuddy, OpenCode, Claude Desktop, Cursor or another MCP client using this repository's cross-client installer. Use when the user asks to set up, repair or reconnect the SolidWorks MCP server.
---

# Install the SolidWorks MCP (2019 fork)

Use the repository's installer to create a dedicated Python environment and
register the MCP server. The SolidWorks server is Windows-only, but this skill
can be run from a terminal or an agent on any machine that has the repository.

## Workflow

1. Find the repository root: it contains `pyproject.toml` and
   `integrations/agent-plugin/install.py`. If it is not present, ask the user
   where the repository is; the upstream is
   `https://atomgit.com/summerwindow741/SolidWorks-MCP` (`main`).
2. Inspect first:

   ```text
   python integrations/agent-plugin/install.py status
   ```

   Explain which client configs are present and what will change. Never print
   secrets from existing configs.
3. Preview, then install:

   ```text
   python integrations/agent-plugin/install.py install --client auto --dry-run
   python integrations/agent-plugin/install.py install --client auto
   ```

   `auto` registers detected clients and always generates a DSH bundle. To
   target explicit clients use `--client dsh --client workbuddy --client opencode`
   (repeatable). Use `--scope project --project <dir>` for project-scoped
   WorkBuddy, CodeBuddy, OpenCode or Cursor configs. `--wheel <path>` installs a
   built wheel instead of an editable install. `--no-install --python <path>`
   reuses an existing environment. Do not use the upstream PyPI package: it
   does not contain the SOLIDWORKS 2019/FeatureWorks changes.
4. **DSH:** the installer writes a full MCP + UI bundle to
   `<install-dir>\dsh-solidworks-mcp` (by default
   `%LOCALAPPDATA%\solidworks-mcp\dsh-solidworks-mcp`). Install that directory
   from DSH **Plugins → Add plugin**, or—when the `plugin_manager` tool is
   available—call `action: install_bundle` with that absolute directory as
   `target`. The bundle registers a `@deepseek-ai/dsh-mcp-manager/server` row
   named `mcp-server-solidworks` (so `solidworks` appears in
   **Plugins → Connectors → Custom MCP servers**), keeps the Connectors tab
   enabled, and provides `/solidworks` slash commands plus an update/check
   panel on the plugin's own detail page. Do not hand-edit a DSH profile's
   `package.json` or `cordis.patch.yml`.
5. **WorkBuddy / CodeBuddy / OpenCode:** the installer writes the MCP entry
   into their config (with a timestamped backup). Restart the client or open a
   new session. For WorkBuddy/CodeBuddy/OpenCode skills, `--with-skills` also
   copies this skill into the detected global skill directories; in WorkBuddy
   the MCP panel is under 插件 → MCP 服务器. WorkBuddy's default tool timeout
   may be 30 seconds; long SolidWorks operations may need a larger per-server
   timeout in its MCP settings.
6. Verify with the user's running SOLIDWORKS: in the client call
   `get_status`/`mcp__solidworks__get_status`; for DSH load tools first with
   `mcp__solidworks__load_tools` because the bundle uses on-demand loading.
   Optionally run:

   ```text
   <managed-venv-python> -m solidworks_mcp.server --selftest
   ```

   Report only what you actually observed. A missing SOLIDWORKS, an inactive
   license or a FeatureWorks licence failure is not an installation success.
7. Conflict or failure: do not overwrite an existing `solidworks` entry unless
   the user explicitly confirms (`--force`); show the reported target and the
   installer output. Use `unregister` to remove the entry again; it leaves the
   runtime and other servers in place unless `--remove-runtime` is given.
8. **Updates:** `install.py check-update --json` compares the local plugin and
   MCP versions with `https://atomgit.com/summerwindow741/SolidWorks-MCP`
   (`main`). `install.py upgrade --client auto` downloads changed files from
   the AtomGit API into `%LOCALAPPDATA%\solidworks-mcp\source`, reinstalls the
   isolated MCP venv, and regenerates the DSH bundle; in DSH you can also run
   `/solidworks check` and `/solidworks upgrade`, or use the buttons on the
   plugin page. The installer never overwrites your original checkout.

## Rules

- Preserve unrelated MCP servers and client settings. The installer creates a
  `.bak-<timestamp>` copy before rewriting an existing file.
- Never print, copy or commit tokens or API keys. Use environment variables
  for any credentials.
- Do not claim the MCP is connected from the installer's exit code alone;
  verify in the client or with `get_status` after SOLIDWORKS is running.
