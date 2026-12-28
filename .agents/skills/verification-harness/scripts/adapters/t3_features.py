"""Read-only T3 journeys. Preserve the CLI transcript and pin the data it reads."""
import json
import re
import sys
from pathlib import Path

from adapters.native_gate import save
from adapters.p0 import invoke, project, tool
from selector import require

LITHOS_ROOT = "client/Assets/ResTemp/Scene/PCGLevel/Lithos"
QA_SCOPE_DATA = (
    "client/Assets/Plugins/JNClient/x86_64/luajit~/luajit.exe",
    "code/LuaScripts/client/qa/auto_map_running/waypoints/scene_waypoints.lua",
    "code/LuaScripts/client/data/scene_data.lua",
)


def scene_folder(item):
    root = project() / LITHOS_ROOT
    scene = (root / item["scene"]).resolve(strict=True)
    require(scene.parent == root.resolve(strict=True), "wrong Silk scene root")
    return scene


def validate_qa_scope(item):
    require(set(item) == {"scene", "block", "total"}, "invalid QA scope keys")
    require(all(type(item[k]) is int and item[k] > 0 for k in ("scene", "total")), "invalid QA scope counts")
    require(isinstance(item["block"], str) and item["block"].strip(), "invalid QA scope block")


def validate_silk_layers(item):
    require(set(item) == {"scene", "layer", "id", "hits"}, "invalid Silk layer keys")
    require(isinstance(item["scene"], str) and re.fullmatch(r"[\w-]+", item["scene"]), "invalid Silk scene name")
    require(isinstance(item["layer"], str) and item["layer"].strip()
            and not item["layer"].startswith("-") and not item["layer"].isdecimal(), "invalid Silk layer name")
    require(type(item["id"]) is int and type(item["hits"]) is int and item["hits"] > 0, "invalid Silk layer id/hits")


def deps_qa_scope(item, root):
    yield tool("qa_scope")
    for rel in QA_SCOPE_DATA:
        yield root / rel


def deps_silk_layers(item, root):
    yield tool("silk_parser")
    scene = scene_folder(item)
    prefabs = list(scene.glob("*_streaming.prefab"))
    blocks = list((scene / "ReleaseData/Silk/BlockV2~").glob("*.bin"))
    require(len(prefabs) == 1 and blocks, "missing or ambiguous Silk export")
    yield from prefabs
    yield from blocks


def run_qa_scope(item, out, query, records):
    scene, total = item["scene"], item["total"]
    plan = json.loads(query("scene", "qa_scope", "--scene", scene))
    block = json.loads(query("block", "qa_scope", "--block", item["block"]))
    require(plan["scope"] == "scene_ids" and block["scope"] == item["block"]
            and dict(block, scope="scene_ids") == plan, "scene and block disagree")
    require(plan["requested_scene_ids"] == plan["scene_ids"] == [scene], "unexpected scene IDs")
    require(plan["scene_count"] == len(plan["scenes"]) == 1
            and plan["scenes"][0]["scene_id"] == scene, "unexpected scene count")
    require(plan["scenes"][0]["waypoint_count"] == plan["waypoint_count"] == total, "unexpected waypoint count")
    save(out / "scope_plan.json", plan)
    records.append(out / "scope_plan.json")
    return dict(item, route_group=plan["scenes"][0]["route_group"])


def run_silk_layers(item, out, query, records):
    scene, layer, ident = scene_folder(item), item["layer"], item["id"]
    listing = query("list", "silk_parser", "list-layers", scene)
    require(f"场景: {scene.name}" in listing.splitlines(), "unexpected Silk scene")
    rows = re.findall(r"^\s*\d+\s+(-?\d+)\s+(.+?)\s*$", listing, re.M)
    require(re.findall(r"动态图层共 (\d+) 个", listing) == [str(len(rows))], "incomplete layer listing")
    matches = [(n, name) for n, name in rows if n == str(ident) or name.casefold() == layer.casefold()]
    require(matches == [(str(ident), layer)], "unexpected or ambiguous layer ID")
    by_name = query("name", "silk_parser", "query-layer", scene, layer)
    by_id = query("id", "silk_parser", "query-layer", scene, ident)
    require(by_name == by_id and f"场景: {scene.name}" in by_name.splitlines()
            and f"图层: layerId={ident} name={layer}" in by_name.splitlines(), "layer queries disagree")
    headers = re.findall(r"^\s*Asset#\d+: Type=\S+ SOL=\S+ LoadDist=\S+ CLCD=\d+ .+$", by_name, re.M)
    require(len(headers) == item["hits"]
            and re.findall(r"共命中 (\d+) 个 StreamingAssetHeader", by_name) == [str(len(headers))],
            "unexpected StreamingAssetHeader count")
    return dict(item, layers=len(rows))


def example_qa_scope(item, clean):
    return dict(scene=item["scene"], block=clean(item["block"]), waypoints=item["total"])


def example_silk_layers(item, clean):
    return dict(scene=clean(item["scene"]), layer=clean(item["layer"]),
                layer_id=item["id"], headers=item["hits"])


OPTIONS = {
    "qa_scope": {
        "tool": "qa_scope",
        "topic": "qa-scope",
        "criterion": "场景和板块选择同一路线，路点数符合预期",
        "validate": validate_qa_scope,
        "dependencies": deps_qa_scope,
        "run": run_qa_scope,
        "example": example_qa_scope,
    },
    "silk_layers": {
        "tool": "silk_parser",
        "topic": "silk-layers",
        "criterion": "图层名称、ID 和非空导出明细一致",
        "validate": validate_silk_layers,
        "dependencies": deps_silk_layers,
        "run": run_silk_layers,
        "example": example_silk_layers,
    },
}


def validate(cfg):
    options = cfg["t3"]
    require(cfg.get("mode", "plan") in ("plan", "verify"), "T3 feature queries require plan or verify mode")
    require(isinstance(options, dict) and options and set(options) <= set(OPTIONS),
            "expected t3.qa_scope or t3.silk_layers")
    for key, item in options.items():
        require(isinstance(item, dict), "invalid t3." + key)
        OPTIONS[key]["validate"](item)


def dependencies(cfg):
    root = project()
    source = cfg.get("p4", {}).get("root", cfg.get("roots", {}).get("project", root))
    require(Path(source).resolve(strict=True) == root, "wrong T3 project root")
    for key, item in cfg["t3"].items():
        yield from OPTIONS[key]["dependencies"](item, root)


def run(cfg, key, out):
    require(key in OPTIONS, "unknown t3 feature " + key)
    item = cfg["t3"][key]
    records = []

    def query(label, script, *args):
        cmd = [sys.executable, "-B", "-X", "utf8", str(tool(script)), *map(str, args)]
        code, text, err = invoke(cmd, 90, project())
        record = out / (label + ".json")
        save(record, dict(command=cmd, cwd=str(project()), exit_code=code, stdout=text, stderr=err))
        records.append(record)
        require(code == 0 and text.strip() and "[!]" not in text, "incomplete " + label + " response")
        return text

    return OPTIONS[key]["run"](item, out, query, records), records
