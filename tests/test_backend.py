"""Backend contract tests for comfyui-magik-background-builder.

Hermetic: stubs the `server` (PromptServer route registration) and
`comfy_api.latest.io` modules, so the pack loads without a ComfyUI runtime.
Needs numpy (provided by the isolated dev venv):

    .dev-comfyui/dev-venv/bin/python -m unittest discover -s comfyui-magik-background-builder/tests -v

Covers: keyword-pool building (weights, caps), weighted distinct selection,
background composition, schema shape, preset-name sanitization (path
traversal), preset save/list/load logic, and the registered aiohttp handlers.
Live node registration + execution is verified separately by
runtime_background_builder_test.py in the workspace root.
"""

import asyncio
import importlib.util
import json
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path

import numpy as np

PACK_ROOT = Path(__file__).resolve().parents[1]
_ROUTES = {}


def _install_stubs():
    """Register minimal `server` and `comfy_api.latest` stand-ins in sys.modules."""

    def _make(method):
        def deco(path):
            def wrap(fn):
                _ROUTES[(method, path)] = fn
                return fn
            return wrap
        return deco

    class _Registrar:
        # staticmethod: otherwise the closures become bound methods and would
        # receive `self` before the path.
        post = staticmethod(_make("POST"))
        get = staticmethod(_make("GET"))

    class _Instance:
        routes = _Registrar()

    server_mod = types.ModuleType("server")
    server_mod.PromptServer = type("PromptServer", (), {"instance": _Instance()})
    sys.modules["server"] = server_mod

    io_mod = types.ModuleType("comfy_api.latest.io")

    class NodeOutput:
        def __init__(self, output=None):
            self.output = output

    class ComfyNode:
        pass

    class Schema:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    def _field(kind):
        def Input(name, **kwargs):
            return {"kind": kind, "name": name, **kwargs}

        def Output(name, **kwargs):
            return {"kind": kind, "name": name, **kwargs}

        return types.SimpleNamespace(Input=Input, Output=Output)

    io_mod.NodeOutput = NodeOutput
    io_mod.ComfyNode = ComfyNode
    io_mod.Schema = Schema
    io_mod.String = _field("STRING")
    io_mod.Int = _field("INT")
    io_mod.Combo = _field("COMBO")
    io_mod.Boolean = _field("BOOLEAN")

    latest_mod = types.ModuleType("comfy_api.latest")
    latest_mod.io = io_mod
    latest_mod.ComfyExtension = type("ComfyExtension", (), {})

    comfy_mod = types.ModuleType("comfy_api")
    comfy_mod.latest = latest_mod

    sys.modules["comfy_api"] = comfy_mod
    sys.modules["comfy_api.latest"] = latest_mod
    sys.modules["comfy_api.latest.io"] = io_mod


_install_stubs()

_spec = importlib.util.spec_from_file_location(
    "magik_background_builder_under_test", PACK_ROOT / "magik_background_builder.py"
)
module = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = module
_spec.loader.exec_module(module)


class TestBuildKeywordPool(unittest.TestCase):
    def test_split_trim_filter(self):
        self.assertEqual(
            module.build_keyword_pool(" bed , doctor ,, chair "),
            ["bed", "doctor", "chair"],
        )

    def test_empty_inputs(self):
        self.assertEqual(module.build_keyword_pool(""), [])
        self.assertEqual(module.build_keyword_pool("   "), [])
        self.assertEqual(module.build_keyword_pool(",, ,"), [])

    def test_weight_suffix(self):
        self.assertEqual(
            module.build_keyword_pool("doctor 3, bed"),
            ["doctor", "doctor", "doctor", "bed"],
        )

    def test_zero_weight_drops_keyword(self):
        self.assertEqual(module.build_keyword_pool("doctor 0, bed"), ["bed"])

    def test_weight_capped(self):
        pool = module.build_keyword_pool("doctor 999999999")
        self.assertEqual(len(pool), module.MAX_MULTIPLIER)
        self.assertEqual(set(pool), {"doctor"})

    def test_non_digit_suffix_is_literal(self):
        self.assertEqual(module.build_keyword_pool("x -2, y abc"), ["x -2", "y abc"])

    def test_bare_number_is_keyword(self):
        self.assertEqual(module.build_keyword_pool("3, bed"), ["3", "bed"])

    def test_multispace_keyword_with_weight(self):
        self.assertEqual(
            module.build_keyword_pool("hospital  wing  2"),
            ["hospital  wing", "hospital  wing"],
        )


class TestSelectKeywords(unittest.TestCase):
    def test_distinct_only(self):
        pool = ["a"] * 3 + ["b", "c"]
        sel = module.select_keywords(pool, 10, np.random.default_rng(7))
        self.assertEqual(sorted(sel), ["a", "b", "c"])
        self.assertEqual(len(sel), len(set(sel)))

    def test_respects_how_many(self):
        sel = module.select_keywords(list("abcdefghij"), 4, np.random.default_rng(1))
        self.assertEqual(len(sel), 4)
        self.assertEqual(len(set(sel)), 4)

    def test_empty_pool(self):
        self.assertEqual(module.select_keywords([], 5, np.random.default_rng(1)), [])

    def test_weights_bias_selection(self):
        pool = ["heavy"] * 95 + ["light"]
        rng = np.random.default_rng(3)
        picks = [module.select_keywords(pool, 1, rng)[0] for _ in range(200)]
        self.assertGreater(picks.count("heavy"), 150)

    def test_pool_not_mutated(self):
        pool = ["a", "b"]
        module.select_keywords(pool, 2, np.random.default_rng(0))
        self.assertEqual(pool, ["a", "b"])


class TestComposeBackground(unittest.TestCase):
    def test_full(self):
        self.assertEqual(
            module.compose_background(
                "indoors", True, "hospital, waiting room", ["bed", "doctor"]
            ),
            "indoors, hospital, waiting room, bed, doctor",
        )

    def test_no_location(self):
        self.assertEqual(
            module.compose_background("outdoors", False, "park", ["bench"]),
            "park, bench",
        )

    def test_minimal(self):
        self.assertEqual(module.compose_background("indoors", True, "", []), "indoors")

    def test_empty_everything(self):
        self.assertEqual(module.compose_background("indoors", False, "", []), "")


class TestExecute(unittest.TestCase):
    def test_output_contract(self):
        out = module.MagikBackgroundBuilder.execute(
            fix="hospital", random_text="bed, doctor, wheelchair",
            how_many=2, location_type="indoors", include_location=True,
        )
        text = out.output
        self.assertIsInstance(text, str)
        self.assertTrue(text.startswith("indoors, hospital, "))
        picked = text.split(", ")[2:]
        self.assertEqual(len(picked), 2)
        self.assertEqual(len(set(picked)), 2)
        self.assertTrue(set(picked) <= {"bed", "doctor", "wheelchair"})

    def test_pool_exhaustion(self):
        out = module.MagikBackgroundBuilder.execute(
            fix="", random_text="a, b", how_many=5,
            location_type="outdoors", include_location=False,
        )
        self.assertEqual(sorted(out.output.split(", ")), ["a", "b"])

    def test_default_include_location(self):
        out = module.MagikBackgroundBuilder.execute(
            fix="", random_text="a", how_many=1, location_type="indoors"
        )
        self.assertEqual(out.output, "indoors, a")

    def test_fingerprint_never_cached(self):
        stamps = {module.MagikBackgroundBuilder.fingerprint_inputs() for _ in range(1000)}
        self.assertGreater(len(stamps), 1)


class TestSchemaShape(unittest.TestCase):
    def test_schema(self):
        schema = module.MagikBackgroundBuilder.define_schema()
        self.assertEqual(schema.node_id, "Magik.BackgroundBuilder")
        self.assertEqual(schema.display_name, "Magik Background Builder")
        self.assertEqual(schema.category, "Magik/Prompt")
        inputs = {i["name"]: i for i in schema.inputs}
        self.assertEqual(
            set(inputs),
            {"fix", "random_text", "how_many", "location_type", "include_location"},
        )
        self.assertEqual(inputs["how_many"]["min"], 1)
        self.assertEqual(inputs["how_many"]["max"], 50)
        self.assertEqual(inputs["location_type"]["options"], ["indoors", "outdoors"])
        self.assertTrue(inputs["include_location"]["default"])
        self.assertEqual(schema.outputs[0]["name"], "background")
        self.assertEqual(schema.outputs[0]["kind"], "STRING")


class TestSanitizePresetName(unittest.TestCase):
    def test_valid(self):
        for name in ["hospital", "waiting room 2", "hôpital", "a-b_c.d'e", "医院", "123"]:
            self.assertEqual(module.sanitize_preset_name(name), name, name)

    def test_strips_surrounding_whitespace(self):
        self.assertEqual(module.sanitize_preset_name("  hospital  "), "hospital")

    def test_rejected(self):
        rejected = [
            "", "   ", None,
            "../evil", "..", "a/b", "a\\b", ".hidden", "-lead",
            "bad\x00name", "semi;colon", "colon:name", "x" * 129,
        ]
        for name in rejected:
            self.assertIsNone(module.sanitize_preset_name(name), repr(name))


class _EndpointTestCase(unittest.TestCase):
    def setUp(self):
        self._orig_dir = module.PRESETS_DIR
        self.tmp = tempfile.mkdtemp(prefix="mbb-endpoints-")
        module.PRESETS_DIR = self.tmp

    def tearDown(self):
        module.PRESETS_DIR = self._orig_dir
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestPresetLogic(_EndpointTestCase):
    def test_save_list_load_roundtrip(self):
        payload = {
            "preset_name": "runtime hospital",
            "fix": "hospital, waiting room",
            "random_text": "bed, doctor",
            "how_many": 4,
            "location_type": "indoors",
            "include_location": True,
        }
        status, body = module.save_preset_data(payload)
        self.assertEqual((status, body["status"]), (200, "success"))
        self.assertTrue((Path(self.tmp) / "runtime hospital.json").is_file())

        status, body = module.list_presets_data()
        self.assertEqual((status, body["presets"]), (200, ["runtime hospital"]))

        status, body = module.load_preset_data({"preset_name": "runtime hospital"})
        self.assertEqual(status, 200)
        self.assertEqual(body["data"], {k: payload[k] for k in
                                       ("fix", "random_text", "how_many",
                                        "location_type", "include_location")})

    def test_save_conflict_and_overwrite(self):
        first = module.save_preset_data({"preset_name": "dup", "fix": "one"})
        self.assertEqual(first[1]["status"], "success")

        conflict = module.save_preset_data({"preset_name": "dup", "fix": "two"})
        self.assertEqual(conflict, (200, {"status": "exists",
                                          "message": "Preset 'dup' already exists."}))

        overwrite = module.save_preset_data(
            {"preset_name": "dup", "fix": "two", "overwrite": True})
        self.assertEqual(overwrite[1]["status"], "success")
        saved = json.loads((Path(self.tmp) / "dup.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["fix"], "two")

    def test_invalid_names_rejected(self):
        for name in ["", "   ", "../evil", "..", "a/b", "a\\b", ".hidden", "x" * 129]:
            status, body = module.save_preset_data({"preset_name": name})
            self.assertEqual(status, 400, name)
            self.assertEqual(body["status"], "error")
            status, body = module.load_preset_data({"preset_name": name})
            self.assertEqual(status, 400, name)
        self.assertEqual(list(Path(self.tmp).iterdir()), [])

    def test_load_missing_is_404(self):
        status, body = module.load_preset_data({"preset_name": "ghost"})
        self.assertEqual((status, body["status"]), (404, "error"))

    def test_list_sorted(self):
        for name in ["zulu", "alpha", "mike"]:
            module.save_preset_data({"preset_name": name})
        status, body = module.list_presets_data()
        self.assertEqual((status, body["presets"]), (200, ["alpha", "mike", "zulu"]))


class _FakeRequest:
    def __init__(self, payload):
        self._payload = payload

    async def json(self):
        return self._payload


class TestRegisteredHandlers(_EndpointTestCase):
    def test_routes_registered(self):
        self.assertEqual(
            set(_ROUTES),
            {
                ("POST", "/magik_background_builder/save_preset"),
                ("GET", "/magik_background_builder/list_presets"),
                ("POST", "/magik_background_builder/load_preset"),
            },
        )

    def test_save_handler_returns_json(self):
        handler = _ROUTES[("POST", "/magik_background_builder/save_preset")]

        async def call():
            resp = await handler(_FakeRequest(
                {"preset_name": "runtime", "fix": "f", "random_text": "r", "how_many": 2}))
            return resp.status, json.loads(resp.text)

        status, body = asyncio.run(call())
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "success")
        self.assertTrue((Path(self.tmp) / "runtime.json").is_file())

    def test_traversal_rejected_by_handler(self):
        handler = _ROUTES[("POST", "/magik_background_builder/save_preset")]

        async def call():
            resp = await handler(_FakeRequest({"preset_name": "../../evil"}))
            return resp.status, json.loads(resp.text)

        status, body = asyncio.run(call())
        self.assertEqual(status, 400)
        self.assertEqual(body["status"], "error")
        self.assertEqual(list(Path(self.tmp).iterdir()), [])


if __name__ == "__main__":
    unittest.main()