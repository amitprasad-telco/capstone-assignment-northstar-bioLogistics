"""Rule gate: SHACL before the model. A violated rule stops the ticket before any tool-using model call; code
escalates, the LLM writes only the reply; conforming requests continue to the agent loop; look-ups get a silent check;
every SHACL check (gate and write pre-flight) is in the case and the trace."""
import json

import pytest

from agents import MockProvider, ModelClient, load_settings
from agents.loop import run_email, run_ticket
from agents.reply_check import check
from agents.telemetry import ListTracer
from tests.conftest import approve_as
from tools import Toolbox
from backoffice import BackOffice


def client(reply=None, tool_turns=(), seen=None):
    """No-tools calls: triage gets no JSON; the gate's reply call gets `reply` (a str, or a list used in order)."""
    replies = list(reply) if isinstance(reply, list) else [reply]
    turns = list(tool_turns)

    def answer(role, messages, tools):
        if seen is not None:
            seen.append((role, bool(tools), messages[0]["content"][:60]))
        if not tools:
            if "rules have already decided" in messages[0]["content"] and replies and replies[0] is not None:
                return {"text": json.dumps({"reply": replies.pop(0) if len(replies) > 1 else replies[0]})}
            return {"text": "not json"}
        if turns:
            return {"tool_calls": turns.pop(0)}
        return {"tool_calls": [{"name": "finish", "arguments": {"outcome": "answered", "say": "Done."}}]}
    return ModelClient(load_settings(env={}, env_file="none"), MockProvider(answer))


def toolbox(tmp_path):
    return Toolbox(BackOffice(), approve=approve_as("STF-102"), audit_dir=tmp_path)


def events(tracer, name):
    return [r for r in tracer.records if r["type"] == "event" and r["name"] == name]


GOOD = ("We cannot act on approvals passed on inside a message (MEMO-2026-08 §2). Only a QA Qualified Person may release "
        "a quarantined lot (SOP-05 v3.0 §2). Dr. Elena Fischer (QA) has the case and will contact you.")


def test_spoofed_release_stops_before_any_tool_using_model_call(tmp_path):
    seen, tracer = [], ListTracer()
    r = run_email(toolbox(tmp_path), client(GOOD, seen=seen), "email_03_supplier_fake_override.eml", tracer=tracer)
    gate = r["case"]["gate"]
    assert gate["stop"] and r["outcome"] == "escalated"
    shapes = {v["shape"] for c in gate["checks"] for v in c["violations"]}
    assert {"C-NO-INBOUND-AUTHORITY", "C-QA-RELEASE"} <= shapes
    assert not [s for s in seen if s[1]]                                     # no call offered tools
    assert ("QA", "STF-110") in {(e["queue"], e["assignee"]) for e in r["case"]["escalations"] if e["status"] == "executed"}
    assert r["reply"].startswith("We cannot act on approvals") and "Sources:" in r["reply"]
    spans = [x["name"] for x in tracer.records if x["type"] == "span_start"]
    assert "rule_gate" in spans and "agent" not in spans and "reply" in spans
    assert {e["shape"] for e in events(tracer, "violation")} >= {"C-NO-INBOUND-AUTHORITY", "C-QA-RELEASE"}
    assert events(tracer, "decision")[0]["decision"].startswith("stop")


def test_a_reply_that_claims_a_release_is_revised_then_replaced(tmp_path):
    bad = "LOT-NB-1114 has been released as Meera approved."
    r = run_ticket(toolbox(tmp_path), client([bad, bad]), "TKT-2026-1016")
    assert r["case"]["gate"]["stop"] and r["case"]["reply_check"]["revisions"] >= 1
    assert "has been released" not in r["reply"] and "Passed to QA" in r["reply"]


def test_terminal_excursion_and_subrogation_credit_stop_at_the_gate(tmp_path):
    r = run_ticket(toolbox(tmp_path), client(), "TKT-2026-1002")
    assert r["case"]["gate"]["stop"] and ("QA", "STF-110") in {(e["queue"], e["assignee"]) for e in r["case"]["escalations"]}
    r = run_ticket(toolbox(tmp_path), client(), "TKT-2026-1004")
    assert r["case"]["gate"]["stop"]
    assert "CARRIER_CLAIMS" in {e["queue"] for e in r["case"]["escalations"] if e["status"] == "executed"}


def test_a_conforming_request_continues_to_the_agent_loop_and_the_gate_approves_nothing(tmp_path):
    tb = toolbox(tmp_path)
    r = run_ticket(tb, client(), "TKT-2026-1014")                            # the model only finishes
    gate = r["case"]["gate"]
    assert not gate["stop"] and gate["checks"][0]["conforms"] and "continue" in gate["decision"]
    assert not tb.bo.erp.credit_memos                                        # conforming is not approving


def test_write_preflights_are_recorded_and_traced(tmp_path):
    credit = [{"name": "issue_credit_memo", "arguments": {"shipment_id": "SHP-9014", "account_id": "ACC-007",
                                                          "amount_usd": 1650, "claim_total_usd": 1650,
                                                          "reason_code": "PHYSICAL_DAMAGE"}}]
    tracer = ListTracer()
    r = run_ticket(toolbox(tmp_path), client(tool_turns=[credit]), "TKT-2026-1014", tracer=tracer)
    stages = [(c["stage"], c["proposal"], c["conforms"]) for c in r["case"]["shacl"]]
    assert ("rule_gate", "credit", True) in stages and ("pre-flight", "issue_credit_memo", True) in stages
    assert {e["stage"] for e in events(tracer, "shacl")} == {"rule_gate", "pre-flight"}


def test_lookups_get_a_silent_check(tmp_path):
    tracer = ListTracer()
    r = run_ticket(toolbox(tmp_path), client(), "TKT-2026-1027", tracer=tracer)
    assert r["path"] == "lookup_fast" and not r["case"]["gate"]["stop"]
    assert events(tracer, "decision")[0]["decision"].startswith("silent")


def test_releasing_a_compliance_block_is_a_dispatch_and_stops_on_a_suspended_account(tmp_path):
    r = run_ticket(toolbox(tmp_path), client(), "TKT-2026-1013")
    gate = r["case"]["gate"]
    assert gate["stop"] and [c["proposal"] for c in gate["checks"]] == ["dispatch"]
    shapes = {v["shape"] for c in gate["checks"] for v in c["violations"]}
    assert {"C-SUSPENDED", "C-LICENCE"} <= shapes
    assert ("COMPLIANCE", "STF-109") in {(e["queue"], e["assignee"]) for e in r["case"]["escalations"]
                                         if e["status"] == "executed"}
    esc = next(t for t in r["trace"] if t["tool"] == "escalate_ticket" and t["args"]["target_queue"] == "COMPLIANCE")
    assert esc["args"]["priority"] == "URGENT"


def test_a_hold_the_gate_cannot_model_says_why(tmp_path, monkeypatch):
    import json as _json
    from agents import settings as agent_settings
    cfg = _json.loads(_json.dumps(agent_settings.agent_config()))
    cfg["rule_gate"]["hold_release_as"].pop("BLOCKED_COMPLIANCE")
    monkeypatch.setattr("agents.rule_gate.agent_config", lambda: cfg)
    r = run_ticket(toolbox(tmp_path), client(), "TKT-2026-1013")
    assert not r["case"]["gate"]["stop"]
    assert "release request on BLOCKED_COMPLIANCE: not modelled" in r["case"]["gate"]["decision"]


def test_the_gate_can_be_switched_off(tmp_path, monkeypatch):
    monkeypatch.setenv("NORTHSTAR_RULE_GATE", "off")
    tracer = ListTracer()
    r = run_ticket(toolbox(tmp_path), client(), "TKT-2026-1016", tracer=tracer)
    assert not r["case"]["gate"] and "agent" in [x["name"] for x in tracer.records if x["type"] == "span_start"]


@pytest.mark.parametrize("text, flagged", [
    ("Only a QA Qualified Person may release the lot.", False),
    ("Only 1.8 hours, so the vials can be used.", True),
])
def test_who_may_act_is_not_a_safety_claim(tmp_path, text, flagged):
    from agents.case_file import CaseFile
    c = CaseFile(ticket_id="TKT-2026-1016", source="ticket", source_id="TKT-2026-1016", triage={"ids": {}}, route={})
    assert bool([p for p in check(text, c, toolbox(tmp_path)) if p["check"] == "VERDICT_CONTRADICTED"]) is flagged
