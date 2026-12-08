"""Who should receive an approval or escalation: role from the policy, region from the hub, ACTIVE only."""
from .guardrails import credit_tier
from .params import P, region_of_hub

ACTIONS = ("credit_memo", "reshipment", "qa_review", "controlled_compliance", "carrier_claims",
           "finance", "ops_lead", "recall_reporting")
QUEUE_OF_ACTION = {"qa_review": "QA", "recall_reporting": "QA", "controlled_compliance": "COMPLIANCE",
                   "carrier_claims": "CARRIER_CLAIMS", "finance": "FINANCE", "ops_lead": "OPS_LEAD",
                   "reshipment": "OPS_LEAD", "credit_memo": "FINANCE"}
ACTION_OF_QUEUE = {"QA": "qa_review", "COMPLIANCE": "controlled_compliance", "CARRIER_CLAIMS": "carrier_claims",
                   "FINANCE": "finance", "OPS_LEAD": "ops_lead"}


def _region(staff):
    return region_of_hub(staff["primary_hub"])


def _roles_for(action, amount_usd):
    if action == "credit_memo":
        tier = credit_tier(amount_usd or 0)
        return tier["approver_roles"], tier["dual"], P["credit"]["source"]
    if action == "reshipment":
        over = (amount_usd or 0) > P["reshipment"]["ops_lead_confirmation_over_usd"]
        return (["Ops_Team_Lead"] if over else ["Tier1_Support_Agent"]), False, P["reshipment"]["source"]
    if action == "qa_review":
        return ["QA_Qualified_Person"], False, "SOP-01 v3.2; SOP-05 v3.0 s.2; MEMO-2026-11"
    if action == "controlled_compliance":
        return ["Compliance_Officer", "QA_Qualified_Person"], False, "SOP-04 v2.5; staff_authority.csv"
    if action == "carrier_claims":
        return ["Carrier_Claims_Specialist"], False, P["subrogation"]["source"]
    if action == "finance":
        return ["Finance_Controller"], False, "MEMO-2026-10 s.1; SOP-03 v4.0 s.3.1; MEMO-2026-11"
    if action == "ops_lead":
        return ["Ops_Team_Lead"], False, "SOP-02 v2.1 s.2; MEMO-2026-11"
    if action == "recall_reporting":
        return ["QA_Qualified_Person"], False, P["recall_reporting"]["source"]
    raise ValueError(f"unknown action {action}")


def _pool(staff_list, action, roles):
    pool = [s for s in staff_list if s["role"] in roles]
    if action == "controlled_compliance":
        pool = [s for s in pool if s["can_approve_controlled_override"]]
    if action == "recall_reporting":
        pool = [s for s in pool if s["staff_id"] == P["recall_reporting"]["log_to"]]
    return sorted(pool, key=lambda s: roles.index(s["role"]))


def find_people(staff_list, action, region, amount_usd=None, covers=None):
    """Returns {"approvers": [...], "skipped": [...], "dual_sign_off": bool, "notes": [...], "cite": str}.
    covers: cover arrangements in effect today, {staff_id: record}, from the back office's cover rota."""
    covers = covers or {}
    roles, dual, cite = _roles_for(action, amount_usd)
    notes, skipped, chosen = [], [], []
    for group in ([[r] for r in roles] if dual else [roles]):
        pool = _pool(staff_list, action, group)
        global_role = all(r in ("VP_Operations", "Carrier_Claims_Specialist") for r in group)
        in_region = pool if global_role else [s for s in pool if _region(s) == region]
        if not in_region and pool:
            notes.append(f"No {' or '.join(group)} is based in {region}; routed to "
                         f"{', '.join(s['staff_id'] for s in pool)} (open question for Northstar).")
            in_region = pool
        for s in in_region:
            if s["availability_status"] != "ACTIVE":
                cover = covers.get(s["staff_id"])
                skipped.append({"staff_id": s["staff_id"], "full_name": s["full_name"],
                                "availability_status": s["availability_status"],
                                "covered_by": cover["covered_by"] if cover else None,
                                "source": f"{cover['source']}, until {cover['until_date']}" if cover else None})
        active = [s for s in in_region if s["availability_status"] == "ACTIVE"]
        if active:
            chosen.append({"staff_id": active[0]["staff_id"], "full_name": active[0]["full_name"],
                           "role": active[0]["role"], "primary_hub": active[0]["primary_hub"]})
    if any(sk["covered_by"] for sk in skipped):
        notes.append("; ".join(f"{sk['full_name']} is {sk['availability_status']}, covered by {sk['covered_by']} "
                               f"({sk['source']})" for sk in skipped if sk["covered_by"]))
    if action == "controlled_compliance" and region != "EU":
        notes.append("No Compliance Officer outside the EU in the staff directory; the regional QA Qualified Person "
                     "(can_approve_controlled_override) takes controlled-substance cases (open question).")
    return {"action": action, "region": region, "amount_usd": amount_usd, "dual_sign_off": dual,
            "approvers": chosen, "skipped": skipped, "notes": notes, "cite": cite}
