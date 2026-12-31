"""Unit tests for the DSH bundle generation and AtomGit update flow.

No SolidWorks or network access is needed: HTTP responses are stubbed.
"""

from __future__ import annotations

import base64
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

PLUGIN_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN_DIR))
import install  # noqa: E402


def make_args(**overrides):
    defaults = dict(
        command="install",
        client=None,
        scope="user",
        project=None,
        install_dir=None,
        source=None,
        wheel=None,
        python=None,
        opencode_config=None,
        config=None,
        dsh_bundle_out=None,
        home_dir=None,
        force=False,
        no_install=False,
        dry_run=False,
        with_skills=False,
        remove_runtime=False,
        json=False,
        update_repo=None,
        update_branch=None,
    )
    defaults.update(overrides)
    import argparse
    return argparse.Namespace(**defaults)


class BundleGenerationTests(unittest.TestCase):
    def test_generated_bundle_registers_managed_server_and_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dest = root / "dsh-solidworks-mcp"
            python = root / "venv" / "Scripts" / "python.exe"
            args = make_args(home_dir=root, install_dir=root, dsh_bundle_out=dest)
            install.generate_dsh_bundle(dest, python, install_dir=root, source=install.REPO_ROOT, dry_run=False)
            patch_text = (dest / "cordis.patch.yml").read_text(encoding="utf-8")
            self.assertIn("client-ui-connectors", patch_text)
            self.assertIn("disabled: false", patch_text)
            self.assertIn("mcp-server-solidworks", patch_text)
            self.assertIn("@deepseek-ai/dsh-mcp-manager/server", patch_text)
            self.assertIn("serverName: solidworks", patch_text)
            self.assertIn("toolLoading: on-demand", patch_text)
            self.assertIn(python.as_posix(), patch_text)
            self.assertFalse((dest / "cordis.patch.yml.tmpl").exists())
            self.assertTrue((dest / "index.js").is_file())
            self.assertTrue((dest / "client.js").is_file())
            self.assertTrue((dest / "docs" / "DETAIL.zh.md").is_file())
            self.assertTrue((dest / "docs" / "DETAIL.md").is_file())
            caps = json.loads((dest / "capabilities.json").read_text(encoding="utf-8"))
            self.assertEqual(caps["toolCount"], 110)
            self.assertEqual(len({t["name"] for c in caps["categories"] for t in c["tools"]}), 110)
            runtime = json.loads((dest / "runtime.json").read_text(encoding="utf-8"))
            self.assertEqual(runtime["python"], str(python))
            self.assertEqual(runtime["serverName"], "solidworks")
            self.assertEqual(runtime["repo"], install.UPDATE_REPO)
            self.assertTrue(runtime["installer"].endswith("install.py"))
            self.assertFalse(args.dry_run)


class UpdateFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.install_dir = self.root / "runtime"
        self.install_dir.mkdir()
        self.bundle = self.install_dir / "dsh-solidworks-mcp"
        self.bundle.mkdir()
        (self.bundle / "package.json").write_text(json.dumps({"version": "0.23.0+sw2019.3"}), encoding="utf-8")
        (self.root / "pyproject.toml").write_text('[project]\nversion = "0.22.0+sw2019.3"\n', encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_check_update_detects_plugin_and_mcp_versions(self):
        def fake_api(path, *, repo, token=None, timeout=20):
            if path == "branches/main":
                return {"commit": {"id": "abc123", "message": "new tools", "authored_date": "2026-12-24T00:00:00Z"}}
            if path.startswith("contents/pyproject.toml"):
                return {"encoding": "base64", "content": base64.b64encode(b'version = "0.23.0+sw2019.3"\n').decode()}
            if "dsh-bundle/package.json" in path:
                return {"encoding": "base64", "content": base64.b64encode(b'{"version": "0.24.0+sw2019.3"}').decode()}
            raise AssertionError(path)

        args = make_args(home_dir=self.home, install_dir=self.install_dir, source=self.root, json=True)
        with patch.object(install, "_api_get_json", side_effect=fake_api), redirect_stdout(io.StringIO()) as out:
            code = install.check_update_command(args, self.home, self.root, ["dsh"])
        self.assertEqual(code, 0)
        info = json.loads(out.getvalue())
        self.assertTrue(info["updateAvailable"])
        self.assertTrue(info["pluginUpdate"])
        self.assertTrue(info["mcpUpdate"])
        self.assertEqual(info["latest"]["commit"], "abc123")
        self.assertEqual(install.read_state(self.install_dir)["lastCheck"]["latest"]["commit"], "abc123")

    def test_upgrade_downloads_changed_files_and_regenerates_bundle(self):
        encoded = base64.b64encode(b'version = "0.24.0+sw2019.3"\n').decode()
        unchanged_server = b"print('ok')\n"
        (self.root / "src" / "solidworks_mcp").mkdir(parents=True)
        (self.root / "src" / "solidworks_mcp" / "server.py").write_bytes(unchanged_server)
        unchanged_sha = install._git_blob_sha(unchanged_server)
        tree_pages = [
            {"tree": [
                {"type": "blob", "path": "pyproject.toml", "sha": "newhash"},
                {"type": "blob", "path": "src/solidworks_mcp/server.py", "sha": unchanged_sha},
                {"type": "blob", "path": "Docs/images/part.png", "sha": "imghash"},
                {"type": "blob", "path": "integrations/agent-plugin/dsh-bundle/package.json", "sha": "pkghash"},
                {"type": "blob", "path": "integrations/agent-plugin/install.py", "sha": "installerhash"},
                {"type": "tree", "path": "src", "sha": "dirhash"},
            ]},
        ]
        calls = []

        def fake_api(path, *, repo, token=None, timeout=20):
            calls.append(path)
            if path == "branches/main":
                return {"commit": {"id": "deadbeef", "message": "upgrade", "authored_date": "2026-12-24T00:00:00Z"}}
            if path.startswith("git/trees/"):
                return tree_pages[0]
            if path.startswith("contents/"):
                if "part.png" in path:
                    return {"encoding": "base64", "content": base64.b64encode(b"\x89PNG\r\n\x1a\n").decode()}
                if "dsh-bundle/package.json" in path:
                    return {"encoding": "base64", "content": base64.b64encode(b'{"version": "0.24.0+sw2019.3"}').decode()}
                return {"encoding": "base64", "content": encoded}
            raise AssertionError(path)

        def fake_install(args, home, project, clients):
            self.assertEqual(Path(args.source), self.install_dir / "source")
            self.assertEqual(
                Path(args.template_dir),
                self.install_dir / "source" / "integrations" / "agent-plugin" / "dsh-bundle",
            )
            self.assertEqual(Path(args.installer), self.install_dir / "installer.py")
            self.assertIsNone(args.wheel)
            self.assertFalse(args.no_install)
            (self.install_dir / "dsh-solidworks-mcp" / "package.json").write_text(
                json.dumps({"version": "0.24.0+sw2019.3"}), encoding="utf-8")
            return 0

        args = make_args(home_dir=self.home, install_dir=self.install_dir, client=["dsh"])
        with patch.object(install, "REPO_ROOT", self.root), \
             patch.object(install, "_api_get_json", side_effect=fake_api), \
             patch.object(install, "install_command", side_effect=fake_install), \
             redirect_stdout(io.StringIO()) as out:
            code = install.upgrade_command(args, self.home, self.root, ["dsh"])
        self.assertEqual(code, 0)
        source = self.install_dir / "source"
        self.assertEqual((source / "pyproject.toml").read_text(encoding="utf-8"), 'version = "0.24.0+sw2019.3"\n')
        self.assertEqual((source / "Docs" / "images" / "part.png").read_bytes(), b"\x89PNG\r\n\x1a\n")
        self.assertEqual((source / "src" / "solidworks_mcp" / "server.py").read_bytes(), unchanged_server)
        # The unchanged file is copied locally instead of being downloaded again.
        contents_requests = [p for p in calls if p.startswith("contents/")]
        self.assertFalse(any("server.py" in p for p in contents_requests))
        self.assertTrue((self.install_dir / "installer.py").is_file())
        self.assertIn("Upgrade complete", out.getvalue())
        state = install.read_state(self.install_dir)
        self.assertEqual(state["commit"], "deadbeef")
        self.assertEqual(state["pluginVersion"], "0.24.0+sw2019.3")


if __name__ == "__main__":
    unittest.main()
