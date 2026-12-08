"""Northstar agents: model layer (4), triage (5), router (6), agent loop (7), reply check (8), telemetry (10).

Exports load lazily, so `python -m agents.telemetry` runs without importing the whole agent first.
"""
from importlib import import_module

_EXPORTS = {
    "ConfigError": "config", "load_settings": "config",
    "run_email": "loop", "run_ticket": "loop",
    "BudgetExceeded": "models", "CostMeter": "models", "MockProvider": "models", "ModelClient": "models",
    "ModelError": "models", "tool_specs": "models",
    "RoutePlan": "router", "route": "router",
    "TriageResult": "triage", "triage_email": "triage", "triage_ticket": "triage",
}

__all__ = sorted(_EXPORTS)


def __getattr__(name):
    if name in _EXPORTS:
        return getattr(import_module(f".{_EXPORTS[name]}", __name__), name)
    raise AttributeError(name)
