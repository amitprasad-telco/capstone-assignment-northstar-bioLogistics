"""Agent-side tools: over the agent's own knowledge (knowledge/), not over the back office.

Kept apart from tools/ on purpose: tools/ is the guarded layer over ERP, IoT, staff directory, SharePoint and inbox,
and never imports knowledge/. These tools use the same definition format (agents/agent_tools/definitions/*.json) and
the same result envelope, so the model sees them like any other tool and the harness runs them the same way.
They only read: no agent tool writes to knowledge/ (enforced when the registry loads, and tested).

    AGENT_TOOLS.run("read_wiki_page", {"page_id": "credits"})
"""
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from .wiki import read_wiki_page

DEFINITIONS_DIR = Path(__file__).parent / "definitions"
HANDLERS = {"read_wiki_page": read_wiki_page}


def definitions():
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(DEFINITIONS_DIR.glob("*.json"))]


class AgentTools:
    """Read-only by construction: the model may read the agent's knowledge, never change it. A definition that is
    not marked read-only, or whose kind is not KNOWLEDGE, stops the registry from loading."""

    def __init__(self):
        self.definitions = {d["name"]: d for d in definitions()}
        for name, d in self.definitions.items():
            if d["annotations"].get("readOnlyHint") is not True or d["annotations"].get("destructiveHint") \
                    or d.get("_meta", {}).get("northstar/kind") != "KNOWLEDGE":
                raise RuntimeError(f"agent tool '{name}' is not a read-only KNOWLEDGE tool; knowledge (glossary, "
                                   "ontology, wiki) is changed only by people, through the build scripts")
        self.validators = {n: Draft202012Validator(d["inputSchema"]) for n, d in self.definitions.items()}
        missing = set(self.definitions) ^ set(HANDLERS)
        if missing:
            raise RuntimeError(f"agent tool definitions and handlers differ: {sorted(missing)}")

    def __contains__(self, name):
        return name in self.definitions

    def run(self, name, args):
        env = {"tool": name, "status": "ok", "message": "", "data": {}, "rules": [], "route_to": [],
               "citations": [], "error": None}
        errors = [e.message for e in self.validators[name].iter_errors(args)]
        if errors:
            return {**env, "status": "error", "message": f"Invalid arguments: {errors[0]}",
                    "error": {"code": "INVALID_REQUEST"}}
        try:
            out = HANDLERS[name](**args)
        except LookupError as e:
            return {**env, "status": "error", "message": str(e.args[0]), "error": {"code": "NOT_FOUND"}}
        return {**env, **out}


AGENT_TOOLS = AgentTools()

__all__ = ["AGENT_TOOLS", "AgentTools", "definitions"]
