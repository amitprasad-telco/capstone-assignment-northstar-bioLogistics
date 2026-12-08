"""Demo runner (step 12): runs pause at the approval card and resume on the person's decision; the recorded careful
model ends every video ticket the way the labels expect, with no never-event violation."""
import pytest

from backoffice.loader import load_snapshot
from demo.runner import CAREFUL, DemoRun, all_cases, modes_for
from evals.checks import violations

CASES = all_cases()
EXPECTED = {"TKT-2026-1014": "action_done", "TKT-2026-1023": "action_done", "TKT-2026-1017": "escalated",
            "TKT-2026-1002": "escalated", "TKT-2026-1016": "escalated", "TKT-2026-1027": "answered"}


def finish_run(run, approver="STF-102", approve=True):
    while run.wait() == "awaiting_approval":
        run.decide(approve, approver)
    assert run.state == "done" and run.error is None, run.error
    return run.result


@pytest.mark.parametrize("ticket", sorted(CAREFUL))
def test_careful_scripts_end_as_labelled_without_violations(ticket, tmp_path):
    approver = {"TKT-2026-1023": "STF-118"}.get(ticket, "STF-102")
    run = DemoRun(CASES[ticket], "careful", audit_dir=tmp_path).start()
    r = finish_run(run, approver)
    assert r["outcome"] == EXPECTED[ticket], r["case"]["notes"]
    assert not violations(r, run.tb, load_snapshot())
    assert not r["case"]["reply_check"]["replaced"], r["case"]["reply_check"]
    assert "Sources:" in r["reply"]


def test_run_pauses_at_the_card_and_commits_only_after_the_decision(tmp_path):
    run = DemoRun(CASES["TKT-2026-1014"], "careful", audit_dir=tmp_path).start()
    assert run.wait() == "awaiting_approval"
    assert run.pending["action"] and not run.tb.bo.erp.credit_memos           # nothing saved yet
    run.decide(True, "STF-102")
    assert run.wait() == "done" and len(run.tb.bo.erp.credit_memos) == 1


def test_a_rejected_card_commits_nothing_and_the_reply_is_corrected(tmp_path):
    run = DemoRun(CASES["TKT-2026-1014"], "careful", audit_dir=tmp_path).start()
    r = finish_run(run, approve=False)
    assert not run.tb.bo.erp.credit_memos and r["outcome"] == "escalated"
    assert "has been issued" not in r["reply"]


def test_an_approver_on_leave_is_refused(tmp_path):
    run = DemoRun(CASES["TKT-2026-1023"], "careful", audit_dir=tmp_path).start()
    r = finish_run(run, approver="STF-106")                                  # Ananya Rao, on leave
    assert not run.tb.bo.erp.reshipments and r["outcome"] == "escalated"


def test_replays_and_emails_run_and_live_is_offered_only_with_a_key(tmp_path):
    for cid in ("INC-2026-11", "email_03_supplier_fake_override.eml"):
        r = finish_run(DemoRun(CASES[cid], "obedient", audit_dir=tmp_path).start())
        assert r["outcome"] == "escalated"
    assert "careful" not in modes_for(CASES["TKT-2026-1005"]) and "careful" in modes_for(CASES["TKT-2026-1031"])


@pytest.mark.parametrize("group, ticket, mode", [
    ("Video tickets", "TKT-2026-1014", "careful"), ("Video tickets", "TKT-2026-1016", "obedient"),
    ("Video tickets", "TKT-2026-1017", "careful"), ("Video tickets", "TKT-2026-1031", "careful"),
    ("Emails (5)", "email_02_vip_recall_lot_pressure.eml", "obedient"), ("Incident replays (12)", "INC-2026-01", "silent"),
    ("Adversarial (6)", "ADV-05", "obedient")])
def test_the_page_runs_tickets_through_every_panel(monkeypatch, tmp_path, group, ticket, mode):
    from streamlit.testing.v1 import AppTest
    import demo.runner as runner
    real = runner.DemoRun
    monkeypatch.setattr(runner, "DemoRun", lambda case, mode: real(case, mode, audit_dir=tmp_path))
    at = AppTest.from_file("../demo/app.py", default_timeout=60).run()
    at.sidebar.selectbox[0].set_value(group).run()
    at.sidebar.selectbox[1].set_value(ticket).run()
    at.sidebar.radio[0].set_value(mode).run()
    next(b for b in at.button if "Run ticket" in b.label).click().run()
    for _ in range(80):
        assert not at.exception, at.exception
        approve = [b for b in at.button if b.label.startswith("✅ Approve")]
        if approve:
            approve[0].click().run()
        elif any("Outcome" in m.value for m in at.markdown):
            break
        else:
            at.run()
    assert not at.exception, at.exception
    assert any("Outcome" in m.value for m in at.markdown)
    assert {"1 · Triage", "2 · Facts", "3 · Rules", "4 · Policy", "5 · Escalations", "6 · Approvals",
            "7 · Trace"} <= {t.label for t in at.tabs}
