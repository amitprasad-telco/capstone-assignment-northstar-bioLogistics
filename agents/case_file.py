"""The case file: everything the agent knows and did for one ticket. Every tool call goes through it.

It enforces the tool-call limit (keeping `reserved_tool_calls` for an escalation and finish), never repeats an
identical call (the first result is reused), and collects the record IDs the model may use (agent rule: an ID must
come from the ticket, an extracted ID, resolve_entity or a tool result; never invented). Read results are also kept
as compact facts for the code safety net and the reply checks.
"""
import json
import re
import time
from dataclasses import asdict, dataclass, field

from .agent_tools import AGENT_TOOLS
from .settings import agent_config

ID_PATTERN = re.compile(r"\b(?:SHP-\d{4}|ACC-\d{3}|PRD-\d{3}|LOT-NB-\d{4}|STF-\d{3}|SENS-\d{4}|TKT-\d{4}-\d{4}"
                        r"|US-EWR|EU-FRA|IN-BLR|IN-HYD)\b")
FINAL_TOOLS = ("escalate_ticket", "finish")


class LimitReached(RuntimeError):
    pass


def _pick(tool, data):
    """The parts of a tool result the model needs; keeps the case file small."""
    try:
        if tool == "lookup_shipment":
            s = data["shipment"]
            return {**{k: s.get(k) for k in ("shipment_id", "account_id", "product_id", "lot_id", "origin_hub",
                                              "quantity", "order_value_usd", "shipment_status", "subrogation_open",
                                              "sensor_log_id")},
                    "status_meaning": data["status_meaning"].get("says"),
                    "history": {k: len(v) for k, v in data["history"].items()}}
        if tool == "lookup_account":
            a = data["account"]
            return {"account_id": a["account_id"], "account_name": a["account_name"],
                    "account_status": a["account_status"], "jurisdiction": a["jurisdiction"],
                    "parent_account_id": a["parent_account_id"], "verified_ship_to_address": a["verified_ship_to_address"],
                    "licence": data["licence"], "contract": {k: data["commercial"][k] for k in
                                                              ("contract_ref", "tier", "inherited_from")}}
        if tool == "lookup_lot":
            return {**{k: data["lot"][k] for k in ("lot_id", "product_id", "hub", "lot_status", "expiry_date",
                                                  "usable_qty")},
                    "dispatchable": data["dispatchable"], "blocked_reason": data["blocked_reason"]}
        if tool == "assess_excursion":
            return {k: data[k] for k in ("verdict", "usable", "requires_qa_review", "total_excursion_hours",
                                         "max_cumulative_excursion_hours", "jurisdiction")} | {
                "findings": [f"{f['code']}: {f['says']}" for f in data["findings"]]}
        if tool == "check_stock":
            return {k: data[k] for k in ("product_id", "hub", "dispatchable_units", "by_hub", "dispatchable_lots",
                                         "blocked_lots")}
        if tool == "find_approver":
            return {k: data[k] for k in ("action", "region", "approvers", "skipped", "notes", "dual_sign_off")}
    except (KeyError, TypeError):
        pass
    text = json.dumps(data, ensure_ascii=False, default=str)
    return data if len(text) <= 1500 else {"truncated": text[:1500]}


@dataclass
class CaseFile:
    ticket_id: str
    source: str
    source_id: str
    triage: dict
    route: dict
    facts: list = field(default_factory=list)
    wiki: dict = field(default_factory=dict)
    actions: list = field(default_factory=list)
    escalations: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    tool_calls: int = 0
    harness_calls: int = 0
    agent_trace: list = field(default_factory=list)
    llm_calls: int = 0
    rejected_calls: list = field(default_factory=list)
    shacl: list = field(default_factory=list)
    gate: dict = field(default_factory=dict)
    fallback: str | None = None
    trace_id: str | None = None
    reply_check: dict = field(default_factory=lambda: {"revisions": 0, "problems": [], "replaced": False})
    outcome: str | None = None
    reply: str = ""
    _seen: dict = field(default_factory=dict, repr=False)

    # ---- tool calls ----------------------------------------------------------------------------------------
    def call(self, tb, tool, args, harness=False):
        """harness=True: a call the code safety net makes (routing look-ups, required escalations). It is counted
        separately and never blocked: the limit bounds what the model chooses, not the hand-over to a person."""
        limits = agent_config()["limits"]
        by = "harness" if harness else "model"
        key = json.dumps([tool, args], sort_keys=True)
        if key in self._seen:
            self.notes.append(f"identical call to {tool} not repeated; first result reused")
            tb.emit({"tool": tool, "by": by, "status": self._seen[key]["status"], "seq": None, "duration_ms": 0,
                     "reused": True})
            return self._seen[key]
        if harness:
            self.harness_calls += 1
        else:
            ceiling = limits["max_tool_calls_per_ticket"]
            if tool not in FINAL_TOOLS:
                ceiling -= limits["reserved_tool_calls"]
            if self.tool_calls >= ceiling:
                raise LimitReached(f"tool-call limit reached ({self.tool_calls} of "
                                   f"{limits['max_tool_calls_per_ticket']}) before {tool}")
            self.tool_calls += 1
        if tool in AGENT_TOOLS:
            started = time.perf_counter()
            env = AGENT_TOOLS.run(tool, args)
            entry = {"trace_id": self.trace_id, "ticket_id": self.ticket_id, "seq": len(self.agent_trace) + 1,
                     "by": by, "duration_ms": round((time.perf_counter() - started) * 1000, 1), "tool": tool,
                     "args": args, "status": env["status"], "citations": env["citations"]}
            self.agent_trace.append(entry)
            tb.emit({"tool": tool, "by": by, "status": env["status"], "seq": f"k{entry['seq']}",
                     "duration_ms": entry["duration_ms"]})
        else:
            with tb.as_caller(by):
                env = tb.run(tool, args)
        self._seen[key] = env
        if tool == "read_wiki_page":
            if env["status"] == "ok":
                d = env["data"]
                self.wiki.setdefault("pages", []).append(d["page_id"])
                self.wiki.setdefault("citations", []).extend(d["citations"])
                self.wiki["tokens"] = self.wiki.get("tokens", 0) + d["tokens"]
        elif tb.definitions.get(tool, {}).get("annotations", {}).get("readOnlyHint"):
            self.facts.append({"tool": tool, "args": args, "status": env["status"], "message": env["message"],
                               "data": _pick(tool, env["data"]) if env["status"] == "ok" else {},
                               "route_to": [{k: r.get(k) for k in ("queue", "staff_id", "full_name", "role", "why")}
                                            for r in env["route_to"]]})
        return env

    def fact(self, tool):
        """The latest successful result of a read tool, or None."""
        for f in reversed(self.facts):
            if f["tool"] == tool and f["status"] == "ok":
                return f
        return None

    # ---- what the agent may refer to -------------------------------------------------------------------------
    def known_ids(self):
        """IDs from the ticket, triage (extracted and resolved names) and every full tool result so far."""
        blob = json.dumps([self.ticket_id, self.triage, list(self._seen.values()), self.actions],
                          ensure_ascii=False, default=str)
        return set(ID_PATTERN.findall(blob))

    def to_dict(self):
        d = asdict(self)
        d.pop("_seen", None)
        return d
