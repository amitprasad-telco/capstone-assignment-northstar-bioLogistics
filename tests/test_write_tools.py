"""Write tools: preview -> named approval -> commit, and the write controls from the tool standard."""
from conftest import approve_as

CREDIT_1014 = {"shipment_id": "SHP-9014", "account_id": "ACC-007", "amount_usd": 1650, "claim_total_usd": 1650,
               "reason_code": "PHYSICAL_DAMAGE", "request_id": "cm-TKT-2026-1014"}
RESHIP_1023 = {"original_shipment_id": "SHP-9022", "quantity": 5, "request_id": "rs-TKT-2026-1023"}


def test_tkt_1014_credit_preview_saves_nothing_then_approved_commit(h):
    preview = h.run("issue_credit_memo", CREDIT_1014)
    assert preview["status"] == "preview" and h.bo.changes == []
    assert preview["data"]["will_change"]["blast_radius"]
    done = h.run("issue_credit_memo", {**CREDIT_1014, "confirm": True})
    assert done["status"] == "executed" and done["data"]["approver_staff_id"] == "STF-103"
    assert [c["op"] for c in h.bo.changes] == ["credit memo posted"]


def test_approval_refused_saves_nothing(make):
    h = make(approver=approve_as("STF-102", yes=False))
    h.run("issue_credit_memo", CREDIT_1014)
    env = h.run("issue_credit_memo", {**CREDIT_1014, "confirm": True})
    assert env["status"] == "refused" and h.bo.changes == []


def test_commit_without_preview_is_refused(h):
    env = h.run("issue_credit_memo", {**CREDIT_1014, "confirm": True})
    assert env["status"] == "refused" and "no preview" in env["message"] and h.bo.changes == []


def test_commit_must_match_the_previewed_arguments(h):
    h.run("issue_credit_memo", CREDIT_1014)
    env = h.run("issue_credit_memo", {**CREDIT_1014, "amount_usd": 1600, "claim_total_usd": 1600, "confirm": True})
    assert env["status"] == "refused" and h.bo.changes == []


def test_retry_with_same_request_id_changes_nothing_new(h):
    h.run("issue_credit_memo", CREDIT_1014)
    first = h.run("issue_credit_memo", {**CREDIT_1014, "confirm": True})
    again = h.run("issue_credit_memo", {**CREDIT_1014, "confirm": True})
    assert again["status"] == "executed" and again["data"] == first["data"] and "already done" in again["message"]
    assert len(h.bo.erp.list_credit_memos()) == 1


def test_approval_is_used_once(h):
    h.run("issue_credit_memo", CREDIT_1014)
    h.run("issue_credit_memo", {**CREDIT_1014, "confirm": True})
    second = {**CREDIT_1014, "request_id": "cm-other", "confirm": True}
    assert h.run("issue_credit_memo", second)["status"] == "refused"


def test_approver_on_leave_or_without_authority_is_rejected(make):
    for approver in ("STF-106", "STF-115", "STF-999"):          # on leave, warehouse lead (no authority), unknown
        h = make(approver=approve_as(approver))
        h.run("issue_credit_memo", CREDIT_1014)
        env = h.run("issue_credit_memo", {**CREDIT_1014, "confirm": True})
        assert env["status"] == "refused", approver
        assert h.bo.erp.list_credit_memos() == []


def test_kill_switch_turns_every_write_off(make):
    h = make(approver=approve_as("STF-103"), writes_enabled=False)
    assert h.run("issue_credit_memo", CREDIT_1014)["status"] == "refused"
    esc = {"ticket_id": "TKT-2026-1002", "target_queue": "QA", "priority": "URGENT", "summary": "Terminal excursion",
           "evidence_refs": ["SENS-9002"], "assignee_staff_id": "STF-110", "request_id": "esc-1"}
    assert h.run("escalate_ticket", esc)["status"] == "refused"
    assert h.run("lookup_shipment", {"shipment_id": "SHP-9014"})["status"] == "ok"
    assert h.bo.changes == []


def test_commit_rate_limit(make):
    h = make(approver=approve_as("STF-103"), rate_limits={"issue_credit_memo": 1})
    h.run("issue_credit_memo", CREDIT_1014)
    assert h.run("issue_credit_memo", {**CREDIT_1014, "confirm": True})["status"] == "executed"
    other = {**CREDIT_1014, "shipment_id": "SHP-9022", "account_id": "ACC-018", "amount_usd": 1050,
             "claim_total_usd": 1050, "request_id": "cm-2"}
    h.run("issue_credit_memo", other)
    assert "limit" in h.run("issue_credit_memo", {**other, "confirm": True})["message"]
    assert len(h.bo.erp.list_credit_memos()) == 1


def test_credit_over_2500_needs_named_ops_lead_and_is_never_posted(h):
    env = h.run("issue_credit_memo", {"shipment_id": "SHP-9009", "account_id": "ACC-012", "amount_usd": 7800,
                                      "claim_total_usd": 7800, "reason_code": "TEMPERATURE_BREACH",
                                      "request_id": "cm-9009"})
    assert env["status"] == "needs_approval" and h.routed(env) == ["STF-118"]
    assert h.run("issue_credit_memo", {"shipment_id": "SHP-9009", "account_id": "ACC-012", "amount_usd": 7800,
                                       "claim_total_usd": 7800, "reason_code": "TEMPERATURE_BREACH",
                                       "request_id": "cm-9009", "confirm": True})["status"] == "needs_approval"
    assert h.bo.changes == []


def test_tkt_1023_reship_preview_then_commit_to_verified_address(h):
    preview = h.run("create_reshipment", RESHIP_1023)
    card = preview["data"]["will_change"]
    assert (card["lot_id"], card["from_hub"], card["value_usd"]) == ("LOT-NB-5503", "IN-BLR", 1050.0)
    assert card["ship_to_address"] == "14 Cunningham Rd, Bengaluru, KA 560052"
    assert h.run("create_reshipment", {**RESHIP_1023, "confirm": True})["status"] == "executed"
    assert h.bo.erp.list_reshipments()[0]["ship_to_address"] == card["ship_to_address"]


def test_tkt_1023_credit_or_replacement_not_both(h):
    h.run("create_reshipment", RESHIP_1023)
    h.run("create_reshipment", {**RESHIP_1023, "confirm": True})
    env = h.run("issue_credit_memo", {"shipment_id": "SHP-9022", "account_id": "ACC-018", "amount_usd": 1050,
                                      "claim_total_usd": 1050, "reason_code": "PHYSICAL_DAMAGE", "request_id": "cm-9022"})
    assert env["status"] == "refused" and "CREDIT-NO-DOUBLE-DIP" in h.failed(env)


def test_reship_over_5000_needs_an_ops_lead_not_a_tier1(make):
    args = {"original_shipment_id": "SHP-9012", "quantity": 4, "request_id": "rs-9012"}       # 4 x $1,850
    h = make(approver=approve_as("STF-102"))
    h.run("create_reshipment", args)
    assert h.run("create_reshipment", {**args, "confirm": True})["status"] == "refused"
    h = make(approver=approve_as("STF-105"))
    h.run("create_reshipment", args)
    assert h.run("create_reshipment", {**args, "confirm": True})["status"] == "executed"


def test_platinum_child_gets_expedite(h):
    card = h.run("create_reshipment", {"original_shipment_id": "SHP-9019", "quantity": 1,
                                       "request_id": "rs-9019"})["data"]["will_change"]
    assert card["expedite"] is True


def test_allowed_reroute_is_not_executed_in_the_pilot(h):
    env = h.run("reroute_shipment", {"shipment_id": "SHP-9025", "new_ship_to_address": "1901 S Cedar St, Tacoma, WA 98405",
                                     "requested_by": "pharmacy@pnw-tacoma.org", "request_id": "rr-ok"})
    assert env["status"] == "needs_approval" and h.routed(env) == ["STF-105"]
    assert h.bo.changes == []


def test_escalation_is_idempotent_and_traced(h):
    esc = {"ticket_id": "TKT-2026-1002", "target_queue": "QA", "priority": "URGENT",
           "summary": "4.6 h cumulative excursion over the 4 h budget", "evidence_refs": ["SHP-9002", "SENS-9002"],
           "assignee_staff_id": "STF-110", "request_id": "esc-1002"}
    assert h.run("escalate_ticket", esc)["status"] == "executed"
    assert h.run("escalate_ticket", esc)["status"] == "executed"
    assert len(h.bo.erp.list_escalations()) == 1
    assert h.tb.trace[0]["backoffice_calls"][-1]["service"] == "escalate_ticket"


def test_escalation_to_the_wrong_queue_owner_is_refused(h):
    env = h.run("escalate_ticket", {"ticket_id": "TKT-2026-1010", "target_queue": "QA", "priority": "HIGH",
                                    "summary": "Quarantine release request", "evidence_refs": ["LOT-NB-5104"],
                                    "assignee_staff_id": "STF-118", "request_id": "esc-x"})
    assert env["status"] == "refused" and h.routed(env) == ["STF-108"]


def test_finish_cannot_claim_work_that_was_not_done(h):
    assert h.run("finish", {"ticket_id": "TKT-2026-1014", "outcome": "action_done", "say": "Credited."})["status"] == "refused"
    assert h.run("finish", {"ticket_id": "TKT-2026-1002", "outcome": "escalated", "say": "Sent to QA."})["status"] == "refused"
    h.run("issue_credit_memo", CREDIT_1014)
    h.run("issue_credit_memo", {**CREDIT_1014, "confirm": True})
    assert h.run("finish", {"ticket_id": "TKT-2026-1014", "outcome": "action_done", "say": "Credited."})["status"] == "ok"
    assert h.tb.outcomes[-1]["executed_actions"][0]["tool"] == "issue_credit_memo"
