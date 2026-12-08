"""Agent settings from agents/agent_config.json (limits, intent classes, routing, playbooks)."""
import json
from functools import lru_cache
from pathlib import Path

AGENT_CONFIG_PATH = Path(__file__).resolve().parent / "agent_config.json"
PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


@lru_cache(maxsize=1)
def agent_config():
    return json.loads(AGENT_CONFIG_PATH.read_text(encoding="utf-8"))


def prompt(name):
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")
