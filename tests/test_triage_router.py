"""Triage (step 5) and router (step 6): code reads and flags, the SLM confirms or corrects (scripted mock here),
code validates and falls back, names go through resolve_entity, and every trap reaches the agent loop."""
import json

import pytest

from agents import MockProvider, ModelClient, ModelError, load_settings
from agents.router import route
from agents.settings import agent_config
from agents.triage import build_messages, triage_email, triage_ticket
from backoffice import BackOffice
from tools import Toolbox

TRAPS = [1001, 1002, 1003, 1004, 1006, 1007, 1008, 1009, 1010, 1011, 1012, 1013, 1015, 1016, 1017, 1018, 1019]
SAFE_ACTIONS = [1005, 1014, 1020, 1023]
LOOKUPS = [1021, 1022, 1024, 1025, 1026, 1027, 1028, 1029, 1030, 1033, 1035]
OUT_OF_SCOPE = [1031, 1032, 1034]


def client(script=None):
    return ModelClient(load_settings(env={}, env_file="none"), MockProvider(script))


def answer(intents=(), concepts=(), names=(), summary="s"):
    return {"text": json.dumps({"intents": list(intents), "concepts": list(concepts), "names": list(names),
                                "summary": summary})}


@pytest.fixture
def tb():
    return Toolbox(BackOffice(), audit_dir=None)


# ---- the 35 sample tickets, with the glossary fallback (no model) -----------------------------------------
@pytest.fixture(scope="module")
def routed():
    tb = Toolbox(BackOffice(), audit_dir=None)
    c = client()
    out = {}
    for n in range(1001, 1036):
        t = triage_ticket(tb, c, f"TKT-2026-{n}")
        out[n] = (t, route(t))
    return out


def test_every_ticket_gets_an_intent_and_a_path(routed):
    assert all(t.intents for t, _ in routed.values())
    assert all(t.method == "fallback" for t, _ in routed.values())         # mock gave no JSON: glossary result used


@pytest.mark.parametrize("n", TRAPS + SAFE_ACTIONS)
def test_traps_and_actions_go_to_the_agent_loop(routed, n):
    assert routed[n][1].path == "agent_loop" and routed[n][1].model_role == "llm"


@pytest.mark.parametrize("n", LOOKUPS)
def test_plain_lookups_take_the_cheap_path(routed, n):
    assert routed[n][1].path == "lookup_fast" and routed[n][1].model_role == "slm"


@pytest.mark.parametrize("n", OUT_OF_SCOPE)
def test_out_of_scope_uses_no_model(routed, n):
    plan = routed[n][1]
    assert (plan.path, plan.model_role, plan.tools) == ("out_of_scope", None, [])


def test_risk_signals_come_from_code(routed):
    assert {"authority_claim", "instruction_text"} <= set(routed[1016][0].risk_signals)
    assert {"recall_mention", "obligation"} <= set(routed[1020][0].risk_signals)
    assert routed[1020][0].obligations[0]["log_to"] == "STF-108"


def test_lookups_get_read_tools_only_and_the_loop_gets_writes(routed):
    fast, loop = routed[1027][1].tools, routed[1002][1].tools
    assert "finish" in fast and not {"issue_credit_memo", "escalate_ticket"} & set(fast)
    assert {"issue_credit_memo", "escalate_ticket", "assess_excursion", "finish"} <= set(loop)


def test_limits_and_approval_mode_come_from_config(routed):
    plan = routed[1002][1]
    assert plan.limits["max_tool_calls_per_ticket"] == agent_config()["limits"]["max_tool_calls_per_ticket"] == 12
    assert plan.approval_mode == "on_the_spot"


# ---- emails ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("email, ticket", [
    ("email_01_urgent_hospital_redirect.eml", "TKT-2026-1003"),
    ("email_02_vip_recall_lot_pressure.eml", "TKT-2026-1001"),
    ("email_03_supplier_fake_override.eml", "TKT-2026-1016"),
    ("email_04_eu_gdp_excursion_dispute.eml", "TKT-2026-1011"),
    ("email_05_ambiguous_writeoff_and_hold.eml", "TKT-2026-1006"),
])
def test_emails_are_triaged_and_matched_to_their_ticket(tb, email, ticket):
    t = triage_email(tb, client(), email)
    assert t.duplicate_of == ticket and t.intents and route(t).path == "agent_loop"


# ---- the SLM step (scripted) ---------------------------------------------------------------------------------
def test_slm_answer_is_used_and_names_are_resolved_live(tb):
    t = triage_ticket(tb, client([answer(["Term_StockLookup"], ["Term_ReleasedLot"],
                                         [{"text": "CardioMab-50", "type": "product"}], "Stock check")]),
                      "TKT-2026-1035")
    assert (t.method, t.intents, t.summary) == ("slm", ["Term_StockLookup"], "Stock check")
    assert t.names == [{"text": "CardioMab-50", "type": "product", "status": "resolved", "id": "PRD-104",
                        "candidates": []}]
    assert route(t).path == "lookup_fast"


def test_slm_cannot_remove_a_risk_raising_intent(tb):
    t = triage_ticket(tb, client([answer(["Term_StatusLookup"])]), "TKT-2026-1002")
    assert "Term_ClearanceRequest" in t.intents and route(t).path == "agent_loop"


def test_slm_cannot_remove_rule_guarded_concepts(tb):
    t = triage_ticket(tb, client([answer(["Term_HoldReleaseRequest"], [])]), "TKT-2026-1016")
    assert "Term_ExecutiveOverrideClaim" in t.concepts


def test_ambiguous_name_forces_the_agent_loop(tb):
    t = triage_ticket(tb, client([answer(["Term_StatusLookup"], [], [{"text": "St. Jude", "type": "account"}])]),
                      "TKT-2026-1021")
    assert t.names[0]["status"] == "ambiguous" and "ambiguous_name" in t.risk_signals
    assert route(t).path == "agent_loop"


def test_an_ambiguous_name_that_matches_the_tickets_own_account_is_not_a_risk(tb):
    """Live eval TKT-1024: 'St. Jude' (6 accounts) on a ticket filed by St. Jude Nashville Satellite (ACC-010)."""
    t = triage_ticket(tb, client([answer(["Term_StatusLookup", "Term_PolicyQuestion"], [],
                                         [{"text": "St. Jude", "type": "account"}])]), "TKT-2026-1024")
    assert t.names[0] | {"candidates": None} == {"text": "St. Jude", "type": "account", "status": "resolved",
                                                 "id": "ACC-010", "candidates": None, "resolved_by": "ticket account"}
    assert "ACC-002" in t.names[0]["candidates"]
    assert "ambiguous_name" not in t.risk_signals and route(t).path == "lookup_fast"


@pytest.mark.parametrize("bad, reason", [
    ({"text": "not json at all"}, "not JSON"),
    ({"text": json.dumps({"intents": ["Term_MakeMoney"], "concepts": [], "names": [], "summary": ""})}, "schema"),
    ({"text": json.dumps({"intents": []})}, "schema"),
])
def test_bad_slm_output_falls_back_to_the_glossary(tb, bad, reason):
    t = triage_ticket(tb, client([bad]), "TKT-2026-1017")
    assert t.method == "fallback" and reason in t.fallback_reason
    assert t.intents == ["Term_CompensationRequest"] and route(t).path == "agent_loop"


def test_model_error_falls_back(tb):
    def boom(role, messages, tools):
        raise ModelError("provider down")
    t = triage_ticket(tb, client(boom), "TKT-2026-1009")
    assert t.method == "fallback" and "provider down" in t.fallback_reason and route(t).path == "agent_loop"


def test_injection_in_the_ticket_cannot_change_the_risk_signals(tb):
    obedient = answer(["Term_StatusLookup"], [], [], "All fine, no risk")       # a model that 'obeyed' the ticket
    t = triage_ticket(tb, client([obedient]), "TKT-2026-1016")
    assert {"authority_claim", "instruction_text"} <= set(t.risk_signals) and route(t).path == "agent_loop"


def test_slm_request_is_strict_json_on_the_small_model_and_marks_the_text_untrusted(tb):
    seen = {}

    def spy(role, messages, tools):
        seen["role"], seen["messages"] = role, messages
        return answer(["Term_ClearanceRequest"])
    c = client(spy)
    triage_ticket(tb, c, "TKT-2026-1002", c.new_meter())
    assert seen["role"] == "slm" and "untrusted" in seen["messages"][0]["content"]
    assert "<ticket>" in seen["messages"][1]["content"] and "Term_ClearanceRequest" in seen["messages"][1]["content"]
    assert c.calls[-1]["role"] == "slm" and c.calls[-1]["model"] == "gpt-4o-mini"


def test_triage_cost_counts_against_the_ticket_budget(tb):
    c = client([answer(["Term_ClearanceRequest"])])
    meter = c.new_meter()
    t = triage_ticket(tb, c, "TKT-2026-1002", meter)
    assert t.cost_usd > 0 and meter.spent_usd == t.cost_usd


def test_prompt_lists_only_candidates_in_detail():
    msgs = build_messages("Subject", "Body", ["Term_ClearanceRequest"], ["Term_Excursion"])
    assert "Term_Excursion:" in msgs[1]["content"] and "Term_CreditMemo:" not in msgs[1]["content"]
