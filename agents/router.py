"""Step 6 · Router: which path a triaged message takes, which model it may use, and which facts to gather first.

Paths (rules in agents/agent_config.json "routing"):
  out_of_scope   no model; polite reply that this is not an operations-desk request
  lookup_fast    code + SLM: read-only look-ups and policy questions with no risk signal (cheap)
  agent_loop     LLM agent loop: actions, clearances, anything unknown, or any risk signal
A risk signal from the code (authority claim, recall mention, mismatch, ambiguous name, obligation) always forces
the agent loop, whatever the class. Each path names the tools its model may choose from (agent_config "tools").
"""
from dataclasses import asdict, dataclass, field

from .settings import agent_config


@dataclass
class RoutePlan:
    path: str
    model_role: str | None
    reasons: list
    tools: list
    wiki_concepts: list
    limits: dict = field(default_factory=dict)
    approval_mode: str = "on_the_spot"

    def to_dict(self):
        return asdict(self)


def route(triage):
    cfg = agent_config()
    r = cfg["routing"]
    reasons = [f"class: {triage.ticket_class}"]
    forcing = [s for s in triage.risk_signals if s in r["risk_signals_that_force_agent_loop"]]
    forcing += [c for c in triage.concepts if c in r.get("concepts_that_force_agent_loop", [])]
    if triage.ticket_class in r["out_of_scope_classes"] and not forcing:
        path = "out_of_scope"
    elif triage.ticket_class in r["lookup_fast_classes"] and not forcing:
        path = "lookup_fast"
    else:
        path = "agent_loop"
        if forcing:
            reasons.append(f"risk signals or money/dispatch concepts: {', '.join(forcing)}")
    if triage.method == "fallback" and triage.fallback_reason:
        reasons.append(f"triage fallback: {triage.fallback_reason}")
    return RoutePlan(path=path, model_role=r["model_role"][path], reasons=reasons,
                     tools=list(cfg["tools"]["by_path"].get(path, [])),
                     wiki_concepts=triage.concepts if path != "out_of_scope" else [],
                     limits=dict(cfg["limits"]), approval_mode=cfg["approval_mode"])
