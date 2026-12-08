"""Builds tools/tool_definitions.json, the one file given to the agent, from tools/definitions/*.json.

Each source file is an MCP-style tool (name, title, description, inputSchema, annotations, _meta) plus
"x-dataSchema": the shape of "data" for each status. The bundle replaces x-dataSchema with a full
"outputSchema": the shared result envelope (_envelope.json) with per-status data rules (if/then).

    python -m tools.build_definitions            # writes tools/tool_definitions.json
Adapters for other model APIs: to_anthropic(), to_openai().
"""
import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
DEF_DIR = HERE / "definitions"
BUNDLE_PATH = HERE / "tool_definitions.json"


def _load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def source_definitions():
    return [_load(p) for p in sorted(DEF_DIR.glob("*.json")) if not p.name.startswith("_")]


def output_schema(data_by_status):
    env = copy.deepcopy(_load(DEF_DIR / "_envelope.json"))
    env["allOf"] = [{"if": {"properties": {"status": {"const": status}}},
                     "then": {"properties": {"data": schema}}} for status, schema in data_by_status.items()]
    return env


def bundle():
    tools = []
    for src in source_definitions():
        Draft202012Validator.check_schema(src["inputSchema"])
        tool = {k: v for k, v in src.items() if k != "x-dataSchema"}
        tool["outputSchema"] = output_schema(src.get("x-dataSchema", {}))
        Draft202012Validator.check_schema(tool["outputSchema"])
        tools.append(tool)
    names = [t["name"] for t in tools]
    if len(names) != len(set(names)):
        raise ValueError("duplicate tool names")
    return tools


def to_anthropic(tools):
    return [{"name": t["name"], "description": t["description"], "input_schema": t["inputSchema"]} for t in tools]


def to_openai(tools):
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": t["inputSchema"]}} for t in tools]


def write_bundle(path=BUNDLE_PATH):
    doc = {"generated_from": "tools/definitions/*.json", "format": "MCP tools/list result (JSON Schema 2020-12)",
           "tools": bundle()}
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return doc


if __name__ == "__main__":
    out = write_bundle()
    print(f"wrote {BUNDLE_PATH.name}: {len(out['tools'])} tools")
