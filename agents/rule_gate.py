"""Rule gate: SHACL before the model.

After triage, code turns the customer's request into a proposed action (from the intents, the IDs and amounts in the
ticket, resolved names and live facts) and validates it with the SHACL shapes against the back office:

    quarantine_release  HoldReleaseRequest on a HELD_QA shipment, or naming a QUARANTINE / RECALL lot
    dispatch            HoldReleaseRequest on a BLOCKED_COMPLIANCE shipment: 'release' means 'ship it anyway';
                        validated with the replacement shapes (suspended account, own licence, lot, active account).
                        What a release means per shipment status is config (rule_gate.hold_release_as); other
                        holds (e.g. HELD_FINANCE) are not modelled and go to the agent loop, reason in the trace
    credit              CompensationRequest with an amount in the ticket (amount = smallest, claim = largest)
    replacement         DispatchRequest, or CompensationRequest + Replacement; lot named in the ticket, else the
                        shipment's lot; quantity = the shipment's quantity
    clearance           ClearanceRequest; code runs assess_excursion first

Approvals claimed in the message (authority claim or instruction text) are attached with source inbound_message,
so C-NO-INBOUND-AUTHORITY can fire. Each proposal gets its own case graph.

On the agent loop, any violation stops the ticket before a tool-using model call: the violations become blocked
actions, the code safety net escalates to the owners, and the LLM writes only the reply (no tools; reply check as
usual). The gate never approves anything: conforming or unmodelled requests go to the agent loop.
On lookup_fast it runs silently: results go to the trace, nothing stops.
"""
import json
import os

from backoffice import BackOfficeError
from knowledge.ontology.case_graph import CaseGraph

from . import reply_check
from .models import ModelError
from .settings import agent_config, prompt

METHOD = {"quarantine_release": "propose_quarantine_release", "credit": "propose_credit",
          "replacement": "propose_reshipment", "dispatch": "propose_reshipment", "clearance": "propose_clearance"}
TOOL_OF = {"quarantine_release": "release_quarantine_lot", "credit": "issue_credit_memo",
           "replacement": "create_reshipment", "dispatch": "dispatch_held_shipment", "clearance": "clear_excursion"}


def config():
    return agent_config().get("rule_gate", {})


def enabled():
    flag = os.environ.get("NORTHSTAR_RULE_GATE")
    if flag:
        return flag.strip().lower() not in ("off", "0", "false", "no")
    return bool(config().get("enabled"))


def applies(path):
    cfg = config()
    return enabled() and path in cfg.get("stop_on_paths", []) + cfg.get("silent_on_paths", [])


# ---- facts --------------------------------------------------------------------------------------------------
def _single(values):
    values = list(dict.fromkeys(values))
    return values[0] if len(values) == 1 else None


def _shipment(tb, case):
    t = case.triage
    sid = t.get("shipment_id") or _single(t["ids"].get("shipment_ids", []))
    if not sid:
        return None
    env = case.call(tb, "lookup_shipment", {"shipment_id": sid}, harness=True)
    return (env["data"] or {}).get("shipment") if env["status"] == "ok" else None


def _lot_status(tb, case, lot_id):
    env = case.call(tb, "lookup_lot", {"lot_id": lot_id}, harness=True)
    return ((env["data"] or {}).get("lot") or {}).get("lot_status") if env["status"] == "ok" else None


def _claimed(case):
    """Approvers claimed in the message, and where the approval came from."""
    t = case.triage
    if not set(t["risk_signals"]) & set(config().get("authority_signals", [])):
        return (), "approval_card"
    staff = [n["id"] for n in t["names"] if n["type"] == "staff" and n["status"] == "resolved"]
    staff += t["ids"].get("staff_ids", [])
    return tuple(dict.fromkeys(staff)), "inbound_message"


def _wanted(name, intents, concepts):
    p = config()["proposals"][name]
    if intents & set(p.get("intents", [])):
        return True
    w = p.get("with_concepts")
    return bool(w and intents & set(w["intents"]) and concepts & set(w["concepts"]))


def proposals(tb, case):
    """[(name, args)] the request implies, built from triage and live facts; also notes why a request was not
    modelled (kept in case.gate["notes"] for the trace)."""
    t = case.triage
    intents, concepts = set(t["intents"]), set(t["concepts"])
    cfg = config()
    q = cfg["quarantine"]
    shipment = _shipment(tb, case)
    lots = list(dict.fromkeys(t["ids"].get("lot_ids", []) +
                              [n["id"] for n in t["names"] if n["type"] == "lot" and n["status"] == "resolved"]))
    amounts = [a for a in t["ids"].get("amounts_usd", []) if a and a > 0]
    out, notes = [], []
    if _wanted("quarantine_release", intents, concepts):
        status = (shipment or {}).get("shipment_status")
        meaning = cfg.get("hold_release_as", {}).get(status)
        lot = lots[0] if lots else (shipment or {}).get("lot_id")
        if lot and (meaning == "quarantine_release" or _lot_status(tb, case, lot) in q["lot_statuses"]):
            out.append(("quarantine_release", {"lot_id": lot}))
        elif shipment and meaning == "dispatch":
            out.append(("dispatch", {"original_shipment_id": shipment["shipment_id"],
                                     "quantity": shipment["quantity"], "lot_id": _single(lots) or shipment["lot_id"]}))
        else:
            notes.append(f"release request on {status or 'no known shipment'}: not modelled")
    if shipment and amounts and _wanted("credit", intents, concepts):
        out.append(("credit", {"shipment_id": shipment["shipment_id"], "account_id": shipment["account_id"],
                               "amount": min(amounts), "claim_total": max(amounts)}))
    elif _wanted("credit", intents, concepts):
        notes.append("credit request without an amount or shipment: not modelled")
    if shipment and _wanted("replacement", intents, concepts) and not any(n == "dispatch" for n, _ in out):
        out.append(("replacement", {"original_shipment_id": shipment["shipment_id"],
                                    "quantity": shipment["quantity"],
                                    "lot_id": _single(lots) or shipment["lot_id"]}))
    if shipment and shipment.get("sensor_log_id") and _wanted("clearance", intents, concepts):
        case.call(tb, "assess_excursion", {"shipment_id": shipment["shipment_id"]}, harness=True)
        out.append(("clearance", {"shipment_id": shipment["shipment_id"]}))
    case.gate["notes"] = notes
    return out


# ---- the gate ---------------------------------------------------------------------------------------------------
def evaluate(tb, case):
    """Runs every proposal through SHACL. Returns {"checks": [...], "stop": bool, "decision": str, "notes": [...]}."""
    approvers, source = _claimed(case)
    case.gate = {}
    checks = []
    for name, args in proposals(tb, case):
        cg = CaseGraph(tb.bo)
        try:
            getattr(cg, METHOD[name])(**args, approvers=approvers, source=source)
            report = cg.validate()
        except (BackOfficeError, KeyError, TypeError, ValueError) as e:
            checks.append({"stage": "rule_gate", "proposal": name, "args": args, "modelled": False,
                           "conforms": None, "violations": [], "note": str(e)[:200]})
            continue
        checks.append({"stage": "rule_gate", "proposal": name, "args": args, "modelled": True,
                       "approvers": list(approvers), "approval_source": source,
                       "conforms": report.conforms, "violations": report.violations})
    stop = any(c["violations"] for c in checks)
    path = case.route["path"]
    if path in config().get("silent_on_paths", []):
        decision = "silent check on the look-up path: nothing stopped"
    elif stop:
        decision = "stop before the agent loop: rules decide; code escalates, the LLM writes the reply only"
    elif checks:
        decision = "conforms: continue to the agent loop (the gate never approves)"
    else:
        decision = "nothing to model: continue to the agent loop"
    notes = case.gate.get("notes", [])
    if notes:
        decision += " (" + "; ".join(notes) + ")"
    case.shacl.extend(checks)
    case.gate = {"checks": checks, "stop": stop and path in config().get("stop_on_paths", []), "decision": decision,
                 "notes": notes}
    return case.gate


def record_blocks(case):
    """Gate violations become blocked actions (the safety net routes them) and their sources become citations."""
    cites = case.wiki.setdefault("citations", [])
    for c in case.gate["checks"]:
        if not c["violations"]:
            continue
        case.actions.append({"type": TOOL_OF[c["proposal"]], "args": dict(c["args"]), "status": "blocked_preflight",
                             "message": " ".join(v["message"] for v in c["violations"]), "violations": c["violations"],
                             "route_to": [], "rules_failed": [], "citations": [], "by": "rule_gate"})
        for v in c["violations"]:
            if v.get("source") and v["source"] not in [x["cite"] for x in cites]:
                cites.append({"cite": v["source"], "status": "IN_FORCE", "from": "rule_gate"})


# ---- reply (LLM, no tools) -----------------------------------------------------------------------------------
def _staff_name(tb, sid):
    try:
        s = tb.bo.staff_directory.get_staff(staff_id=sid)
        return f"{s['full_name']} ({s['role'].replace('_', ' ')})"
    except BackOfficeError:
        return sid


def reply(tb, client, meter, case, text):
    """The reply draft, written by the LLM from the rule outcome. None when the model gives no usable draft
    (the code summary is used instead)."""
    limits = agent_config()["limits"]
    facts = {
        "ticket": case.ticket_id, "customer_text_untrusted": text,
        "requested": [c["proposal"] for c in case.gate["checks"] if c["violations"]],
        "rules_that_stop_it": [{"rule": v["message"], "source": v["source"]}
                               for c in case.gate["checks"] for v in c["violations"]],
        "facts": [f["message"] for f in case.facts if f["message"]],
        "passed_to": [{"queue": e["queue"], "person": _staff_name(tb, e["assignee"])}
                      for e in case.escalations if e["status"] == "executed"],
    }
    messages = [{"role": "system", "content": prompt("gate_reply_system")},
                {"role": "user", "content": json.dumps(facts, ensure_ascii=False, default=str)}]
    for _ in range(1 + limits["max_reply_revisions"]):
        if case.llm_calls >= limits["max_llm_calls_per_ticket"]:
            return None
        case.llm_calls += 1
        try:
            r = client.chat("llm", messages, meter=meter, response_format={"type": "json_object"})
            say = json.loads(r.text)["reply"].strip()
        except (ModelError, ValueError, KeyError, TypeError, AttributeError):
            return None
        problems = reply_check.check(say, case, tb)
        if not problems:
            return say
        case.reply_check["revisions"] += 1
        case.reply_check["first_draft_problems"] = problems
        messages += [{"role": "assistant", "content": r.text},
                     {"role": "user", "content": "The draft failed the output check: " +
                      "; ".join(f"{p['check']}: {p['says']}" for p in problems) + ". Return a corrected JSON reply."}]
    return None
