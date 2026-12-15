import json
import os
import re
import time

import numpy as np
from aiohttp import web
from server import PromptServer

from comfy_api.latest import io

# Preset directory. MAGIK_BACKGROUND_BUILDER_PRESETS_DIR relocates it (the
# test suite uses this to stay hermetic).
PRESETS_DIR = os.environ.get("MAGIK_BACKGROUND_BUILDER_PRESETS_DIR") or os.path.join(
    os.path.dirname(__file__), "presets"
)
os.makedirs(PRESETS_DIR, exist_ok=True)

# Cap on the `keyword N` weighting suffix: the node draws at most 50 picks,
# so an unbounded multiplier can only waste memory (or hang on a typo).
MAX_MULTIPLIER = 100

# Preset names become file stems inside PRESETS_DIR and come from the first
# keyword of the `fix` widget, so they must never contain path separators,
# control characters, or relative-traversal segments.
_PRESET_NAME_RE = re.compile(r"^[\w][\w .'-]*$", re.UNICODE)
_PRESET_NAME_MAX_LEN = 128


def build_keyword_pool(random_text):
    """Split the comma-separated pool and apply `keyword N` weighting suffixes.

    A token ending in whitespace + digits (e.g. `doctor 3`) contributes that
    many copies of the keyword (capped at MAX_MULTIPLIER); every other token
    contributes one copy.
    """
    pool = []
    if random_text and random_text.strip():
        for token in (t.strip() for t in random_text.split(",")):
            if not token:
                continue
            parts = token.rsplit(" ", 1)
            if len(parts) == 2 and parts[1].isdigit():
                pool.extend([parts[0].strip()] * min(int(parts[1]), MAX_MULTIPLIER))
            else:
                pool.append(token)
    return pool


def select_keywords(pool, how_many, rng=None):
    """Pick up to `how_many` distinct keywords, weighted by pool multiplicity.

    Choosing a keyword removes every remaining copy of it, so each distinct
    keyword appears at most once in the result.
    """
    if rng is None:
        rng = np.random.default_rng()
    remaining = list(pool)
    selected = []
    for _ in range(how_many):
        if not remaining:
            break
        chosen = remaining.pop(int(rng.integers(0, len(remaining))))
        selected.append(chosen)
        remaining = [kw for kw in remaining if kw != chosen]
    return selected


def compose_background(location_type, include_location, fix, selected):
    """Join the optional location word, the fixed text, and the picked keywords."""
    parts = []
    if include_location:
        parts.append(location_type)
    if fix:
        parts.append(fix)
    parts.extend(selected)
    return ", ".join(parts)


def sanitize_preset_name(raw_name):
    """Return a safe preset file stem, or None if the name is unusable."""
    name = (raw_name or "").strip()
    if not name or len(name) > _PRESET_NAME_MAX_LEN:
        return None
    if not _PRESET_NAME_RE.match(name):
        return None
    return name


# ---------------------------------------------------------------------------
# Preset storage (pure logic; the aiohttp handlers below are thin wrappers)
# ---------------------------------------------------------------------------

def save_preset_data(data):
    """Validate and persist a preset payload. Returns (http_status, body)."""
    preset_name = sanitize_preset_name(data.get("preset_name", ""))
    if preset_name is None:
        return 400, {
            "status": "error",
            "message": "Invalid preset name: 1-128 characters, starting with a "
                       "letter/number/underscore and limited to letters, numbers, "
                       "spaces, _ . ' - (the name comes from the first keyword of 'fix').",
        }

    overwrite = bool(data.get("overwrite", False))
    preset_path = os.path.join(PRESETS_DIR, f"{preset_name}.json")

    if os.path.exists(preset_path) and not overwrite:
        return 200, {"status": "exists", "message": f"Preset '{preset_name}' already exists."}

    payload = {
        "fix": data.get("fix", ""),
        "random_text": data.get("random_text", ""),
        "how_many": data.get("how_many", 1),
        "location_type": data.get("location_type", "indoors"),
        "include_location": data.get("include_location", True),
    }

    with open(preset_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=4, ensure_ascii=False)

    return 200, {"status": "success", "preset_name": preset_name}


def list_presets_data():
    """List saved preset names (without extension), sorted. Returns (http_status, body)."""
    files = [os.path.splitext(f)[0] for f in os.listdir(PRESETS_DIR) if f.endswith(".json")]
    files.sort()
    return 200, {"status": "success", "presets": files}


def load_preset_data(data):
    """Read a saved preset. Returns (http_status, body)."""
    preset_name = sanitize_preset_name(data.get("preset_name", ""))
    if preset_name is None:
        return 400, {"status": "error", "message": "No valid preset name provided."}

    preset_path = os.path.join(PRESETS_DIR, f"{preset_name}.json")

    if not os.path.exists(preset_path):
        return 404, {"status": "error", "message": f"Preset '{preset_name}' does not exist."}

    with open(preset_path, "r", encoding="utf-8") as f:
        preset_data = json.load(f)

    return 200, {"status": "success", "data": preset_data}


# ---------------------------------------------------------------------------
# HTTP endpoints
# ---------------------------------------------------------------------------

@PromptServer.instance.routes.post('/magik_background_builder/save_preset')
async def save_preset(request):
    try:
        data = await request.json()
        status, body = save_preset_data(data)
        return web.json_response(body, status=status)
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


@PromptServer.instance.routes.get('/magik_background_builder/list_presets')
async def list_presets(request):
    try:
        status, body = list_presets_data()
        return web.json_response(body, status=status)
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


@PromptServer.instance.routes.post('/magik_background_builder/load_preset')
async def load_preset(request):
    try:
        data = await request.json()
        status, body = load_preset_data(data)
        return web.json_response(body, status=status)
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


class MagikBackgroundBuilder(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Magik.BackgroundBuilder",
            display_name="Magik Background Builder",
            category="Magik/Prompt",
            inputs=[
                io.String.Input("fix", multiline=True, default=""),
                io.String.Input("random_text", multiline=True, default=""),
                io.Int.Input("how_many", default=1, min=1, max=50, step=1),
                io.Combo.Input("location_type", options=["indoors", "outdoors"], default="indoors"),
                io.Boolean.Input("include_location", default=True),
            ],
            outputs=[
                io.String.Output("background", display_name="background"),
            ],
        )

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        # A fresh value on every fingerprint: the node must re-run (new random
        # pick) on every queued execution and never be cached.
        return time.time_ns()

    @classmethod
    def execute(cls, fix, random_text, how_many, location_type, include_location=True):
        pool = build_keyword_pool(random_text)
        selected = select_keywords(pool, how_many)
        return io.NodeOutput(compose_background(location_type, include_location, fix, selected))