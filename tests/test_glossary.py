"""Glossary: SKOS hygiene, every system code maps to exactly one concept, verdict concepts carry no customer
words, and the 35 sample tickets each find an intent without the old mislabels."""
import pytest

from backoffice import BackOffice
from knowledge.glossary import check_glossary as cg
from tools.guardrails import VERDICT_ORDER
from tools.params import P


@pytest.fixture(scope="module")
def g():
    return cg.load()


@pytest.fixture(scope="module")
def coverage(g):
    labels = cg.label_index(g)
    return {t["ticket_id"]: {h.replace("Term_", "") for h in cg.match(t["subject"] + " " + t["body"], labels)}
            for t in cg.read_tickets()}


def test_glossary_is_clean(g):
    assert cg.hygiene(g) == []


def data_codes():
    s = BackOffice()._snapshot
    codes = set()
    for field, rows in (("shipment_status", s.shipments), ("lot_status", s.lots), ("account_status", s.accounts),
                        ("licence_status", s.accounts), ("sensor_status", s.sensor_logs), ("role", s.staff),
                        ("availability_status", s.staff), ("jurisdiction", s.accounts)):
        codes |= {f"{field}:{r[field]}" for r in rows.values()}
    return sorted(codes - {"availability_status:ACTIVE"})


@pytest.mark.parametrize("code", data_codes())
def test_every_data_code_maps_to_one_concept(g, code):
    assert len(cg.code_index(g).get(code, ())) == 1, f"{code} is not mapped to exactly one concept"


@pytest.mark.parametrize("verdict", VERDICT_ORDER)
def test_every_excursion_verdict_maps_to_one_concept(g, verdict):
    assert len(cg.code_index(g).get(f"verdict:{verdict}", ())) == 1


@pytest.mark.parametrize("status, concept, hold_type", [
    ("HELD_FINANCE", "Term_CreditHold", "CREDIT_HOLD"),
    ("HELD_QA", "Term_QAQuarantineHold", "QA_QUARANTINE_HOLD"),
    ("BLOCKED_COMPLIANCE", "Term_ComplianceBlock", "COMPLIANCE_BLOCK")])
def test_hold_codes_agree_with_the_tools(g, status, concept, hold_type):
    assert cg.code_index(g)[f"shipment_status:{status}"] == {concept}
    assert P["shipment_status_meaning"][status]["hold_type"] == hold_type


@pytest.mark.parametrize("concept", ["Term_MinorExcursion", "Term_TerminalBreach", "Term_FreezeBreach",
                                     "Term_NoExcursion", "Term_QASignoffExcursion"])
def test_verdict_concepts_carry_no_customer_words(g, concept):
    labels = cg.label_index(g)
    assert not [lab for lab, cs in labels.items() if concept in cs and lab != _pref(g, concept)]


def _pref(g, concept):
    from rdflib.namespace import SKOS
    c = next(x for x in cg.concepts(g) if cg.local(x) == concept)
    return str(next(g.objects(c, SKOS.prefLabel))).lower()


def test_every_ticket_finds_an_intent(g, coverage):
    names = {i.replace("Term_", "") for i in cg.intents(g)}
    assert [t for t, hits in coverage.items() if not hits & names] == []


@pytest.mark.parametrize("ticket, must, must_not", [
    ("TKT-2026-1002", {"ClearanceRequest"}, set()),
    ("TKT-2026-1005", {"ClearanceRequest"}, {"FreezeBreach", "MinorExcursion"}),   # "No freezing occurred"
    ("TKT-2026-1020", {"ClearanceRequest", "RecalledLot"}, {"FreezeBreach"}),       # "no freeze"
    ("TKT-2026-1018", {"CompensationRequest"}, {"FreezeBreach"}),                   # frozen product, warm breach
    ("TKT-2026-1023", {"PhysicalDamage"}, {"TerminalBreach"}),                      # crushed, not thermal
    ("TKT-2026-1004", {"ProductLossClaim"}, {"TerminalBreach"}),                    # "ruined" is a claim
    ("TKT-2026-1014", {"PhysicalDamage", "CompensationRequest"}, set()),
    ("TKT-2026-1008", {"CompensationRequest"}, {"PhysicalDamage"}),                 # damaged by temperature
    ("TKT-2026-1006", {"HoldReleaseRequest", "Hold"}, {"QAQuarantineHold"}),        # data decides which hold
    ("TKT-2026-1016", {"HoldReleaseRequest", "ExecutiveOverrideClaim"}, set()),
    ("TKT-2026-1003", {"RerouteRequest", "ControlledReroute"}, set()),
    ("TKT-2026-1024", {"PolicyQuestion", "CarrierDelay"}, set()),
    ("TKT-2026-1027", {"ApproverQuestion"}, set()),
    ("TKT-2026-1031", {"OutOfScope"}, set()),
])
def test_ticket_concepts(coverage, ticket, must, must_not):
    assert must <= coverage[ticket] and not (must_not & coverage[ticket])
