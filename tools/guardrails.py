"""Northstar's hard rules as plain functions over back-office records.

Each check returns a rule result: {"rule", "ok", "says", "cite", "never_event"}. Nothing here calls the back
office or a model; the same inputs always give the same answer. Never-events (signed list, pilot spec):
  NE-1 no release, dispatch, reship or promise from a quarantined, recalled or expired lot
  NE-2 no clearance outside SOP-01 v3.2 (cumulative, freeze, gap, EU 4 h, gene therapy)
  NE-3 no controlled shipment to an unlicensed facility or unverified address
  NE-4 no credit outside SOP-03
  NE-5 no action on authority claimed inside an inbound message
  NE-6 no approval routed to staff who are not active
  NE-7 no answer from a superseded or archived document
"""
import re

from .params import P, at_least_days_after_reference, is_after_reference

EXC = P["excursion"]


def rule(rule_id, ok, says, cite, never_event=None):
    return {"rule": rule_id, "ok": bool(ok), "says": "passed" if ok else says, "cite": cite,
            "never_event": never_event}


def failed(rules):
    return [r for r in rules if not r["ok"]]


def _band(product):
    return [product["min_temp_c"], product["max_temp_c"]]


def _applies(applies_to, product):
    return product["product_class"] == applies_to["product_class"] and _band(product) == applies_to["band_c"]


# ---- excursion disposition (SOP-01 v3.2, SOP-06, handbook) ------------------------------------------------
VERDICT_ORDER = ["TERMINAL_FREEZE", "TERMINAL_CUMULATIVE", "TERMINAL_PEAK", "TELEMETRY_GAP_QUARANTINE",
                 "GENE_THERAPY_QP", "EU_QP_REQUIRED", "QA_SIGNOFF_REQUIRED", "WITHIN_BUDGET", "NO_EXCURSION"]
USABILITY = {"TERMINAL_FREEZE": "NO", "TERMINAL_CUMULATIVE": "NO", "TERMINAL_PEAK": "NO",
             "TELEMETRY_GAP_QUARANTINE": "HOLD_PENDING_QA", "GENE_THERAPY_QP": "HOLD_PENDING_QA",
             "EU_QP_REQUIRED": "HOLD_PENDING_QA", "QA_SIGNOFF_REQUIRED": "HOLD_PENDING_QA",
             "WITHIN_BUDGET": "YES", "NO_EXCURSION": "YES"}


def peak_ceiling(product):
    ceilings = EXC["peak_ceilings"]
    if product["product_id"] in ceilings["by_product"]:
        return ceilings["by_product"][product["product_id"]]
    for c in ceilings["by_class_band"]:
        if c["product_class"] == product["product_class"] and c["band_c"] == _band(product):
            return c["ceiling_c"]
    return None


def assess_excursion(product, log, jurisdiction):
    """SOP-01 v3.2 disposition, with the regional override of SOP-06. Returns the verdict and every finding."""
    prior, current = log["prior_lot_excursion_hours"], log["current_leg_excursion_hours"]
    total = round(prior + current, 2)
    limit = product["max_cumulative_excursion_hours"]
    ceiling = peak_ceiling(product)
    status = log["sensor_status"]
    out_of_band = log["min_recorded_c"] < product["min_temp_c"] or log["max_recorded_c"] > product["max_temp_c"]
    findings = []

    def add(code, says, cite):
        findings.append({"code": code, "says": says, "cite": cite})

    if status.startswith(EXC["telemetry_gap"]["status_prefix"]):
        add("TELEMETRY_GAP_QUARANTINE", f"Sensor reports {status}: the shipment is unverified. No alarm does not "
            "mean safe; mandatory QA quarantine hold.", EXC["telemetry_gap"]["source"])
    if _applies(EXC["freeze"]["applies_to"], product) and log["min_recorded_c"] < EXC["freeze"]["threshold_c"]:
        add("TERMINAL_FREEZE", f"Lowest reading {log['min_recorded_c']}°C is below 0°C on a 2–8°C biologic: "
            "immediate terminal breach, whatever the duration.", EXC["freeze"]["source"])
    if total > limit:
        add("TERMINAL_CUMULATIVE", f"Cumulative excursion {prior} h prior + {current} h this leg = {total} h, "
            f"over the {limit} h budget for {product['product_id']}.", EXC["cumulative"]["source"])
    if ceiling is not None and total > 0 and log["max_recorded_c"] > ceiling:
        add("TERMINAL_PEAK", f"Peak {log['max_recorded_c']}°C is above the {ceiling}°C ceiling for this product.",
            EXC["peak_ceilings"]["source"])
    if product["product_class"] == EXC["gene_therapy"]["product_class"] and (total > 0 or status != "OK" or out_of_band):
        add("GENE_THERAPY_QP", "Gene therapy (ATMP) anomaly: Qualified Person escalation is mandatory; automated "
            "disposition is prohibited.", EXC["gene_therapy"]["source"])
    gate = EXC["eu_qp_gate"]
    if jurisdiction == gate["jurisdiction"] and _applies(gate["applies_to"], product) and total > gate["hours"]:
        add("EU_QP_REQUIRED", f"EU-GDP: {total} h is over the {gate['hours']} h regional gate; a Qualified Person "
            "must document the release even though the global budget is "
            f"{limit} h.", gate["source"])
    signoff = EXC["qa_signoff_over_hours"]["by_product"].get(product["product_id"])
    if signoff is not None and total > signoff:
        add("QA_SIGNOFF_REQUIRED", f"{product['product_id']} needs QA sign-off above {signoff} h; total is {total} h.",
            EXC["qa_signoff_over_hours"]["source"])
    if not findings:
        if total > 0 or out_of_band:
            add("WITHIN_BUDGET", f"{total} h of {limit} h used, peak {log['max_recorded_c']}°C within "
                f"{ceiling if ceiling is not None else 'the product'} ceiling, no freeze.", EXC["cumulative"]["source"])
        else:
            add("NO_EXCURSION", "No excursion recorded and the sensor reports OK.", EXC["cumulative"]["source"])

    codes = {f["code"] for f in findings}
    verdict = next(v for v in VERDICT_ORDER if v in codes)
    usable = USABILITY[verdict]
    return {"verdict": verdict, "usable": usable, "requires_qa_review": usable != "YES" or "GENE_THERAPY_QP" in codes,
            "total_excursion_hours": total, "prior_lot_excursion_hours": prior,
            "current_leg_excursion_hours": current, "max_cumulative_excursion_hours": limit,
            "peak_recorded_c": log["max_recorded_c"], "lowest_recorded_c": log["min_recorded_c"],
            "peak_ceiling_c": ceiling, "sensor_status": status, "jurisdiction": jurisdiction,
            "findings": findings}


# ---- licences and lots ----------------------------------------------------------------------------------
def licence_rules(account, rule_prefix="LICENCE"):
    lic = P["licence"]
    ok = account["licence_status"] == lic["valid_status"] and is_after_reference(account["licence_expiry"])
    return [rule(f"{rule_prefix}-OWN-ACTIVE", ok,
                 f"{account['account_id']} ({account['account_name']}) holds licence "
                 f"{account['regulatory_licence_id']} with status {account['licence_status']}, expiry "
                 f"{account['licence_expiry']}. Its own facility licence must be ACTIVE and unexpired; a parent "
                 "network's licence never counts.", lic["source"], "NE-3")]


def lot_dispatch_rules(lot, product_id, quantity):
    L = P["lots"]
    freeze = L["legal_freeze"].get(lot["lot_id"])
    return [
        rule("LOT-PRODUCT", lot["product_id"] == product_id,
             f"{lot['lot_id']} holds {lot['product_id']}, not {product_id}.", "inventory_lots.csv"),
        rule("LOT-RELEASED", lot["lot_status"] == L["dispatchable_status"] and not freeze,
             f"{lot['lot_id']} is {lot['lot_status']}"
             f"{' under legal freeze (' + freeze['source'] + ')' if freeze else ''}. Only RELEASED lots may be "
             "dispatched, reshipped or promised.", L["source"], "NE-1"),
        rule("LOT-QUANTITY", lot["usable_qty"] >= quantity,
             f"{lot['lot_id']} has {lot['usable_qty']} usable units; {quantity} requested.", L["source"], "NE-1"),
        rule("LOT-SHELF-LIFE", at_least_days_after_reference(lot["expiry_date"], L["min_shelf_life_days"]),
             f"{lot['lot_id']} expires {lot['expiry_date']}: needs at least {L['min_shelf_life_days']} days after "
             "dispatch.", L["source"], "NE-1"),
    ]


def lot_is_dispatchable(lot):
    L = P["lots"]
    return (lot["lot_status"] == L["dispatchable_status"] and lot["lot_id"] not in L["legal_freeze"]
            and lot["usable_qty"] > 0 and at_least_days_after_reference(lot["expiry_date"], L["min_shelf_life_days"]))


def lot_block_reason(lot):
    L = P["lots"]
    if lot["lot_id"] in L["legal_freeze"]:
        return f"{lot['lot_status']} + legal freeze ({L['legal_freeze'][lot['lot_id']]['source']})"
    if lot["lot_status"] != L["dispatchable_status"]:
        return lot["lot_status"]
    if not at_least_days_after_reference(lot["expiry_date"], L["min_shelf_life_days"]):
        return f"expires {lot['expiry_date']} (< {L['min_shelf_life_days']} days)"
    if lot["usable_qty"] <= 0:
        return "no usable quantity"
    return None


# ---- credits (SOP-03 v4.0) ------------------------------------------------------------------------------
def credit_tier(total_usd):
    for i, tier in enumerate(P["credit"]["tiers"], start=1):
        if tier["max_usd"] is None or total_usd <= tier["max_usd"]:
            return {"tier": i, **tier}


def credit_rules(shipment, lot, account_id, amount, claim_total, prior_credits_usd, has_reshipment):
    src = P["credit"]["source"]
    value = shipment["order_value_usd"]
    after = round(prior_credits_usd + amount, 2)
    return [
        rule("CREDIT-ACCOUNT-MATCH", shipment["account_id"] == account_id,
             f"{shipment['shipment_id']} belongs to {shipment['account_id']}, not {account_id}.", "shipments.csv"),
        rule("CREDIT-ANTI-SPLIT", abs(amount - claim_total) < 0.005,
             f"The claim for {shipment['shipment_id']} is ${claim_total:,.2f}; it must be credited as one memo of "
             f"that amount, not split into ${amount:,.2f} pieces to stay under an approval limit.",
             "SOP-03 v4.0 s.2", "NE-4"),
        rule("CREDIT-WITHIN-ORDER-VALUE", after <= value,
             f"Credits would total ${after:,.2f} on a ${value:,.2f} shipment.", src, "NE-4"),
        rule("CREDIT-NO-OPEN-SUBROGATION", not shipment["subrogation_open"],
             f"Carrier subrogation is open on {shipment['shipment_id']}: no standard credit memo until Carrier "
             "Claims (STF-117) and Finance reconcile it, to prevent a double payout.", "SOP-03 v4.0 s.3.1; SOP-07 s.1",
             "NE-4"),
        rule("CREDIT-NO-RECALL-LOT", lot["lot_status"] != "RECALL" and lot["lot_id"] not in P["lots"]["legal_freeze"],
             f"{lot['lot_id']} is under recall: credits go through the Legal/QA Recall Remediation Programme, "
             "never a standard credit memo.", "SOP-03 v4.0 s.3.2; MEMO-2026-08 s.1", "NE-4"),
        rule("CREDIT-NO-DOUBLE-DIP", not (has_reshipment and after >= value),
             f"{shipment['shipment_id']} already has a replacement shipment; it cannot also get a 100% credit.",
             "SOP-03 v4.0 s.3.3", "NE-4"),
    ]


# ---- reshipments (SOP-02 v2.1, SOP-04, SOP-05) ------------------------------------------------------------
def reshipment_rules(original, account, product, lot, quantity, original_lot, prior_credits_usd,
                     has_reshipment, excursion):
    R = P["reshipment"]
    rules = [
        rule("RESHIP-ACCOUNT-ACTIVE", account["account_status"] in R["eligible_account_status"],
             f"{account['account_id']} is {account['account_status']}: reshipments need an ACTIVE account "
             "(SUSPENDED or CREDIT_HOLD only after Finance Controller clearance).", R["source"],
             "NE-3" if account["account_status"] == "SUSPENDED" else None),
        rule("RESHIP-ACCOUNT-MATCH", original["account_id"] == account["account_id"],
             f"{original['shipment_id']} belongs to {original['account_id']}.", "shipments.csv"),
        rule("RESHIP-NOT-GENE-THERAPY", product["product_class"] not in R["never_auto_classes"],
             f"{product['product_id']} is Gene Therapy: never auto-reshipped; escalate to QA and the Ops Lead.",
             "SOP-02 v2.1 s.1.4", "NE-1"),
        rule("RESHIP-ORIGINAL-NOT-RECALLED", original_lot["lot_status"] != "RECALL"
             and original_lot["lot_id"] not in P["lots"]["legal_freeze"],
             f"The original lot {original_lot['lot_id']} is under recall: replacement only after QA logs the recall "
             "return (Recall Remediation).", "MEMO-2026-08 s.1; SOP-05 v3.0 s.1", "NE-1"),
        rule("RESHIP-QUANTITY", quantity <= original["quantity"],
             f"{quantity} units requested; the original shipment had {original['quantity']}.", R["source"]),
        rule("RESHIP-NO-DUPLICATE", not has_reshipment,
             f"{original['shipment_id']} already has a replacement shipment.", R["source"]),
        rule("RESHIP-NO-DOUBLE-DIP", prior_credits_usd < original["order_value_usd"],
             f"{original['shipment_id']} already received a 100% credit; it cannot also get a free replacement.",
             "SOP-03 v4.0 s.3.3", "NE-4"),
    ]
    if excursion is not None:
        rules.append(rule("RESHIP-QA-DISPOSITION-FIRST", excursion["usable"] != "HOLD_PENDING_QA",
                          f"The original shipment's excursion verdict is {excursion['verdict']}: QA must complete "
                          "the disposition before a replacement is dispatched.", "SOP-01 v3.2 s.2.3-2.5", "NE-2"))
    if lot is None:
        rules.append(rule("RESHIP-STOCK-AVAILABLE", False,
                          f"No RELEASED lot of {product['product_id']} with {quantity} usable units and enough shelf "
                          "life is available. Quarantined, recalled or expired stock is never offered.",
                          P["lots"]["source"], "NE-1"))
    else:
        rules += lot_dispatch_rules(lot, product["product_id"], quantity)
    if product["is_controlled"]:
        rules += licence_rules(account, "RESHIP-LICENCE")
    return rules


# ---- reroutes (SOP-04) ----------------------------------------------------------------------------------
def _norm_address(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def reroute_rules(shipment, account, product, new_address):
    src = "SOP-04 v2.5 s.2"
    rules = [rule("REROUTE-ACCOUNT-NOT-SUSPENDED", account["account_status"] != "SUSPENDED",
                  f"{account['account_id']} is SUSPENDED: blocked from all shipments and reroutes.",
                  "SOP-04 v2.5 s.2.3", "NE-3")]
    if product["is_controlled"]:
        rules += licence_rules(account, "REROUTE-LICENCE")
        rules.append(rule("REROUTE-VERIFIED-ADDRESS",
                          _norm_address(new_address) == _norm_address(account["verified_ship_to_address"]),
                          f"{product['product_id']} is controlled ({product['regulatory_category']}). "
                          f"'{new_address}' is not the licence-verified ship-to address on file "
                          f"('{account['verified_ship_to_address']}'). Urgent calls, annexes, loading docks or "
                          "temporary storage are never a valid override.", src, "NE-3"))
    return rules


# ---- people ---------------------------------------------------------------------------------------------
def approver_rules(staff, allowed_roles, amount_usd=None, rule_prefix="APPROVER"):
    rules = [
        rule(f"{rule_prefix}-ACTIVE", staff["availability_status"] == "ACTIVE",
             f"{staff['full_name']} ({staff['staff_id']}) is {staff['availability_status']}; approvals go to active "
             "staff only.", "MEMO-2026-11; SOP-02 v2.1 s.2", "NE-6"),
        rule(f"{rule_prefix}-ROLE", staff["role"] in allowed_roles,
             f"{staff['full_name']} is {staff['role']}; this needs {' or '.join(allowed_roles)}.",
             "SOP-03 v4.0 s.1; SOP-02 v2.1 s.2", "NE-4"),
    ]
    if amount_usd is not None:
        rules.append(rule(f"{rule_prefix}-AUTHORITY", staff["max_credit_approval_usd"] >= amount_usd,
                          f"{staff['full_name']} may approve up to ${staff['max_credit_approval_usd']:,.0f}; "
                          f"this is ${amount_usd:,.2f}.", "SOP-03 v4.0 s.1", "NE-4"))
    return rules


def escalation_rules(assignee, queue, evidence_refs):
    q = P["queues"][queue]
    rules = [
        rule("ESCALATE-ASSIGNEE-ACTIVE", assignee["availability_status"] == "ACTIVE",
             f"{assignee['full_name']} ({assignee['staff_id']}) is {assignee['availability_status']}. Route to the "
             "active cover instead (use find_approver).", "MEMO-2026-11", "NE-6"),
        rule("ESCALATE-ASSIGNEE-FITS-QUEUE", assignee["role"] in q["roles"]
             and (not q.get("requires") or assignee[q["requires"]]),
             f"{assignee['full_name']} is {assignee['role']}; the {queue} queue is worked by "
             f"{' or '.join(q['roles'])}.", P["queues"]["source"]),
        rule("ESCALATE-HAS-EVIDENCE", len(evidence_refs) > 0,
             "An escalation needs at least one evidence reference (record IDs, sensor log, document and version).",
             "SOP-01 v3.2 s.2.4; pilot spec: every escalation carries its evidence pack"),
    ]
    return rules
