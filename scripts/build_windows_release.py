"""Build the Windows portable EXE folder and ZIP release.

Usage (from the repository root, with PyInstaller installed in the build venv):

    python scripts/build_windows_release.py

Outputs:
    dist/solidworks-mcp/solidworks-mcp.exe (with _internal runtime beside it)
    dist/solidworks-mcp-<version>-win64.zip
    dist/SHA256SUMS.txt
    dist/release-info.json
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
BUILD = ROOT / "build" / "release"
PACKAGING = ROOT / "packaging" / "windows"


def _version() -> str:
    import re
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
    if not match:
        raise SystemExit("pyproject.toml has no [project] version")
    return match.group(1)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_exe(version: str) -> Path:
    entry = BUILD / "entry.py"
    work = BUILD / "work"
    spec = BUILD / "spec"
    for folder in (BUILD, DIST):
        folder.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    spec.mkdir(parents=True, exist_ok=True)
    entry.write_text(
        "from solidworks_mcp.server import main\n\nif __name__ == '__main__':\n    main()\n",
        encoding="utf-8",
    )
    command = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onedir", "--console",
        "--name", "solidworks-mcp",
        "--distpath", str(DIST),
        "--workpath", str(work),
        "--specpath", str(spec),
        "--paths", str(ROOT / "src"),
        "--collect-data", "solidworks_mcp",
        "--collect-data", "mcp",
        "--hidden-import", "mcp.server.fastmcp",
        "--hidden-import", "mcp.server.stdio",
        "--hidden-import", "mcp.server.streamable_http",
        "--hidden-import", "mcp.server.streamable_http_manager",
        "--hidden-import", "mcp.server.sse",
        "--collect-submodules", "uvicorn",
        "--collect-submodules", "win32com",
        "--collect-submodules", "comtypes",
        "--hidden-import", "pythoncom",
        "--hidden-import", "pywintypes",
        "--hidden-import", "win32api",
        "--hidden-import", "win32con",
        "--hidden-import", "win32gui",
        "--hidden-import", "win32com.client.gencache",
        "--hidden-import", "win32com.client.makepy",
        "--hidden-import", "sse_starlette",
        "--hidden-import", "anyio",
        "--hidden-import", "httpx",
        "--hidden-import", "httpcore",
        str(entry),
    ]
    print("Building:", " ".join(command), flush=True)
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    subprocess.run(command, cwd=ROOT, env=env, check=True)
    exe = DIST / "solidworks-mcp" / "solidworks-mcp.exe"
    if not exe.is_file() or exe.stat().st_size < 1_000_000:
        raise SystemExit(f"PyInstaller did not produce a usable {exe}")
    return exe


def build_zip(exe: Path, version: str) -> Path:
    stage = BUILD / "stage" / "solidworks-mcp"
    if stage.parent.exists():
        shutil.rmtree(stage.parent)
    stage.mkdir(parents=True)
    shutil.copytree(exe.parent, stage, dirs_exist_ok=True)
    for name in ("README.txt", "solidworks-mcp-http.ps1", "start-http.cmd",
                 "start-http-lan.cmd", "selftest.cmd"):
        shutil.copy2(PACKAGING / name, stage / name)
    shutil.copytree(PACKAGING / "examples", stage / "examples")
    shutil.copy2(ROOT / "LICENSE", stage / "LICENSE")
    zip_path = DIST / f"solidworks-mcp-{version.split('+', 1)[0]}-win64.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                archive.write(path, Path("solidworks-mcp") / path.relative_to(stage))
    return zip_path


def main() -> int:
    version = _version()
    exe = build_exe(version)
    zip_path = build_zip(exe, version)
    sums = DIST / "SHA256SUMS.txt"
    sums.write_text(
        f"{_sha256(exe)}  solidworks-mcp/solidworks-mcp.exe\n{_sha256(zip_path)}  {zip_path.name}\n",
        encoding="utf-8",
    )
    info = {
        "version": version,
        "platform": "win64",
        "executable": "solidworks-mcp/solidworks-mcp.exe",
        "executable_bytes": exe.stat().st_size,
        "executable_sha256": _sha256(exe),
        "portable_zip": zip_path.name,
        "portable_zip_bytes": zip_path.stat().st_size,
        "portable_zip_sha256": _sha256(zip_path),
    }
    (DIST / "release-info.json").write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
