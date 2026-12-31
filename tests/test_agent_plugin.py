"""Tests for the cross-client agent installer (no SolidWorks required)."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
INSTALLER = ROOT / "integrations" / "agent-plugin" / "install.py"
PLUGIN = ROOT / "integrations" / "agent-plugin"


def _load_installer():
    spec = importlib.util.spec_from_file_location("sw_agent_plugin_installer", INSTALLER)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_agent_plugin_files_present():
    assert INSTALLER.is_file()
    assert (PLUGIN / "README.md").is_file()
    assert (PLUGIN / "skills" / "solidworks-mcp-install" / "SKILL.md").is_file()
    package = json.loads((PLUGIN / "dsh-bundle" / "package.json").read_text(encoding="utf-8"))
    assert package["name"] == "@local/solidworks-mcp-2019"
    assert package["dsh"]["bundle"]["patch"] == "./cordis.patch.yml"
    assert "./icon" in package["exports"]
    assert "./locale/*.json" in package["exports"]
    assert "cordis.patch.yml" in package["files"]
    for locale in ("en", "zh"):
        meta = json.loads((PLUGIN / "dsh-bundle" / "locale" / f"{locale}.json").read_text(encoding="utf-8"))["meta"]
        assert meta["title"] and meta["description"]
        assert meta["detail"] in ("docs/DETAIL.md", "docs/DETAIL.zh.md")
        assert (PLUGIN / "dsh-bundle" / meta["detail"]).is_file()
    assert not (PLUGIN / "dsh-bundle" / "cordis.patch.yml").exists()
    assert (PLUGIN / "dsh-bundle" / "cordis.patch.yml.tmpl").is_file()
    assert (PLUGIN / "dsh-bundle" / "icon.svg").stat().st_size < 256 * 1024


def test_dsh_bundle_generation_replaces_path_and_renders_patch(tmp_path):
    installer = _load_installer()
    python = tmp_path / "O'Brien" / "python.exe"
    dest = tmp_path / "generated-bundle"
    installer.generate_dsh_bundle(dest, python)
    assert (dest / "package.json").is_file()
    assert (dest / "cordis.patch.yml").is_file()
    assert not (dest / "cordis.patch.yml.tmpl").exists()
    patch = (dest / "cordis.patch.yml").read_text(encoding="utf-8")
    expected = python.as_posix().replace("'", "''")
    assert f"command: '{expected}'" in patch
    assert "__SOLIDWORKS_MCP_PYTHON__" not in patch
    assert "serverName: solidworks" in patch
    assert "transport: stdio" in patch
    assert "toolLoading: on-demand" in patch
    assert "mcp__solidworks__load_tools" in (dest / "locale" / "zh.json").read_text(encoding="utf-8")
    assert python.as_posix() in (dest / "README.md").read_text(encoding="utf-8")
    assert (dest / "icon.svg").read_bytes().startswith(b"<svg")


def test_config_mergers_are_idempotent_and_back_up(tmp_path):
    installer = _load_installer()
    python = tmp_path / "venv" / "Scripts" / "python.exe"

    wb = tmp_path / "home" / ".workbuddy" / "mcp.json"
    wb.parent.mkdir(parents=True)
    wb.write_text(json.dumps({"mcpServers": {"other": {"command": "x", "args": []}}, "extra": {"keep": True}}), encoding="utf-8")
    msg = installer.update_named_entry(wb, "mcpServers", installer.workbuddy_entry(python))
    assert "registered" in msg
    data = json.loads(wb.read_text(encoding="utf-8"))
    assert data["mcpServers"]["other"] == {"command": "x", "args": []}
    assert data["extra"] == {"keep": True}
    assert data["mcpServers"]["solidworks"]["command"] == str(python)
    assert data["mcpServers"]["solidworks"]["args"] == ["-m", "solidworks_mcp.server"]
    assert list(wb.parent.glob("mcp.json.bak-*"))
    assert "up to date" in installer.update_named_entry(wb, "mcpServers", installer.workbuddy_entry(python))
    with pytest.raises(installer.ConflictError):
        installer.update_named_entry(wb, "mcpServers", installer.workbuddy_entry(tmp_path / "other-python.exe"))
    assert "updated" in installer.update_named_entry(
        wb, "mcpServers", installer.workbuddy_entry(tmp_path / "other-python.exe"), force=True
    )
    assert json.loads(wb.read_text(encoding="utf-8"))["mcpServers"]["solidworks"]["command"].endswith("other-python.exe")
    assert len(list(wb.parent.glob("mcp.json.bak-*"))) >= 2

    oc = tmp_path / "home" / ".config" / "opencode" / "opencode.json"
    oc.parent.mkdir(parents=True)
    oc.write_text(json.dumps({"$schema": "https://opencode.ai/config.json", "provider": {"keep": True}}), encoding="utf-8")
    assert "registered" in installer.update_opencode(oc, python)
    data = json.loads(oc.read_text(encoding="utf-8"))
    assert data["provider"] == {"keep": True}
    entry = data["mcp"]["servers"]["solidworks"]
    assert entry["type"] == "local"
    assert entry["command"] == [str(python), "-m", "solidworks_mcp.server"]
    assert entry["protocol"] == "legacy"
    assert entry["environment"] == {"PYTHONIOENCODING": "utf-8"}
    assert "up to date" in installer.update_opencode(oc, python)
    with pytest.raises(installer.ConflictError):
        installer.update_opencode(oc, tmp_path / "other-python.exe")

    # Legacy OpenCode layout: mcp.<server> directly.
    legacy = tmp_path / "legacy-opencode.json"
    legacy.write_text(json.dumps({"mcp": {"existing": {"type": "local", "command": ["x"]}}}), encoding="utf-8")
    installer.update_opencode(legacy, python)
    data = json.loads(legacy.read_text(encoding="utf-8"))
    assert "servers" not in data["mcp"]
    assert data["mcp"]["existing"]["command"] == ["x"]
    assert data["mcp"]["solidworks"]["type"] == "local"
    assert data["mcp"]["solidworks"]["enabled"] is True


def test_opencode_jsonc_comments_are_accepted_and_backed_up(tmp_path):
    installer = _load_installer()
    path = tmp_path / "opencode.jsonc"
    path.write_text(
        '{\n  // existing config\n  "$schema": "https://opencode.ai/config.json",\n  "mcp": {"servers": {"other": {"type": "remote", "url": "https://example.test/mcp",},},},\n}\n',
        encoding="utf-8",
    )
    installer.update_opencode(path, tmp_path / "python.exe")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["mcp"]["servers"]["other"]["url"] == "https://example.test/mcp"
    assert "solidworks" in data["mcp"]["servers"]
    assert list(tmp_path.glob("opencode.jsonc.bak-*"))


def test_upgrade_does_not_fail_on_other_client_conflict(tmp_path, monkeypatch, capsys):
    """WorkBuddy's own older entry must not make a DSH upgrade exit non-zero."""
    installer = _load_installer()
    args = installer.build_parser().parse_args([
        "upgrade", "--client", "workbuddy", "--client", "dsh",
        "--install-dir", str(tmp_path / "runtime"), "--dsh-bundle-out", str(tmp_path / "bundle"),
    ])
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(installer, "ensure_runtime", lambda args, home: Path(sys.executable))

    def conflict(path, key, entry, force=False, dry_run=False):
        raise installer.ConflictError(f"{path}: a different 'solidworks' entry already exists")

    monkeypatch.setattr(installer, "update_named_entry", conflict)
    code = installer.install_command(args, home, tmp_path, ["workbuddy", "dsh"])
    captured = capsys.readouterr()
    assert code == 0
    assert "WARNING [workbuddy]" in captured.err
    assert (tmp_path / "bundle" / "cordis.patch.yml").is_file()


def test_cli_install_status_unregister_end_to_end(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    dummy_python = tmp_path / "runtime" / "python.exe"
    dummy_python.parent.mkdir()
    dummy_python.write_text("", encoding="utf-8")
    bundle = tmp_path / "dsh-bundle"
    other_wb = tmp_path / "home" / ".workbuddy" / "mcp.json"
    other_wb.parent.mkdir(parents=True)
    other_wb.write_text(json.dumps({"mcpServers": {"keep": {"command": "x"}}}), encoding="utf-8")
    other_oc = tmp_path / "home" / ".config" / "opencode" / "opencode.json"
    other_oc.parent.mkdir(parents=True)
    other_oc.write_text(json.dumps({"$schema": "https://opencode.ai/config.json", "mcp": {"servers": {"keep": {"type": "local", "command": ["x"]}}}}), encoding="utf-8")

    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    base = [
        sys.executable, str(INSTALLER),
        "--client", "workbuddy", "--client", "opencode", "--client", "dsh",
        "--python", str(dummy_python), "--home-dir", str(home),
        "--install-dir", str(tmp_path / "runtime"), "--dsh-bundle-out", str(bundle),
    ]
    dry = subprocess.run([*base, "install", "--dry-run"], capture_output=True, text=True, encoding="utf-8", env=env)
    assert dry.returncode == 0, dry.stderr + dry.stdout
    assert not bundle.exists()
    assert "keep" in json.loads(other_wb.read_text(encoding="utf-8"))["mcpServers"]

    installed = subprocess.run([*base, "install"], capture_output=True, text=True, encoding="utf-8", env=env)
    assert installed.returncode == 0, installed.stderr + installed.stdout
    assert (bundle / "cordis.patch.yml").is_file()
    wb = json.loads(other_wb.read_text(encoding="utf-8"))["mcpServers"]
    assert wb["solidworks"]["command"] == str(dummy_python)
    assert "keep" in wb
    oc = json.loads(other_oc.read_text(encoding="utf-8"))["mcp"]["servers"]
    assert oc["solidworks"]["command"][0] == str(dummy_python)
    assert "keep" in oc

    again = subprocess.run([*base, "install"], capture_output=True, text=True, encoding="utf-8", env=env)
    assert again.returncode == 0, again.stderr + again.stdout
    assert "up to date" in again.stdout

    status = subprocess.run([*base, "status"], capture_output=True, text=True, encoding="utf-8", env=env)
    assert status.returncode == 0
    assert "workbuddy: registered" in status.stdout
    assert "opencode: registered" in status.stdout
    assert "dsh: generated" in status.stdout

    removed = subprocess.run([*base, "unregister"], capture_output=True, text=True, encoding="utf-8", env=env)
    assert removed.returncode == 0, removed.stderr + removed.stdout
    assert "solidworks" not in json.loads(other_wb.read_text(encoding="utf-8"))["mcpServers"]
    assert "keep" in json.loads(other_wb.read_text(encoding="utf-8"))["mcpServers"]
    assert "solidworks" not in json.loads(other_oc.read_text(encoding="utf-8"))["mcp"]["servers"]
    assert not bundle.exists()


def test_skill_has_agent_metadata():
    text = (PLUGIN / "skills" / "solidworks-mcp-install" / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\n")
    assert "name: solidworks-mcp-install" in text
    assert "description:" in text
    assert "install.py" in text
