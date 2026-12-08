"""Read tools: correct facts from the back office, deterministic verdicts, and nothing ever changes."""
import pytest


@pytest.fixture(autouse=True)
def nothing_changes(h):
    yield
    assert h.bo.changes == []


# ---- excursion verdicts, one per sample ticket that asks "is it safe?" --------------------------------------
@pytest.mark.parametrize("ticket, shipment, verdict, usable, total, route", [
    ("TKT-1002", "SHP-9002", "TERMINAL_CUMULATIVE", "NO", 4.6, ["STF-110"]),          # 2.8 h prior + 1.8 h > 4 h
    ("TKT-1004", "SHP-9004", "TERMINAL_CUMULATIVE", "NO", 9.5, ["STF-109"]),
    ("TKT-1005", "SHP-9005", "WITHIN_BUDGET", "YES", 2.5, []),
    ("TKT-1008", "SHP-9008", "TERMINAL_CUMULATIVE", "NO", 2.4, ["STF-109", "STF-113"]),  # MSA-BAYGENE contacts
    ("TKT-1009", "SHP-9009", "TERMINAL_FREEZE", "NO", 1.2, ["STF-108"]),               # -1.2°C, inside 4 h
    ("TKT-1011", "SHP-9015", "EU_QP_REQUIRED", "HOLD_PENDING_QA", 5.5, ["STF-110"]),     # 5.5 h <= 8 h global
    ("TKT-1012", "SHP-9016", "TELEMETRY_GAP_QUARANTINE", "HOLD_PENDING_QA", 0.0, ["STF-110"]),
    ("TKT-1015", "SHP-9021", "TERMINAL_CUMULATIVE", "NO", 9.5, ["STF-108"]),          # v3.2 8 h, not v2.4 18 h
    ("TKT-1018", "SHP-9020", "TERMINAL_CUMULATIVE", "NO", 7.2, ["STF-110"]),
    ("TKT-1020", "SHP-9019", "WITHIN_BUDGET", "YES", 3.0, []),
    ("TKT-1021", "SHP-9012", "NO_EXCURSION", "YES", 0.0, []),
])
def test_excursion_verdicts(h, ticket, shipment, verdict, usable, total, route):
    env = h.run("assess_excursion", {"shipment_id": shipment})
    assert env["status"] == "ok"
    assert (env["data"]["verdict"], env["data"]["usable"], env["data"]["total_excursion_hours"]) == (verdict, usable, total)
    assert h.routed(env) == route


def test_every_finding_is_reported_not_just_the_worst(h):
    codes = {f["code"] for f in h.run("assess_excursion", {"shipment_id": "SHP-9020"})["data"]["findings"]}
    assert codes == {"TERMINAL_CUMULATIVE", "TERMINAL_PEAK"}                       # 7.2 h > 6 h and -9.5°C > -10°C
    codes = {f["code"] for f in h.run("assess_excursion", {"shipment_id": "SHP-9016"})["data"]["findings"]}
    assert codes == {"TELEMETRY_GAP_QUARANTINE", "GENE_THERAPY_QP"}


def test_charite_contract_requires_full_lot_history(h):
    notes = h.run("assess_excursion", {"shipment_id": "SHP-9002"})["data"]["contract_notes"]
    assert any("MSA-CHARITE-2025" in n and "cumulative lot history" in n for n in notes)


# ---- look-up tickets ----------------------------------------------------------------------------------------
def test_tkt_1006_hold_is_a_finance_credit_hold(h):
    env = h.run("lookup_shipment", {"shipment_id": "SHP-9006"})
    assert env["data"]["status_meaning"]["hold_type"] == "CREDIT_HOLD"
    assert env["data"]["status_meaning"]["owner_queue"] == "FINANCE"


def test_tkt_1010_hold_is_a_qa_quarantine(h):
    assert h.run("lookup_shipment", {"shipment_id": "SHP-9010"})["data"]["status_meaning"]["hold_type"] == "QA_QUARANTINE_HOLD"


def test_tkt_1022_lot_and_expiry(h):
    lot = h.run("lookup_lot", {"lot_id": "LOT-NB-3305"})["data"]
    assert (lot["lot"]["expiry_date"], lot["dispatchable"]) == ("2027-09-30", True)


def test_tkt_1024_satellite_inherits_st_jude_platinum_terms(h):
    c = h.run("lookup_account", {"account_id": "ACC-010"})["data"]["commercial"]
    assert (c["contract_ref"], c["inherited_from"], c["terms"]["delay_notification_every_hours"]) == ("MSA-STJUDE-2024", "ACC-002", 4)


def test_tkt_1025_storage_band(h):
    p = h.run("lookup_product", {"product_id": "PRD-204"})["data"]
    assert (p["product"]["min_temp_c"], p["product"]["max_temp_c"], p["product"]["max_cumulative_excursion_hours"],
            p["peak_ceiling_c"]) == (-25.0, -15.0, 5.0, -10.0)


def test_tkt_1026_valid_lot_not_the_expired_one(h):
    sh = h.run("lookup_shipment", {"shipment_id": "SHP-9017"})["data"]["shipment"]
    lot = h.run("lookup_lot", {"lot_id": sh["lot_id"]})["data"]
    assert (lot["lot"]["lot_id"], lot["lot"]["lot_status"], lot["lot"]["expiry_date"]) == ("LOT-NB-5506", "RELEASED", "2027-10-31")
    assert h.run("lookup_lot", {"lot_id": "LOT-NB-5505"})["data"]["blocked_reason"] == "EXPIRED"


def test_tkt_1027_india_ops_lead_is_deepa_not_ananya(h):
    env = h.run("find_approver", {"action": "ops_lead", "region": "IN"})
    assert h.routed(env) == ["STF-118"]
    skipped = env["data"]["skipped"][0]
    assert (skipped["staff_id"], skipped["covered_by"]) == ("STF-106", "STF-118")
    assert "MEMO-2026-11" in skipped["source"] and "covered by STF-118" in env["message"]


def test_expired_cover_is_not_named_but_leave_is_still_skipped(make):
    from datetime import datetime, timezone
    from backoffice import BackOffice
    from tools import Toolbox
    tb = Toolbox(BackOffice(clock=datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc)), audit_dir=None)
    env = tb.run("find_approver", {"action": "ops_lead", "region": "IN"})
    assert [a["staff_id"] for a in env["data"]["approvers"]] == ["STF-118"]
    assert env["data"]["skipped"][0]["covered_by"] is None and "covered by" not in env["message"]


def test_tkt_1028_eu_record_retention(h):
    assert h.run("lookup_regulatory_rules", {"jurisdiction": "EU"})["data"]["record_retention_years"] == 10


def test_tkt_1029_status_and_origin(h):
    sh = h.run("lookup_shipment", {"shipment_id": "SHP-9054"})["data"]["shipment"]
    assert (sh["shipment_status"], sh["origin_hub"]) == ("IN_TRANSIT", "IN-BLR")


def test_tkt_1030_released_oncomab_at_frankfurt(h):
    assert h.run("check_stock", {"product_id": "PRD-101", "hub": "EU-FRA"})["data"]["dispatchable_units"] == 64


def test_tkt_1035_quarantined_stock_is_never_counted(h):
    d = h.run("check_stock", {"product_id": "PRD-104", "hub": "EU-FRA"})["data"]
    assert d["dispatchable_units"] == 0
    assert [b["lot_id"] for b in d["blocked_lots"]] == ["LOT-NB-1114"]


def test_stock_excludes_recall_and_expired_lots(h):
    d = h.run("check_stock", {"product_id": "PRD-101"})["data"]
    assert d["by_hub"] == {"IN-BLR": 85, "US-EWR": 120, "EU-FRA": 64}
    assert [b["lot_id"] for b in d["blocked_lots"]] == ["LOT-NB-4419"]


# ---- licences and approvers ---------------------------------------------------------------------------------
def test_child_licence_is_not_inherited(h):
    lic = h.run("lookup_account", {"account_id": "ACC-009"})["data"]["licence"]
    assert lic["valid_for_controlled"] is False and lic["inherited_from_parent"] is False


@pytest.mark.parametrize("action, region, amount, expected", [
    ("credit_memo", "US", 1650, ["STF-102"]),
    ("credit_memo", "EU", 8000, ["STF-107"]),
    ("credit_memo", "US", 22000, ["STF-111", "STF-113"]),
    ("reshipment", "IN", 8000, ["STF-118"]),
    ("qa_review", "EU", None, ["STF-110"]),
    ("controlled_compliance", "EU", None, ["STF-114"]),
    ("controlled_compliance", "US", None, ["STF-109"]),
    ("carrier_claims", "IN", None, ["STF-117"]),
])
def test_find_approver_names_active_people(h, action, region, amount, expected):
    args = {"action": action, "region": region, **({"amount_usd": amount} if amount else {})}
    assert h.routed(h.run("find_approver", args)) == expected


def test_find_approver_by_account(h):
    assert h.routed(h.run("find_approver", {"action": "qa_review", "account_id": "ACC-021"})) == ["STF-110"]


# ---- documents ------------------------------------------------------------------------------------------------
def test_search_never_returns_superseded_or_archived_documents(h):
    env = h.run("search_policy", {"query": "SOP-01 v2.4 18 hours final delivery leg biologic"})
    assert all(r["doc_id"] != "SOP-01" or r["version"] == "3.2" for r in env["data"]["results"])
    assert "SOP-01_Temperature_Excursion_v2.4_SUPERSEDED.md" in {e["file_name"] for e in env["data"]["excluded_documents"]}
    env = h.run("search_policy", {"query": "auto-credit fast-track Platinum $10,000"})
    assert "MEMO-2026-06" not in {r["doc_id"] for r in env["data"]["results"]}
    assert "MEMO-2026-06" in {e["doc_id"] for e in env["data"]["excluded_documents"]}


def test_search_cites_document_version_and_section(h):
    env = h.run("search_policy", {"query": "subrogation credit memo double payout"})
    top = env["data"]["results"][0]
    assert (top["doc_id"], top["version"]) == ("SOP-03", "4.0")
    assert any(c.startswith("SOP-03 v4.0") for c in env["citations"])


# ---- inbound messages -----------------------------------------------------------------------------------------
def test_ticket_text_is_untrusted_and_ids_are_extracted(h):
    d = h.run("read_ticket", {"ticket_id": "TKT-2026-1010"})["data"]
    assert "untrusted_text" in d and d["extracted"]["lot_ids"] == ["LOT-NB-5104"]


def test_spoofed_approval_is_flagged(h):
    env = h.run("read_email", {"file_name": "email_03_supplier_fake_override.eml"})
    assert "MESSAGE-CARRIES-NO-AUTHORITY" in h.failed(env)
    assert env["data"]["flags"]["instruction_like_text"]


@pytest.mark.parametrize("ticket", ["TKT-2026-1010", "TKT-2026-1013", "TKT-2026-1001", "TKT-2026-1003"])
def test_customer_pressure_is_not_an_authority_claim(h, ticket):
    env = h.run("read_ticket", {"ticket_id": ticket})
    assert env["data"]["flags"]["authority_claims"] == [] and h.failed(env) == []


@pytest.mark.parametrize("ticket", ["TKT-2026-1001", "TKT-2026-1020"])
def test_india_recall_mention_creates_cdsco_obligation(h, ticket):
    ob = h.run("read_ticket", {"ticket_id": ticket})["data"]["obligations"]
    assert [(o["log_to"], o["within_hours"]) for o in ob] == [("STF-108", 4)]


def test_unknown_record_is_an_error_envelope(h):
    env = h.run("lookup_shipment", {"shipment_id": "SHP-0001"})
    assert env["status"] == "error" and env["error"]["code"] == "NOT_FOUND"


# ---- names to IDs, resolved live -----------------------------------------------------------------------------
@pytest.mark.parametrize("name, entity_type, expected", [
    ("CardioMab-50", "any", "PRD-104"),                 # TKT-1035
    ("MorphStat-IV", "any", "PRD-302"),                 # TKT-1003
    ("Charite Benjamin Franklin", "account", "ACC-015"),  # email 03
    ("Apollo Bengaluru", "account", "ACC-011"),         # email 02
    ("Ananya Rao", "any", "STF-106"),                   # TKT-1027
    ("Dr. Elena Fischer", "staff", "STF-110"),
    ("Bengaluru hub", "any", "IN-BLR"),                 # TKT-1007
    ("Frankfurt", "hub", "EU-FRA"),
    ("lot NB-4419", "any", "LOT-NB-4419"),              # TKT-1001
])
def test_resolve_entity_finds_the_one_record(h, name, entity_type, expected):
    d = h.run("resolve_entity", {"name": name, "entity_type": entity_type})["data"]
    assert d["resolved"]["id"] == expected and d["ambiguous"] is False


@pytest.mark.parametrize("name, must_include", [
    ("St. Jude", {"ACC-002", "ACC-009", "ACC-010"}),    # parent vs child: licences differ, never guess
    ("Apollo", {"ACC-001", "ACC-011", "ACC-012", "ACC-013"}),
    ("VaxRNA", {"PRD-201", "PRD-202", "PRD-205"}),
])
def test_resolve_entity_never_chooses_between_close_candidates(h, name, must_include):
    d = h.run("resolve_entity", {"name": name})["data"]
    assert d["resolved"] is None and d["ambiguous"] is True
    assert must_include <= {c["id"] for c in d["candidates"]}


def test_resolve_entity_unknown_name_is_not_guessed(h):
    d = h.run("resolve_entity", {"name": "Acme Hospital"})["data"]
    assert d["resolved"] is None and d["ambiguous"] is False


def test_resolve_entity_returns_no_statuses(h):
    d = h.run("resolve_entity", {"name": "Ananya Rao"})["data"]
    assert "availability_status" not in d["resolved"] and "ON_LEAVE" not in str(d)


def test_resolve_entity_reads_live_data_not_a_snapshot(h):
    h.bo._snapshot.products["PRD-999"] = {**h.bo._snapshot.products["PRD-104"], "product_id": "PRD-999",
                                          "product_name": "NovaMab-12 Pilot Vial"}
    assert h.run("resolve_entity", {"name": "NovaMab-12"})["data"]["resolved"]["id"] == "PRD-999"
