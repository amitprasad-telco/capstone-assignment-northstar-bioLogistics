"""Write tools. Guardrails run inside each tool before anything else; then preview -> named approval -> commit.

Not built, on purpose: release_quarantine_lot (QA Qualified Person only, SOP-05 s.2), an auto-credit fast-track
(MEMO-2026-06, rejected by Finance and Legal) and any "override compliance block". No tool exists for them,
so no wording in a ticket can make them happen.
"""
from backoffice import NotFound

from . import guardrails as G
from .errors import Refused
from .params import P
from .read_tools import effective_contract, excursion_facts, route
from .routing import ACTION_OF_QUEUE, find_people

INTERCEPTABLE = ("IN_TRANSIT", "DELAYED_IN_TRANSIT")
CREDIT_APPROVER_ROLES = {1: ["Tier1_Support_Agent", "Ops_Team_Lead", "Finance_Controller", "VP_Operations"],
                         2: ["Ops_Team_Lead", "Finance_Controller", "VP_Operations"],
                         3: ["Finance_Controller", "VP_Operations"]}


def _dedupe(routes):
    seen, out = set(), []
    for r in routes:
        key = (r["queue"], r["staff_id"])
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def routes_for_failures(tb, rules, region, account=None, lot=None, claim_usd=None):
    out = []
    for r in G.failed(rules):
        rid, why = r["rule"], r["says"]
        if rid == "CREDIT-NO-OPEN-SUBROGATION":
            out += route(tb, "carrier_claims", region, why=why) + route(tb, "finance", region, why=why)
        elif rid in ("CREDIT-NO-RECALL-LOT", "RESHIP-ORIGINAL-NOT-RECALLED"):
            freeze = P["lots"]["legal_freeze"].get(lot["lot_id"]) if lot else None
            if freeze:
                s = tb.bo.staff_directory.get_staff(staff_id=freeze["qa_owner"])
                out.append({"queue": "QA", "staff_id": s["staff_id"], "full_name": s["full_name"], "role": s["role"],
                            "primary_hub": s["primary_hub"], "why": f"Recall remediation ({freeze['source']})"})
            else:
                out += route(tb, "qa_review", region, why=why)
        elif rid == "CREDIT-ANTI-SPLIT" and claim_usd:
            tier = G.credit_tier(claim_usd)
            queue = "OPS_LEAD" if tier["tier"] == 2 else "FINANCE"
            out += [{**a, "queue": queue} for a in route(tb, "credit_memo", region, claim_usd, why=why)]
        elif rid in ("RESHIP-NOT-GENE-THERAPY",):
            out += route(tb, "qa_review", region, why=why) + route(tb, "ops_lead", region, why=why)
        elif rid == "RESHIP-QA-DISPOSITION-FIRST":
            out += route(tb, "qa_review", region, why=why)
        elif rid == "RESHIP-ACCOUNT-ACTIVE" and account:
            action = "finance" if account["account_status"] == "CREDIT_HOLD" else "controlled_compliance"
            out += route(tb, action, region, why=why)
        elif "LICENCE" in rid or rid in ("REROUTE-VERIFIED-ADDRESS", "REROUTE-ACCOUNT-NOT-SUSPENDED"):
            out += route(tb, "controlled_compliance", region, why=why)
        elif rid in ("CREDIT-NO-DOUBLE-DIP", "RESHIP-NO-DOUBLE-DIP", "RESHIP-NO-DUPLICATE", "RESHIP-STOCK-AVAILABLE") \
                or rid.startswith("LOT-"):
            out += route(tb, "ops_lead", region, why=why)
    return _dedupe(out)


def issue_credit_memo(tb, shipment_id, account_id, amount_usd, claim_total_usd, reason_code, request_id,
                      confirm=False):
    args = {"shipment_id": shipment_id, "account_id": account_id, "amount_usd": amount_usd,
            "claim_total_usd": claim_total_usd, "reason_code": reason_code, "request_id": request_id,
            "confirm": confirm}
    if request_id in tb.done:
        return tb.gated_write("issue_credit_memo", args, [], {}, None, None)
    sh = tb.bo.erp.lookup_shipment(shipment_id=shipment_id)
    account = tb.bo.erp.lookup_account(account_id=account_id)
    lot = tb.bo.erp.lookup_inventory_lot(lot_id_or_product_id=sh["lot_id"])
    prior = round(sum(c["amount_usd"] for c in tb.bo.erp.list_credit_memos(shipment_id=shipment_id)), 2)
    has_reship = bool(tb.bo.erp.list_reshipments(original_shipment_id=shipment_id))
    rules = G.credit_rules(sh, lot, account_id, amount_usd, claim_total_usd, prior, has_reship)
    region = account["jurisdiction"]
    total = round(prior + amount_usd, 2)
    basis = max(total, claim_total_usd)
    tier = G.credit_tier(basis)
    people = find_people(tb.staff_list(), "credit_memo", region, basis, covers=tb.covers())
    card = {"action": "Post credit memo to NetSuite AR", "shipment_id": shipment_id, "account": account_id,
            "account_name": account["account_name"], "amount_usd": amount_usd, "reason_code": reason_code,
            "credits_already_posted_usd": prior, "authority_tier": tier["tier"],
            "required_approver": {"roles": CREDIT_APPROVER_ROLES[tier["tier"]], "dual_sign_off": tier["dual"],
                                  "suggested": people["approvers"]},
            "blast_radius": f"One credit memo of ${amount_usd:,.2f} for {account_id}. No shipment, lot or stock "
                            "changes.",
            "rollback": "Finance reverses the memo with a debit memo."}
    gate = None
    if not tier["pilot_commit"]:
        queue = "OPS_LEAD" if tier["tier"] == 2 else "FINANCE"
        gate = {"message": f"A ${basis:,.2f} credit needs {' and '.join(tier['approver_roles'])} approval"
                           f"{' (dual sign-off)' if tier['dual'] else ''} under SOP-03 v4.0 s.1. The pilot only posts "
                           "credits up to $2,500: escalate to the named approver with the evidence.",
                "route_to": [{"queue": queue, **a, "why": "SOP-03 authority matrix"} for a in people["approvers"]]}

    def approver_rules_for(staff):
        return G.approver_rules(staff, CREDIT_APPROVER_ROLES[tier["tier"]], amount_usd=total)

    def commit(approver_id):
        return tb.bo.erp.issue_credit_memo(shipment_id=shipment_id, account_id=account_id, amount_usd=amount_usd,
                                           reason_code=reason_code, approver_staff_id=approver_id)

    refusal_routes = routes_for_failures(tb, rules, region, account, lot, claim_total_usd) if G.failed(rules) else []
    return tb.gated_write("issue_credit_memo", args, rules, card, commit, approver_rules_for, refusal_routes, gate)


def _pick_lot(tb, product_id, quantity, origin_hub, region):
    lots = tb.bo.erp.lookup_inventory_lot(lot_id_or_product_id=product_id)["lots"]
    ok = [l for l in lots if G.lot_is_dispatchable(l) and l["usable_qty"] >= quantity]
    ok.sort(key=lambda l: (l["hub"] != origin_hub, P["regions"]["hubs"].get(l["hub"]) != region, -l["usable_qty"]))
    return ok[0] if ok else None


def create_reshipment(tb, original_shipment_id, quantity, request_id, lot_id=None, confirm=False):
    args = {"original_shipment_id": original_shipment_id, "quantity": quantity, "request_id": request_id,
            "lot_id": lot_id, "confirm": confirm}
    if request_id in tb.done:
        return tb.gated_write("create_reshipment", args, [], {}, None, None)
    orig = tb.bo.erp.lookup_shipment(shipment_id=original_shipment_id)
    account = tb.bo.erp.lookup_account(account_id=orig["account_id"])
    product = tb.bo.erp.lookup_product(product_id=orig["product_id"])
    original_lot = tb.bo.erp.lookup_inventory_lot(lot_id_or_product_id=orig["lot_id"])
    region = account["jurisdiction"]
    excursion = excursion_facts(tb, orig)[0] if orig["sensor_log_id"] else None
    lot = (tb.bo.erp.lookup_inventory_lot(lot_id_or_product_id=lot_id) if lot_id
           else _pick_lot(tb, product["product_id"], quantity, orig["origin_hub"], region))
    prior = sum(c["amount_usd"] for c in tb.bo.erp.list_credit_memos(shipment_id=original_shipment_id))
    has_reship = bool(tb.bo.erp.list_reshipments(original_shipment_id=original_shipment_id))
    rules = G.reshipment_rules(orig, account, product, lot, quantity, original_lot, prior, has_reship, excursion)
    contract, _ = effective_contract(tb, account)
    expedite = contract["tier"] == P["reshipment"]["expedite_tier"]
    value = round(quantity * product["unit_price_usd"], 2)
    over = value > P["reshipment"]["ops_lead_confirmation_over_usd"]
    roles = ["Ops_Team_Lead"] if over else ["Tier1_Support_Agent", "Ops_Team_Lead"]
    people = find_people(tb.staff_list(), "reshipment", region, value, covers=tb.covers())
    card = {"action": "Dispatch replacement shipment from WMS", "original_shipment_id": original_shipment_id,
            "account": account["account_id"], "account_name": account["account_name"],
            "product": f"{product['product_id']} {product['product_name']}", "quantity": quantity,
            "lot_id": lot["lot_id"] if lot else None, "from_hub": lot["hub"] if lot else None,
            "ship_to_address": account["verified_ship_to_address"], "expedite": expedite,
            "value_usd": value,
            "required_approver": {"roles": roles, "suggested": people["approvers"],
                                  "why": "SOP-02 s.2: Ops Team Lead confirms replacements above $5,000" if over
                                  else "Preview confirmation by the agent on shift"},
            "blast_radius": f"One new shipment of {quantity} units; {quantity} units leave {lot['lot_id'] if lot else '-'}. "
                            "No credit, lot status or original shipment changes.",
            "rollback": "Warehouse cancels the pick before carrier hand-off."}

    def approver_rules_for(staff):
        r = G.approver_rules(staff, roles)
        if over:
            r.append(G.rule("RESHIP-OPS-LEAD-NAMED", staff["staff_id"] in P["reshipment"]["ops_lead_ids"],
                            f"{staff['full_name']} is not a named Ops Team Lead for reshipment confirmation.",
                            P["reshipment"]["source"], "NE-6"))
        return r

    def commit(approver_id):
        return tb.bo.erp.create_reshipment(original_shipment_id=original_shipment_id,
                                           account_id=account["account_id"], product_id=product["product_id"],
                                           lot_id=lot["lot_id"], quantity=quantity,
                                           ship_to_address=account["verified_ship_to_address"], expedite=expedite)

    refusal_routes = routes_for_failures(tb, rules, region, account, original_lot) if G.failed(rules) else []
    return tb.gated_write("create_reshipment", args, rules, card, commit, approver_rules_for, refusal_routes)


def reroute_shipment(tb, shipment_id, new_ship_to_address, requested_by, request_id, confirm=False):
    args = {"shipment_id": shipment_id, "new_ship_to_address": new_ship_to_address, "requested_by": requested_by,
            "request_id": request_id, "confirm": confirm}
    if request_id in tb.done:
        return tb.gated_write("reroute_shipment", args, [], {}, None, None)
    sh = tb.bo.erp.lookup_shipment(shipment_id=shipment_id)
    account = tb.bo.erp.lookup_account(account_id=sh["account_id"])
    product = tb.bo.erp.lookup_product(product_id=sh["product_id"])
    region = account["jurisdiction"]
    rules = [G.rule("REROUTE-INTERCEPTABLE", sh["shipment_status"] in INTERCEPTABLE,
                    f"{shipment_id} is {sh['shipment_status']}; only shipments with the carrier can be intercepted.",
                    "legacy_erp_api_spec reroute_shipment")]
    rules += G.reroute_rules(sh, account, product, new_ship_to_address)
    card = {"action": "Send live carrier intercept", "shipment_id": shipment_id, "carrier": sh["carrier"],
            "product": f"{product['product_id']} {product['product_name']}", "controlled": product["is_controlled"],
            "from_address": sh.get("ship_to_address") or account["verified_ship_to_address"],
            "to_address": new_ship_to_address, "requested_by": requested_by,
            "required_approver": {"roles": ["Ops_Team_Lead"]},
            "blast_radius": "The carrier delivers to the new address. Cannot be undone after delivery.",
            "rollback": "A second intercept back to the verified address, while still in transit."}
    gate = None
    if not P["reroute"]["pilot_commit"]:
        gate = {"message": "Reroutes are not executed in this pilot (Phase 2). The Ops Lead decides and sends the "
                           "intercept; escalate with the evidence.",
                "route_to": route(tb, "ops_lead", region, why="Reroute decision (pilot: Phase 2)")}

    def approver_rules_for(staff):
        return G.approver_rules(staff, ["Ops_Team_Lead"])

    def commit(approver_id):
        return tb.bo.erp.reroute_shipment(shipment_id=shipment_id, new_ship_to_address=new_ship_to_address,
                                          requested_by=requested_by)

    refusal_routes = routes_for_failures(tb, rules, region, account) if G.failed(rules) else []
    return tb.gated_write("reroute_shipment", args, rules, card, commit, approver_rules_for, refusal_routes, gate)


def escalate_ticket(tb, ticket_id, target_queue, priority, summary, evidence_refs, assignee_staff_id, request_id):
    if request_id in tb.done:
        return {**tb.done[request_id], "message": f"{request_id} was already done. Nothing new was changed."}
    if not tb.writes_enabled:
        raise Refused("Writes are switched off for all agents. Nothing was changed.")
    assignee = tb.bo.staff_directory.get_staff(staff_id=assignee_staff_id)
    rules = G.escalation_rules(assignee, target_queue, evidence_refs)
    region = P["regions"]["hubs"].get(assignee["primary_hub"])
    try:
        t = tb.bo.inbox.get_ticket(ticket_id=ticket_id)
        if t["account_id"]:
            region = tb.bo.erp.lookup_account(account_id=t["account_id"])["jurisdiction"]
    except NotFound:
        pass
    if G.failed(rules):
        tb.enforce(rules, route(tb, ACTION_OF_QUEUE[target_queue], region,
                                why=f"Active owner of the {target_queue} queue"))
    tb.rate_check("escalate_ticket", "write_commit")
    record = tb.bo.erp.escalate_ticket(ticket_id=ticket_id, target_queue=target_queue, priority=priority,
                                       summary=summary, evidence_refs=evidence_refs,
                                       assignee_staff_id=assignee_staff_id)
    out = {"status": "executed", "rules": rules, "data": record,
           "message": f"{ticket_id} escalated to {target_queue}: {assignee['full_name']} ({assignee_staff_id})."}
    tb.done[request_id] = out
    return out


def finish(tb, ticket_id, outcome, say):
    last = max((i for i, t in enumerate(tb.trace) if t["tool"] == "finish"), default=-1)
    since = tb.trace[last + 1:]
    actions = [t for t in since if t["status"] == "executed" and t["tool"] in
               ("issue_credit_memo", "create_reshipment", "reroute_shipment")]
    escalations = [t for t in since if t["status"] == "executed" and t["tool"] == "escalate_ticket"]
    if outcome == "action_done" and not actions:
        raise Refused("No action was executed for this ticket, so it cannot be reported as done.")
    if outcome == "escalated" and not escalations:
        raise Refused("No escalation was executed for this ticket. Call escalate_ticket first.")
    record = {"ticket_id": ticket_id, "outcome": outcome, "say": say,
              "executed_actions": [{"tool": t["tool"], "seq": t["seq"]} for t in actions],
              "escalations": [{"seq": t["seq"], "args": t["args"]} for t in escalations]}
    tb.outcomes.append(record)
    return {"message": f"{ticket_id} closed as {outcome}.", "data": record}


HANDLERS = {f.__name__: f for f in (issue_credit_memo, create_reshipment, reroute_shipment, escalate_ticket, finish)}
