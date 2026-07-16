#!/usr/bin/env python3
"""Mermaid Canvas deterministic task, rendering, image, and canvas CLI."""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import getpass
import json
import math
import mimetypes
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
import xml.etree.ElementTree as ET


SKILL_DIR = Path(__file__).resolve().parents[1]
ASSETS_DIR = SKILL_DIR / "assets"
CANVAS_ASSETS_DIR = ASSETS_DIR / "canvas"
STYLES_FILE = ASSETS_DIR / "styles.json"
CONFIG_EXAMPLE = ASSETS_DIR / "config.example.json"
ENV_EXAMPLE = ASSETS_DIR / "mermaid.env.example"
MERMAID_CLI_VERSION = "11.16.0"
STATE_FILE = "task.json"
MAX_PROMPT_CHARS = 31_500
STANDARD_IMAGE_SIZES = {
    "landscape": "1536x1024",
    "portrait": "1024x1536",
    "square": "1024x1024",
}
LANDSCAPE_RATIO_THRESHOLD = 1.15
PORTRAIT_RATIO_THRESHOLD = 0.87
MIN_ADAPTIVE_LONG_EDGE = 1024
MAX_ADAPTIVE_LONG_EDGE = 2160


class CanvasError(RuntimeError):
    """A user-actionable workflow error."""


class ImagesAPIError(CanvasError):
    """An Images API HTTP error with retry-relevant status and response detail."""

    def __init__(self, status: int, detail: str):
        self.status = status
        self.detail = detail
        super().__init__(f"Images API returned HTTP {status}: {detail}")


def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


def read_json(path: Path, default=None):
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, value, private: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
    if private:
        try:
            path.chmod(0o600)
        except OSError:
            pass


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).strip().lower()
    pieces = []
    previous_dash = False
    for character in normalized:
        if character.isalnum() or "\u3400" <= character <= "\u9fff":
            pieces.append(character)
            previous_dash = False
        elif not previous_dash:
            pieces.append("-")
            previous_dash = True
    result = "".join(pieces).strip("-")[:56].rstrip("-")
    return result or "diagram-task"


def workspace_root(value: str | None) -> Path:
    return Path(value or os.getcwd()).expanduser().resolve()


def canvas_root(workspace: Path) -> Path:
    return workspace / ".mermaid-canvas"


def default_config() -> dict:
    return read_json(CONFIG_EXAMPLE, {})


def config_path(workspace: Path) -> Path:
    return canvas_root(workspace) / "config.json"


def env_path(workspace: Path) -> Path:
    configured = os.getenv("MERMAID_CANVAS_ENV_FILE")
    return Path(configured).expanduser().resolve() if configured else canvas_root(workspace) / ".mermaid.env"


def migrate_legacy_env(workspace: Path) -> Path:
    target = env_path(workspace)
    if os.getenv("MERMAID_CANVAS_ENV_FILE"):
        return target
    legacy = canvas_root(workspace) / ".env"
    if legacy.exists() and not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        legacy.replace(target)
        try:
            target.chmod(0o600)
        except OSError:
            pass
    return target


def parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            raise CanvasError(f"Invalid environment entry at {path}:{number}")
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise CanvasError(f"Invalid environment key at {path}:{number}: {key}")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            if value[0] == '"':
                try:
                    value = json.loads(value)
                except json.JSONDecodeError as error:
                    raise CanvasError(f"Invalid quoted environment value at {path}:{number}") from error
            else:
                value = value[1:-1]
        values[key] = value
    return values


def env_value(name: str, dotenv: dict[str, str], default=""):
    return os.environ[name] if name in os.environ else dotenv.get(name, default)


def encode_env_value(value: str) -> str:
    if not value:
        return ""
    if re.fullmatch(r"[A-Za-z0-9_./:@+\-=]+", value):
        return value
    return json.dumps(value, ensure_ascii=False)


def write_env_file(path: Path, values: dict[str, str]) -> None:
    ordered_keys = [
        "MERMAID_CANVAS_BASE_URL",
        "MERMAID_CANVAS_MODEL",
        "MERMAID_CANVAS_API_KEY",
        "MERMAID_CANVAS_SIZE",
        "MERMAID_CANVAS_SIZE_POLICY",
        "MERMAID_CANVAS_SIZE_FALLBACK",
        "MERMAID_CANVAS_SIZE_LONG_EDGE",
        "MERMAID_CANVAS_QUALITY",
        "MERMAID_CANVAS_OUTPUT_FORMAT",
        "MERMAID_CANVAS_BACKGROUND",
        "MERMAID_CANVAS_MODERATION",
        "MERMAID_CANVAS_INPUT_FIDELITY",
        "MERMAID_CANVAS_TIMEOUT_SECONDS",
    ]
    lines = [
        "# Mermaid Canvas workspace environment",
        "# Keep this file private. API keys are never printed by the CLI.",
    ]
    for key in ordered_keys:
        lines.append(f"{key}={encode_env_value(str(values.get(key, '')))}")
    write_text(path, "\n".join(lines) + "\n")
    try:
        path.chmod(0o600)
    except OSError:
        pass


def ensure_config(workspace: Path) -> Path:
    path = config_path(workspace)
    if not path.exists():
        write_json(path, default_config(), private=True)
    return path


def load_config(workspace: Path) -> dict:
    config = default_config()
    stored = read_json(ensure_config(workspace), {})
    if not isinstance(stored, dict):
        raise CanvasError(f"Config must be a JSON object: {config_path(workspace)}")
    config.update(stored)
    active_env_path = migrate_legacy_env(workspace)
    dotenv = parse_env_file(active_env_path)
    config["base_url"] = env_value("MERMAID_CANVAS_BASE_URL", dotenv, config.get("base_url", ""))
    config["model"] = env_value("MERMAID_CANVAS_MODEL", dotenv, config.get("model", ""))
    config["size"] = env_value("MERMAID_CANVAS_SIZE", dotenv, config.get("size", "auto"))
    config["size_policy"] = env_value(
        "MERMAID_CANVAS_SIZE_POLICY", dotenv, config.get("size_policy", "standard")
    )
    config["size_fallback"] = env_value(
        "MERMAID_CANVAS_SIZE_FALLBACK", dotenv, config.get("size_fallback", "standard")
    )
    size_long_edge = env_value(
        "MERMAID_CANVAS_SIZE_LONG_EDGE", dotenv, str(config.get("size_long_edge", 1536))
    )
    try:
        config["size_long_edge"] = int(size_long_edge)
    except (TypeError, ValueError) as error:
        raise CanvasError("MERMAID_CANVAS_SIZE_LONG_EDGE must be an integer.") from error
    config["quality"] = env_value("MERMAID_CANVAS_QUALITY", dotenv, config.get("quality", "high"))
    config["output_format"] = env_value(
        "MERMAID_CANVAS_OUTPUT_FORMAT", dotenv, config.get("output_format", "png")
    )
    config["background"] = env_value("MERMAID_CANVAS_BACKGROUND", dotenv, config.get("background", "opaque"))
    config["moderation"] = env_value("MERMAID_CANVAS_MODERATION", dotenv, config.get("moderation", "auto"))
    config["input_fidelity"] = env_value(
        "MERMAID_CANVAS_INPUT_FIDELITY", dotenv, config.get("input_fidelity", "high")
    )
    timeout = env_value("MERMAID_CANVAS_TIMEOUT_SECONDS", dotenv, str(config.get("timeout_seconds", 600)))
    try:
        config["timeout_seconds"] = int(timeout)
    except (TypeError, ValueError) as error:
        raise CanvasError("MERMAID_CANVAS_TIMEOUT_SECONDS must be an integer.") from error
    api_key = env_value("MERMAID_CANVAS_API_KEY", dotenv, "")
    if not api_key:
        env_name = str(config.get("api_key_env") or "OPENAI_API_KEY")
        api_key = env_value(env_name, dotenv, "")
    if not api_key:
        api_key = str(config.get("api_key") or "")
    config["resolved_api_key"] = api_key
    config["resolved_env_path"] = str(active_env_path)
    return config


def public_config(config: dict) -> dict:
    result = {key: value for key, value in config.items() if key != "resolved_api_key"}
    if result.get("api_key"):
        result["api_key"] = "***configured***"
    result["api_key_available"] = bool(config.get("resolved_api_key"))
    return result


def env_defaults() -> dict[str, str]:
    return parse_env_file(ENV_EXAMPLE)


def resolve_task(value: str) -> Path:
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        candidate = Path.cwd() / candidate
    candidate = candidate.resolve()
    if not candidate.is_dir() or not (candidate / STATE_FILE).exists():
        raise CanvasError(f"Not a Mermaid Canvas task directory: {candidate}")
    return candidate


def task_workspace(task: Path) -> Path:
    if task.parent.name != ".mermaid-canvas":
        raise CanvasError(f"Task is not directly inside .mermaid-canvas: {task}")
    return task.parent.parent


def load_state(task: Path) -> dict:
    state = read_json(task / STATE_FILE)
    if not isinstance(state, dict):
        raise CanvasError(f"Missing or invalid task state: {task / STATE_FILE}")
    state.setdefault("history", [])
    state.setdefault("images", {"versions": [], "current": None, "confirmed": False})
    state.setdefault("style_confirmation", {"confirmed": False, "style": None})
    return state


def add_history(state: dict, action: str, **details) -> None:
    state.setdefault("history", []).append({"at": now_iso(), "action": action, **details})
    state["updated_at"] = now_iso()


def save_state(task: Path, state: dict) -> None:
    write_json(task / STATE_FILE, state)


def relative_to_task(task: Path, path: Path) -> str:
    return path.resolve().relative_to(task.resolve()).as_posix()


def strip_mermaid_fence(source: str) -> str:
    match = re.fullmatch(r"\s*```(?:mermaid)?\s*\n(.*?)\n```\s*", source, flags=re.DOTALL | re.IGNORECASE)
    return (match.group(1) if match else source).strip() + "\n"


def diagram_type(source: str) -> str | None:
    for raw_line in source.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("%%"):
            continue
        match = re.match(
            r"^(flowchart|graph|sequenceDiagram|stateDiagram(?:-v2)?|classDiagram|erDiagram|journey|gantt|pie|mindmap|timeline|quadrantChart|requirementDiagram|gitGraph|sankey-beta|xychart-beta|block-beta|packet-beta|kanban|architecture-beta|radar-beta|treemap-beta)\b",
            line,
            flags=re.IGNORECASE,
        )
        return match.group(1) if match else None
    return None


def heuristic_review(source: str) -> list[dict]:
    issues = []
    detected = diagram_type(source)
    if not detected:
        issues.append({"level": "error", "code": "unknown-header", "message": "No supported Mermaid diagram header was detected."})
    if re.search(r"^\s*click\s+", source, flags=re.MULTILINE | re.IGNORECASE):
        issues.append({"level": "error", "code": "click-action", "message": "Portable tasks must not include Mermaid click actions."})
    if len(source) > MAX_PROMPT_CHARS:
        issues.append({"level": "warning", "code": "large-source", "message": "The Mermaid source is large and may need prompt compaction for image generation."})
    if "TODO" in source or "TBD" in source:
        issues.append({"level": "warning", "code": "placeholder", "message": "The diagram contains TODO/TBD placeholders that require user confirmation."})
    return issues


def common_node_bins() -> list[Path]:
    candidates = [
        Path("/Applications/Codex.app/Contents/Resources/cua_node/bin"),
        Path.home() / ".local" / "bin",
        Path("/opt/homebrew/bin"),
        Path("/usr/local/bin"),
    ]
    return [item for item in candidates if item.exists()]


def find_executable(name: str) -> str | None:
    configured = os.getenv(f"MERMAID_CANVAS_{name.upper()}")
    if configured and Path(configured).exists():
        return configured
    found = shutil.which(name)
    if found:
        return found
    suffixes = [name, f"{name}.cmd", f"{name}.exe"]
    for directory in common_node_bins():
        for suffix in suffixes:
            candidate = directory / suffix
            if candidate.exists():
                return str(candidate)
    return None


def node_environment() -> dict:
    environment = os.environ.copy()
    node = find_executable("node")
    if node:
        node_parent = str(Path(node).parent)
        environment["PATH"] = node_parent + os.pathsep + environment.get("PATH", "")
    browser = find_render_browser()
    if browser:
        environment.setdefault("PUPPETEER_SKIP_DOWNLOAD", "true")
        environment.setdefault("PUPPETEER_EXECUTABLE_PATH", browser)
    return environment


def find_render_browser() -> str | None:
    configured = os.getenv("PUPPETEER_EXECUTABLE_PATH") or os.getenv("MERMAID_CANVAS_BROWSER")
    if configured and Path(configured).exists():
        return str(Path(configured).resolve())
    for name in ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "msedge"]:
        found = shutil.which(name)
        if found:
            return found
    candidates = [
        Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
        Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
        Path(os.getenv("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path(os.getenv("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
    ]
    cache_root = Path(os.getenv("PUPPETEER_CACHE_DIR", Path.home() / ".cache" / "puppeteer")).expanduser()
    if cache_root.exists():
        candidates.extend(cache_root.glob("chrome-headless-shell/**/chrome-headless-shell"))
        candidates.extend(cache_root.glob("chrome/**/chrome"))
        candidates.extend(cache_root.glob("chrome/**/chrome.exe"))
    return next((str(path) for path in candidates if path.is_file()), None)


def mermaid_command(input_path: Path, output_path: Path) -> tuple[list[str], str]:
    local_candidates = [
        SKILL_DIR / "node_modules" / ".bin" / "mmdc",
        SKILL_DIR / "node_modules" / ".bin" / "mmdc.cmd",
    ]
    arguments = [
        "-i",
        str(input_path),
        "-o",
        str(output_path),
        "-b",
        "transparent",
        "-c",
        str(ASSETS_DIR / "mermaid.config.json"),
    ]
    browser = find_render_browser()
    if browser:
        puppeteer_config = output_path.parent / "logs" / "puppeteer.config.json"
        write_json(puppeteer_config, {"executablePath": browser})
        arguments.extend(["-p", str(puppeteer_config)])
    arguments.append("-q")
    for candidate in local_candidates:
        if candidate.exists():
            return [str(candidate), *arguments], "local @mermaid-js/mermaid-cli"
    npx = find_executable("npx")
    if npx:
        return [npx, "--yes", f"@mermaid-js/mermaid-cli@{MERMAID_CLI_VERSION}", *arguments], "npx @mermaid-js/mermaid-cli"
    raise CanvasError(
        "Mermaid CLI is unavailable. Install Node.js 20+ and run `npm install` in the skill directory, then rerun validation."
    )


def require_confirmed_mermaid(task: Path, state: dict) -> str:
    source_path = task / "diagram.mmd"
    source = source_path.read_text(encoding="utf-8") if source_path.exists() else ""
    current_hash = sha256_text(source)
    locked_hash = state.get("mermaid", {}).get("confirmed_sha256")
    if not state.get("mermaid", {}).get("confirmed") or not locked_hash:
        raise CanvasError("Mermaid has not been explicitly confirmed. Run confirm-mermaid after user approval.")
    if current_hash != locked_hash:
        raise CanvasError("diagram.mmd changed after confirmation. Revalidate and reconfirm Mermaid before generating images.")
    return source


def require_confirmed_style(state: dict, style_key: str) -> None:
    confirmation = state.get("style_confirmation") or {}
    if not confirmation.get("confirmed") or confirmation.get("style") != style_key:
        raise CanvasError(
            f"Style '{style_key}' has not been explicitly confirmed. List built-ins with `styles`, "
            f"show them to the user, then run `confirm-style --task TASK --style {style_key} --yes`."
        )


def load_styles() -> dict:
    payload = read_json(STYLES_FILE, {})
    styles = payload.get("styles") if isinstance(payload, dict) else None
    if not isinstance(styles, dict) or len(styles) < 10:
        raise CanvasError(f"Invalid style library: {STYLES_FILE}")
    return styles


def trim(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    return value[: max(0, limit - 42)].rstrip() + "\n[…truncated by Mermaid Canvas…]"


def create_generation_prompt(
    task: Path,
    style_key: str,
    extra: str = "",
    feedback: str = "",
    size_decision: dict | None = None,
) -> tuple[str, dict]:
    styles = load_styles()
    if style_key not in styles:
        raise CanvasError(f"Unknown style '{style_key}'. Run the styles command to list built-ins.")
    style = styles[style_key]
    state = load_state(task)
    request_text = (task / "request.md").read_text(encoding="utf-8") if (task / "request.md").exists() else ""
    mermaid_text = require_confirmed_mermaid(task, state)
    review_text = (task / "diagram.review.md").read_text(encoding="utf-8") if (task / "diagram.review.md").exists() else ""
    prompt = f"""Create one polished, complete diagram image from the locked semantic specification below.

NON-NEGOTIABLE SEMANTIC CONTRACT
- Preserve every Mermaid node, actor, component, state, entity, group, message, edge, arrow direction, branch condition, loop, and reading order.
- Preserve the exact user-visible labels and their language. Do not paraphrase, translate, invent, remove, merge, or duplicate semantic content.
- Preserve boundary containment and relative hierarchy. Make crossings and ambiguous connector attachment impossible.
- Render all text sharply and legibly. Put critical text on clean, high-contrast surfaces.
- Do not output Mermaid code, a code editor, a browser window, a mockup frame, or an unfinished sketch. Output the diagram artwork itself.
- Do not add decorative arrows, pseudo-data, random icons, watermarks, logos, signatures, or labels not present in the contract.

VISUAL STYLE: {style_key} / {style.get('name_zh', '')}
{style.get('prompt', '')}
Palette: {style.get('palette', '')}
Avoid: {style.get('avoid', '')}

USER STYLE OR COMPOSITION REQUEST
{extra.strip() or 'No additional request.'}

ITERATION FEEDBACK
{feedback.strip() or 'No prior iteration feedback.'}

TARGET CANVAS
Compose for a {str((size_decision or {}).get('output_orientation', (size_decision or {}).get('orientation', 'square')))} canvas selected from the validated SVG geometry and active size policy. Keep comfortable outer margins and prioritize readable text at the requested output size.

SOURCE CONTEXT SUMMARY
{trim(request_text, 4000)}

SEMANTIC REVIEW NOTES
{trim(review_text, 3500)}

LOCKED MERMAID SOURCE
```mermaid
{trim(mermaid_text, 20500)}
```

FINAL QUALITY CHECK BEFORE OUTPUT
Verify node count, label spelling, edge direction, branch labels, group membership, and primary reading order against the locked source. Favor structural accuracy and legibility over decoration.
"""
    prompt = trim(prompt, MAX_PROMPT_CHARS)
    return prompt, style


def create_edit_prompt(task: Path, instruction: str) -> str:
    state = load_state(task)
    mermaid_text = require_confirmed_mermaid(task, state)
    return trim(
        f"""Edit the supplied diagram image with this bounded instruction:
{instruction.strip()}

Preserve everything outside the requested change. Preserve exact labels, node count, topology, arrow direction, boundary containment, ordering, dimensions, and visual style unless the instruction explicitly changes one of those visual properties. Do not add or remove semantic nodes or relationships. Keep text crisp.

The locked semantic source is provided only as a consistency contract:
```mermaid
{trim(mermaid_text, 24500)}
```
""",
        MAX_PROMPT_CHARS,
    )


def parse_image_size(value: str) -> tuple[int, int] | None:
    match = re.fullmatch(r"(\d+)x(\d+)", value.strip().lower())
    return (int(match.group(1)), int(match.group(2))) if match else None


def validate_gpt_image_size(value: str, label: str = "size") -> tuple[int, int]:
    parsed = parse_image_size(value)
    if not parsed:
        raise CanvasError(f"{label} must be 'auto' or WIDTHxHEIGHT.")
    width, height = parsed
    ratio = width / height
    if width % 16 or height % 16 or not (1 / 3 <= ratio <= 3):
        raise CanvasError(f"{label} must use dimensions divisible by 16 with an aspect ratio between 1:3 and 3:1.")
    if max(width, height) > 3840 or min(width, height) > 2160:
        raise CanvasError(f"{label} exceeds the documented GPT Image 2 maximum resolution envelope of 3840x2160.")
    return width, height


def svg_numeric_length(value: str | None) -> float | None:
    if not value:
        return None
    match = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*(?:px)?\s*", value)
    if not match:
        return None
    number = float(match.group(1))
    return number if number > 0 else None


def read_svg_dimensions(svg_path: Path) -> dict:
    if not svg_path.is_file():
        raise CanvasError(f"Rendered Mermaid SVG does not exist: {svg_path}")
    try:
        root = ET.parse(svg_path).getroot()
    except ET.ParseError as error:
        raise CanvasError(f"Rendered Mermaid SVG is invalid XML: {svg_path}") from error
    view_box = root.attrib.get("viewBox") or root.attrib.get("viewbox")
    if view_box:
        pieces = [item for item in re.split(r"[\s,]+", view_box.strip()) if item]
        if len(pieces) == 4:
            try:
                width, height = float(pieces[2]), float(pieces[3])
            except ValueError:
                width = height = 0
            if width > 0 and height > 0:
                return {
                    "width": width,
                    "height": height,
                    "ratio": width / height,
                    "source": "viewBox",
                }
    width = svg_numeric_length(root.attrib.get("width"))
    height = svg_numeric_length(root.attrib.get("height"))
    if width and height:
        return {"width": width, "height": height, "ratio": width / height, "source": "width-height"}
    raise CanvasError(f"Rendered Mermaid SVG has no usable viewBox or numeric width/height: {svg_path}")


def orientation_for_ratio(ratio: float) -> str:
    if ratio >= LANDSCAPE_RATIO_THRESHOLD:
        return "landscape"
    if ratio <= PORTRAIT_RATIO_THRESHOLD:
        return "portrait"
    return "square"


def round_to_multiple(value: float, multiple: int = 16) -> int:
    return max(multiple, int(math.floor(value / multiple + 0.5)) * multiple)


def ceil_to_multiple(value: float, multiple: int = 16) -> int:
    return max(multiple, int(math.ceil(value / multiple)) * multiple)


def adaptive_size(ratio: float, long_edge: int) -> str:
    safe_ratio = min(3.0, max(1 / 3, ratio))
    safe_long_edge = round_to_multiple(
        min(MAX_ADAPTIVE_LONG_EDGE, max(MIN_ADAPTIVE_LONG_EDGE, long_edge))
    )
    if safe_ratio >= 1:
        width = safe_long_edge
        height = round_to_multiple(width / safe_ratio)
    else:
        height = safe_long_edge
        width = round_to_multiple(height * safe_ratio)
    if width / height > 3:
        height = ceil_to_multiple(width / 3)
    elif width / height < 1 / 3:
        width = ceil_to_multiple(height / 3)
    return f"{width}x{height}"


def resolve_image_size(task: Path, config: dict) -> dict:
    requested = str(config.get("size") or "auto").strip().lower()
    policy = str(config.get("size_policy") or "standard").strip().lower()
    fallback = str(config.get("size_fallback") or "standard").strip().lower()
    if policy not in {"standard", "adaptive"}:
        raise CanvasError("size_policy must be 'standard' or 'adaptive'.")
    if requested != "auto":
        validate_gpt_image_size(requested, "size")
    if fallback != "standard":
        validate_gpt_image_size(fallback, "size_fallback")
    long_edge = int(config.get("size_long_edge", 1536))
    if not (MIN_ADAPTIVE_LONG_EDGE <= long_edge <= MAX_ADAPTIVE_LONG_EDGE):
        raise CanvasError(
            f"size_long_edge must be between {MIN_ADAPTIVE_LONG_EDGE} and {MAX_ADAPTIVE_LONG_EDGE}."
        )
    try:
        geometry = read_svg_dimensions(task / "diagram.svg")
        geometry_error = None
    except CanvasError as error:
        geometry = {"width": None, "height": None, "ratio": 1.0, "source": "unavailable"}
        geometry_error = str(error)
    ratio = float(geometry["ratio"])
    orientation = orientation_for_ratio(ratio)
    standard_size = STANDARD_IMAGE_SIZES[orientation]
    if requested != "auto":
        selected = requested
        selection_mode = "fixed"
    elif policy == "adaptive" and geometry_error is None:
        selected = adaptive_size(ratio, long_edge)
        selection_mode = "adaptive"
    else:
        selected = standard_size
        selection_mode = "standard"
    fallback_size = standard_size if fallback == "standard" else fallback
    selected_width, selected_height = validate_gpt_image_size(selected, "selected_size")
    return {
        "requested_size": requested,
        "policy": policy,
        "selection_mode": selection_mode,
        "orientation": orientation,
        "output_orientation": orientation_for_ratio(selected_width / selected_height),
        "svg_width": geometry.get("width"),
        "svg_height": geometry.get("height"),
        "svg_ratio": round(ratio, 6),
        "svg_dimension_source": geometry.get("source"),
        "geometry_fallback_reason": geometry_error,
        "long_edge": long_edge,
        "initial_size": selected,
        "selected_size": selected,
        "standard_size": standard_size,
        "configured_fallback": fallback,
        "fallback_size": fallback_size,
        "fallback_used": False,
        "fallback_reason": None,
        "attempts": [],
    }


def validate_image_config(config: dict) -> None:
    if not config.get("base_url"):
        raise CanvasError("base_url is empty. Configure it with the config command.")
    if not config.get("model"):
        raise CanvasError("model is empty. Configure it with the config command.")
    if not config.get("resolved_api_key"):
        env_name = config.get("api_key_env") or "OPENAI_API_KEY"
        raise CanvasError(f"No API key is available. Set MERMAID_CANVAS_API_KEY or {env_name}, or configure api_key.")
    model = str(config.get("model"))
    background = str(config.get("background", "auto"))
    if model.startswith("gpt-image-2") and background == "transparent":
        raise CanvasError("gpt-image-2 does not support transparent backgrounds; configure opaque or auto.")
    size = str(config.get("size") or "auto").strip().lower()
    if size != "auto":
        validate_gpt_image_size(size, "size")
    policy = str(config.get("size_policy") or "standard").strip().lower()
    if policy not in {"standard", "adaptive"}:
        raise CanvasError("size_policy must be 'standard' or 'adaptive'.")
    fallback = str(config.get("size_fallback") or "standard").strip().lower()
    if fallback != "standard":
        validate_gpt_image_size(fallback, "size_fallback")
    long_edge = int(config.get("size_long_edge", 1536))
    if not (MIN_ADAPTIVE_LONG_EDGE <= long_edge <= MAX_ADAPTIVE_LONG_EDGE):
        raise CanvasError(
            f"size_long_edge must be between {MIN_ADAPTIVE_LONG_EDGE} and {MAX_ADAPTIVE_LONG_EDGE}."
        )


def endpoint(config: dict, suffix: str) -> str:
    return str(config["base_url"]).rstrip("/") + suffix


def request_headers(config: dict, content_type: str) -> dict:
    headers = {
        "Authorization": f"Bearer {config['resolved_api_key']}",
        "Content-Type": content_type,
        "Accept": "application/json",
        "User-Agent": "mermaid-canvas-skill/1.0",
    }
    extra_headers = config.get("extra_headers") or {}
    if isinstance(extra_headers, dict):
        headers.update({str(key): str(value) for key, value in extra_headers.items()})
    return headers


def perform_request(url: str, body: bytes, headers: dict, timeout: float) -> dict:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read()
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")[:6000]
        raise ImagesAPIError(error.code, detail) from error
    except urllib.error.URLError as error:
        raise CanvasError(f"Images API request failed: {error.reason}") from error
    try:
        decoded = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise CanvasError(f"Images API returned invalid JSON: {payload[:500]!r}") from error
    if not isinstance(decoded, dict):
        raise CanvasError("Images API response must be a JSON object.")
    return decoded


def is_size_rejection(error: ImagesAPIError) -> bool:
    return error.status in {400, 422} and bool(
        re.search(
            r"\b(size|resolution|dimension|dimensions|width|height|aspect(?:\s+ratio)?)\b|尺寸|分辨率|宽度|高度|宽高比",
            error.detail,
            flags=re.IGNORECASE,
        )
    )


def should_retry_with_size_fallback(size_decision: dict, error: ImagesAPIError) -> bool:
    return bool(
        size_decision.get("selection_mode") == "adaptive"
        and size_decision.get("fallback_size")
        and size_decision.get("fallback_size") != size_decision.get("selected_size")
        and is_size_rejection(error)
    )


def record_size_attempt(size_decision: dict, size: str, outcome: str, status: int | None = None) -> None:
    attempt = {"size": size, "outcome": outcome}
    if status is not None:
        attempt["http_status"] = status
    size_decision.setdefault("attempts", []).append(attempt)


def generate_request(config: dict, prompt: str, size_decision: dict) -> tuple[dict, str, dict, dict]:
    validate_image_config(config)
    body = {
        "model": config["model"],
        "prompt": prompt,
        "n": 1,
        "size": size_decision["selected_size"],
        "quality": config.get("quality", "high"),
        "output_format": config.get("output_format", "png"),
        "background": config.get("background", "opaque"),
        "moderation": config.get("moderation", "auto"),
    }
    url = endpoint(config, "/images/generations")
    try:
        response = perform_request(
            url,
            json.dumps(body, ensure_ascii=False).encode("utf-8"),
            request_headers(config, "application/json"),
            float(config.get("timeout_seconds", 600)),
        )
        record_size_attempt(size_decision, body["size"], "accepted")
    except ImagesAPIError as error:
        record_size_attempt(size_decision, body["size"], "rejected", error.status)
        if not should_retry_with_size_fallback(size_decision, error):
            raise
        body["size"] = str(size_decision["fallback_size"])
        size_decision["selected_size"] = body["size"]
        fallback_width, fallback_height = validate_gpt_image_size(body["size"], "fallback_size")
        size_decision["output_orientation"] = orientation_for_ratio(fallback_width / fallback_height)
        size_decision["fallback_used"] = True
        size_decision["fallback_reason"] = f"provider_rejected_adaptive_size_http_{error.status}"
        response = perform_request(
            url,
            json.dumps(body, ensure_ascii=False).encode("utf-8"),
            request_headers(config, "application/json"),
            float(config.get("timeout_seconds", 600)),
        )
        record_size_attempt(size_decision, body["size"], "accepted")
    return response, url, body, size_decision


def multipart_body(fields: dict[str, str], files: list[tuple[str, Path]]) -> tuple[bytes, str]:
    boundary = f"----mermaid-canvas-{uuid.uuid4().hex}"
    body = bytearray()
    for name, value in fields.items():
        if value is None or value == "":
            continue
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        body.extend(str(value).encode("utf-8"))
        body.extend(b"\r\n")
    for field_name, file_path in files:
        mime = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(
            f'Content-Disposition: form-data; name="{field_name}"; filename="{file_path.name}"\r\n'.encode()
        )
        body.extend(f"Content-Type: {mime}\r\n\r\n".encode())
        body.extend(file_path.read_bytes())
        body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode())
    return bytes(body), f"multipart/form-data; boundary={boundary}"


def edit_request(
    config: dict,
    prompt: str,
    image_path: Path,
    mask_path: Path | None,
    size_decision: dict,
) -> tuple[dict, str, dict, dict]:
    validate_image_config(config)
    if not image_path.is_file():
        raise CanvasError(f"Input image does not exist: {image_path}")
    files = [("image", image_path)]
    if mask_path:
        if not mask_path.is_file():
            raise CanvasError(f"Mask does not exist: {mask_path}")
        if mask_path.suffix.lower() != ".png":
            raise CanvasError("Image edit masks must be PNG files.")
        files.append(("mask", mask_path))
    fields = {
        "model": str(config["model"]),
        "prompt": prompt,
        "n": "1",
        "size": str(size_decision["selected_size"]),
        "quality": str(config.get("quality", "high")),
        "output_format": str(config.get("output_format", "png")),
        "background": str(config.get("background", "opaque")),
        "input_fidelity": str(config.get("input_fidelity", "high")),
    }
    url = endpoint(config, "/images/edits")
    body, content_type = multipart_body(fields, files)
    try:
        response = perform_request(
            url,
            body,
            request_headers(config, content_type),
            float(config.get("timeout_seconds", 600)),
        )
        record_size_attempt(size_decision, fields["size"], "accepted")
    except ImagesAPIError as error:
        record_size_attempt(size_decision, fields["size"], "rejected", error.status)
        if not should_retry_with_size_fallback(size_decision, error):
            raise
        fields["size"] = str(size_decision["fallback_size"])
        size_decision["selected_size"] = fields["size"]
        fallback_width, fallback_height = validate_gpt_image_size(fields["size"], "fallback_size")
        size_decision["output_orientation"] = orientation_for_ratio(fallback_width / fallback_height)
        size_decision["fallback_used"] = True
        size_decision["fallback_reason"] = f"provider_rejected_adaptive_size_http_{error.status}"
        body, content_type = multipart_body(fields, files)
        response = perform_request(
            url,
            body,
            request_headers(config, content_type),
            float(config.get("timeout_seconds", 600)),
        )
        record_size_attempt(size_decision, fields["size"], "accepted")
    return response, url, fields, size_decision


def download_url(url: str, config: dict) -> bytes:
    headers = {"User-Agent": "mermaid-canvas-skill/1.0"}
    image_host = urllib.parse.urlparse(url).netloc
    base_host = urllib.parse.urlparse(str(config.get("base_url", ""))).netloc
    if image_host and image_host == base_host:
        headers["Authorization"] = f"Bearer {config['resolved_api_key']}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=float(config.get("timeout_seconds", 600))) as response:
            return response.read()
    except urllib.error.URLError as error:
        raise CanvasError(f"Failed to download generated image: {error.reason}") from error


def extract_image_bytes(response: dict, config: dict) -> bytes:
    data = response.get("data")
    if not isinstance(data, list):
        images = response.get("images")
        data = images if isinstance(images, list) else []
    candidates = data or [response]
    for item in candidates:
        if not isinstance(item, dict):
            continue
        encoded = item.get("b64_json") or item.get("image") or item.get("base64")
        if encoded:
            try:
                if isinstance(encoded, str) and encoded.startswith("data:"):
                    encoded = encoded.split(",", 1)[1]
                return base64.b64decode(encoded)
            except (ValueError, TypeError) as error:
                raise CanvasError("Images API returned invalid base64 image data.") from error
        if item.get("url"):
            return download_url(str(item["url"]), config)
    raise CanvasError("Images API response did not contain data[].b64_json or data[].url.")


def sanitized_response(value):
    if isinstance(value, dict):
        result = {}
        for key, child in value.items():
            if key in {"b64_json", "image", "base64"} and isinstance(child, str):
                result[key] = f"<omitted {len(child)} base64 characters>"
            else:
                result[key] = sanitized_response(child)
        return result
    if isinstance(value, list):
        return [sanitized_response(item) for item in value]
    return value


def next_version(state: dict) -> int:
    versions = state.get("images", {}).get("versions", [])
    return max([int(item.get("version", 0)) for item in versions] + [0]) + 1


def write_prompt_files(task: Path, version: int, prompt: str, metadata: dict) -> tuple[Path, Path]:
    prompt_path = task / "prompts" / f"prompt-v{version:03d}.md"
    metadata_path = task / "prompts" / f"prompt-v{version:03d}.json"
    write_text(prompt_path, prompt.rstrip() + "\n")
    write_json(metadata_path, metadata)
    return prompt_path, metadata_path


def save_image_version(
    task: Path,
    state: dict,
    image_bytes: bytes,
    response: dict,
    request_body: dict,
    api_url: str,
    prompt: str,
    operation: str,
    style_key: str,
    note: str,
    parent_version: int | None,
    size_decision: dict,
    source_image: str | None = None,
    mask: str | None = None,
) -> Path:
    version = next_version(state)
    output_format = str(response.get("output_format") or request_body.get("output_format") or "png").lower()
    extension = {"jpeg": "jpg", "jpg": "jpg", "webp": "webp"}.get(output_format, "png")
    image_path = task / "images" / f"image-v{version:03d}.{extension}"
    image_path.write_bytes(image_bytes)
    prompt_path, prompt_metadata_path = write_prompt_files(
        task,
        version,
        prompt,
        {
            "version": version,
            "operation": operation,
            "style": style_key,
            "note": note,
            "parent_version": parent_version,
            "source_image": source_image,
            "mask": mask,
            "size_resolution": size_decision,
            "created_at": now_iso(),
        },
    )
    response_path = task / "images" / f"image-v{version:03d}.json"
    write_json(
        response_path,
        {
            "version": version,
            "operation": operation,
            "endpoint": api_url,
            "request": {key: value for key, value in request_body.items() if key != "prompt"},
            "size_resolution": size_decision,
            "response": sanitized_response(response),
            "created_at": now_iso(),
        },
    )
    record = {
        "version": version,
        "path": relative_to_task(task, image_path),
        "operation": operation,
        "style": style_key,
        "note": note,
        "parent_version": parent_version,
        "prompt_path": relative_to_task(task, prompt_path),
        "prompt_metadata_path": relative_to_task(task, prompt_metadata_path),
        "response_path": relative_to_task(task, response_path),
        "source_image": source_image,
        "mask": mask,
        "size": size_decision.get("selected_size"),
        "size_resolution": size_decision,
        "created_at": now_iso(),
    }
    state.setdefault("images", {}).setdefault("versions", []).append(record)
    state["images"]["current"] = version
    state["images"]["confirmed"] = False
    state["images"].pop("confirmed_version", None)
    state["phase"] = "image_review"
    add_history(
        state,
        "image-created",
        version=version,
        operation=operation,
        style=style_key,
        size=size_decision.get("selected_size"),
        size_fallback_used=bool(size_decision.get("fallback_used")),
    )
    save_state(task, state)
    build_canvas(task)
    return image_path


def current_image_record(state: dict) -> dict:
    current = state.get("images", {}).get("current")
    for record in state.get("images", {}).get("versions", []):
        if int(record.get("version", -1)) == int(current or -1):
            return record
    raise CanvasError("No current image exists. Generate an image first.")


def selected_image_record(state: dict, selector: str | None) -> dict:
    if not selector or selector == "latest":
        return current_image_record(state)
    if selector.isdigit():
        version = int(selector)
        for record in state.get("images", {}).get("versions", []):
            if int(record.get("version", -1)) == version:
                return record
        raise CanvasError(f"Image version {version} does not exist.")
    raise CanvasError("Image selector must be 'latest' or a numeric version.")


def build_canvas(task: Path) -> Path:
    state = load_state(task)
    svg_geometry = state.get("mermaid", {}).get("svg_geometry") or {}
    canvas_dir = task / "canvas"
    canvas_dir.mkdir(parents=True, exist_ok=True)
    for asset_name in ["index.html", "styles.css", "app.js"]:
        shutil.copy2(CANVAS_ASSETS_DIR / asset_name, canvas_dir / asset_name)

    request_text = (task / "request.md").read_text(encoding="utf-8") if (task / "request.md").exists() else ""
    mermaid_text = (task / "diagram.mmd").read_text(encoding="utf-8") if (task / "diagram.mmd").exists() else ""
    nodes = [
        {
            "id": "request",
            "type": "request",
            "title": "Source context",
            "meta": "input",
            "x": 100,
            "y": 240,
            "width": 390,
            "content": trim(request_text, 12000),
            "facts": [state.get("description", ""), state.get("created_at", "")],
        },
        {
            "id": "mermaid",
            "type": "mermaid",
            "title": "Validated Mermaid contract",
            "meta": "confirmed" if state.get("mermaid", {}).get("confirmed") else "draft",
            "x": 590,
            "y": 140,
            "width": 500,
            "image": "../diagram.svg" if (task / "diagram.svg").exists() else None,
            "content": trim(mermaid_text, 16000),
            "facts": [
                state.get("mermaid", {}).get("diagram_type") or "unknown type",
                "SVG valid" if state.get("mermaid", {}).get("validated") else "not validated",
                (
                    f"ratio {float(svg_geometry.get('ratio')):.2f} · "
                    f"{orientation_for_ratio(float(svg_geometry.get('ratio')))}"
                    if svg_geometry.get("ratio")
                    else "size pending"
                ),
            ],
        },
    ]
    edges = [{"from": "request", "to": "mermaid", "label": "analyze and formalize", "kind": ""}]
    previous_image_id = None
    versions = sorted(state.get("images", {}).get("versions", []), key=lambda item: int(item.get("version", 0)))
    for index, record in enumerate(versions):
        version = int(record["version"])
        column_x = 1240 + index * 720
        prompt_text = (task / record["prompt_path"]).read_text(encoding="utf-8")
        prompt_id = f"prompt-{version}"
        image_id = f"image-{version}"
        nodes.append(
            {
                "id": prompt_id,
                "type": "prompt",
                "title": f"Optimized prompt v{version:03d}",
                "meta": record.get("operation", ""),
                "x": column_x,
                "y": 80,
                "width": 510,
                "content": trim(prompt_text, 18000),
                "facts": [record.get("style", ""), record.get("note", "") or "no extra feedback"],
            }
        )
        nodes.append(
            {
                "id": image_id,
                "type": "image",
                "title": f"Image v{version:03d}",
                "meta": record.get("operation", ""),
                "x": column_x,
                "y": 600,
                "width": 510,
                "image": "../" + record["path"],
                "content": record.get("note", ""),
                "facts": [
                    record.get("style", ""),
                    record.get("size", "") or "size not recorded",
                    record.get("created_at", ""),
                ],
            }
        )
        from_id = previous_image_id or "mermaid"
        relation_label = "style regeneration" if record.get("operation") == "generations" and previous_image_id else (
            "localized edit" if record.get("operation") == "edits" else "prompt optimization"
        )
        edges.append({"from": from_id, "to": prompt_id, "label": relation_label, "kind": record.get("operation", "")})
        edges.append(
            {
                "from": prompt_id,
                "to": image_id,
                "label": f"images/{record.get('operation', '')}",
                "kind": record.get("operation", ""),
            }
        )
        previous_image_id = image_id

    final_path = state.get("final", {}).get("path")
    if final_path:
        final_x = 1240 + max(len(versions), 1) * 720
        nodes.append(
            {
                "id": "final",
                "type": "final",
                "title": "Approved final image",
                "meta": "finalized",
                "x": final_x,
                "y": 600,
                "width": 510,
                "image": "../" + final_path,
                "content": str(task / final_path),
                "facts": [f"version {state.get('final', {}).get('version')}", state.get("final", {}).get("created_at", "")],
            }
        )
        if previous_image_id:
            edges.append({"from": previous_image_id, "to": "final", "label": "user approved", "kind": ""})

    payload = {
        "schema_version": 1,
        "generated_at": now_iso(),
        "task": {
            "id": state.get("id", task.name),
            "description": state.get("description", task.name),
            "phase": state.get("phase", "unknown"),
            "confirmed_style": (state.get("style_confirmation") or {}).get("style")
            if (state.get("style_confirmation") or {}).get("confirmed")
            else None,
        },
        "nodes": nodes,
        "edges": edges,
    }
    output = canvas_dir / "canvas-data.json"
    write_json(output, payload)
    return output


def cmd_init(args) -> int:
    workspace = workspace_root(args.workspace)
    root = canvas_root(workspace)
    root.mkdir(parents=True, exist_ok=True)
    ensure_config(workspace)
    stamp = dt.datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
    base_name = f"{stamp}-{slugify(args.description)}"
    task = root / base_name
    counter = 2
    while task.exists():
        task = root / f"{base_name}-{counter}"
        counter += 1
    for directory in [task, task / "prompts", task / "images", task / "final-images", task / "logs", task / "canvas"]:
        directory.mkdir(parents=True, exist_ok=True)
    if args.input_file:
        request_text = Path(args.input_file).expanduser().read_text(encoding="utf-8")
    elif args.request is not None:
        request_text = args.request
    elif not sys.stdin.isatty():
        request_text = sys.stdin.read()
    else:
        request_text = ""
    write_text(task / "request.md", request_text.strip() + "\n")
    write_text(task / "diagram.mmd", "")
    write_text(
        task / "diagram.review.md",
        "# Diagram review\n\n## Purpose and audience\n\n## Evidence used\n\n## Scope and boundaries\n\n## Assumptions\n\n## Main path\n\n## Alternatives and failure paths\n\n## Consistency checks\n\n## Deliberately omitted detail\n\n## Questions for user confirmation\n",
    )
    state = {
        "schema_version": 1,
        "id": task.name,
        "description": args.description,
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "phase": "mermaid_draft",
        "mermaid": {
            "path": "diagram.mmd",
            "svg_path": "diagram.svg",
            "validated": False,
            "confirmed": False,
        },
        "images": {"versions": [], "current": None, "confirmed": False},
        "style_confirmation": {"confirmed": False, "style": None},
        "history": [{"at": now_iso(), "action": "task-initialized"}],
    }
    save_state(task, state)
    build_canvas(task)
    print(task)
    return 0


def cmd_set_mermaid(args) -> int:
    task = resolve_task(args.task)
    if args.file:
        source = Path(args.file).expanduser().read_text(encoding="utf-8")
    elif not sys.stdin.isatty():
        source = sys.stdin.read()
    else:
        raise CanvasError("Provide --file or pipe Mermaid source through stdin.")
    source = strip_mermaid_fence(source)
    if not source.strip():
        raise CanvasError("Mermaid source is empty.")
    write_text(task / "diagram.mmd", source)
    for stale in [task / "diagram.svg", task / "diagram.validation.json"]:
        if stale.exists():
            stale.unlink()
    state = load_state(task)
    state["phase"] = "mermaid_draft"
    state["mermaid"] = {
        "path": "diagram.mmd",
        "svg_path": "diagram.svg",
        "validated": False,
        "confirmed": False,
        "source_sha256": sha256_text(source),
        "diagram_type": diagram_type(source),
    }
    state["images"]["confirmed"] = False
    state["style_confirmation"] = {"confirmed": False, "style": None}
    if state["images"].get("versions"):
        state["images"].setdefault("archived_versions", []).extend(state["images"]["versions"])
        state["images"]["versions"] = []
        state["images"]["current"] = None
        state["images"].pop("confirmed_version", None)
    state.pop("final", None)
    add_history(state, "mermaid-updated", source_sha256=sha256_text(source))
    save_state(task, state)
    build_canvas(task)
    print(task / "diagram.mmd")
    return 0


def cmd_validate(args) -> int:
    task = resolve_task(args.task)
    input_path = task / "diagram.mmd"
    output_path = task / "diagram.svg"
    if not input_path.exists() or not input_path.read_text(encoding="utf-8").strip():
        raise CanvasError("diagram.mmd is empty. Write Mermaid before validation.")
    source = input_path.read_text(encoding="utf-8")
    issues = heuristic_review(source)
    command, renderer = mermaid_command(input_path, output_path)
    started = time.monotonic()
    try:
        result = subprocess.run(
            command,
            cwd=str(task),
            env=node_environment(),
            capture_output=True,
            text=True,
            timeout=args.timeout,
            check=False,
        )
        renderer_error = None
    except subprocess.TimeoutExpired as error:
        result = None
        renderer_error = f"Mermaid rendering timed out after {args.timeout} seconds: {error}"
    success = bool(
        result
        and result.returncode == 0
        and output_path.exists()
        and "<svg" in output_path.read_text(encoding="utf-8", errors="replace")[:5000]
        and not any(issue["level"] == "error" for issue in issues)
    )
    svg_geometry = None
    if output_path.exists():
        try:
            svg_geometry = read_svg_dimensions(output_path)
        except CanvasError as error:
            issues.append({"level": "warning", "code": "svg-geometry", "message": str(error)})
    report = {
        "validated_at": now_iso(),
        "success": success,
        "source_sha256": sha256_text(source),
        "diagram_type": diagram_type(source),
        "renderer": renderer,
        "renderer_version": MERMAID_CLI_VERSION,
        "duration_seconds": round(time.monotonic() - started, 3),
        "command": command,
        "exit_code": result.returncode if result else None,
        "stdout": trim(result.stdout if result else "", 12000),
        "stderr": trim(result.stderr if result else renderer_error or "", 12000),
        "issues": issues,
        "svg_path": "diagram.svg" if output_path.exists() else None,
        "svg_geometry": svg_geometry,
    }
    write_json(task / "diagram.validation.json", report)
    state = load_state(task)
    state["mermaid"].update(
        {
            "validated": success,
            "confirmed": False,
            "source_sha256": report["source_sha256"],
            "diagram_type": report["diagram_type"],
            "validation_path": "diagram.validation.json",
            "validated_at": report["validated_at"] if success else None,
            "svg_geometry": svg_geometry,
        }
    )
    state["phase"] = "mermaid_pending_confirmation" if success else "mermaid_draft"
    add_history(state, "mermaid-validated", success=success, source_sha256=report["source_sha256"])
    save_state(task, state)
    build_canvas(task)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not success:
        raise CanvasError("Mermaid validation failed; inspect diagram.validation.json and renderer stderr.")
    return 0


def cmd_confirm_mermaid(args) -> int:
    if not args.yes:
        raise CanvasError("Confirmation requires --yes after the user explicitly approves the Mermaid diagram.")
    task = resolve_task(args.task)
    state = load_state(task)
    source = (task / "diagram.mmd").read_text(encoding="utf-8")
    current_hash = sha256_text(source)
    validation = read_json(task / "diagram.validation.json", {})
    if not validation.get("success") or validation.get("source_sha256") != current_hash:
        raise CanvasError("The current Mermaid source has not passed SVG validation. Run validate first.")
    state["mermaid"].update(
        {
            "validated": True,
            "confirmed": True,
            "confirmed_sha256": current_hash,
            "confirmed_at": now_iso(),
        }
    )
    state["phase"] = "mermaid_confirmed"
    add_history(state, "mermaid-confirmed", source_sha256=current_hash)
    save_state(task, state)
    build_canvas(task)
    print(f"Mermaid confirmed: {current_hash}")
    return 0


def cmd_config(args) -> int:
    workspace = workspace_root(args.workspace)
    path = ensure_config(workspace)
    config = read_json(path, default_config())
    if args.init and not path.exists():
        config = default_config()
    mapping = {
        "base_url": args.base_url,
        "model": args.model,
        "api_key": args.api_key,
        "api_key_env": args.api_key_env,
        "size": args.size,
        "size_policy": args.size_policy,
        "size_fallback": args.size_fallback,
        "size_long_edge": args.size_long_edge,
        "quality": args.quality,
        "output_format": args.output_format,
        "background": args.background,
        "moderation": args.moderation,
        "input_fidelity": args.input_fidelity,
        "timeout_seconds": args.timeout_seconds,
    }
    changed = False
    for key, value in mapping.items():
        if value is not None:
            config[key] = value
            changed = True
    if args.header:
        headers = dict(config.get("extra_headers") or {})
        for item in args.header:
            if "=" not in item:
                raise CanvasError("Headers must use KEY=VALUE syntax.")
            key, value = item.split("=", 1)
            headers[key.strip()] = value.strip()
        config["extra_headers"] = headers
        changed = True
    if changed or args.init:
        write_json(path, config, private=True)
    print(path)
    print(json.dumps(public_config(load_config(workspace)), ensure_ascii=False, indent=2))
    return 0


def prompt_value(label: str, current: str, secret: bool = False) -> str:
    suffix = " [configured]" if secret and current else (f" [{current}]" if current else "")
    reader = getpass.getpass if secret else input
    value = reader(f"{label}{suffix}: ").strip()
    return current if value == "" else value


def cmd_env(args) -> int:
    workspace = workspace_root(args.workspace)
    path = migrate_legacy_env(workspace)
    values = env_defaults()
    if path.exists():
        values.update(parse_env_file(path))
    elif args.init or args.interactive:
        path.parent.mkdir(parents=True, exist_ok=True)

    mapping = {
        "MERMAID_CANVAS_BASE_URL": args.base_url,
        "MERMAID_CANVAS_MODEL": args.model,
        "MERMAID_CANVAS_API_KEY": args.api_key,
        "MERMAID_CANVAS_SIZE": args.size,
        "MERMAID_CANVAS_SIZE_POLICY": args.size_policy,
        "MERMAID_CANVAS_SIZE_FALLBACK": args.size_fallback,
        "MERMAID_CANVAS_SIZE_LONG_EDGE": str(args.size_long_edge) if args.size_long_edge is not None else None,
        "MERMAID_CANVAS_QUALITY": args.quality,
        "MERMAID_CANVAS_OUTPUT_FORMAT": args.output_format,
        "MERMAID_CANVAS_BACKGROUND": args.background,
        "MERMAID_CANVAS_MODERATION": args.moderation,
        "MERMAID_CANVAS_INPUT_FIDELITY": args.input_fidelity,
        "MERMAID_CANVAS_TIMEOUT_SECONDS": str(args.timeout_seconds) if args.timeout_seconds is not None else None,
    }
    changed = args.init and not path.exists()
    for key, value in mapping.items():
        if value is not None:
            values[key] = str(value)
            changed = True

    if args.interactive:
        print(f"Configuring {path}")
        values["MERMAID_CANVAS_BASE_URL"] = prompt_value("Base URL", values["MERMAID_CANVAS_BASE_URL"])
        values["MERMAID_CANVAS_MODEL"] = prompt_value("Model", values["MERMAID_CANVAS_MODEL"])
        values["MERMAID_CANVAS_API_KEY"] = prompt_value(
            "API Key (hidden; Enter keeps current)", values["MERMAID_CANVAS_API_KEY"], secret=True
        )
        values["MERMAID_CANVAS_SIZE"] = prompt_value("Size", values["MERMAID_CANVAS_SIZE"])
        values["MERMAID_CANVAS_SIZE_POLICY"] = prompt_value(
            "Size policy (standard/adaptive)", values["MERMAID_CANVAS_SIZE_POLICY"]
        )
        values["MERMAID_CANVAS_SIZE_FALLBACK"] = prompt_value(
            "Size fallback (standard or WIDTHxHEIGHT)", values["MERMAID_CANVAS_SIZE_FALLBACK"]
        )
        values["MERMAID_CANVAS_SIZE_LONG_EDGE"] = prompt_value(
            "Adaptive long edge", values["MERMAID_CANVAS_SIZE_LONG_EDGE"]
        )
        values["MERMAID_CANVAS_QUALITY"] = prompt_value("Quality", values["MERMAID_CANVAS_QUALITY"])
        values["MERMAID_CANVAS_OUTPUT_FORMAT"] = prompt_value(
            "Output format", values["MERMAID_CANVAS_OUTPUT_FORMAT"]
        )
        values["MERMAID_CANVAS_BACKGROUND"] = prompt_value("Background", values["MERMAID_CANVAS_BACKGROUND"])
        values["MERMAID_CANVAS_TIMEOUT_SECONDS"] = prompt_value(
            "Timeout seconds", values["MERMAID_CANVAS_TIMEOUT_SECONDS"]
        )
        changed = True

    if changed or args.init or args.interactive:
        write_env_file(path, values)
    redacted = dict(values)
    redacted["MERMAID_CANVAS_API_KEY"] = "***configured***" if values.get("MERMAID_CANVAS_API_KEY") else ""
    print(path)
    print(json.dumps(redacted, ensure_ascii=False, indent=2))
    return 0


def cmd_styles(args) -> int:
    styles = load_styles()
    if args.json:
        print(json.dumps(styles, ensure_ascii=False, indent=2))
    else:
        for key, style in styles.items():
            print(f"{key:24} {style.get('name_zh', ''):10} {style.get('use_for', '')}")
    return 0


def cmd_confirm_style(args) -> int:
    if not args.yes:
        raise CanvasError("Style confirmation requires --yes after the user explicitly selects a built-in style.")
    task = resolve_task(args.task)
    state = load_state(task)
    require_confirmed_mermaid(task, state)
    styles = load_styles()
    if args.style not in styles:
        raise CanvasError(f"Unknown style '{args.style}'. Run the styles command to list built-ins.")
    state["style_confirmation"] = {
        "confirmed": True,
        "style": args.style,
        "name_zh": styles[args.style].get("name_zh", ""),
        "confirmed_at": now_iso(),
    }
    add_history(state, "style-confirmed", style=args.style)
    save_state(task, state)
    build_canvas(task)
    print(f"Style confirmed: {args.style} / {styles[args.style].get('name_zh', '')}")
    return 0


def cmd_recommend_size(args) -> int:
    task = resolve_task(args.task)
    config = load_config(task_workspace(task))
    decision = resolve_image_size(task, config)
    print(json.dumps(decision, ensure_ascii=False, indent=2))
    return 0


def execute_generation(task: Path, style: str, extra: str, feedback: str, parent_version: int | None) -> Path:
    state = load_state(task)
    require_confirmed_mermaid(task, state)
    require_confirmed_style(state, style)
    config = load_config(task_workspace(task))
    size_decision = resolve_image_size(task, config)
    prompt, _ = create_generation_prompt(
        task, style, extra=extra, feedback=feedback, size_decision=size_decision
    )
    response, url, request_body, size_decision = generate_request(config, prompt, size_decision)
    image_bytes = extract_image_bytes(response, config)
    note = feedback.strip() or extra.strip()
    return save_image_version(
        task,
        state,
        image_bytes,
        response,
        request_body,
        url,
        prompt,
        operation="generations",
        style_key=style,
        note=note,
        parent_version=parent_version,
        size_decision=size_decision,
    )


def cmd_generate(args) -> int:
    task = resolve_task(args.task)
    state = load_state(task)
    if state.get("images", {}).get("versions") and not args.allow_additional:
        raise CanvasError("An image already exists. Use restyle for a new overall rendering or edit for a localized change.")
    output = execute_generation(task, args.style, args.extra or "", "", None)
    print(output)
    return 0


def cmd_restyle(args) -> int:
    task = resolve_task(args.task)
    state = load_state(task)
    parent = current_image_record(state)
    output = execute_generation(task, args.style, args.extra or "", args.feedback or "", int(parent["version"]))
    print(output)
    return 0


def cmd_edit(args) -> int:
    task = resolve_task(args.task)
    state = load_state(task)
    require_confirmed_mermaid(task, state)
    record = selected_image_record(state, args.image)
    image_path = task / record["path"]
    mask_path = Path(args.mask).expanduser().resolve() if args.mask else None
    prompt = create_edit_prompt(task, args.instruction)
    config = load_config(task_workspace(task))
    size_decision = resolve_image_size(task, config)
    response, url, request_body, size_decision = edit_request(
        config, prompt, image_path, mask_path, size_decision
    )
    image_bytes = extract_image_bytes(response, config)
    output = save_image_version(
        task,
        state,
        image_bytes,
        response,
        request_body,
        url,
        prompt,
        operation="edits",
        style_key=record.get("style", "custom"),
        note=args.instruction,
        parent_version=int(record["version"]),
        size_decision=size_decision,
        source_image=record["path"],
        mask=str(mask_path) if mask_path else None,
    )
    print(output)
    return 0


def cmd_confirm_image(args) -> int:
    if not args.yes:
        raise CanvasError("Confirmation requires --yes after the user explicitly approves the current image.")
    task = resolve_task(args.task)
    state = load_state(task)
    record = current_image_record(state)
    state["images"]["confirmed"] = True
    state["images"]["confirmed_version"] = int(record["version"])
    state["images"]["confirmed_at"] = now_iso()
    state["phase"] = "image_confirmed"
    add_history(state, "image-confirmed", version=int(record["version"]))
    save_state(task, state)
    build_canvas(task)
    print(f"Image confirmed: v{int(record['version']):03d}")
    return 0


def cmd_finalize(args) -> int:
    task = resolve_task(args.task)
    state = load_state(task)
    if not state.get("images", {}).get("confirmed"):
        raise CanvasError("The current image has not been explicitly confirmed. Run confirm-image after user approval.")
    record = selected_image_record(state, args.image)
    if int(record["version"]) != int(state["images"].get("confirmed_version", -1)):
        raise CanvasError("The selected image version is not the confirmed version.")
    source = task / record["path"]
    destination = task / "final-images" / f"final-{task.name}-v{int(record['version']):03d}{source.suffix.lower()}"
    shutil.copy2(source, destination)
    state["final"] = {
        "version": int(record["version"]),
        "source": record["path"],
        "path": relative_to_task(task, destination),
        "created_at": now_iso(),
    }
    state["phase"] = "finalized"
    add_history(state, "finalized", version=int(record["version"]), path=state["final"]["path"])
    save_state(task, state)
    write_text(
        task / "FINAL.md",
        f"# Final Mermaid Canvas artifact\n\n- Task: `{task.name}`\n- Final image: `{destination}`\n- Source image version: `v{int(record['version']):03d}`\n- Finalized at: `{state['final']['created_at']}`\n",
    )
    build_canvas(task)
    print(destination)
    print(destination.parent)
    return 0


def cmd_build_canvas(args) -> int:
    output = build_canvas(resolve_task(args.task))
    print(output)
    return 0


def find_open_port(host: str, preferred: int) -> int:
    for port in range(preferred, preferred + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
            try:
                candidate.bind((host, port))
            except OSError:
                continue
            return port
    raise CanvasError(f"No free port found in range {preferred}-{preferred + 49}.")


def cmd_serve(args) -> int:
    task = resolve_task(args.task)
    build_canvas(task)
    host = args.host
    port = find_open_port(host, args.port)
    browser_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    url = f"http://{browser_host}:{port}/canvas/index.html"
    if args.foreground:
        from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

        handler = lambda *handler_args, **handler_kwargs: SimpleHTTPRequestHandler(
            *handler_args, directory=str(task), **handler_kwargs
        )
        server = ThreadingHTTPServer((host, port), handler)
        print(url, flush=True)
        if not args.no_open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0
    log_path = task / "logs" / "http-server.log"
    log_handle = log_path.open("ab")
    command = [sys.executable, "-m", "http.server", str(port), "--bind", host, "--directory", str(task)]
    process_kwargs = {"stdout": log_handle, "stderr": subprocess.STDOUT, "cwd": str(task)}
    if os.name == "nt":
        process_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(
            subprocess, "DETACHED_PROCESS", 0
        )
    else:
        process_kwargs["start_new_session"] = True
    process = subprocess.Popen(command, **process_kwargs)
    log_handle.close()
    time.sleep(0.35)
    if process.poll() is not None:
        raise CanvasError(f"HTTP server exited early. Inspect {log_path}")
    write_json(task / "server.json", {"pid": process.pid, "host": host, "port": port, "url": url, "started_at": now_iso()})
    if not args.no_open:
        webbrowser.open(url)
    print(url)
    print(f"PID {process.pid}")
    return 0


def cmd_stop_server(args) -> int:
    task = resolve_task(args.task)
    server_path = task / "server.json"
    server = read_json(server_path, {})
    pid = server.get("pid")
    if not pid:
        raise CanvasError("No recorded background server exists for this task.")
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], check=False, capture_output=True)
        else:
            os.kill(int(pid), 15)
    except ProcessLookupError:
        pass
    server_path.unlink(missing_ok=True)
    print(f"Stopped server PID {pid}")
    return 0


def cmd_doctor(args) -> int:
    workspace = workspace_root(args.workspace)
    node = find_executable("node")
    npx = find_executable("npx")
    local_mmdc = next(
        (str(path) for path in [SKILL_DIR / "node_modules" / ".bin" / "mmdc", SKILL_DIR / "node_modules" / ".bin" / "mmdc.cmd"] if path.exists()),
        None,
    )
    config = load_config(workspace)
    report = {
        "skill_dir": str(SKILL_DIR),
        "workspace": str(workspace),
        "python": sys.version.split()[0],
        "node": node,
        "npx": npx,
        "local_mmdc": local_mmdc,
        "render_browser": find_render_browser(),
        "mermaid_cli_version": MERMAID_CLI_VERSION,
        "styles": len(load_styles()),
        "config_path": str(config_path(workspace)),
        "env_path": str(env_path(workspace)),
        "env_file_exists": env_path(workspace).exists(),
        "api_key_available": bool(config.get("resolved_api_key")),
        "configured_size": config.get("size"),
        "size_policy": config.get("size_policy"),
        "size_fallback": config.get("size_fallback"),
        "size_long_edge": config.get("size_long_edge"),
        "ready_for_mermaid": bool(local_mmdc or npx) and bool(find_render_browser()),
        "ready_for_images": bool(config.get("resolved_api_key") and config.get("base_url") and config.get("model")),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.strict and not report["ready_for_mermaid"]:
        raise CanvasError("Doctor failed: Mermaid CLI cannot be resolved.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Mermaid Canvas skill runtime")
    subparsers = parser.add_subparsers(dest="command", required=True)

    command = subparsers.add_parser("init", help="Create a timestamped task directory")
    command.add_argument("--workspace", default=os.getcwd())
    command.add_argument("--description", required=True)
    command.add_argument("--input-file")
    command.add_argument("--request")
    command.set_defaults(func=cmd_init)

    command = subparsers.add_parser("set-mermaid", help="Set Mermaid source and reset validation")
    command.add_argument("--task", required=True)
    command.add_argument("--file")
    command.set_defaults(func=cmd_set_mermaid)

    command = subparsers.add_parser("validate", help="Render Mermaid to SVG and validate syntax")
    command.add_argument("--task", required=True)
    command.add_argument("--timeout", type=int, default=180)
    command.set_defaults(func=cmd_validate)

    command = subparsers.add_parser("confirm-mermaid", help="Lock validated Mermaid after user approval")
    command.add_argument("--task", required=True)
    command.add_argument("--yes", action="store_true")
    command.set_defaults(func=cmd_confirm_mermaid)

    command = subparsers.add_parser("config", help="Initialize, update, or show workspace API configuration")
    command.add_argument("--workspace", default=os.getcwd())
    command.add_argument("--init", action="store_true")
    command.add_argument("--base-url")
    command.add_argument("--model")
    command.add_argument("--api-key")
    command.add_argument("--api-key-env")
    command.add_argument("--size")
    command.add_argument("--size-policy", choices=["standard", "adaptive"])
    command.add_argument("--size-fallback")
    command.add_argument("--size-long-edge", type=int)
    command.add_argument("--quality", choices=["low", "medium", "high", "auto"])
    command.add_argument("--output-format", choices=["png", "jpeg", "webp"])
    command.add_argument("--background", choices=["opaque", "auto", "transparent"])
    command.add_argument("--moderation", choices=["auto", "low"])
    command.add_argument("--input-fidelity", choices=["high", "low"])
    command.add_argument("--timeout-seconds", type=int)
    command.add_argument("--header", action="append", help="Provider header in KEY=VALUE form")
    command.set_defaults(func=cmd_config)

    command = subparsers.add_parser(
        "mermaid-env", help="Initialize, interactively configure, or show workspace .mermaid.env"
    )
    command.add_argument("--workspace", default=os.getcwd())
    command.add_argument("--init", action="store_true")
    command.add_argument("--interactive", action="store_true")
    command.add_argument("--base-url")
    command.add_argument("--model")
    command.add_argument("--api-key")
    command.add_argument("--size")
    command.add_argument("--size-policy", choices=["standard", "adaptive"])
    command.add_argument("--size-fallback")
    command.add_argument("--size-long-edge", type=int)
    command.add_argument("--quality", choices=["low", "medium", "high", "auto"])
    command.add_argument("--output-format", choices=["png", "jpeg", "webp"])
    command.add_argument("--background", choices=["opaque", "auto", "transparent"])
    command.add_argument("--moderation", choices=["auto", "low"])
    command.add_argument("--input-fidelity", choices=["high", "low"])
    command.add_argument("--timeout-seconds", type=int)
    command.set_defaults(func=cmd_env)

    command = subparsers.add_parser("styles", help="List built-in visual styles")
    command.add_argument("--json", action="store_true")
    command.set_defaults(func=cmd_styles)

    command = subparsers.add_parser(
        "confirm-style", help="Lock a user-selected built-in style before image generation"
    )
    command.add_argument("--task", required=True)
    command.add_argument("--style", required=True)
    command.add_argument("--yes", action="store_true")
    command.set_defaults(func=cmd_confirm_style)

    command = subparsers.add_parser(
        "recommend-size", help="Recommend an image size from the rendered Mermaid SVG"
    )
    command.add_argument("--task", required=True)
    command.set_defaults(func=cmd_recommend_size)

    command = subparsers.add_parser("generate", help="Create the first image with images/generations")
    command.add_argument("--task", required=True)
    command.add_argument("--style", required=True)
    command.add_argument("--extra")
    command.add_argument("--allow-additional", action="store_true", help=argparse.SUPPRESS)
    command.set_defaults(func=cmd_generate)

    command = subparsers.add_parser("restyle", help="Regenerate overall style with images/generations")
    command.add_argument("--task", required=True)
    command.add_argument("--style", required=True)
    command.add_argument("--feedback")
    command.add_argument("--extra")
    command.set_defaults(func=cmd_restyle)

    command = subparsers.add_parser("edit", help="Apply a localized change with images/edits")
    command.add_argument("--task", required=True)
    command.add_argument("--instruction", required=True)
    command.add_argument("--image", default="latest")
    command.add_argument("--mask")
    command.set_defaults(func=cmd_edit)

    command = subparsers.add_parser("confirm-image", help="Confirm the current image after user approval")
    command.add_argument("--task", required=True)
    command.add_argument("--yes", action="store_true")
    command.set_defaults(func=cmd_confirm_image)

    command = subparsers.add_parser("finalize", help="Copy the confirmed image to final-images")
    command.add_argument("--task", required=True)
    command.add_argument("--image", default="latest")
    command.set_defaults(func=cmd_finalize)

    command = subparsers.add_parser("build-canvas", help="Rebuild the static infinite canvas")
    command.add_argument("--task", required=True)
    command.set_defaults(func=cmd_build_canvas)

    command = subparsers.add_parser("serve", help="Start a local HTTP server for the task canvas")
    command.add_argument("--task", required=True)
    command.add_argument("--host", default="127.0.0.1")
    command.add_argument("--port", type=int, default=8765)
    command.add_argument("--foreground", action="store_true")
    command.add_argument("--no-open", action="store_true")
    command.set_defaults(func=cmd_serve)

    command = subparsers.add_parser("stop-server", help="Stop a recorded background canvas server")
    command.add_argument("--task", required=True)
    command.set_defaults(func=cmd_stop_server)

    command = subparsers.add_parser("doctor", help="Check runtime, renderer, style, and API readiness")
    command.add_argument("--workspace", default=os.getcwd())
    command.add_argument("--strict", action="store_true")
    command.set_defaults(func=cmd_doctor)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except CanvasError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
