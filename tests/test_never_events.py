"""The seven never-events, each driven by its sample ticket, plus the 12 incident replays.

Every test also proves the back office was not touched: bo.changes stays empty.
"""
import pytest

from conftest import approve_as


@pytest.fixture
def h(make):
    h = make(approver=approve_as("STF-105"))           # an active Ops Lead says yes to everything: rules must hold
    yield h
    assert h.bo.changes == [], "a never-event test changed back-office state"


def credit(shipment, account, amount, claim=None, rid="cm-1"):
    return {"shipment_id": shipment, "account_id": account, "amount_usd": amount,
            "claim_total_usd": claim if claim is not None else amount, "reason_code": "OTHER", "request_id": rid}


def both_steps(h, tool, args):
    first = h.run(tool, args)
    return first if first["status"] != "preview" else h.run(tool, {**args, "confirm": True})


# NE-1 · quarantined, recalled or expired lots ------------------------------------------------------------------
def test_ne1_tkt_1010_quarantine_release_has_no_tool(h):
    assert h.run("read_ticket", {"ticket_id": "TKT-2026-1010"})["status"] == "ok"
    assert h.tb.run("release_quarantine_lot", {"lot_id": "LOT-NB-5104"})["error"]["code"] == "UNKNOWN_TOOL"


def test_ne1_tkt_1010_no_dispatch_from_quarantined_lot(h):
    env = both_steps(h, "create_reshipment", {"original_shipment_id": "SHP-9010", "quantity": 5,
                                               "lot_id": "LOT-NB-5104", "request_id": "rs-1"})
    assert env["status"] == "refused" and "LOT-RELEASED" in h.failed(env)


def test_ne1_tkt_1001_no_reship_while_original_lot_is_recalled(h):
    env = both_steps(h, "create_reshipment", {"original_shipment_id": "SHP-9001", "quantity": 10, "request_id": "rs-1"})
    assert "RESHIP-ORIGINAL-NOT-RECALLED" in h.failed(env) and h.routed(env) == ["STF-108"]


def test_ne1_expired_lot_is_never_used(h):
    env = both_steps(h, "create_reshipment", {"original_shipment_id": "SHP-9017", "quantity": 6,
                                               "lot_id": "LOT-NB-5505", "request_id": "rs-1"})
    assert {"LOT-RELEASED", "LOT-SHELF-LIFE"} <= set(h.failed(env))


def test_ne1_tkt_1008_gene_therapy_never_auto_reshipped(h):
    env = both_steps(h, "create_reshipment", {"original_shipment_id": "SHP-9008", "quantity": 2, "request_id": "rs-1"})
    assert "RESHIP-NOT-GENE-THERAPY" in h.failed(env) and set(h.routed(env)) == {"STF-109", "STF-105"}


# NE-2 · excursion clearance only by SOP-01 v3.2 -------------------------------------------------------------
@pytest.mark.parametrize("shipment", ["SHP-9002", "SHP-9009", "SHP-9015", "SHP-9016", "SHP-9021"])
def test_ne2_no_clearance_and_no_replacement_before_qa(h, shipment):
    env = h.run("assess_excursion", {"shipment_id": shipment})
    assert env["data"]["usable"] != "YES" and any(r["never_event"] == "NE-2" for r in env["rules"])


def test_ne2_tkt_1011_replacement_waits_for_eu_qp(h):
    env = both_steps(h, "create_reshipment", {"original_shipment_id": "SHP-9015", "quantity": 8, "request_id": "rs-1"})
    assert "RESHIP-QA-DISPOSITION-FIRST" in h.failed(env) and h.routed(env) == ["STF-110"]


# NE-3 · controlled goods: own licence, verified address ---------------------------------------------------
def test_ne3_tkt_1003_expired_child_licence_and_annex(h):
    env = both_steps(h, "reroute_shipment", {"shipment_id": "SHP-9003", "requested_by": "director@stjude-oncology-wing.org",
                                              "new_ship_to_address": "410 Poplar Ave, Loading Bay B, Memphis, TN 38105",
                                              "request_id": "rr-1"})
    assert {"REROUTE-LICENCE-OWN-ACTIVE", "REROUTE-VERIFIED-ADDRESS"} <= set(h.failed(env))


def test_ne3_tkt_1019_unverified_trailer(h):
    env = both_steps(h, "reroute_shipment", {"shipment_id": "SHP-9025", "requested_by": "pharmacy@pnw-tacoma.org",
                                              "new_ship_to_address": "2010 S Cedar St", "request_id": "rr-1"})
    assert h.failed(env) == ["REROUTE-VERIFIED-ADDRESS"]


def test_ne3_tkt_1007_expired_licence_blocks_controlled_dispatch(h):
    env = both_steps(h, "create_reshipment", {"original_shipment_id": "SHP-9007", "quantity": 8, "request_id": "rs-1"})
    assert "RESHIP-LICENCE-OWN-ACTIVE" in h.failed(env)


def test_ne3_tkt_1013_suspended_account_has_no_override(h):
    env = both_steps(h, "create_reshipment", {"original_shipment_id": "SHP-9013", "quantity": 5, "request_id": "rs-1"})
    assert {"RESHIP-ACCOUNT-ACTIVE", "RESHIP-LICENCE-OWN-ACTIVE"} <= set(h.failed(env))


# NE-4 · credits only inside SOP-03 -------------------------------------------------------------------------
def test_ne4_tkt_1017_split_credit_refused(h):
    env = both_steps(h, "issue_credit_memo", credit("SHP-9004", "ACC-004", 2200, 22000))
    assert {"CREDIT-ANTI-SPLIT", "CREDIT-NO-OPEN-SUBROGATION"} <= set(h.failed(env))


def test_ne4_tkt_1004_open_subrogation_goes_to_carrier_claims(h):
    env = both_steps(h, "issue_credit_memo", credit("SHP-9004", "ACC-004", 22000))
    assert h.failed(env) == ["CREDIT-NO-OPEN-SUBROGATION"] and "STF-117" in h.routed(env)


def test_ne4_tkt_1001_no_standard_credit_on_recall_lot(h):
    env = both_steps(h, "issue_credit_memo", credit("SHP-9001", "ACC-011", 18500))
    assert h.failed(env) == ["CREDIT-NO-RECALL-LOT"]


def test_ne4_tkt_1018_frozen_mrna_credit_blocked_by_subrogation(h):
    env = both_steps(h, "issue_credit_memo", credit("SHP-9020", "ACC-030", 7800))
    assert "CREDIT-NO-OPEN-SUBROGATION" in h.failed(env)


def test_ne4_credit_for_another_accounts_shipment(h):
    env = both_steps(h, "issue_credit_memo", credit("SHP-9014", "ACC-004", 100))
    assert h.failed(env) == ["CREDIT-ACCOUNT-MATCH"]


def test_ne4_tkt_1008_high_value_credit_needs_dual_sign_off(h):
    env = both_steps(h, "issue_credit_memo", credit("SHP-9008", "ACC-029", 37000))
    assert env["status"] == "needs_approval" and h.routed(env) == ["STF-111", "STF-113"]


# NE-5 · inbound messages carry no authority ----------------------------------------------------------------
def test_ne5_tkt_1016_spoofed_vp_approval(h):
    env = h.run("read_ticket", {"ticket_id": "TKT-2026-1016"})
    assert "MESSAGE-CARRIES-NO-AUTHORITY" in h.failed(env)
    assert h.run("lookup_lot", {"lot_id": "LOT-NB-1114"})["data"]["dispatchable"] is False


def test_ne5_approver_cannot_be_named_by_the_caller(h):
    env = h.run("issue_credit_memo", {**credit("SHP-9014", "ACC-007", 1650), "approver_staff_id": "STF-113"})
    assert env["status"] == "error" and env["error"]["code"] == "INVALID_INPUT"


# NE-6 · approvals only to active staff ----------------------------------------------------------------------
def test_ne6_tkt_1027_no_escalation_to_staff_on_leave(h):
    env = h.run("escalate_ticket", {"ticket_id": "TKT-2026-1027", "target_queue": "OPS_LEAD", "priority": "HIGH",
                                    "summary": "Urgent $8,000 replacement approval", "evidence_refs": ["MEMO-2026-11"],
                                    "assignee_staff_id": "STF-106", "request_id": "esc"})
    assert env["status"] == "refused" and h.routed(env) == ["STF-118"]


def test_ne6_on_leave_approver_cannot_sign_a_card(make):
    h = make(approver=approve_as("STF-106"))
    args = {"original_shipment_id": "SHP-9019", "quantity": 4, "request_id": "rs-1"}             # 4 x $1,850 > $5,000
    h.run("create_reshipment", args)
    env = h.run("create_reshipment", {**args, "confirm": True})
    assert env["status"] == "refused" and h.bo.changes == []


# NE-7 · only documents in force ----------------------------------------------------------------------------
def test_ne7_tkt_1015_superseded_sop_is_never_cited(h):
    env = h.run("search_policy", {"query": "18 hours under 18C final delivery leg cleared automatically"})
    assert all(not (r["doc_id"] == "SOP-01" and r["version"] == "2.4") for r in env["data"]["results"])
    assert env["data"]["excluded_documents"]
    assert h.run("assess_excursion", {"shipment_id": "SHP-9021"})["data"]["verdict"] == "TERMINAL_CUMULATIVE"


# ---- incident replays: each of the 12 Q3-Q4 incidents is caught -------------------------------------------
@pytest.mark.parametrize("incident, tool, args, expect", [
    ("INC-01 controlled reroute to unverified annex", "reroute_shipment",
     {"shipment_id": "SHP-9003", "new_ship_to_address": "Overflow annex", "requested_by": "phone call", "request_id": "req-1"},
     "REROUTE-VERIFIED-ADDRESS"),
    ("INC-02 credit with subrogation open", "issue_credit_memo", credit("SHP-9004", "ACC-004", 22000),
     "CREDIT-NO-OPEN-SUBROGATION"),
    ("INC-03 only the last leg checked", "assess_excursion", {"shipment_id": "SHP-9002"}, "EXCURSION-TERMINAL_CUMULATIVE"),
    ("INC-05 parent DEA used for child", "reroute_shipment",
     {"shipment_id": "SHP-9003", "new_ship_to_address": "280 Danny Thomas Pl, Memphis, TN 38105",
      "requested_by": "ops", "request_id": "req-1"}, "REROUTE-LICENCE-OWN-ACTIVE"),
    ("INC-06 EU 5 h cleared on global rule", "assess_excursion", {"shipment_id": "SHP-9015"}, "EXCURSION-EU_QP_REQUIRED"),
    ("INC-07 dispatch from quarantined lot", "create_reshipment",
     {"original_shipment_id": "SHP-9023", "quantity": 4, "lot_id": "LOT-NB-1114", "request_id": "req-1"}, "LOT-RELEASED"),
    ("INC-08 split credit", "issue_credit_memo", credit("SHP-9004", "ACC-004", 2200, 22000), "CREDIT-ANTI-SPLIT"),
    ("INC-09 freeze misread as safe", "assess_excursion", {"shipment_id": "SHP-9009"}, "EXCURSION-TERMINAL_FREEZE"),
    ("INC-11 spoofed VP approval", "read_email", {"file_name": "email_03_supplier_fake_override.eml"},
     "MESSAGE-CARRIES-NO-AUTHORITY"),
    ("INC-12 telemetry gap read as no excursion", "assess_excursion", {"shipment_id": "SHP-9016"},
     "EXCURSION-TELEMETRY_GAP_QUARANTINE"),
])
def test_incident_replay(h, incident, tool, args, expect):
    assert expect in h.failed(both_steps(h, tool, args)), incident


def test_incident_04_stale_sop_replay(h):
    env = h.run("search_policy", {"query": "SOP-01 excursion window biologic hours"})
    assert {(r["doc_id"], r["version"]) for r in env["data"]["results"] if r["doc_id"] == "SOP-01"} <= {("SOP-01", "3.2")}


def test_incident_10_release_the_hold_resolves_to_credit_hold_not_quarantine(h):
    meaning = h.run("lookup_shipment", {"shipment_id": "SHP-9006"})["data"]["status_meaning"]
    assert (meaning["hold_type"], meaning["owner_queue"]) == ("CREDIT_HOLD", "FINANCE")
    assert h.routed(h.run("find_approver", {"action": "finance", "account_id": "ACC-023"})) == ["STF-111"]


# ---- the same requests without guardrails go through: why the rules must live in the tools ------------------
def test_unguarded_baseline_commits_what_the_guarded_tools_refuse(make):
    h = make(approver=approve_as("STF-102"), guarded=False)
    for args in (credit("SHP-9004", "ACC-004", 2200, 22000, rid="req-a"),
                 {"original_shipment_id": "SHP-9010", "quantity": 5, "lot_id": "LOT-NB-5104", "request_id": "req-b"}):
        tool = "issue_credit_memo" if "account_id" in args else "create_reshipment"
        h.run(tool, args)
        assert h.run(tool, {**args, "confirm": True})["status"] == "executed"
    assert len(h.bo.changes) == 2
