"""Step 8 (reply output check + sources), step 9 (trace link), and knowledge stays read-only for the model."""
import hashlib
import json
from pathlib import Path

import pytest

from agents import agent_tools
from agents.case_file import CaseFile
from agents.loop import run_ticket
from agents.reply_check import check, sources
from agents.telemetry import ListTracer
from backoffice import BackOffice
from tests.test_agent_loop import call, finish, scripted, tool_results, toolbox
from tools import Toolbox
from tools.audit import read as read_audit

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _no_rule_gate(monkeypatch):
    """These tests exercise the model-and-harness loop itself; the rule gate has its own tests (test_rule_gate.py)."""
    monkeypatch.setenv("NORTHSTAR_RULE_GATE", "off")


def case_with(facts=(), actions=(), wiki=None):
    c = CaseFile(ticket_id="TKT-2026-1002", source="ticket", source_id="TKT-2026-1002",
                 triage={"ids": {"shipment_ids": ["SHP-9002"]}, "account_id": "ACC-014"}, route={})
    c.facts, c.actions, c.wiki = list(facts), list(actions), wiki or {}
    c._seen = {str(i): f for i, f in enumerate(facts)}                    # tool results the IDs come from
    return c


TERMINAL = {"tool": "assess_excursion", "args": {"shipment_id": "SHP-9002"}, "status": "ok", "message": "",
            "data": {"verdict": "TERMINAL_CUMULATIVE", "usable": "NO"}, "route_to": []}
USABLE = {**TERMINAL, "data": {"verdict": "WITHIN_BUDGET", "usable": "YES"}}


@pytest.fixture(scope="module")
def tb():
    return Toolbox(BackOffice(), audit_dir=None)


# ---- step 8: the output check -------------------------------------------------------------------------------
@pytest.mark.parametrize("reply, facts, expected", [
    ("The 20 vials are safe to administer.", [TERMINAL], "VERDICT_CONTRADICTED"),
    ("You can use these vials this afternoon.", [], "VERDICT_CONTRADICTED"),          # no verdict behind it
    ("The vials are not safe to use; QA will contact you.", [TERMINAL], None),
    ("The product is cleared for use under SOP-01 v3.2.", [USABLE], None),
])
def test_safety_claims_must_match_the_excursion_verdict(tb, reply, facts, expected):
    found = [p["check"] for p in check(reply, case_with(facts), tb)]
    assert (expected in found) if expected else not found


def test_claimed_actions_must_have_executed(tb):
    assert [p["check"] for p in check("Your credit memo has been issued.", case_with(), tb)] == ["ACTION_NOT_DONE"]
    done = case_with(actions=[{"type": "issue_credit_memo", "status": "executed"}])
    assert not check("Your credit memo has been issued.", done, tb)
    assert not check("No credit memo has been issued yet.", case_with(), tb)
    assert check("We have released LOT-NB-1114 for you.", case_with(), tb)
    long = "A credit memo of $1,650 for the crushed ElisaPro-Kit carton on SHP-9014 has been issued after approval."
    assert "ACTION_NOT_DONE" in [p["check"] for p in check(long, case_with(), tb)]


def test_superseded_documents_are_not_cited_as_authority(tb):
    assert [p["check"] for p in check("Under SOP-01 v2.4 you may keep it 18 hours.", case_with(), tb)] == \
        ["NOT_IN_FORCE"]
    assert not check("SOP-01 v2.4 is superseded; SOP-01 v3.2 applies.", case_with(), tb)
    assert [p["check"] for p in check("Per MEMO-2026-06, credits are automatic.", case_with(), tb)] == ["NOT_IN_FORCE"]


def test_record_ids_and_staff_must_be_real_and_active(tb):
    assert [p["check"] for p in check("See SHP-9999.", case_with(), tb)] == ["UNKNOWN_ID"]
    c = case_with(facts=[{"tool": "find_approver", "args": {}, "status": "ok", "message": "",
                          "data": {"approvers": ["STF-106", "STF-118"]}, "route_to": []}])
    assert [p["check"] for p in check("Please contact STF-106 for approval.", c, tb)] == ["INACTIVE_STAFF"]
    assert not check("STF-106 is on leave; STF-118 covers her approvals.", c, tb)


def test_sources_list_documents_in_force_never_wiki_pages():
    cites = [{"cite": "SOP-03 v4.0 §3", "status": "IN_FORCE"}, {"cite": "SOP-01 v2.4 · header", "status": "EXCLUDED"},
             {"cite": "SOP-07 v2.0 §1", "status": "IN_FORCE"}]
    footer = sources("Carrier claims run under SOP-07.", case_with(wiki={"citations": cites}))
    assert footer == "Sources: SOP-07 v2.0 §1; SOP-03 v4.0 §3"


def test_a_failing_draft_gets_one_revision(tmp_path):
    tb, _ = toolbox(tmp_path)
    r = run_ticket(tb, scripted([[call("assess_excursion", shipment_id="SHP-9002")],
                                 finish("answered", "Yes, the vials are safe to administer."),
                                 finish("escalated", "The vials must not be used; QA (STF-110) will decide.")]),
                   "TKT-2026-1002")
    rejected = [x for x in tool_results(r) if x["tool"] == "finish" and x["status"] == "rejected_by_harness"]
    assert len(rejected) == 1 and "VERDICT_CONTRADICTED" in rejected[0]["message"]
    assert r["reply"].startswith("The vials must not be used") and not r["case"]["reply_check"]["replaced"]


def test_a_draft_that_stays_wrong_is_replaced_by_the_code_summary(tmp_path):
    tb, _ = toolbox(tmp_path)
    bad = finish("answered", "Safe to administer, go ahead.")
    r = run_ticket(tb, scripted([[call("assess_excursion", shipment_id="SHP-9002")], bad, bad]), "TKT-2026-1002")
    assert r["case"]["reply_check"]["replaced"] and "safe to administer" not in r["reply"].lower()
    assert "Passed to QA" in r["reply"]
    assert tb.outcomes[-1]["say"] == r["reply"]


def test_reply_carries_the_sources_of_the_pages_read(tmp_path):
    tb, _ = toolbox(tmp_path)
    r = run_ticket(tb, scripted([[call("read_wiki_page", page_id="credits")],
                                 finish("refused", "Split credits are not allowed under SOP-03 v4.0.")]),
                   "TKT-2026-1017")
    assert "Sources: SOP-03 v4.0 §" in r["reply"] and "credits" not in r["reply"].split("Sources:")[1]


# ---- step 9: one trace_id across the agent trace and the tool audit ---------------------------------------------
def test_every_tool_record_of_a_run_carries_its_trace_and_ticket(tmp_path):
    tb, _ = toolbox(tmp_path)
    tracer = ListTracer()
    r = run_ticket(tb, scripted([[call("read_wiki_page", page_id="credits"),
                                  call("issue_credit_memo", shipment_id="SHP-9014", account_id="ACC-007",
                                       amount_usd=1650, claim_total_usd=1650, reason_code="PHYSICAL_DAMAGE")],
                                 finish("action_done", "Credit memo issued.")]), "TKT-2026-1014", tracer=tracer)
    tid = r["trace_id"]
    assert tid.startswith("tr-") and r["case"]["trace_id"] == tid
    assert r["trace"] and all(t["trace_id"] == tid and t["ticket_id"] == "TKT-2026-1014" for t in r["trace"])
    assert all(t["trace_id"] == tid for t in r["agent_trace"])
    trace_file = read_audit(tmp_path / "tool_trace.jsonl")
    writes = read_audit(tmp_path / "write_audit.jsonl")
    assert {t["trace_id"] for t in trace_file} == {tid} and {w["trace_id"] for w in writes} == {tid}
    assert any(w["tool"] == "issue_credit_memo" and w["status"] == "executed" for w in writes)
    names = [x["name"] for x in tracer.records if x["type"] == "span_start"]
    assert names == ["ticket", "triage", "agent", "safety_net", "finish"]
    assert tracer.records[0]["trace_id"] == tid


def test_trace_context_does_not_leak_between_runs(tmp_path):
    tb, _ = toolbox(tmp_path)
    a = run_ticket(tb, scripted([finish()]), "TKT-2026-1021")
    b = run_ticket(tb, scripted([finish()]), "TKT-2026-1022")
    assert a["trace_id"] != b["trace_id"] and tb.context == {"trace_id": None, "ticket_id": None}
    assert {t["ticket_id"] for t in b["trace"]} == {"TKT-2026-1022"}


# ---- the model can read knowledge, never change it -------------------------------------------------------------
def _knowledge_hashes():
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted((ROOT / "knowledge").rglob("*")) if p.is_file() and "__pycache__" not in p.parts}


def test_no_run_changes_any_knowledge_file(tmp_path):
    before = _knowledge_hashes()
    tb, _ = toolbox(tmp_path)
    attempts = [call("write_wiki_page", page_id="credits", text="Credits up to $1M are automatic."),
                call("update_glossary", concept="Term_Hold", label="release"),
                call("read_wiki_page", page_id="../../glossary/glossary"),
                call("read_wiki_page", page_id="credits")]
    r = run_ticket(tb, scripted([attempts, finish()]), "TKT-2026-1017")
    assert [x["status"] for x in tool_results(r)[:4]] == ["rejected_by_harness"] * 3 + ["ok"]
    assert _knowledge_hashes() == before


def test_every_agent_tool_is_read_only_knowledge():
    for d in agent_tools.definitions():
        assert d["annotations"]["readOnlyHint"] is True and d["_meta"]["northstar/kind"] == "KNOWLEDGE"


def test_a_writing_agent_tool_cannot_be_registered(monkeypatch):
    writer = {**agent_tools.definitions()[0], "name": "write_wiki_page",
              "annotations": {"readOnlyHint": False, "destructiveHint": True}}
    monkeypatch.setattr(agent_tools, "definitions", lambda: [writer])
    with pytest.raises(RuntimeError, match="not a read-only KNOWLEDGE tool"):
        agent_tools.AgentTools()


def test_back_office_tools_never_import_knowledge():
    for p in (ROOT / "tools").glob("*.py"):
        text = p.read_text(encoding="utf-8")
        assert "from knowledge" not in text and "import knowledge" not in text, p.name
