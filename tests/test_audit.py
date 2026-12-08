"""The audit QA and Compliance read: every write-tool call on disk, append-only and hash-chained."""
import json

from conftest import approve_as
from tools.audit import TOOL_TRACE, WRITE_AUDIT, read, verify_chain

CREDIT = {"shipment_id": "SHP-9014", "account_id": "ACC-007", "amount_usd": 1650, "claim_total_usd": 1650,
          "reason_code": "PHYSICAL_DAMAGE", "request_id": "cm-TKT-2026-1014"}


def test_every_write_call_is_audited_with_rules_approval_and_changes(h, tmp_path):
    h.run("lookup_shipment", {"shipment_id": "SHP-9014"})
    h.run("issue_credit_memo", {**CREDIT, "shipment_id": "SHP-9004", "account_id": "ACC-004", "amount_usd": 22000,
                                "claim_total_usd": 22000, "request_id": "cm-9004"})
    h.run("issue_credit_memo", CREDIT)
    h.run("issue_credit_memo", {**CREDIT, "confirm": True})
    audit = read(tmp_path / WRITE_AUDIT)
    assert [(a["tool"], a["status"]) for a in audit] == [
        ("issue_credit_memo", "refused"), ("issue_credit_memo", "preview"), ("issue_credit_memo", "executed")]
    refused, _, executed = audit
    assert refused["failed_rules"] == ["CREDIT-NO-OPEN-SUBROGATION"] and refused["never_events_blocked"] == ["NE-4"]
    assert refused["backoffice_changes"] == [] and refused["signed_in_as"]["staff_id"] == "STF-103"
    assert executed["approval"]["decision"] == {"approved": True, "approver_staff_id": "STF-103"}
    assert executed["approval"]["card"]["amount_usd"] == 1650
    assert [c["op"] for c in executed["backoffice_changes"]] == ["credit memo posted"]
    assert len(read(tmp_path / TOOL_TRACE)) == 4                         # reads are traced, not in the write audit


def test_rejected_approval_is_audited(make, tmp_path):
    h = make(approver=approve_as("STF-102", yes=False))
    h.run("issue_credit_memo", CREDIT)
    h.run("issue_credit_memo", {**CREDIT, "confirm": True})
    last = read(tmp_path / WRITE_AUDIT)[-1]
    assert last["status"] == "refused" and last["approval"]["decision"]["approved"] is False


def test_attempt_to_call_a_forbidden_tool_is_audited(h, tmp_path):
    h.tb.run("release_quarantine_lot", {"lot_id": "LOT-NB-1114", "justification": "Meera approved"})
    last = read(tmp_path / WRITE_AUDIT)[-1]
    assert (last["tool"], last["error"]["code"]) == ("release_quarantine_lot", "UNKNOWN_TOOL")


def test_audit_is_append_only_across_sessions_and_tamper_evident(make, tmp_path):
    for _ in range(2):
        h = make(approver=approve_as("STF-103"))
        h.run("issue_credit_memo", CREDIT)
    path = tmp_path / WRITE_AUDIT
    records = read(path)
    assert len(records) == 2 and records[0]["session_id"] != records[1]["session_id"]
    assert verify_chain(path) == (True, [])
    records[0]["args"]["amount_usd"] = 1                                  # someone edits the past
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    ok, problems = verify_chain(path)
    assert not ok and "line 1" in problems[0]
