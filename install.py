#!/usr/bin/env python3
"""Install the Mermaid Canvas skill into supported agent skill directories."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


PROJECT_ROOT = Path(__file__).resolve().parent
SOURCE_SKILL = PROJECT_ROOT / "mermaid-canvas"
SUPPORTED_TARGETS = ("claude", "codex", "cursor", "opencode")


def user_destinations() -> dict[str, Path]:
    home = Path.home()
    codex_home = Path(os.getenv("CODEX_HOME", home / ".codex")).expanduser()
    xdg_config = Path(os.getenv("XDG_CONFIG_HOME", home / ".config")).expanduser()
    return {
        "claude": home / ".claude" / "skills" / "mermaid-canvas",
        "codex": codex_home / "skills" / "mermaid-canvas",
        "cursor": home / ".cursor" / "skills" / "mermaid-canvas",
        "opencode": xdg_config / "opencode" / "skills" / "mermaid-canvas",
    }


def project_destinations(project: Path) -> dict[str, Path]:
    return {
        "claude": project / ".claude" / "skills" / "mermaid-canvas",
        "codex": project / ".agents" / "skills" / "mermaid-canvas",
        "cursor": project / ".cursor" / "skills" / "mermaid-canvas",
        "opencode": project / ".opencode" / "skills" / "mermaid-canvas",
    }


def parse_targets(values: list[str]) -> list[str]:
    parts = []
    for value in values:
        parts.extend(item.strip().lower() for item in value.split(",") if item.strip())
    if "all" in parts:
        return list(SUPPORTED_TARGETS)
    unknown = sorted(set(parts) - set(SUPPORTED_TARGETS))
    if unknown:
        raise SystemExit(f"Unsupported targets: {', '.join(unknown)}")
    return list(dict.fromkeys(parts))


def ignore_copy(_directory: str, names: list[str]) -> set[str]:
    ignored = {"node_modules", "__pycache__", ".DS_Store"}
    return {name for name in names if name in ignored or name.endswith(".pyc")}


def install_one(destination: Path, force: bool) -> None:
    if destination.exists():
        if not force:
            raise RuntimeError(f"Destination exists (use --force to replace): {destination}")
        if destination.is_symlink() or destination.is_file():
            destination.unlink()
        else:
            shutil.rmtree(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mermaid-canvas-install-", dir=str(destination.parent)) as temporary:
        staged = Path(temporary) / "mermaid-canvas"
        shutil.copytree(SOURCE_SKILL, staged, ignore=ignore_copy)
        staged.replace(destination)
    for script in (destination / "scripts").glob("*.py"):
        try:
            script.chmod(script.stat().st_mode | 0o111)
        except OSError:
            pass


def install_runtime(destination: Path) -> None:
    npm = shutil.which("npm")
    if not npm:
        common = Path("/Applications/Codex.app/Contents/Resources/cua_node/bin/npm")
        npm = str(common) if common.exists() else None
    if not npm:
        raise RuntimeError("npm was not found; install Node.js 20+ or omit --install-runtime.")
    environment = os.environ.copy()
    environment["PATH"] = str(Path(npm).parent) + os.pathsep + environment.get("PATH", "")
    browser_candidates = [
        Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
        Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
    ]
    has_browser = any(path.is_file() for path in browser_candidates) or any(
        shutil.which(name) for name in ["google-chrome", "chromium", "chromium-browser", "microsoft-edge", "msedge"]
    )
    if has_browser:
        environment["PUPPETEER_SKIP_DOWNLOAD"] = "true"
    subprocess.run([npm, "install", "--no-audit", "--no-fund"], cwd=str(destination), env=environment, check=True)
    if not has_browser:
        npx = destination / "node_modules" / ".bin" / ("npx.cmd" if os.name == "nt" else "npx")
        command = [str(npx if npx.exists() else Path(npm).with_name("npx")), "puppeteer", "browsers", "install", "chrome-headless-shell"]
        subprocess.run(command, cwd=str(destination), env=environment, check=True)


def uninstall_one(destination: Path) -> None:
    if not destination.exists() and not destination.is_symlink():
        return
    if destination.is_symlink() or destination.is_file():
        destination.unlink()
    else:
        shutil.rmtree(destination)


def main() -> int:
    parser = argparse.ArgumentParser(description="Install Mermaid Canvas for Claude Code, Codex, Cursor, and OpenCode")
    parser.add_argument("--targets", nargs="+", default=["all"], help="all or a comma/space-separated target list")
    parser.add_argument("--scope", choices=["user", "project"], default="user")
    parser.add_argument("--project", default=os.getcwd(), help="Project root for --scope project")
    parser.add_argument("--force", action="store_true", help="Replace an existing installation")
    parser.add_argument("--install-runtime", action="store_true", help="Run npm install in every installed skill copy")
    parser.add_argument("--uninstall", action="store_true")
    args = parser.parse_args()

    if not (SOURCE_SKILL / "SKILL.md").is_file():
        raise SystemExit(f"Skill source is missing: {SOURCE_SKILL}")
    targets = parse_targets(args.targets)
    destinations = user_destinations() if args.scope == "user" else project_destinations(Path(args.project).expanduser().resolve())
    action = "Removed" if args.uninstall else "Installed"
    failures = []
    for target in targets:
        destination = destinations[target]
        try:
            if args.uninstall:
                uninstall_one(destination)
            else:
                install_one(destination, args.force)
                if args.install_runtime:
                    install_runtime(destination)
            print(f"{action} {target:8} {destination}")
        except Exception as error:  # keep processing independent targets
            failures.append((target, destination, error))
            print(f"FAILED    {target:8} {destination}: {error}", file=sys.stderr)
    if failures:
        return 2
    if not args.uninstall:
        print("Restart the target tools or open a new session, then invoke $mermaid-canvas or ask for a Mermaid/diagram task.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
