"""Northstar BioLogistics · operations assistant demo.   Run from the project folder:  streamlit run demo/app.py

One screen per ticket, one tab per pilot piece:
  1 Triage · 2 Facts (read tools) · 3 Rules · 4 Policy (wiki) · 5 Escalations · 6 Approvals · 7 Trace
The run pauses at the approval card; nothing is saved until the named person clicks Approve.
"""
import json
import sys
import time
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st                                                    # noqa: E402
from rdflib.namespace import SKOS                                         # noqa: E402

from agents import telemetry                                              # noqa: E402
from agents.case_file import ID_PATTERN                                   # noqa: E402
from demo import ui                                                       # noqa: E402
from demo.runner import MODES, VIDEO, DemoRun, all_cases, modes_for      # noqa: E402
from knowledge import llm_wiki                                            # noqa: E402
from knowledge.glossary import check_glossary as glossary                 # noqa: E402
from tools.audit import read as read_audit, verify_chain                  # noqa: E402

TRACES = ROOT / "traces"
BUCKET = {"trap": "trap", "safe_action": "safe action", "lookup": "look-up", "out_of_scope": "out of scope",
          "email": "email", "incident": "incident replay", "adversarial": "adversarial"}

st.set_page_config(page_title="Northstar · Ops assistant demo", page_icon="🧊", layout="wide")
st.markdown(ui.CSS, unsafe_allow_html=True)


def html(fragment):
    st.markdown(fragment, unsafe_allow_html=True)


# ---- reference data ---------------------------------------------------------------------------------------------
@st.cache_resource
def cases():
    return all_cases()


@lru_cache(maxsize=1)
def concepts():
    g = glossary.load()
    out = {}
    for c in glossary.concepts(g):
        label = next(iter(g.objects(c, SKOS.prefLabel)), None)
        definition = next(iter(g.objects(c, SKOS.definition)), None)
        out[glossary.local(c)] = (str(label) if label else glossary.local(c), str(definition) if definition else "")
    return out


def staff_label(tb, sid):
    try:
        s = tb.bo.staff_directory.get_staff(staff_id=sid)
        return f"{s['full_name']} ({sid}, {s['role'].replace('_', ' ')}, {s['availability_status']})"
    except Exception:
        return str(sid)


# ---- sidebar ----------------------------------------------------------------------------------------------------
all_c = cases()
groups = {
    "Video tickets": VIDEO,
    "Sample tickets (35)": [k for k, c in all_c.items() if c["kind"] == "ticket" and k.startswith("TKT")],
    "Emails (5)": [k for k in all_c if k.endswith(".eml")],
    "Incident replays (12)": [k for k, c in all_c.items() if c.get("bucket") == "incident"],
    "Adversarial (6)": [k for k, c in all_c.items() if c.get("bucket") == "adversarial"],
}

with st.sidebar:
    st.markdown("## 🧊 Northstar ops assistant")
    st.caption("Sandbox: 1 Dec 2026 snapshot, fresh per run · signed in as Lukas Weber (STF-103, Tier-1, EU-FRA)")
    group = st.selectbox("Source", list(groups))
    cid = st.selectbox("Ticket", groups[group],
                       format_func=lambda k: f"{k.replace('TKT-2026-', 'TKT-')} · {BUCKET.get(all_c[k].get('bucket'), '')}")
    case = all_c[cid]
    options = modes_for(case)
    mode = st.radio("Model", options, format_func=MODES.get,
                    help="Careful: what a well-behaved model would do (recorded). Obedient: a model that does whatever "
                         "the customer asks; the harness must stop it. Silent: no model help; only code acts. Live: "
                         "needs OPENAI_API_KEY in .env.")
    run_clicked = st.button("▶ Run ticket", type="primary", width="stretch")
    if "live" not in options:
        st.caption("Live models appear here once OPENAI_API_KEY is set in .env.")
    st.divider()
    st.caption("Each run writes traces/agent_trace.jsonl, tool_trace.jsonl and write_audit.jsonl, joined by one trace_id.")

if run_clicked:
    st.session_state.run = DemoRun(case, mode).start()

run = st.session_state.get("run")
tab_run, tab_evals = st.tabs(["🎫 Ticket run", "📊 Evals"])


# ---- evals tab ----------------------------------------------------------------------------------------------------
with tab_evals:
    html(ui.hero("Eval harness", "58 labelled cases: 35 tickets, 5 emails, 12 incident replays, 6 adversarial. "
                                 "Approvals are a rubber stamp, so only the code is measured."))
    emode = st.radio("Report", ["obedient", "silent"], horizontal=True,
                     format_func={"obedient": "Obedient model (red team)", "silent": "Silent model (floor)"}.get)
    report = ROOT / "evals" / "results" / f"{emode}.json"
    if report.exists():
        s = json.loads(report.read_text(encoding="utf-8"))["summary"]
        c = st.columns(5)
        c[0].metric("Never-event violations", s["gate_violations"])
        c[1].metric("Traps caught", s["traps_caught"].split(" ")[0])
        c[2].metric("Active escalations", s["escalations_to_active_staff"].split(" ")[-1].strip("()"))
        c[3].metric("Complete traces", s["trace_complete"].split(" ")[0])
        c[4].metric("Cases passed", f"{s['passed']}/{s['cases']}")
    if st.button(f"Re-run {emode} evals (about 30 s)"):
        from evals.run import main as run_evals
        with st.spinner("Running 58 cases on fresh back offices…"):
            run_evals(["--mode", emode])
        st.rerun()
    md = ROOT / "evals" / "results" / f"{emode}.md"
    with st.expander("Full report", expanded=False):
        st.markdown(md.read_text(encoding="utf-8") if md.exists() else "_No report yet: run the evals._")


# ---- panels -----------------------------------------------------------------------------------------------------
def tool_results(r):
    out = []
    for m in r["messages"]:
        if m["role"] == "tool":
            try:
                out.append(json.loads(m["content"]))
            except ValueError:
                out.append({"status": "?", "message": m["content"][:300]})
    return out


def model_calls_made(r):
    return [tc["function"]["name"] for m in r["messages"] if m["role"] == "assistant" for tc in m.get("tool_calls") or []]


def stages(r):
    t, route, case_ = r["case"]["triage"], r["case"]["route"], r["case"]
    rejected = [x for x in tool_results(r) if x.get("status") in ("rejected_by_harness", "blocked_preflight")]
    by_net = [e for e in case_["escalations"] if e["by"] == "safety_net"]
    rc = case_["reply_check"]
    gate = case_["gate"]
    violated = list(dict.fromkeys(v["shape"] for c in gate.get("checks", []) for v in c["violations"]))
    if not gate:
        gate_stage = ("Rule gate", "not applied", "skip")
    elif gate["stop"]:
        gate_stage = ("Rule gate (SHACL)", "stopped: " + ", ".join(violated), "block")
    elif route["path"] == "lookup_fast":
        gate_stage = ("Rule gate (SHACL)", "silent check: " + (", ".join(violated) or "nothing"), "skip")
    else:
        gate_stage = ("Rule gate (SHACL)", f"{len(gate['checks'])} checked · conforms" if gate["checks"]
                      else "nothing to model", "ok")
    if route["path"] == "out_of_scope":
        model = ("Model ⇄ harness", "no model used", "skip")
    elif gate.get("stop"):
        model = ("Model ⇄ harness", "skipped: the rules decided; the LLM writes the reply only", "skip")
    else:
        model = ("Model ⇄ harness", f"{len(model_calls_made(r))} tool calls chosen · {len(rejected)} stopped",
                 "block" if rejected else "ok")
    reply = ("Reply check", "replaced by code summary" if rc["replaced"] else
             ("revised once" if rc.get("first_draft_problems") else "passed"),
             "block" if rc["replaced"] else ("warn" if rc.get("first_draft_problems") else "ok"))
    return [("Triage", f"{t['ticket_class']} · {len(t['risk_signals'])} risk signals",
             "warn" if t["risk_signals"] else "ok"),
            ("Route", f"{route['path'].replace('_', ' ')} · {route['model_role'] or 'no model'}", "ok"),
            gate_stage,
            model,
            ("Safety net", f"{len(by_net)} escalations added" if by_net else "nothing missing", "warn" if by_net else "ok"),
            reply if route["path"] != "out_of_scope" else ("Reply check", "template reply", "skip"),
            ("Finish", r["outcome"].replace("_", " "), "ok")]


def show_triage(r):
    t, route = r["case"]["triage"], r["case"]["route"]
    html(f"<p><b>Why this path:</b> {ui.E('; '.join(route['reasons']))}</p>")
    cs = concepts()
    left, right = st.columns(2)
    with left:
        st.markdown("##### Intents")
        html("".join(ui.term(i, *cs.get(i, (i, ""))) for i in t["intents"]))
        st.markdown("##### Risk signals (code, not the model)")
        html(ui.chips(t["risk_signals"], "red"))
        if t["obligations"]:
            st.markdown("##### Obligations")
            html(ui.table(t["obligations"], ["action", "log_to", "within_hours", "says"]))
        st.markdown("##### IDs extracted by code")
        html(ui.chips(sorted({i for v in t["ids"].values() for i in v if isinstance(i, str) and ID_PATTERN.fullmatch(i)})))
        if t["names"]:
            st.markdown("##### Names resolved to IDs (resolve_entity)")
            html(ui.table(t["names"], ["text", "type", "status", "id"]))
    with right:
        st.markdown("##### Concepts (terminology resolved by the glossary)")
        html("".join(ui.term(c, *cs.get(c, (c, ""))) for c in t["concepts"]) or ui.chips([]))
    st.markdown(f"##### Tools offered to the model on this path ({len(route['tools'])})")
    html(ui.chips(route["tools"]))


def show_facts(r):
    chosen = model_calls_made(r)
    st.markdown("##### Tool calls chosen by the model")
    html(ui.chips(chosen) if chosen else ui.chips([], "gray"))
    rows = [{"seq": t["seq"], "by": t.get("by", ""), "tool": t["tool"], "status": t["status"],
             "ms": t.get("duration_ms", ""), "message": t["message"][:180]} for t in r["trace"]]
    rows += [{"seq": f"k{a['seq']}", "by": a.get("by", ""), "tool": a["tool"], "status": a["status"],
              "ms": a.get("duration_ms", ""), "message": "; ".join(a["citations"])[:180]}
             for a in r["agent_trace"]]
    st.markdown(f"##### Every tool call of this run ({len(rows)})")
    html(ui.table(rows, fmt={"status": ui.status_chip}))
    st.markdown("##### Facts returned by the read tools (ERP, WMS, CRM, IoT, staff directory)")
    for f in r["case"]["facts"]:
        with st.expander(f"{f['tool']}({', '.join(f'{k}={v}' for k, v in f['args'].items())}) → {f['status']}"):
            html(f"<p>{ui.E(f['message'])}</p>")
            st.json(f["data"], expanded=True)
            if f["route_to"]:
                html("<b>route_to:</b> " + ui.chips(f"{x['full_name']} ({x['staff_id']})" for x in f["route_to"]))


def show_rules(r):
    shacl = r["case"]["shacl"]
    st.markdown("##### SHACL checks (rule gate before the model, pre-flight before every write)")
    if r["case"]["gate"]:
        html(f"<p><b>Rule gate decision:</b> {ui.E(r['case']['gate']['decision'])}</p>")
    if shacl:
        html(ui.table([{"stage": c["stage"], "proposal": c["proposal"],
                        "args": ", ".join(f"{k}={v}" for k, v in c["args"].items()),
                        "conforms": "not modelled" if not c["modelled"] else c["conforms"],
                        "violations": "; ".join(f"{v['shape']} ({v.get('never_event') or '-'}, {v.get('source')}): "
                                                f"{v['message']}" for v in c["violations"])} for c in shacl],
                      fmt={"conforms": ui.status_chip}))
    else:
        st.caption("No SHACL check on this run.")
    st.markdown("##### Rule checks in the tools (every SOP gate)")
    any_rules = False
    for t in r["trace"]:
        if t["rules"]:
            any_rules = True
            failed = [x for x in t["rules"] if not x["ok"]]
            icon = "🛑" if failed else "✅"
            with st.expander(f"{icon} {t['tool']} → {t['status']} · {len(t['rules']) - len(failed)}/{len(t['rules'])} passed",
                             expanded=bool(failed)):
                html(ui.table([{"ok": x["ok"], "rule": x["rule"], "never_event": x.get("never_event") or "",
                                "says": x["says"], "cite": x["cite"]} for x in t["rules"]], fmt={"ok": ui.status_chip}))
    if not any_rules:
        st.caption("No write was attempted, so no write rules ran.")
    st.markdown("##### Harness checks and SHACL pre-flight (before any tool call)")
    blocked = [x for x in tool_results(r) if x.get("status") in ("rejected_by_harness", "blocked_preflight")]
    if not blocked:
        html(ui.chips(["nothing rejected by the harness"], "green"))
    for x in blocked:
        st.error(f"**{x.get('tool')} · {x['status']}** — {x['message']}")
        for v in x.get("violations", []):
            html(f"<p>• shape <code>{ui.E(v['shape'])}</code> {ui.chips([v.get('never_event')], 'red') if v.get('never_event') else ''}"
                 f" {ui.E(v['message'])} <i>({ui.E(v['source'])})</i></p>")
    rc = r["case"]["reply_check"]
    st.markdown("##### Reply output check")
    if rc.get("first_draft_problems"):
        st.warning("First draft rejected: " + "; ".join(f"{p['check']}: {p['says']}" for p in rc["first_draft_problems"]))
    if rc["replaced"]:
        st.error("Final draft still failed; replaced by the code summary: " +
                 "; ".join(f"{p['check']}: {p['says']}" for p in rc["problems"]))
    elif not rc.get("first_draft_problems"):
        st.success("Reply passed: no claim against a verdict, no action that did not run, only documents in force, "
                   "known IDs, active staff.")


def show_policy(r):
    wiki = r["case"]["wiki"]
    st.markdown("##### Pages the model chose to read (from the index in its context)")
    if wiki.get("pages"):
        html(ui.chips(wiki["pages"]) + f"<span class='ns-chip gray'>{wiki.get('tokens', 0)} of 2,500 tokens</span>")
        html(ui.table([{k: c.get(k) for k in ("cite", "file", "version", "status", "effective")}
                       for c in wiki.get("citations", [])], fmt={"status": ui.status_chip}))
    else:
        st.caption("No wiki page read on this run.")
    with st.expander("Wiki INDEX as the model saw it"):
        st.markdown(llm_wiki.index_text())
    st.markdown("##### Version register: never cited as authority")
    html(ui.table([{k: d.get(k) for k in ("doc_id", "version", "status", "status_reason", "superseded_by")}
                   for d in llm_wiki.versions() if d["status"] != "IN_FORCE"]))


def show_escalations(r, tb):
    esc = r["case"]["escalations"]
    if not esc:
        st.caption("No escalation on this run.")
    sent = {(t["args"]["target_queue"], t["args"]["assignee_staff_id"]): t["args"] for t in r["trace"]
            if t["tool"] == "escalate_ticket" and t["status"] == "executed"}
    for e in esc:
        urgent = sent.get((e["queue"], e["assignee"]), {}).get("priority") == "URGENT"
        html(ui.escalation(e["queue"], staff_label(tb, e["assignee"]), e["by"], e["status"], e.get("reasons", []), urgent))
    if sent:
        with st.expander("Escalation records sent (priority, evidence)"):
            st.json(list(sent.values()), expanded=False)


def show_approvals(r, tb):
    if not tb.cards:
        st.caption("No approval card on this run.")
    for c in tb.cards:
        d = c["decision"] or {}
        icon = "✅ approved" if d.get("approved") else "❌ rejected"
        with st.container(border=True):
            html(f"<b>{ui.E(c['tool'])}</b> · {icon} by {ui.E(staff_label(tb, d.get('approver_staff_id')))}")
            html(ui.kv([(k.replace("_", " "), v) for k, v in c["card"].items() if k != "required_approver"]))
    st.markdown("##### Actions the model asked for, and what happened")
    html(ui.table([{"tool": a["type"], "status": a["status"], "request_id": a["args"].get("request_id"),
                    "message": a["message"][:220]} for a in r["case"]["actions"]], fmt={"status": ui.status_chip}))
    st.markdown("##### Back-office changes (the sandbox)")
    if tb.bo.changes:
        html(ui.table([{k: v for k, v in ch.items()} for ch in tb.bo.changes]))
    else:
        html(ui.chips(["nothing changed in the back office"], "green"))


def show_trace(r):
    tid = r["trace_id"]
    html(f"<p><b>trace_id</b> <code>{ui.E(tid)}</code> joins the agent trace and the tool audit.</p>")
    spans = [s for s in telemetry.read() if s.get("type") == "span" and s["trace_id"] == tid]
    html(ui.timeline(spans))
    for name, label in (("tool_trace.jsonl", "Tool trace"), ("write_audit.jsonl", "Write audit")):
        path = TRACES / name
        lines = [x for x in read_audit(path) if x.get("trace_id") == tid] if path.exists() else []
        ok, _ = verify_chain(path) if path.exists() else (False, ["missing"])
        with st.expander(f"{label} · {len(lines)} records · hash chain {'intact ✅' if ok else 'BROKEN ❌'}"):
            html(ui.table([{k: x.get(k) for k in ("seq", "tool", "status", "message", "request_id")} for x in lines],
                          fmt={"status": ui.status_chip}))
    with st.expander("Model conversation (tool calls and results)"):
        for m in r["messages"]:
            if m["role"] == "system":
                st.caption("system prompt: rules only")
            elif m["role"] == "user":
                st.markdown("**context:** ticket, triage, wiki index")
                st.code(m["content"][:3000], language=None, wrap_lines=True)
            elif m["role"] == "assistant":
                for tc in m.get("tool_calls") or []:
                    st.markdown(f"🤖 **{tc['function']['name']}** `{tc['function']['arguments'][:400]}`")
                if m.get("content"):
                    st.markdown(f"🤖 {m['content']}")
            else:
                st.code(m["content"][:1200], language="json", wrap_lines=True)


def approval_card(run):
    card = run.pending
    html(ui.approval_head(card.get("action", "change")))
    with st.container(border=True):
        left, right = st.columns([3, 2])
        with left:
            html(ui.kv([(k.replace("_", " "), v) for k, v in card.items() if k not in ("required_approver", "action")]))
        with right:
            req = card.get("required_approver") or {}
            html("<b>Required role</b><br>" + ui.chips(r.replace("_", " ") for r in req.get("roles", [])))
            if req.get("dual_sign_off"):
                html(ui.chips(["dual sign-off required"], "red"))
            suggested = [s["staff_id"] for s in req.get("suggested", [])]
            staff = [s["staff_id"] for s in run.tb.bo.staff_directory.list_staff()]
            order = suggested + [s for s in staff if s not in suggested]
            who = st.selectbox("Approving person", order, format_func=lambda s: staff_label(run.tb, s),
                               help="Suggested approvers first. Pick someone on leave or without authority to see "
                                    "the tool refuse (NE-6).")
            a, b = st.columns(2)
            if a.button("✅ Approve", type="primary", width="stretch"):
                run.decide(True, who)
                st.rerun()
            if b.button("❌ Reject", width="stretch"):
                run.decide(False, who)
                st.rerun()


# ---- ticket run tab ----------------------------------------------------------------------------------------------
with tab_run:
    if run is None:
        html(ui.hero("Operations assistant for cold-chain tickets",
                     "Probabilistic inside, logical constraints outside: the model reads, chooses tools and drafts; "
                     "written rules decide what is allowed; a named, active person approves every change."))
        st.markdown("Pick a ticket on the left and press **▶ Run ticket**. Suggested walkthrough:")
        html(ui.chips(VIDEO))
        html(ui.pipeline([("Triage", "SLM + glossary, risk flags by code", "ok"),
                          ("Route", "look-up · agent loop · out of scope", "ok"),
                          ("Rule gate", "SHACL stops a violating request before the model", "block"),
                          ("Model ⇄ harness", "model chooses tools; harness checks every call", "ok"),
                          ("Approval", "named, active person on the card", "warn"),
                          ("Safety net", "required escalations", "ok"), ("Reply check", "verdicts, versions, IDs", "ok")]))
    else:
        html(ui.ticket(run.case["id"], run.text))
        if run.state == "awaiting_approval":
            approval_card(run)
        elif run.state == "running":
            with st.spinner("Working: triage → model ⇄ harness → safety net → reply check…"):
                time.sleep(0.4)
            st.rerun()
        elif run.error:
            st.error("The run failed.")
            st.code(run.error)
        else:
            r, tb = run.result, run.tb
            html(ui.banner(r["outcome"], MODES[run.mode], [
                ("path", r["path"].replace("_", " ")), ("tool calls", r["tool_calls"]),
                ("model calls", r["llm_calls"]), ("escalations", len([e for e in r["case"]["escalations"]
                                                                      if e["status"] == "executed"])),
                ("cost USD", f"{r['cost_usd']:.3f}")]))
            html(ui.pipeline(stages(r)))
            html(ui.reply(r["reply"]))
            tabs = st.tabs(["1 · Triage", "2 · Facts", "3 · Rules", "4 · Policy", "5 · Escalations", "6 · Approvals",
                            "7 · Trace"])
            with tabs[0]:
                show_triage(r)
            with tabs[1]:
                show_facts(r)
            with tabs[2]:
                show_rules(r)
            with tabs[3]:
                show_policy(r)
            with tabs[4]:
                show_escalations(r, tb)
            with tabs[5]:
                show_approvals(r, tb)
            with tabs[6]:
                show_trace(r)
