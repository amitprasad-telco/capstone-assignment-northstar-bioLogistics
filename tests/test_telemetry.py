"""Step 10 (JSON): one agent trace per ticket in traces/agent_trace.jsonl, joined to the tool audit by trace_id."""
import pytest

from agents import telemetry
from agents.loop import run_ticket
from agents.telemetry import JsonTracer, NullTracer, default_tracer, read, tree
from tests.test_agent_loop import CREDIT_1014, call, finish, scripted, toolbox
from tools.audit import read as read_audit


def test_a_ticket_run_writes_nested_spans_joined_to_the_tool_audit(tmp_path):
    path = tmp_path / "agent_trace.jsonl"
    tb, _ = toolbox(tmp_path / "audit")
    r = run_ticket(tb, scripted([[call("read_wiki_page", page_id="credits")], [CREDIT_1014],
                                 finish("action_done", "Credit memo issued.")]), "TKT-2026-1014",
                   tracer=JsonTracer(path))
    spans = [s for s in read(path) if s["type"] == "span"]
    assert {s["trace_id"] for s in spans} == {r["trace_id"]}
    by_name = {s["name"]: s for s in spans}
    assert set(by_name) == {"ticket", "triage", "rule_gate", "agent", "safety_net", "finish"}
    root = by_name["ticket"]
    assert root["parent_span_id"] is None and root["attributes"]["source_id"] == "TKT-2026-1014"
    assert all(by_name[n]["parent_span_id"] == root["span_id"] for n in ("triage", "rule_gate", "agent", "safety_net", "finish"))
    events = [e["name"] for s in spans for e in s["events"]]
    assert {"triage", "route", "model_call", "tool_call", "write", "outcome"} <= set(events)
    calls = [e for e in by_name["agent"]["events"] if e["name"] == "model_call"]
    assert calls and all("messages" not in e and "content" not in e for e in calls)      # metrics only
    audit_ids = {t["trace_id"] for t in read_audit(tmp_path / "audit" / "tool_trace.jsonl")}
    assert audit_ids == {r["trace_id"]}
    lines = tree(r["trace_id"], path)
    assert lines[0].startswith("ticket") and any(l.strip().startswith("agent") for l in lines)


def test_every_tool_record_appears_in_the_agent_trace_with_who_asked_seq_and_duration(tmp_path):
    path = tmp_path / "agent_trace.jsonl"
    tb, _ = toolbox(tmp_path / "audit")
    r = run_ticket(tb, scripted([[call("read_wiki_page", page_id="credits")], [CREDIT_1014],
                                 finish("action_done", "Credit memo issued.")]), "TKT-2026-1014",
                   tracer=JsonTracer(path))
    events = [e for s in read(path) if s["type"] == "span" for e in s["events"] if e["name"] == "tool_call"]
    tool_records = read_audit(tmp_path / "audit" / "tool_trace.jsonl")
    assert all(t["by"] in ("model", "harness") and t["duration_ms"] >= 0 for t in tool_records)
    ran = {e["seq"]: e for e in events if e.get("seq") and not str(e["seq"]).startswith("k")}
    assert set(ran) == {t["seq"] for t in tool_records}                       # one event per tool record, by seq
    assert all(ran[t["seq"]]["by"] == t["by"] and ran[t["seq"]]["tool"] == t["tool"] for t in tool_records)
    assert ran[1]["tool"] == "read_ticket" and ran[1]["by"] == "harness"     # triage call, made by code
    assert any(e["tool"] == "issue_credit_memo" and e["by"] == "model" for e in ran.values())
    assert any(e["tool"] == "read_wiki_page" and e["seq"] == "k1" and e["by"] == "model" for e in events)
    assert any(e["tool"] == "finish" and e.get("ran") is False for e in events)   # model's finish, run later by code
    writes = read_audit(tmp_path / "audit" / "write_audit.jsonl")
    assert writes and all("by" in w and "duration_ms" in w for w in writes)
    assert r["trace"][0]["by"] == "harness"


def test_a_failing_span_is_recorded_as_error(tmp_path):
    t = JsonTracer(tmp_path / "t.jsonl")
    with pytest.raises(ValueError):
        with t.span("ticket", trace_id="tr-x"):
            with t.span("triage"):
                raise ValueError("boom")
    spans = read(tmp_path / "t.jsonl")
    assert [(s["name"], s["status"]) for s in spans] == [("triage", "error"), ("ticket", "error")]
    assert spans[0]["error"] == "ValueError: boom"


def test_tracer_comes_from_config_and_the_environment(monkeypatch):
    monkeypatch.setenv("NORTHSTAR_TRACER", "none")
    assert type(default_tracer()) is NullTracer
    monkeypatch.setenv("NORTHSTAR_TRACER", "json")
    assert isinstance(default_tracer(), JsonTracer)
    monkeypatch.setenv("NORTHSTAR_TRACER", "langfuse")
    with pytest.raises(ValueError, match="parked"):
        default_tracer()


def test_the_cli_lists_and_shows_traces(tmp_path, monkeypatch, capsys):
    path = tmp_path / "agent_trace.jsonl"
    t = JsonTracer(path)
    with t.span("ticket", trace_id="tr-demo", source_id="TKT-2026-1031"):
        t.event("outcome", outcome="out_of_scope")
    monkeypatch.setattr(telemetry, "JsonTracer", lambda path_=None: JsonTracer(path))
    telemetry.main([])
    telemetry.main(["tr-demo"])
    out = capsys.readouterr().out
    assert "tr-demo" in out and "TKT-2026-1031" in out and "outcome: outcome=out_of_scope" in out
