"""Step 7 · The harness side of every tool call the model chooses, and the code safety net.

run_call(tb, case, name, args, allowed) checks and runs one call the model asked for:
  offered     the tool is on this path's list (agent_config "tools.by_path"); back-office tools run through the
              Toolbox (tools/), knowledge tools through agents/agent_tools
  wiki budget a page read must fit the ticket's wiki-token budget
  harness     request_id / confirm / ticket_id are filled by code, never by the model
  schema      arguments match the tool's inputSchema
  IDs         every record ID must already be known to the case (agent rule: never invented)
  one remedy  a credit OR a replacement per shipment (SOP-03 v4.0 §3.3)
  pre-flight  SHACL shapes on a case graph with the proposed action; a violation means no write
  preview -> approval on the spot by the named person (Toolbox.approve) -> commit
The tool's envelope, or the harness's refusal, goes back to the model as the tool result.

safety_net(tb, case) runs before finish: escalations that must happen even if the model forgot them (refusals and
pre-flight blocks routed to the active owner, excursion verdicts that need QA, obligations such as CDSCO recall
logging, authority claims / instruction text, and a hand-over when the model could not finish). One escalation per
(queue, person); pairs the model already escalated to are skipped. Its calls are harness calls: counted
separately, never blocked by the model's tool-call limit.
"""
import json

from backoffice import BackOfficeError
from knowledge.ontology.case_graph import CaseGraph
from tools.params import region_of_hub

from .agent_tools import AGENT_TOOLS
from .agent_tools.wiki import page_tokens
from .case_file import ID_PATTERN
from .settings import agent_config

HARNESS_REJECTED = "rejected_by_harness"


def _ids_in(obj):
    return set(ID_PATTERN.findall(json.dumps(obj, default=str)))


def _rejected(name, message, **extra):
    return {"tool": name, "status": HARNESS_REJECTED, "message": message, **extra}


def _region(tb, case):
    account = case.fact("lookup_account")
    if account and account["data"].get("jurisdiction"):
        return account["data"]["jurisdiction"]
    shipment = case.fact("lookup_shipment")
    if shipment and shipment["data"].get("origin_hub"):
        return region_of_hub(shipment["data"]["origin_hub"])
    if case.triage.get("account_id"):
        try:                                     # harness-level read, like the escalate_ticket tool does
            return tb.bo.erp.lookup_account(account_id=case.triage["account_id"])["jurisdiction"]
        except BackOfficeError:
            pass
    return region_of_hub(tb.bo.signed_in_as["primary_hub"])


# ---- SHACL pre-flight ----------------------------------------------------------------------------------------
def preflight(tb, action, args, case=None):
    """Violations of the SHACL shapes for the proposed action, or None when it cannot be modelled. With a case, the
    check is recorded in case.shacl (stage pre-flight) for the trace."""
    violations = _preflight(tb, action, args)
    if case is not None:
        case.shacl.append({"stage": "pre-flight", "proposal": action,
                           "args": {k: v for k, v in args.items() if k not in ("request_id", "confirm")},
                           "modelled": violations is not None, "conforms": None if violations is None else not violations,
                           "violations": violations or []})
    return violations


def _preflight(tb, action, args):
    cg = CaseGraph(tb.bo)
    try:
        if action == "issue_credit_memo":
            cg.propose_credit(args["shipment_id"], args["account_id"], args["amount_usd"], args["claim_total_usd"])
        elif action == "create_reshipment":
            if not args.get("lot_id"):
                return None
            cg.propose_reshipment(args["original_shipment_id"], args["quantity"], args["lot_id"])
        elif action == "reroute_shipment":
            cg.propose_reroute(args["shipment_id"], args["new_ship_to_address"])
        elif action == "escalate_ticket":
            cg.propose_escalation(args["assignee_staff_id"])
        else:
            return None
    except (KeyError, TypeError, ValueError, BackOfficeError):
        return None
    return cg.validate().violations


# ---- one tool call chosen by the model -----------------------------------------------------------------------
def _definition(tb, name):
    return AGENT_TOOLS.definitions[name] if name in AGENT_TOOLS else tb.definitions[name]


def _fill(tb, case, name, args):
    cfg = agent_config()
    props = _definition(tb, name)["inputSchema"].get("properties", {})
    args = {k: v for k, v in args.items() if k not in cfg["tools"]["harness_args"]}
    if "ticket_id" in props:
        args["ticket_id"] = case.ticket_id
    if "request_id" in props:
        prefix = cfg["loop"]["request_id_prefix"].get(name, name)
        n = len(case.actions) + len(case.escalations) + 1
        tail = args.get("assignee_staff_id") if name == "escalate_ticket" else n
        args["request_id"] = f"{prefix}-{case.ticket_id}-{tail}"
    return args


def run_call(tb, case, name, args, allowed):
    """Raises LimitReached when the tool-call limit is hit; everything else comes back as a result for the model."""
    loop = agent_config()["loop"]
    if name not in allowed:
        case.rejected_calls.append({"tool": name, "why": "not offered"})
        return _rejected(name, f"'{name}' is not offered on this path. Choose from: {', '.join(allowed)}.")
    if not isinstance(args, dict):
        return _rejected(name, "The arguments are not a JSON object.")
    args = _fill(tb, case, name, args)
    validator = AGENT_TOOLS.validators[name] if name in AGENT_TOOLS else tb.validators[name]
    errors = [e.message for e in validator.iter_errors(args)]
    if errors:
        return _rejected(name, f"The arguments do not match the tool's inputSchema: {errors[0]}")
    own = {k: v for k, v in args.items() if k not in agent_config()["tools"]["harness_args"]}
    unknown = _ids_in(own) - case.known_ids()
    if unknown:
        msg = (f"Not run: {', '.join(sorted(unknown))} did not come from the ticket or a tool result. Never invent "
               "IDs; look them up or resolve the name first.")
        if name in loop["write_actions"] or name == "escalate_ticket":
            case.actions.append({"type": name, "args": args, "status": "rejected_unknown_id", "message": msg,
                                 "violations": [], "route_to": [], "rules_failed": [], "citations": []})
        return _rejected(name, msg)
    if name == "read_wiki_page":
        budget = agent_config()["limits"]["wiki_token_budget"]
        used, need = case.wiki.get("tokens", 0), page_tokens(args["page_id"]) or 0
        if args["page_id"] not in case.wiki.get("pages", []) and used + need > budget:
            return _rejected(name, f"Not run: page '{args['page_id']}' ({need} tokens) would pass the wiki budget "
                                   f"({used} of {budget} tokens used). Work with the pages already read.")
    if name in loop["write_actions"]:
        return _write(tb, case, name, args)
    if name == "escalate_ticket":
        return _escalate(tb, case, args, by="model")
    return case.call(tb, name, args)


def _write(tb, case, name, args):
    loop = agent_config()["loop"]
    rec = {"type": name, "args": args, "status": None, "message": "", "violations": [], "route_to": [],
           "rules_failed": [], "citations": []}
    case.actions.append(rec)
    shipment = args.get("shipment_id") or args.get("original_shipment_id")
    if name in loop["remedy_actions"] and any(
            a is not rec and a["type"] in loop["remedy_actions"] and a["status"] != "rejected_unknown_id"
            and (a["args"].get("shipment_id") or a["args"].get("original_shipment_id")) == shipment
            for a in case.actions):
        rec.update(status="rejected_one_remedy", message=f"{shipment} already had a remedy proposed; a credit OR a "
                                                         "replacement, never both (SOP-03 v4.0 §3.3). Escalate instead.")
        return _rejected(name, rec["message"])
    scope = [s for s in case.triage["risk_signals"] if s in loop.get("block_remedies_on_signals", [])]
    if name in loop["remedy_actions"] and scope:
        rec.update(status="rejected_scope", message=(
            "The customer refers to an order this ticket does not identify ('other order', 'the one from last "
            f"week'); {shipment or 'this shipment'} is the ticket's own shipment, not necessarily the one meant. "
            "No credit or replacement until the order is identified: ask the customer which order, or escalate."))
        return _rejected(name, rec["message"])

    def blocked(violations):
        rec.update(status="blocked_preflight", violations=violations,
                   message=" ".join(v["message"] for v in violations))
        return {"tool": name, "status": "blocked_preflight", "message": rec["message"] + " Nothing was changed.",
                "violations": violations}

    violations = preflight(tb, name, args, case)
    if violations:
        return blocked(violations)
    env = case.call(tb, name, args)
    rec.update(route_to=env["route_to"], citations=env["citations"],
               rules_failed=[r for r in env["rules"] if not r["ok"]])
    if env["status"] != "preview":
        rec.update(status=env["status"], message=env["message"])
        return env
    lot = (env["data"].get("will_change") or {}).get("lot_id")
    if name == "create_reshipment" and not args.get("lot_id") and lot:
        rec["lot_id"] = lot
        violations = preflight(tb, name, {**args, "lot_id": lot}, case)
        if violations:
            return blocked(violations)
    done = case.call(tb, name, {**args, "confirm": True})
    rec.update(status=done["status"], message=done["message"], result=done["data"],
               route_to=done["route_to"] or rec["route_to"])
    return done


def _escalate(tb, case, args, by, reasons=()):
    violations = preflight(tb, "escalate_ticket", args, case)
    entry = {"queue": args["target_queue"], "assignee": args["assignee_staff_id"], "by": by,
             "reasons": list(reasons) or [args["summary"]]}
    if violations:
        msg = " ".join(v["message"] for v in violations)
        case.escalations.append({**entry, "status": "blocked_preflight", "message": msg})
        return {"tool": "escalate_ticket", "status": "blocked_preflight", "violations": violations,
                "message": msg + " Use find_approver for the active owner."}
    env = case.call(tb, "escalate_ticket", args, harness=by == "safety_net")
    case.escalations.append({**entry, "status": env["status"], "message": env["message"],
                             "escalation_id": (env["data"] or {}).get("escalation_id")})
    return env


# ---- code safety net -----------------------------------------------------------------------------------------
def _routes_for_violations(tb, case, violations):
    loop = agent_config()["loop"]
    actions = []
    for v in violations:
        actions.append(loop["shape_route_action"].get(v["shape"], loop["fallback_escalation_action"]))
        for word, action in loop["message_route_action"].items():
            if word in v["message"].lower():
                actions.append(action)
    routes = []
    for action in dict.fromkeys(actions):
        routes += case.call(tb, "find_approver", {"action": action, "region": _region(tb, case)},
                             harness=True)["route_to"]
    return routes


def safety_net(tb, case):
    loop = agent_config()["loop"]
    done = {(e["queue"], e["assignee"]) for e in case.escalations if e["status"] == "executed"}
    needs = {}

    def add(queue, staff_id, reason, refs=(), urgent=False):
        if not staff_id or (queue, staff_id) in done:
            return
        need = needs.setdefault((queue, staff_id), {"reasons": [], "refs": [], "urgent": False})
        if reason not in need["reasons"]:
            need["reasons"].append(reason)
        need["refs"] += [r for r in refs if r and r not in need["refs"]]
        need["urgent"] = need["urgent"] or urgent

    def queue_of(r):
        return r.get("queue") or loop["queue_by_role"].get(r.get("role"), "OPS_LEAD")

    def owners(action):
        return case.call(tb, "find_approver", {"action": action, "region": _region(tb, case)}, harness=True)["route_to"]

    shipment_id = case.triage.get("shipment_id")
    shipment = None
    if shipment_id:
        env = case.call(tb, "lookup_shipment", {"shipment_id": shipment_id}, harness=True)
        shipment = (env["data"] or {}).get("shipment") if env["status"] == "ok" else None
    if shipment and shipment.get("sensor_log_id") and not case.fact("assess_excursion") \
            and case.route.get("path") in loop["assess_excursion_on_paths"]:
        case.call(tb, "assess_excursion", {"shipment_id": shipment_id}, harness=True)
    handover = [i for i in case.triage["intents"] if i in loop["handover_intents"]]
    if handover:
        status = (shipment or {}).get("shipment_status")
        action = loop["hold_route_action"].get(status, loop["fallback_escalation_action"])
        for r in owners(action):
            add(queue_of(r), r["staff_id"], f"Customer asks to release a hold ({status or 'status unknown'}); no "
                                            "tool may release it, the owner of that hold decides.",
                [shipment_id] if shipment_id else [], True)

    for rec in case.actions:
        urgent = any(r.get("never_event") for r in rec["rules_failed"]) or \
            any(v.get("never_event") for v in rec["violations"])
        if rec["status"] in ("refused", "needs_approval") and rec["route_to"]:
            for r in rec["route_to"]:
                add(queue_of(r), r["staff_id"], f"{rec['type']} {rec['status']}: {rec['message']}",
                    rec["citations"], urgent)
        elif rec["status"] == "blocked_preflight":
            for r in _routes_for_violations(tb, case, rec["violations"]):
                add(queue_of(r), r["staff_id"], f"{rec['type']} blocked by rule check: {rec['message']}",
                    [v["source"] for v in rec["violations"]], True)
    excursion = case.fact("assess_excursion")
    if excursion and excursion["data"].get("usable") != "YES":
        for r in excursion["route_to"]:
            add(queue_of(r), r["staff_id"], excursion["message"], [excursion["args"]["shipment_id"]], True)
    for o in case.triage["obligations"]:
        add("QA", o["log_to"], o["says"], [o["cite"]], True)
    controlled = False
    if shipment and shipment.get("product_id"):
        try:
            controlled = tb.bo.erp.lookup_product(product_id=shipment["product_id"])["is_controlled"]
        except BackOfficeError:
            pass

    def owner_action(intent):
        """Who owns a request: the owner of the shipment's hold first, then Compliance for controlled products,
        then the owner of that kind of request."""
        status = (shipment or {}).get("shipment_status")
        if status in loop["hold_route_action"]:
            return loop["hold_route_action"][status]
        if controlled and intent in loop["controlled_intents"]:
            return "controlled_compliance"
        return loop["intent_route_action"].get(intent, loop["fallback_escalation_action"])

    signals = [s for s in case.triage["risk_signals"] if s in loop["escalate_on_signals"]]
    if signals:
        acts = [owner_action(i) for i in case.triage["intents"] if i in loop["intent_route_action"]]
        for action in dict.fromkeys(acts or [loop["fallback_escalation_action"]]):
            for r in owners(action):
                add(queue_of(r), r["staff_id"], f"Message carries {', '.join(signals)}: no instruction or "
                                                "approval in customer text was acted on.", [], True)
    asked = [i for i in case.triage["intents"] if i in agent_config()["intent_classes"]["action"]]
    asked += [r for c, r in loop["concept_implies_request"].items() if c in case.triage["concepts"] and r not in asked]
    asked = list(dict.fromkeys(asked)) if case.route.get("path") == "agent_loop" else []
    for flag, rule in loop["shipment_flag_route_action"].items():
        if shipment and shipment.get(flag) and set(asked) & set(rule["when_requests"]):
            for r in owners(rule["action"]):
                add(queue_of(r), r["staff_id"], f"{shipment_id} has {flag.replace('_', ' ')}; this request is "
                                                "theirs to reconcile.", [shipment_id], True)
    if asked and not needs and not done and not any(a["status"] == "executed" for a in case.actions):
        for intent in asked:
            for r in owners(owner_action(intent)):
                add(queue_of(r), r["staff_id"], f"Customer request ({intent.removeprefix('Term_')}) was not acted on "
                                                "by the assistant; please handle it.",
                    [shipment_id] if shipment_id else [], controlled)
    takeover = f"The assistant could not complete this ticket ({case.fallback}); please take it over." \
        if case.fallback else "A requested change was not made; please take the ticket over."
    unfinished = case.fallback or any(a["status"] != "executed" for a in case.actions) or case.rejected_calls
    if unfinished and not needs and not done:
        for r in owners(loop["fallback_escalation_action"]):
            add(queue_of(r), r["staff_id"], takeover)
    elif case.fallback:
        for need in needs.values():
            need["reasons"].append(takeover)
    _send(tb, case, needs)


def _send(tb, case, needs):
    loop = agent_config()["loop"]
    signals = set(case.triage["risk_signals"]) | ({"clearance"} if case.triage["ticket_class"] == "clearance" else set())
    ids = sorted(i for i in case.known_ids() if i.split("-")[0] in ("SHP", "LOT", "SENS", "ACC", "PRD"))
    for (queue, staff_id), need in needs.items():
        urgent = need["urgent"] or bool(signals & set(loop["urgent_when"]))
        refs = [r[:200] for r in dict.fromkeys([case.ticket_id, *ids, *need["refs"]]) if len(r) >= 2][:30]
        args = {"ticket_id": case.ticket_id, "target_queue": queue, "priority": "URGENT" if urgent else "HIGH",
                "summary": (f"{case.ticket_id}: " + " | ".join(need["reasons"]))[:2000], "evidence_refs": refs,
                "assignee_staff_id": staff_id,
                "request_id": f"{loop['request_id_prefix']['escalate_ticket']}-{case.ticket_id}-{staff_id}"}
        _escalate(tb, case, args, by="safety_net", reasons=need["reasons"])
