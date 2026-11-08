import time
import numpy as np
import os
import json
from aiohttp import web
from server import PromptServer

from comfy_api.latest import io

# Base Directory Setup for Presets
PRESETS_DIR = os.path.join(os.path.dirname(__file__), "presets")
os.makedirs(PRESETS_DIR, exist_ok=True)

# Endpoint: Save Preset with Overwrite Protection
@PromptServer.instance.routes.post('/magik_background_builder/save_preset')
async def save_preset(request):
    try:
        data = await request.json()
        preset_name = data.get('preset_name', '').strip()
        overwrite = data.get('overwrite', False)
        
        if not preset_name:
            return web.json_response({"status": "error", "message": "No valid keyword found in 'fix' area for preset name."}, status=400)
            
        filename = f"{preset_name}.json"
        preset_path = os.path.join(PRESETS_DIR, filename)
        
        if os.path.exists(preset_path) and not overwrite:
            return web.json_response({"status": "exists", "message": f"Preset '{preset_name}' already exists."})
        
        payload = {
            "fix": data.get('fix', ''),
            "random_text": data.get('random_text', ''),
            "how_many": data.get('how_many', 1),
            "location_type": data.get('location_type', 'indoors'),
            "include_location": data.get('include_location', True)
        }
        
        with open(preset_path, 'w', encoding='utf-8') as f:
            json.dump(payload, f, indent=4, ensure_ascii=False)
            
        return web.json_response({"status": "success", "preset_name": preset_name})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


# Endpoint: List All Presets
@PromptServer.instance.routes.get('/magik_background_builder/list_presets')
async def list_presets(request):
    try:
        files = [os.path.splitext(f)[0] for f in os.listdir(PRESETS_DIR) if f.endswith('.json')]
        files.sort()
        return web.json_response({"status": "success", "presets": files})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


# Endpoint: Load Selected Preset
@PromptServer.instance.routes.post('/magik_background_builder/load_preset')
async def load_preset(request):
    try:
        data = await request.json()
        preset_name = data.get('preset_name', '').strip()
        
        if not preset_name:
            return web.json_response({"status": "error", "message": "No preset name provided."}, status=400)
            
        filename = f"{preset_name}.json"
        preset_path = os.path.join(PRESETS_DIR, filename)
        
        if not os.path.exists(preset_path):
            return web.json_response({"status": "error", "message": f"Preset '{preset_name}' does not exist."}, status=404)
            
        with open(preset_path, 'r', encoding='utf-8') as f:
            preset_data = json.load(f)
            
        return web.json_response({"status": "success", "data": preset_data})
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
        return time.time_ns()

    @classmethod
    def execute(cls, fix, random_text, how_many, location_type, include_location=True):
        rng = np.random.default_rng()
        keyword_list = []
        if random_text.strip():
            tokens = [t.strip() for t in random_text.split(',') if t.strip()]
            for token in tokens:
                parts = token.rsplit(' ', 1)
                if len(parts) == 2 and parts[1].isdigit():
                    keyword = parts[0].strip()
                    count = int(parts[1])
                else:
                    keyword = token
                    count = 1
                keyword_list.extend([keyword] * count)

        selected = []
        temp_list = keyword_list[:]
        for _ in range(how_many):
            if not temp_list: break
            idx = rng.integers(0, len(temp_list))
            chosen = temp_list[idx]
            selected.append(chosen)
            temp_list = [kw for kw in temp_list if kw != chosen]

        parts = []
        if include_location:
            parts.append(location_type)
        if fix: 
            parts.append(fix)
            
        parts.extend(selected)
        output = ", ".join(parts)
        return io.NodeOutput(output)
