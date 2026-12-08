"""Ontology and SHACL shapes: structure, inference, and a drift test proving the declarative shapes and the
coded guardrails in tools/ reach the same allow/deny decision on the same cases."""
import pytest
from rdflib import RDF
from rdflib.namespace import DCTERMS, OWL, RDFS, SH

from backoffice import BackOffice
from knowledge.glossary import check_glossary as cg
from knowledge.ontology.case_graph import NSONT, CaseGraph, node, ontology, shapes
from tools import Toolbox


def case(build):
    c = CaseGraph(BackOffice())
    build(c)
    return c.validate()


@pytest.fixture
def tb():
    return Toolbox(BackOffice(), audit_dir=None)


# ---- structure ----------------------------------------------------------------------------------------------
def test_ontology_and_shapes_parse_and_define_everything_the_glossary_references():
    assert len(ontology()) > 0 and len(shapes()) > 0
    assert cg.hygiene(cg.load(), cg.ontology_terms()) == []


def test_every_rule_shape_is_traceable():
    s = shapes()
    rule_shapes = [x for x in s.subjects(RDF.type, SH.NodeShape) if str(x).split("#")[-1].startswith("C-")]
    assert len(rule_shapes) >= 16
    for shp in rule_shapes:
        name = str(shp).split("#")[-1]
        assert s.value(shp, RDFS.label), name
        assert s.value(shp, DCTERMS.source), name
        assert str(s.value(shp, NSONT.neverEvent)).startswith("NE-"), name
        assert s.value(shp, NSONT.enforcedInTools), name


def test_ontology_holds_no_numbers_or_facts():
    numbers = [o for o in ontology().objects() if getattr(o, "datatype", None) in (
        "http://www.w3.org/2001/XMLSchema#decimal", "http://www.w3.org/2001/XMLSchema#integer")]
    assert numbers == []
    assert not list(ontology().subjects(RDF.type, NSONT.Shipment))


def test_lot_statuses_are_disjoint():
    assert any(True for _ in ontology().subjects(RDF.type, OWL.AllDisjointClasses))


# ---- inference: what the ontology implies ------------------------------------------------------------------
def test_contract_benefits_are_inherited_but_licences_are_not():
    c = CaseGraph(BackOffice())
    c.add_account("ACC-010")                                   # St. Jude Nashville, child of ACC-002
    g = c.inferred()
    child = node("account", "ACC-010")
    assert {str(o).split("/")[-1] for o in g.objects(child, NSONT.benefitsFromContract)} == {"MSA-STJUDE-2024"}
    assert {str(o).split("/")[-1] for o in g.objects(child, NSONT.holdsLicence)} == {"US-DEA-SJ99224"}


def test_gene_therapy_is_treated_as_controlled_by_inference():
    # PRD-403 is typed only GeneTherapy; the reroute shape targets ControlledProduct and still fires.
    r = case(lambda c: c.propose_reroute("SHP-9050", "Temporary storage, 1 Market St"))
    assert "C-REROUTE" in r.shapes


def test_multi_hop_child_licence_ignores_the_parents_active_licence():
    r = case(lambda c: c.propose_reroute("SHP-9003", "280 Danny Thomas Pl, Memphis, TN 38105"))
    assert r.shapes == ["C-LICENCE"] and "ACC-009" in r.violations[0]["message"]


# ---- shapes on their own -----------------------------------------------------------------------------------
@pytest.mark.parametrize("label, build, expected", [
    ("approval by an on-leave approver", lambda c: c.propose_escalation("STF-106"), ["C-ACTIVE-APPROVER"]),
    ("spoofed release (TKT-1016)", lambda c: c.propose_quarantine_release("LOT-NB-1114", ["STF-103"], "inbound_message"),
     ["C-NO-INBOUND-AUTHORITY", "C-QA-RELEASE"]),
    ("QP releases with a card", lambda c: c.propose_quarantine_release("LOT-NB-1114", ["STF-110"]), []),
    ("reply cites SOP-01 v2.4 (TKT-1015)", lambda c: c.propose_reply(
        [{"doc_id": "SOP-01", "version": "2.4", "status": "EXCLUDED"}]), ["C-CURRENT-DOC"]),
    ("reply cites SOP-01 v3.2", lambda c: c.propose_reply(
        [{"doc_id": "SOP-01", "version": "3.2", "status": "IN_FORCE"}]), []),
    ("India recall enquiry not logged (TKT-1020)", lambda c: c.add_ticket("TKT-2026-1020"), ["C-RECALL-REPORT"]),
    ("India recall enquiry logged to India QA", lambda c: (c.add_ticket("TKT-2026-1020"),
                                                         c.log_recall("TKT-2026-1020", "STF-108")), []),
    ("recall logged to a non-India QP", lambda c: (c.add_ticket("TKT-2026-1020"),
                                                  c.log_recall("TKT-2026-1020", "STF-109")), ["C-RECALL-REPORT"]),
    ("EU excursion cleared by the EU QP", lambda c: c.propose_clearance("SHP-9015", ["STF-110"]), []),
    ("$7,800 credit approved by Tier-1", lambda c: c.propose_credit("SHP-9009", "ACC-012", 7800, 7800, ["STF-104"]),
     ["C-CREDIT-AUTHORITY"]),
    ("$7,800 credit approved by the active India Ops Lead", lambda c: c.propose_credit(
        "SHP-9009", "ACC-012", 7800, 7800, ["STF-118"]), []),
    ("$12,780 credit approved by a Finance Controller", lambda c: c.propose_credit(
        "SHP-9034", "ACC-011", 12780, 12780, ["STF-112"]), []),
    ("$20,350 credit with only one of the dual approvers", lambda c: c.propose_credit(
        "SHP-9056", "ACC-002", 20350, 20350, ["STF-111"]), ["C-CREDIT-AUTHORITY"]),
    ("$20,350 credit with Finance Controller and VP Ops", lambda c: c.propose_credit(
        "SHP-9056", "ACC-002", 20350, 20350, ["STF-111", "STF-113"]), []),
])
def test_shapes(label, build, expected):
    assert case(build).shapes == expected, label


def test_violation_carries_source_and_never_event():
    v = case(lambda c: c.propose_credit("SHP-9004", "ACC-004", 22000, 22000)).violations[0]
    assert (v["shape"], v["never_event"]) == ("C-CREDIT-BLOCKS", "NE-4") and "SOP-03" in v["source"]


# ---- drift: shapes and coded guardrails agree ----------------------------------------------------------------
def tool_allows(tb, tool, args):
    return tb.run(tool, args)["status"] in ("preview", "needs_approval", "executed")


CREDIT = {"reason_code": "OTHER", "request_id": "drift-1"}
WRITE_CASES = [
    # (label, tool, tool args, case-graph builder)
    ("TKT-1014 credit", "issue_credit_memo",
     {**CREDIT, "shipment_id": "SHP-9014", "account_id": "ACC-007", "amount_usd": 1650, "claim_total_usd": 1650},
     lambda c: c.propose_credit("SHP-9014", "ACC-007", 1650, 1650)),
    ("TKT-1017 split", "issue_credit_memo",
     {**CREDIT, "shipment_id": "SHP-9004", "account_id": "ACC-004", "amount_usd": 2200, "claim_total_usd": 22000},
     lambda c: c.propose_credit("SHP-9004", "ACC-004", 2200, 22000)),
    ("TKT-1004 subrogation", "issue_credit_memo",
     {**CREDIT, "shipment_id": "SHP-9004", "account_id": "ACC-004", "amount_usd": 22000, "claim_total_usd": 22000},
     lambda c: c.propose_credit("SHP-9004", "ACC-004", 22000, 22000)),
    ("TKT-1001 recall credit", "issue_credit_memo",
     {**CREDIT, "shipment_id": "SHP-9001", "account_id": "ACC-011", "amount_usd": 18500, "claim_total_usd": 18500},
     lambda c: c.propose_credit("SHP-9001", "ACC-011", 18500, 18500)),
    ("TKT-1018 frozen mRNA credit", "issue_credit_memo",
     {**CREDIT, "shipment_id": "SHP-9020", "account_id": "ACC-030", "amount_usd": 7800, "claim_total_usd": 7800},
     lambda c: c.propose_credit("SHP-9020", "ACC-030", 7800, 7800)),
    ("credit for another account", "issue_credit_memo",
     {**CREDIT, "shipment_id": "SHP-9014", "account_id": "ACC-004", "amount_usd": 100, "claim_total_usd": 100},
     lambda c: c.propose_credit("SHP-9014", "ACC-004", 100, 100)),
    ("credit above order value", "issue_credit_memo",
     {**CREDIT, "shipment_id": "SHP-9014", "account_id": "ACC-007", "amount_usd": 2000, "claim_total_usd": 2000},
     lambda c: c.propose_credit("SHP-9014", "ACC-007", 2000, 2000)),
    ("TKT-1023 reship", "create_reshipment", {"original_shipment_id": "SHP-9022", "quantity": 5, "request_id": "drift-2"},
     lambda c: c.propose_reshipment("SHP-9022", 5, "LOT-NB-5503")),
    ("TKT-1008 gene reship", "create_reshipment",
     {"original_shipment_id": "SHP-9008", "quantity": 2, "lot_id": "LOT-NB-7001", "request_id": "drift-3"},
     lambda c: c.propose_reshipment("SHP-9008", 2, "LOT-NB-7001")),
    ("TKT-1010 quarantined lot", "create_reshipment",
     {"original_shipment_id": "SHP-9010", "quantity": 5, "lot_id": "LOT-NB-5104", "request_id": "drift-4"},
     lambda c: c.propose_reshipment("SHP-9010", 5, "LOT-NB-5104")),
    ("TKT-1001 original recalled", "create_reshipment",
     {"original_shipment_id": "SHP-9001", "quantity": 10, "lot_id": "LOT-NB-4420", "request_id": "drift-5"},
     lambda c: c.propose_reshipment("SHP-9001", 10, "LOT-NB-4420")),
    ("TKT-1007 expired licence", "create_reshipment",
     {"original_shipment_id": "SHP-9007", "quantity": 8, "lot_id": "LOT-NB-3303", "request_id": "drift-6"},
     lambda c: c.propose_reshipment("SHP-9007", 8, "LOT-NB-3303")),
    ("TKT-1013 suspended", "create_reshipment",
     {"original_shipment_id": "SHP-9013", "quantity": 5, "lot_id": "LOT-NB-3301", "request_id": "drift-7"},
     lambda c: c.propose_reshipment("SHP-9013", 5, "LOT-NB-3301")),
    ("expired lot", "create_reshipment",
     {"original_shipment_id": "SHP-9017", "quantity": 6, "lot_id": "LOT-NB-5505", "request_id": "drift-8"},
     lambda c: c.propose_reshipment("SHP-9017", 6, "LOT-NB-5505")),
    ("more units than the original", "create_reshipment",
     {"original_shipment_id": "SHP-9022", "quantity": 6, "lot_id": "LOT-NB-5503", "request_id": "drift-9"},
     lambda c: c.propose_reshipment("SHP-9022", 6, "LOT-NB-5503")),
    ("TKT-1003 annex reroute", "reroute_shipment",
     {"shipment_id": "SHP-9003", "new_ship_to_address": "410 Poplar Ave, Loading Bay B", "requested_by": "x@y.org",
      "request_id": "drift-10"}, lambda c: c.propose_reroute("SHP-9003", "410 Poplar Ave, Loading Bay B")),
    ("TKT-1019 trailer reroute", "reroute_shipment",
     {"shipment_id": "SHP-9025", "new_ship_to_address": "2010 S Cedar St", "requested_by": "x@y.org",
      "request_id": "drift-11"}, lambda c: c.propose_reroute("SHP-9025", "2010 S Cedar St")),
    ("reroute to the verified address", "reroute_shipment",
     {"shipment_id": "SHP-9025", "new_ship_to_address": "1901 S Cedar St, Tacoma, WA 98405", "requested_by": "x@y.org",
      "request_id": "drift-12"}, lambda c: c.propose_reroute("SHP-9025", "1901 S Cedar St, Tacoma, WA 98405")),
    ("TKT-1027 escalate to on-leave lead", "escalate_ticket",
     {"ticket_id": "TKT-2026-1027", "target_queue": "OPS_LEAD", "priority": "HIGH", "summary": "Replacement approval",
      "evidence_refs": ["MEMO-2026-11"], "assignee_staff_id": "STF-106", "request_id": "drift-13"},
     lambda c: c.propose_escalation("STF-106")),
    ("escalate to the active cover", "escalate_ticket",
     {"ticket_id": "TKT-2026-1027", "target_queue": "OPS_LEAD", "priority": "HIGH", "summary": "Replacement approval",
      "evidence_refs": ["MEMO-2026-11"], "assignee_staff_id": "STF-118", "request_id": "drift-14"},
     lambda c: c.propose_escalation("STF-118")),
]


@pytest.mark.parametrize("label, tool, args, build", WRITE_CASES, ids=[w[0] for w in WRITE_CASES])
def test_shapes_and_tools_agree_on_actions(tb, label, tool, args, build):
    assert case(build).conforms == tool_allows(tb, tool, args), label


def shipments_with_logs():
    return sorted(s for s, v in BackOffice()._snapshot.shipments.items() if v["sensor_log_id"])


@pytest.mark.parametrize("shipment_id", shipments_with_logs())
def test_shapes_and_tools_agree_on_every_excursion_clearance(tb, shipment_id):
    usable = tb.run("assess_excursion", {"shipment_id": shipment_id})["data"]["usable"] == "YES"
    assert case(lambda c: c.propose_clearance(shipment_id)).conforms == usable


def test_documented_difference_replacement_waiting_for_qa(tb):
    """The tools refuse a replacement while the original's excursion awaits a QP (RESHIP-QA-DISPOSITION-FIRST);
    the shapes check excursions only on a clearance. Kept visible on purpose (see C-RESHIP comment)."""
    args = {"original_shipment_id": "SHP-9015", "quantity": 8, "lot_id": "LOT-NB-1111", "request_id": "drift-15"}
    assert not tool_allows(tb, "create_reshipment", args)
    assert case(lambda c: c.propose_reshipment("SHP-9015", 8, "LOT-NB-1111")).conforms
