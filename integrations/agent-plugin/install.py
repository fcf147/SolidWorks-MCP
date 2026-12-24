#!/usr/bin/env python3
"""Cross-client installer for the SOLIDWORKS 2019 MCP server.

This file is intentionally standard-library only (Python 3.11+).  It creates
one dedicated runtime environment for the MCP server, then registers that
single absolute command in supported MCP clients:

* DeepSeek Harness (DSH): generates a configuration-only DSH bundle.
* WorkBuddy / CodeBuddy: merges ``mcpServers.solidworks`` into their JSON config.
* OpenCode: merges the local server into ``mcp.servers`` (V2 config).
* Claude Desktop, Cursor and arbitrary ``mcpServers`` JSON files.

Existing configuration is backed up before it is rewritten.  The installer is
idempotent: a second run with the same runtime is a no-op.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

PLUGIN_DIR = Path(__file__).resolve().parent
REPO_ROOT = PLUGIN_DIR.parents[1]
TEMPLATE_DIR = PLUGIN_DIR / "dsh-bundle"
SKILL_DIR = PLUGIN_DIR / "skills" / "solidworks-mcp-install"

SERVER_NAME = "solidworks"
BUNDLE_PACKAGE = "@local/solidworks-mcp-2019"
CLIENTS = ("workbuddy", "codebuddy", "opencode", "dsh", "claude-desktop", "cursor", "generic")
CONFIG_CLIENTS = ("workbuddy", "codebuddy", "opencode", "claude-desktop", "cursor", "generic")
UPDATE_REPO = "summerwindow741/SolidWorks-MCP"
UPDATE_BRANCH = "main"
REPO_URL = "https://atomgit.com/summerwindow741/SolidWorks-MCP"
ATOMGIT_API = "https://api.atomgit.com/api/v5"
UPGRADE_IGNORE_PREFIXES = (".git/", ".venv/", "node_modules/", "__pycache__/")


class InstallError(RuntimeError):
    """A user-facing installation error."""


class ConflictError(InstallError):
    """An existing entry differs and --force was not given."""


class UpdateError(InstallError):
    """Checking or applying an update from AtomGit failed."""


def home_path(home: Path | None = None) -> Path:
    if home is not None:
        return Path(home).expanduser()
    explicit = os.environ.get("USERPROFILE") or os.environ.get("HOME")
    if explicit:
        return Path(explicit).expanduser()
    try:
        return Path.home()
    except RuntimeError:
        pass
    for key in ("LOCALAPPDATA", "APPDATA"):
        value = os.environ.get(key)
        if value:
            parent = Path(value).parent.parent
            if parent.is_dir():
                return parent
    raise InstallError("Cannot determine the home directory; set USERPROFILE or pass --home-dir.")


def default_install_dir(home: Path) -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "solidworks-mcp"
    if os.name == "nt":
        return home / "AppData" / "Local" / "solidworks-mcp"
    return home / ".local" / "share" / "solidworks-mcp"


def runtime_python(install_dir: Path) -> Path:
    venv = Path(install_dir) / "venv"
    if os.name == "nt":
        return venv / "Scripts" / "python.exe"
    return venv / "bin" / "python"


def mcp_args() -> list[str]:
    return ["-m", "solidworks_mcp.server"]


def mcp_env() -> dict[str, str]:
    return {"PYTHONIOENCODING": "utf-8"}


def state_path(install_dir: Path) -> Path:
    return install_dir / "update-state.json"


def read_state(install_dir: Path) -> dict[str, Any]:
    path = state_path(install_dir)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(install_dir: Path, patch: dict[str, Any]) -> dict[str, Any]:
    data = read_state(install_dir)
    data.update(patch)
    data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    path = state_path(install_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_json(path, data)
    return data


def local_versions(source: Path, bundle_dir: Path) -> tuple[str | None, str | None]:
    """Return (mcp_version, plugin_version) from the active source and bundle."""
    mcp_version = None
    pyproject = source / "pyproject.toml"
    if pyproject.is_file():
        match = re.search(r"(?m)^version\s*=\s*['\"]([^'\"]+)['\"]", pyproject.read_text(encoding="utf-8"))
        if match:
            mcp_version = match.group(1)
    plugin_version = None
    package = bundle_dir / "package.json"
    if package.is_file():
        try:
            plugin_version = json.loads(package.read_text(encoding="utf-8")).get("version")
        except (OSError, ValueError):
            pass
    return mcp_version, plugin_version


def workbuddy_entry(python: Path) -> dict[str, Any]:
    """Entry shape used by WorkBuddy (and the generic mcpServers clients)."""
    return {"command": str(python), "args": mcp_args(), "env": mcp_env()}


def codebuddy_entry(python: Path) -> dict[str, Any]:
    entry = workbuddy_entry(python)
    return {"type": "stdio", **entry}


def opencode_entry_v2(python: Path) -> dict[str, Any]:
    return {
        "type": "local",
        "command": [str(python), *mcp_args()],
        "environment": mcp_env(),
        # The server uses the classic MCP initialize handshake; skip the
        # optional 2026-07-28 probe process in OpenCode V2.
        "protocol": "legacy",
    }


def opencode_entry_v1(python: Path) -> dict[str, Any]:
    return {
        "type": "local",
        "command": [str(python), *mcp_args()],
        "environment": mcp_env(),
        "enabled": True,
    }


def _strip_jsonc(text: str) -> str:
    """Remove // and /* */ comments and trailing commas outside strings."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_string = False
    escaped = False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] not in "\r\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(ch)
        i += 1
    without_comments = "".join(out)
    # Trailing commas before a closing brace/bracket are legal in JSONC.
    out = []
    i = 0
    n = len(without_comments)
    in_string = False
    escaped = False
    while i < n:
        ch = without_comments[i]
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue
        if ch == ",":
            j = i + 1
            while j < n and without_comments[j] in " \t\r\n":
                j += 1
            if j < n and without_comments[j] in "}]":
                i += 1
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def read_json(path: Path, *, allow_jsonc: bool = False) -> Any:
    if not path.exists():
        return {}
    try:
        text = path.read_text(encoding="utf-8-sig")
        if allow_jsonc:
            text = _strip_jsonc(text)
        return json.loads(text)
    except (OSError, ValueError) as exc:
        raise InstallError(f"Cannot parse {path}: {exc}. Fix the file or edit it manually.") from exc


def _backup(path: Path) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = path.with_name(f"{path.name}.bak-{stamp}")
    counter = 1
    while target.exists():
        target = path.with_name(f"{path.name}.bak-{stamp}-{counter}")
        counter += 1
    shutil.copy2(path, target)
    return target


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".tmp-{os.getpid()}")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def _check_entry(path: Path, existing: Any, wanted: Any, force: bool) -> bool:
    """Return True when ``wanted`` already exists; raise on a conflict."""
    if existing == wanted:
        return True
    if existing is not None and not force:
        raise ConflictError(
            f"{path}: a different '{SERVER_NAME}' entry already exists; "
            "re-run with --force to replace it (a backup is kept)."
        )
    return False


def update_named_entry(
    path: Path,
    top_key: str,
    entry: dict[str, Any],
    *,
    force: bool = False,
    dry_run: bool = False,
) -> str:
    """Merge entry under data[top_key][SERVER_NAME]. Returns a status line."""
    data = read_json(path)
    if not isinstance(data, dict):
        raise InstallError(f"{path}: expected a JSON object at the top level.")
    servers = data.setdefault(top_key, {})
    if not isinstance(servers, dict):
        raise InstallError(f"{path}: '{top_key}' must be a JSON object.")
    had_existing = servers.get(SERVER_NAME) is not None
    _check_entry(path, servers.get(SERVER_NAME), entry, force)
    if servers.get(SERVER_NAME) == entry:
        return f"up to date: {path}"
    if dry_run:
        return f"would write: {path}"
    backup = _backup(path) if path.exists() else None
    servers[SERVER_NAME] = entry
    _write_json(path, data)
    suffix = f" (backup: {backup.name})" if backup else ""
    verb = "updated" if had_existing else "registered"
    return f"{verb}: {path}{suffix}"


def remove_named_entry(path: Path, top_key: str, *, dry_run: bool = False) -> str:
    if not path.exists():
        return f"not present: {path}"
    data = read_json(path)
    if not isinstance(data, dict) or SERVER_NAME not in (data.get(top_key) or {}):
        return f"not registered: {path}"
    if dry_run:
        return f"would remove '{SERVER_NAME}': {path}"
    backup = _backup(path)
    servers = data[top_key]
    del servers[SERVER_NAME]
    _write_json(path, data)
    return f"removed '{SERVER_NAME}': {path} (backup: {backup.name})"


def read_opencode(path: Path) -> tuple[Any, bool, str]:
    """Return (data, is_v2, had_comments)."""
    if not path.exists():
        return {}, True, False
    text = path.read_text(encoding="utf-8-sig")
    parsed = read_json(path, allow_jsonc=True)
    if not isinstance(parsed, dict):
        raise InstallError(f"{path}: expected a JSON object at the top level.")
    mcp = parsed.get("mcp")
    legacy = False
    if isinstance(mcp, dict) and "servers" not in mcp:
        legacy = any(
            isinstance(value, dict)
            and any(key in value for key in ("command", "type", "url"))
            for value in mcp.values()
        )
    had_comments = ("//" in text or "/*" in text)
    return parsed, not legacy, had_comments


def update_opencode(
    path: Path,
    python: Path,
    *,
    force: bool = False,
    dry_run: bool = False,
) -> str:
    data, is_v2, had_comments = read_opencode(path)
    mcp = data.setdefault("mcp", {})
    if not isinstance(mcp, dict):
        raise InstallError(f"{path}: 'mcp' must be a JSON object.")
    if is_v2:
        servers = mcp.setdefault("servers", {})
        if not isinstance(servers, dict):
            raise InstallError(f"{path}: 'mcp.servers' must be a JSON object.")
        entry = opencode_entry_v2(python)
    else:
        servers = mcp
        entry = opencode_entry_v1(python)
    if servers.get(SERVER_NAME) == entry:
        return f"up to date: {path}"
    _check_entry(path, servers.get(SERVER_NAME), entry, force)
    if dry_run:
        return f"would write: {path}"
    backup = _backup(path) if path.exists() else None
    servers[SERVER_NAME] = entry
    _write_json(path, data)
    suffix = f" (backup: {backup.name})" if backup else ""
    note = " [JSONC comments were normalized to JSON]" if had_comments else ""
    return f"registered: {path}{suffix}{note}"


def remove_opencode(path: Path, *, dry_run: bool = False) -> str:
    if not path.exists():
        return f"not present: {path}"
    data, is_v2, _ = read_opencode(path)
    mcp = data.get("mcp")
    if not isinstance(mcp, dict):
        return f"not registered: {path}"
    container = mcp.get("servers") if is_v2 else mcp
    if not isinstance(container, dict) or SERVER_NAME not in container:
        return f"not registered: {path}"
    if dry_run:
        return f"would remove '{SERVER_NAME}': {path}"
    backup = _backup(path)
    del container[SERVER_NAME]
    _write_json(path, data)
    return f"removed '{SERVER_NAME}': {path} (backup: {backup.name})"


def workbuddy_config(home: Path, scope: str, project: Path) -> Path:
    if scope == "project":
        return project / ".workbuddy" / "mcp.json"
    return home / ".workbuddy" / "mcp.json"


def codebuddy_config(home: Path, scope: str, project: Path) -> Path:
    if scope == "project":
        return project / ".mcp.json"
    for candidate in (
        home / ".codebuddy" / ".mcp.json",
        home / ".codebuddy" / "mcp.json",
        home / ".codebuddy.json",
    ):
        if candidate.exists():
            return candidate
    return home / ".codebuddy" / ".mcp.json"


def opencode_config(home: Path, scope: str, project: Path) -> Path:
    base = home / ".config" / "opencode" if scope == "user" else project
    for name in ("opencode.jsonc", "opencode.json"):
        candidate = base / name
        if candidate.exists():
            return candidate
    return base / "opencode.jsonc"


def claude_desktop_config(home: Path) -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "Claude" / "claude_desktop_config.json"
    return home / ".config" / "Claude" / "claude_desktop_config.json"


def cursor_config(home: Path, scope: str, project: Path) -> Path:
    if scope == "project":
        return project / ".cursor" / "mcp.json"
    return home / ".cursor" / "mcp.json"


def dsh_bundle_config(home: Path, install_dir: Path | None) -> Path:
    return (install_dir or default_install_dir(home)) / "dsh-solidworks-mcp"


def detect_clients(home: Path, project: Path) -> list[str]:
    found: list[str] = []
    if (home / ".workbuddy").exists():
        found.append("workbuddy")
    if (home / ".codebuddy").exists() or (home / ".codebuddy.json").exists():
        found.append("codebuddy")
    if shutil.which("opencode") or (home / ".config" / "opencode").exists():
        found.append("opencode")
    if os.environ.get("DSH_PROFILE") or (home / ".dsh").exists():
        found.append("dsh")
    if claude_desktop_config(home).parent.exists():
        found.append("claude-desktop")
    if (home / ".cursor").exists():
        found.append("cursor")
    return found


def _copy_replace(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def generate_dsh_bundle(
    dest: Path,
    python: Path,
    *,
    template_dir: Path = TEMPLATE_DIR,
    install_dir: Path | None = None,
    source: Path | None = None,
    installer: Path | None = None,
    dry_run: bool = False,
) -> Path:
    """Render the DSH configuration-only bundle with an absolute Python path."""
    if not (template_dir / "package.json").is_file():
        raise InstallError(f"DSH template is missing: {template_dir}")
    package = json.loads((template_dir / "package.json").read_text(encoding="utf-8"))
    if package.get("name") != BUNDLE_PACKAGE:
        raise InstallError(f"Unexpected DSH bundle template: {template_dir}")
    dest = Path(dest)
    if dry_run:
        return dest
    dest.mkdir(parents=True, exist_ok=True)
    runtime_dir = Path(install_dir) if install_dir else Path(python).parent.parent.parent
    source_dir = Path(source) if source else REPO_ROOT
    python_text = Path(python).as_posix()
    yaml_text = python_text.replace("'", "''")
    for src in sorted(template_dir.rglob("*")):
        if src.is_dir():
            continue
        rel = src.relative_to(template_dir)
        is_template = src.name.endswith(".tmpl")
        target_rel = rel.with_name(rel.name[:-5]) if is_template else rel
        dst = dest / target_rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if is_template or src.suffix.lower() in (".md", ".json", ".yml", ".yaml", ".txt"):
            text = src.read_text(encoding="utf-8")
            text = text.replace("__SOLIDWORKS_MCP_PYTHON__", yaml_text if is_template else python_text)
            dst.write_text(text, encoding="utf-8")
        else:
            shutil.copy2(src, dst)
    runtime = {
        "python": str(Path(python)),
        "installer": str(Path(installer) if installer else PLUGIN_DIR / "install.py"),
        "source": str(source_dir),
        "runtimeDir": str(runtime_dir),
        "bundleDir": str(dest),
        "serverName": SERVER_NAME,
        "bundlePackage": BUNDLE_PACKAGE,
        "repo": UPDATE_REPO,
        "branch": UPDATE_BRANCH,
        "repoUrl": REPO_URL,
    }
    _write_json(dest / "runtime.json", runtime)
    return dest


def _run(cmd: list[str], *, dry_run: bool = False) -> None:
    print("+ " + " ".join(str(part) for part in cmd))
    if dry_run:
        return
    try:
        subprocess.run([str(part) for part in cmd], check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise InstallError(f"Command failed: {' '.join(cmd)}: {exc}") from exc


def ensure_runtime(args: argparse.Namespace, home: Path) -> Path:
    """Create/reuse the dedicated venv and install the MCP package."""
    install_dir = Path(args.install_dir).expanduser() if args.install_dir else default_install_dir(home)
    if args.python:
        python = Path(args.python).expanduser()
        if not args.dry_run and not python.is_file():
            raise InstallError(f"Python executable does not exist: {python}")
        return python
    python = runtime_python(install_dir)
    if args.no_install or args.dry_run:
        if not args.dry_run and not python.is_file():
            raise InstallError(
                f"Managed runtime not found at {python}; run without --no-install first."
            )
        return python
    source = Path(args.source).expanduser() if args.source else REPO_ROOT
    wheel = Path(args.wheel).expanduser() if args.wheel else None
    if wheel is not None and not wheel.is_file():
        raise InstallError(f"Wheel does not exist: {wheel}")
    if wheel is None and not (source / "pyproject.toml").is_file():
        raise InstallError(
            f"Not a SolidWorks MCP checkout: {source} (missing pyproject.toml); pass --source or --wheel."
        )
    uv = shutil.which("uv")
    if not python.is_file():
        install_dir.mkdir(parents=True, exist_ok=True)
        if uv:
            _run([uv, "venv", str(install_dir / "venv"), "--python", sys.executable])
        else:
            _run([sys.executable, "-m", "venv", str(install_dir / "venv")])
    if wheel is not None:
        if uv:
            cmd = [uv, "pip", "install", "--python", str(python), "--reinstall", str(wheel)]
        else:
            cmd = [str(python), "-m", "pip", "install", "--force-reinstall", str(wheel)]
    else:
        if uv:
            cmd = [uv, "pip", "install", "--python", str(python), "-e", str(source)]
        else:
            cmd = [str(python), "-m", "pip", "install", "-e", str(source)]
    _run(cmd)
    _run([str(python), "-c", "import solidworks_mcp; print('solidworks_mcp', solidworks_mcp.__version__)"])
    return python


def _read_registration(kind: str, path: Path, python: Path) -> tuple[str, Any]:
    """Return (state, existing_entry) for status/unregister helpers."""
    if kind == "opencode":
        if not path.exists():
            return "file missing", None
        data, is_v2, _ = read_opencode(path)
        mcp = data.get("mcp")
        container = mcp.get("servers") if is_v2 and isinstance(mcp, dict) else mcp
        existing = container.get(SERVER_NAME) if isinstance(container, dict) else None
        wanted = opencode_entry_v2(python) if is_v2 else opencode_entry_v1(python)
    else:
        if not path.exists():
            return "file missing", None
        data = read_json(path)
        servers = data.get("mcpServers") if isinstance(data, dict) else None
        existing = servers.get(SERVER_NAME) if isinstance(servers, dict) else None
        wanted = codebuddy_entry(python) if kind == "codebuddy" else workbuddy_entry(python)
    if existing is None:
        return "not registered", None
    return ("registered" if existing == wanted else "registered (different entry)"), existing


def _copy_skill(dest_root: Path, *, dry_run: bool = False) -> str:
    dest = dest_root / "solidworks-mcp-install"
    if dry_run:
        return f"would install skill: {dest}"
    dest.mkdir(parents=True, exist_ok=True)
    taken = _backup(dest / "SKILL.md") if (dest / "SKILL.md").exists() else None
    _copy_replace(SKILL_DIR / "SKILL.md", dest / "SKILL.md")
    suffix = f" (backup: {taken.name})" if taken else ""
    return f"installed skill: {dest}{suffix}"


def install_command(args: argparse.Namespace, home: Path, project: Path, clients: list[str]) -> int:
    errors = 0
    python = ensure_runtime(args, home)
    install_dir = Path(args.install_dir).expanduser() if args.install_dir else default_install_dir(home)
    source_dir = Path(args.source).expanduser() if args.source else REPO_ROOT
    template_dir = Path(args.template_dir).expanduser() if getattr(args, "template_dir", None) else (
        source_dir / "integrations" / "agent-plugin" / "dsh-bundle"
    )
    if not (template_dir / "package.json").is_file():
        template_dir = TEMPLATE_DIR
    installer_script = Path(args.installer).expanduser() if getattr(args, "installer", None) else PLUGIN_DIR / "install.py"
    print(f"Runtime Python: {python}")
    for client in clients:
        try:
            if client == "dsh":
                dest = dsh_bundle_config(home, Path(args.install_dir).expanduser() if args.install_dir else None)
                if args.dsh_bundle_out:
                    dest = Path(args.dsh_bundle_out).expanduser()
                if args.dry_run:
                    print(f"DSH bundle would be generated at: {dest}")
                else:
                    generate_dsh_bundle(
                        dest, python,
                        template_dir=template_dir,
                        install_dir=install_dir,
                        source=source_dir,
                        installer=installer_script,
                    )
                    print(f"DSH bundle generated: {dest}")
                    print("  Install it in DSH: Plugins → Add plugin → select this directory (or plugin_manager install_bundle).")
            elif client == "workbuddy":
                path = workbuddy_config(home, args.scope, project)
                print(update_named_entry(path, "mcpServers", workbuddy_entry(python), force=args.force, dry_run=args.dry_run))
            elif client == "codebuddy":
                path = codebuddy_config(home, args.scope, project)
                print(update_named_entry(path, "mcpServers", codebuddy_entry(python), force=args.force, dry_run=args.dry_run))
            elif client == "opencode":
                path = Path(args.opencode_config).expanduser() if args.opencode_config else opencode_config(home, args.scope, project)
                print(update_opencode(path, python, force=args.force, dry_run=args.dry_run))
            elif client == "claude-desktop":
                path = claude_desktop_config(home)
                print(update_named_entry(path, "mcpServers", workbuddy_entry(python), force=args.force, dry_run=args.dry_run))
            elif client == "cursor":
                path = cursor_config(home, args.scope, project)
                print(update_named_entry(path, "mcpServers", workbuddy_entry(python), force=args.force, dry_run=args.dry_run))
            elif client == "generic":
                if not args.config:
                    raise InstallError("--client generic requires --config <path-to-json>.")
                print(update_named_entry(Path(args.config).expanduser(), "mcpServers", workbuddy_entry(python), force=args.force, dry_run=args.dry_run))
            else:
                raise InstallError(f"Unknown client: {client}")
        except InstallError as exc:
            if getattr(args, "command", "") == "upgrade" and isinstance(exc, ConflictError):
                # An existing entry owned by another setup (for example WorkBuddy
                # pointing at an older checkout) must not turn a successful DSH
                # upgrade into a reported failure. Leave that client untouched.
                print(f"WARNING [{client}]: {exc}; existing entry left unchanged", file=sys.stderr)
            else:
                print(f"ERROR [{client}]: {exc}", file=sys.stderr)
                errors += 1
    if args.with_skills and not args.dry_run:
        for client in clients:
            try:
                if client == "workbuddy":
                    print(_copy_skill(home / ".workbuddy" / "skills"))
                elif client == "opencode":
                    print(_copy_skill(home / ".config" / "opencode" / "skills"))
                elif client == "codebuddy":
                    print(_copy_skill(home / ".codebuddy" / "skills"))
            except (OSError, InstallError) as exc:
                print(f"ERROR [skill {client}]: {exc}", file=sys.stderr)
                errors += 1
    if not args.dry_run and "dsh" in clients:
        dest = Path(args.dsh_bundle_out).expanduser() if args.dsh_bundle_out else dsh_bundle_config(home, install_dir)
        mcp_version, plugin_version = local_versions(source_dir, dest)
        state = read_state(install_dir)
        state.update({
            "python": str(python),
            "installer": str(installer_script),
            "source": str(source_dir),
            "bundleDir": str(dest),
            "runtimeDir": str(install_dir),
            "templateDir": str(template_dir),
            "mcpVersion": mcp_version,
            "pluginVersion": plugin_version,
            "repo": UPDATE_REPO,
            "branch": UPDATE_BRANCH,
            "repoUrl": REPO_URL,
        })
        write_state(install_dir, state)
    return 1 if errors else 0


def status_command(args: argparse.Namespace, home: Path, project: Path, clients: list[str]) -> int:
    install_dir = Path(args.install_dir).expanduser() if args.install_dir else default_install_dir(home)
    python = Path(args.python).expanduser() if args.python else runtime_python(install_dir)
    print(f"Runtime Python: {python} ({'exists' if python.is_file() else 'missing'})")
    for client in clients:
        if client == "dsh":
            dest = Path(args.dsh_bundle_out).expanduser() if args.dsh_bundle_out else dsh_bundle_config(home, install_dir)
            package = dest / "package.json"
            state = "generated" if package.is_file() else "not generated"
            print(f"dsh: {state} -> {dest}")
            continue
        if client == "workbuddy":
            path = workbuddy_config(home, args.scope, project)
        elif client == "codebuddy":
            path = codebuddy_config(home, args.scope, project)
        elif client == "opencode":
            path = Path(args.opencode_config).expanduser() if args.opencode_config else opencode_config(home, args.scope, project)
        elif client == "claude-desktop":
            path = claude_desktop_config(home)
        elif client == "cursor":
            path = cursor_config(home, args.scope, project)
        elif client == "generic":
            if not args.config:
                print("ERROR [generic]: --config is required", file=sys.stderr)
                continue
            path = Path(args.config).expanduser()
        else:
            continue
        try:
            state, _ = _read_registration(client, path, python)
            print(f"{client}: {state} -> {path}")
        except InstallError as exc:
            print(f"ERROR [{client}]: {exc}", file=sys.stderr)
    return 0


def unregister_command(args: argparse.Namespace, home: Path, project: Path, clients: list[str]) -> int:
    errors = 0
    for client in clients:
        try:
            if client == "dsh":
                dest = Path(args.dsh_bundle_out).expanduser() if args.dsh_bundle_out else dsh_bundle_config(home, Path(args.install_dir).expanduser() if args.install_dir else None)
                package = dest / "package.json"
                if not package.is_file():
                    print(f"dsh bundle not present: {dest}")
                else:
                    try:
                        bundle_name = json.loads(package.read_text(encoding="utf-8")).get("name")
                    except (OSError, ValueError):
                        bundle_name = None
                    if bundle_name != BUNDLE_PACKAGE:
                        raise InstallError(f"Refusing to delete {dest}: it is not the generated SolidWorks bundle.")
                    if args.dry_run:
                        print(f"would remove DSH bundle: {dest}")
                    else:
                        shutil.rmtree(dest)
                        print(f"removed DSH bundle: {dest}")
            elif client == "workbuddy":
                print(remove_named_entry(workbuddy_config(home, args.scope, project), "mcpServers", dry_run=args.dry_run))
            elif client == "codebuddy":
                print(remove_named_entry(codebuddy_config(home, args.scope, project), "mcpServers", dry_run=args.dry_run))
            elif client == "opencode":
                path = Path(args.opencode_config).expanduser() if args.opencode_config else opencode_config(home, args.scope, project)
                print(remove_opencode(path, dry_run=args.dry_run))
            elif client == "claude-desktop":
                print(remove_named_entry(claude_desktop_config(home), "mcpServers", dry_run=args.dry_run))
            elif client == "cursor":
                print(remove_named_entry(cursor_config(home, args.scope, project), "mcpServers", dry_run=args.dry_run))
            elif client == "generic":
                if not args.config:
                    raise InstallError("--client generic requires --config <path-to-json>.")
                print(remove_named_entry(Path(args.config).expanduser(), "mcpServers", dry_run=args.dry_run))
            else:
                raise InstallError(f"Unknown client: {client}")
        except InstallError as exc:
            print(f"ERROR [{client}]: {exc}", file=sys.stderr)
            errors += 1
    if args.remove_runtime:
        install_dir = Path(args.install_dir).expanduser() if args.install_dir else default_install_dir(home)
        if install_dir.exists():
            if args.dry_run:
                print(f"would remove runtime: {install_dir}")
            else:
                shutil.rmtree(install_dir)
                print(f"removed runtime: {install_dir}")
    return 1 if errors else 0


def _api_get_json(path: str, *, repo: str = UPDATE_REPO, token: str | None = None, timeout: int = 20) -> Any:
    url = f"{ATOMGIT_API}/repos/{repo}/{path.lstrip('/')}"
    headers = {"Accept": "application/json", "User-Agent": "solidworks-mcp-agent-plugin"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise UpdateError(f"AtomGit API request failed ({path}): {exc}") from exc


def _api_file_bytes(path: str, ref: str, *, repo: str = UPDATE_REPO, token: str | None = None) -> bytes:
    query = urllib.parse.urlencode({"ref": ref})
    data = _api_get_json(f"contents/{path}?{query}", repo=repo, token=token)
    if not isinstance(data, dict) or data.get("encoding") != "base64" or "content" not in data:
        raise UpdateError(f"Unexpected content response for {path} ({ref})")
    try:
        return base64.b64decode(data["content"])
    except ValueError as exc:
        raise UpdateError(f"Cannot decode {path} ({ref}): {exc}") from exc


def _api_file_text(path: str, ref: str, *, repo: str = UPDATE_REPO, token: str | None = None) -> str:
    try:
        return _api_file_bytes(path, ref, repo=repo, token=token).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UpdateError(f"Cannot decode UTF-8 text for {path} ({ref}): {exc}") from exc


def _remote_head(repo: str, branch: str, token: str | None) -> dict[str, str]:
    data = _api_get_json(f"branches/{urllib.parse.quote(branch, safe='')}", repo=repo, token=token)
    if not isinstance(data, dict) or not isinstance(data.get("commit"), dict):
        raise UpdateError(f"Unexpected branch response for {repo}@{branch}")
    raw = data["commit"]
    commit = raw.get("commit") if isinstance(raw.get("commit"), dict) else raw
    sha = raw.get("id") or raw.get("sha") or commit.get("sha") or ""
    if not sha:
        raise UpdateError(f"No commit SHA for {repo}@{branch}")
    return {
        "sha": sha,
        "message": commit.get("message") or "",
        "date": commit.get("authored_date")
        or commit.get("committed_date")
        or (commit.get("author", {}).get("date") if isinstance(commit.get("author"), dict) else "")
        or "",
    }


def _remote_versions(sha: str, repo: str, token: str | None) -> tuple[str | None, str | None]:
    mcp_version = None
    plugin_version = None
    try:
        text = _api_file_text("pyproject.toml", sha, repo=repo, token=token)
        match = re.search(r"(?m)^version\s*=\s*['\"]([^'\"]+)['\"]", text)
        if match:
            mcp_version = match.group(1)
    except UpdateError:
        pass
    try:
        text = _api_file_text("integrations/agent-plugin/dsh-bundle/package.json", sha, repo=repo, token=token)
        plugin_version = json.loads(text).get("version")
    except (UpdateError, ValueError):
        pass
    return mcp_version, plugin_version


def _version_tuple(version: str | None) -> tuple[int, ...]:
    if not version:
        return (0,)
    head = version.split("+", 1)[0]
    parts: list[int] = []
    for chunk in re.split(r"[.\-]", head):
        if chunk.isdigit():
            parts.append(int(chunk))
        else:
            break
    return tuple(parts) or (0,)


def _version_newer(latest: str | None, current: str | None) -> bool:
    if not latest:
        return False
    if not current:
        return True
    return _version_tuple(latest) > _version_tuple(current)


def _download_tree(sha: str, repo: str, token: str | None) -> list[dict[str, Any]]:
    blobs: list[dict[str, Any]] = []
    page = 1
    while True:
        query = urllib.parse.urlencode({"recursive": 1, "per_page": 100, "page": page})
        data = _api_get_json(f"git/trees/{sha}?{query}", repo=repo, token=token)
        entries = data.get("tree") if isinstance(data, dict) else None
        if not isinstance(entries, list) or not entries:
            break
        blobs.extend(item for item in entries if item.get("type") == "blob" and isinstance(item.get("path"), str))
        if len(entries) < 100:
            break
        page += 1
        if page > 50:
            raise UpdateError("Repository tree is too large to upgrade safely.")
    return blobs


def _git_blob_sha(content: bytes) -> str:
    """Git blob object id of file content, matching the tree API's ``sha``."""
    header = f"blob {len(content)}\0".encode("ascii")
    return hashlib.sha1(header + content).hexdigest()


def _safe_tree_path(path: str) -> bool:
    if not path or path.startswith("/") or "\\" in path:
        return False
    pure = Path(path)
    if ".." in pure.parts:
        return False
    return not any(path.startswith(prefix) for prefix in UPGRADE_IGNORE_PREFIXES)


def check_update_command(args: argparse.Namespace, home: Path, project: Path, clients: list[str]) -> int:
    install_dir = Path(args.install_dir).expanduser() if args.install_dir else default_install_dir(home)
    bundle_dir = Path(args.dsh_bundle_out).expanduser() if args.dsh_bundle_out else dsh_bundle_config(home, install_dir)
    repo = args.update_repo or UPDATE_REPO
    branch = args.update_branch or UPDATE_BRANCH
    token = os.environ.get("ATOMGIT_TOKEN") or None
    state = read_state(install_dir)
    mcp_current, plugin_current = local_versions(Path(args.source).expanduser() if args.source else REPO_ROOT, bundle_dir)
    if not mcp_current:
        mcp_current = state.get("mcpVersion")
    if not plugin_current:
        plugin_current = state.get("pluginVersion")
    head = _remote_head(repo, branch, token)
    mcp_latest, plugin_latest = _remote_versions(head["sha"], repo, token)
    commit = state.get("commit")
    plugin_update = _version_newer(plugin_latest, plugin_current) or (
        bool(commit) and commit != head["sha"] and plugin_latest == plugin_current
    )
    mcp_update = _version_newer(mcp_latest, mcp_current) or (
        bool(commit) and commit != head["sha"] and mcp_latest == mcp_current
    )
    info = {
        "repo": repo,
        "branch": branch,
        "repoUrl": f"https://atomgit.com/{repo}",
        "current": {"mcpVersion": mcp_current, "pluginVersion": plugin_current, "commit": commit},
        "latest": {
            "mcpVersion": mcp_latest,
            "pluginVersion": plugin_latest,
            "commit": head["sha"],
            "message": head["message"],
            "date": head["date"],
        },
        "pluginUpdate": plugin_update,
        "mcpUpdate": mcp_update,
        "updateAvailable": bool(plugin_update or mcp_update),
        "checkedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    write_state(install_dir, {"lastCheck": info, "repo": repo, "branch": branch})
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        print(f"Repository: https://atomgit.com/{repo}@{branch}")
        print(f"Current: plugin={plugin_current or 'unknown'}  mcp={mcp_current or 'unknown'}  commit={commit or 'unknown'}")
        print(f"Latest:  plugin={plugin_latest or 'unknown'}  mcp={mcp_latest or 'unknown'}  commit={head['sha'][:12]}")
        if head["message"]:
            print(f"Latest commit: {head['message'].strip().splitlines()[0]}")
        print("Update available: " + ("yes" if info["updateAvailable"] else "no"))
        if info["updateAvailable"]:
            print("  Run: python integrations/agent-plugin/install.py upgrade --client auto")
    return 0


def upgrade_command(args: argparse.Namespace, home: Path, project: Path, clients: list[str]) -> int:
    install_dir = Path(args.install_dir).expanduser() if args.install_dir else default_install_dir(home)
    repo = args.update_repo or UPDATE_REPO
    branch = args.update_branch or UPDATE_BRANCH
    token = os.environ.get("ATOMGIT_TOKEN") or None
    head = _remote_head(repo, branch, token)
    sha = head["sha"]
    state = read_state(install_dir)
    if not args.force:
        mcp_latest, plugin_latest = _remote_versions(sha, repo, token)
        mcp_current, plugin_current = local_versions(
            Path(args.source).expanduser() if args.source else REPO_ROOT,
            dsh_bundle_config(home, install_dir),
        )
        if plugin_latest and plugin_current and _version_tuple(plugin_latest) < _version_tuple(plugin_current):
            raise UpdateError(
                f"Upstream plugin version {plugin_latest} is older than installed {plugin_current}; "
                "re-run with --force to install it anyway."
            )
    tree = _download_tree(sha, repo, token)
    blobs = [item for item in tree if _safe_tree_path(item["path"])]
    managed_source = install_dir / "source"
    staging = install_dir / "updates" / f"staging-{sha[:12]}"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, exist_ok=True)

    changed: list[dict[str, Any]] = []
    for item in blobs:
        rel = item["path"]
        target = staging / rel
        previous = managed_source / rel
        local_sha = None
        if previous.is_file():
            local_sha = _git_blob_sha(previous.read_bytes())
        else:
            fallback = REPO_ROOT / rel
            if fallback.is_file():
                local_sha = _git_blob_sha(fallback.read_bytes())
        remote_sha = item.get("sha")
        if local_sha is not None and remote_sha == local_sha:
            source_file = previous if previous.is_file() else REPO_ROOT / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_file, target)
        else:
            changed.append(item)

    print(f"Upstream commit: {sha[:12]} ({len(blobs)} files, {len(changed)} changed)")
    if args.dry_run:
        print("Dry run: no files written.")
        for item in changed[:30]:
            print("  would update: " + item["path"])
        if len(changed) > 30:
            print(f"  ... and {len(changed) - 30} more")
        return 0

    def fetch_blob(item: dict[str, Any]) -> None:
        rel = item["path"]
        content = _api_file_bytes(rel, sha, repo=repo, token=token)
        target = staging / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    if changed:
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(fetch_blob, changed))

    if managed_source.exists():
        backup = install_dir / f"source.bak-{time.strftime('%Y%m%d-%H%M%S')}"
        managed_source.rename(backup)
        backups = sorted(install_dir.glob("source.bak-*"), key=lambda p: p.stat().st_mtime)
        for old in backups[:-3]:
            shutil.rmtree(old, ignore_errors=True)
    staging.rename(managed_source)
    print(f"Managed source updated: {managed_source}")

    upgrade_args = argparse.Namespace(**vars(args))
    upgrade_args.source = str(managed_source)
    upgrade_args.wheel = None
    upgrade_args.python = None
    upgrade_args.no_install = False
    upgrade_args.dry_run = False
    upstream_template = managed_source / "integrations" / "agent-plugin" / "dsh-bundle"
    if (upstream_template / "package.json").is_file():
        upgrade_args.template_dir = str(upstream_template)
    upstream_installer = managed_source / "integrations" / "agent-plugin" / "install.py"
    if upstream_installer.is_file():
        # Persist the upgraded installer so future update checks/one-click upgrades
        # run the new logic without touching the user's original checkout.
        managed_installer = install_dir / "installer.py"
        shutil.copy2(upstream_installer, managed_installer)
        upgrade_args.installer = str(managed_installer)
    result = install_command(upgrade_args, home, project, clients)
    if result != 0:
        return result
    mcp_version, plugin_version = local_versions(managed_source, dsh_bundle_config(home, install_dir))
    write_state(install_dir, {
        "commit": sha,
        "commitMessage": head["message"],
        "mcpVersion": mcp_version,
        "pluginVersion": plugin_version,
        "source": str(managed_source),
        "installer": str(install_dir / "installer.py") if (install_dir / "installer.py").is_file() else str(PLUGIN_DIR / "install.py"),
        "upgradedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    })
    print(f"Upgrade complete: plugin={plugin_version} mcp={mcp_version} commit={sha[:12]}")
    return 0


def _parse_clients(values: list[str] | None, home: Path, project: Path) -> list[str]:
    raw: list[str] = []
    for value in values or ["auto"]:
        raw.extend(part.strip().lower() for part in value.replace(";", ",").split(",") if part.strip())
    if not raw:
        raw = ["auto"]
    clients: list[str] = []
    for item in raw:
        if item == "auto":
            candidates = detect_clients(home, project)
            if "dsh" not in candidates:
                candidates.append("dsh")
            for candidate in candidates:
                if candidate not in clients:
                    clients.append(candidate)
        elif item == "all":
            for candidate in ("workbuddy", "codebuddy", "opencode", "dsh", "claude-desktop", "cursor"):
                if candidate not in clients:
                    clients.append(candidate)
        elif item in CLIENTS:
            if item not in clients:
                clients.append(item)
        else:
            raise InstallError(f"Unknown client '{item}'. Choose from: auto, all, {', '.join(CLIENTS)}.")
    return clients


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="install.py",
        description="Install and register the SOLIDWORKS 2019 MCP server (DSH, WorkBuddy, CodeBuddy, OpenCode, Claude Desktop, Cursor).",
    )
    parser.add_argument(
        "command", nargs="?",
        choices=("install", "status", "unregister", "check-update", "upgrade"),
        default="install",
    )
    parser.add_argument("--client", action="append", help="auto, all, or one of: " + ", ".join(CLIENTS) + " (repeatable/comma-separated)")
    parser.add_argument("--scope", choices=("user", "project"), default="user", help="user config or project-local config (default: user)")
    parser.add_argument("--project", help="project root for --scope project (default: current directory)")
    parser.add_argument("--install-dir", help="managed runtime parent (default: %%LOCALAPPDATA%%\\solidworks-mcp)")
    parser.add_argument("--source", help="SolidWorks MCP checkout to install editable (default: repository root)")
    parser.add_argument("--template-dir", help="directory containing the DSH bundle template (default: <source>/integrations/agent-plugin/dsh-bundle)")
    parser.add_argument("--installer", help="installer script path recorded in update state")
    parser.add_argument("--wheel", help="built wheel to install instead of the editable checkout")
    parser.add_argument("--python", help="use this existing Python executable for the MCP command instead of creating a venv")
    parser.add_argument("--opencode-config", help="explicit OpenCode config path")
    parser.add_argument("--config", help="JSON config path for --client generic")
    parser.add_argument("--dsh-bundle-out", help="directory for the generated DSH bundle")
    parser.add_argument("--home-dir", help="override home directory (for tests or portable setups)")
    parser.add_argument("--force", action="store_true", help="replace a conflicting solidworks entry (keeps a backup)")
    parser.add_argument("--no-install", action="store_true", help="reuse the managed runtime; do not create/install packages")
    parser.add_argument("--dry-run", action="store_true", help="show what would change; write nothing")
    parser.add_argument("--with-skills", action="store_true", help="also copy the agent skill into WorkBuddy/CodeBuddy/OpenCode global skill dirs")
    parser.add_argument("--remove-runtime", action="store_true", help="with unregister: remove the managed runtime directory")
    parser.add_argument("--json", action="store_true", help="with check-update: print machine-readable JSON")
    parser.add_argument("--update-repo", help=f"AtomGit owner/repo for update checks (default: {UPDATE_REPO})")
    parser.add_argument("--update-branch", help=f"branch for update checks (default: {UPDATE_BRANCH})")
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass
    args = build_parser().parse_args(argv)
    home = home_path(args.home_dir)
    project = Path(args.project).expanduser().resolve() if args.project else Path.cwd()
    try:
        clients = _parse_clients(args.client, home, project)
    except InstallError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    try:
        if args.command == "install":
            return install_command(args, home, project, clients)
        if args.command == "status":
            return status_command(args, home, project, clients)
        if args.command == "check-update":
            return check_update_command(args, home, project, clients)
        if args.command == "upgrade":
            return upgrade_command(args, home, project, clients)
        return unregister_command(args, home, project, clients)
    except InstallError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
