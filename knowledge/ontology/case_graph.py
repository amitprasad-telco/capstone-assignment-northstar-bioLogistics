"""Case graph: live back-office facts for one ticket + the action the agent proposes, validated with SHACL.

    cg = CaseGraph(BackOffice())
    cg.propose_credit("SHP-9004", "ACC-004", amount=22000, claim_total=22000)
    report = cg.validate()           # Report(conforms=False, violations=[C-CREDIT-BLOCKS ...])

The ontology (northstar.ttl) says what things are; the facts come live from the back office (nothing stored);
the numbers come from tools/policy_params.json; the rules are the shapes (shapes.ttl). RDFS inference adds what
the ontology implies, e.g. a gene therapy product is a ControlledProduct, so the licence shape applies to it.
"""
import json
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from pyshacl import validate as shacl_validate
from rdflib import RDF, Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, SH, XSD

HERE = Path(__file__).resolve().parent
ONTOLOGY_PATH = HERE / "northstar.ttl"
SHAPES_PATH = HERE / "shapes.ttl"
POLICY_PATH = HERE.parents[1] / "tools" / "policy_params.json"

NSONT = Namespace("https://northstar-bio.example/ontology#")
NSPOL = Namespace("https://northstar-bio.example/policy#")
NSDATA = Namespace("https://northstar-bio.example/data#")

PRODUCT_CLASS = {"Biologic": NSONT.Biologic, "mRNA_Vaccine": NSONT.MRNAVaccine,
                 "Controlled_Substance": NSONT.ControlledSubstance, "Gene_Therapy": NSONT.GeneTherapy,
                 "Diagnostics_Ambient": NSONT.DiagnosticsAmbient}
LOT_CLASS = {"RELEASED": NSONT.ReleasedLot, "QUARANTINE": NSONT.QuarantinedLot,
             "RECALL": NSONT.RecalledLot, "EXPIRED": NSONT.ExpiredLot}
ROLE_CLASS = {"Tier1_Support_Agent": NSONT.Tier1Agent, "Ops_Team_Lead": NSONT.OpsTeamLead,
              "QA_Qualified_Person": NSONT.QAQualifiedPerson, "Finance_Controller": NSONT.FinanceController,
              "VP_Operations": NSONT.VPOperations, "Compliance_Officer": NSONT.ComplianceOfficer,
              "Carrier_Claims_Specialist": NSONT.CarrierClaimsSpecialist, "Warehouse_Lead": NSONT.WarehouseLead}
LICENCE_CLASS = {"US": NSONT.DEARegistration, "EU": NSONT.EUGDPLicence, "IN": NSONT.CDSCOLicence}
LOT_MENTION = re.compile(r"\b(?:LOT-)?NB-\d{4}\b")

_cache = {}


def _graph(path):
    if path not in _cache:
        g = Graph()
        g.parse(path)
        _cache[path] = g
    return _cache[path]


def ontology():
    return _graph(ONTOLOGY_PATH)


def shapes():
    return _graph(SHAPES_PATH)


def node(kind, ident):
    return NSDATA[f"{kind}/{ident}"]


def dec(x):
    return Literal(str(x), datatype=XSD.decimal)


@dataclass
class Report:
    conforms: bool
    violations: list = field(default_factory=list)

    @property
    def shapes(self):
        return sorted({v["shape"] for v in self.violations})


class CaseGraph:
    def __init__(self, backoffice):
        self.bo = backoffice
        self.g = Graph()
        for prefix, ns in (("nsont", NSONT), ("nspol", NSPOL), ("nsdata", NSDATA), ("dcterms", DCTERMS)):
            self.g.bind(prefix, ns)
        self._seen = set()
        self._n = 0
        self.params = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
        self._add_policy()

    # ---- policy values (numbers live in tools/policy_params.json) -------------------------------------------
    def _add_policy(self):
        p, pol = self.params, NSPOL.current
        today = date.fromisoformat(p["reference_date"])
        tiers = p["credit"]["tiers"]
        for prop, value in (
                (NSPOL.referenceDate, Literal(today, datatype=XSD.date)),
                (NSPOL.shelfLifeCutoff, Literal(today + timedelta(days=p["lots"]["min_shelf_life_days"]), datatype=XSD.date)),
                (NSPOL.freezeThresholdC, dec(p["excursion"]["freeze"]["threshold_c"])),
                (NSPOL.euQpGateHours, dec(p["excursion"]["eu_qp_gate"]["hours"])),
                (NSPOL.tier1MaxUSD, dec(tiers[0]["max_usd"])),
                (NSPOL.opsLeadMaxUSD, dec(tiers[1]["max_usd"])),
                (NSPOL.reshipOpsLeadOverUSD, dec(p["reshipment"]["ops_lead_confirmation_over_usd"]))):
            self.g.add((pol, prop, value))

    def _once(self, key):
        if key in self._seen:
            return False
        self._seen.add(key)
        return True

    # ---- facts, read live from the back office ----------------------------------------------------------
    def add_hub(self, hub):
        n = node("hub", hub)
        if self._once(n):
            self.g.add((n, RDF.type, NSONT.Hub))
            self.g.add((n, NSONT.identifier, Literal(hub)))
            self.g.add((n, NSONT.inJurisdiction, NSONT[self.params["regions"]["hubs"][hub]]))
        return n

    def add_account(self, account_id):
        n = node("account", account_id)
        if not self._once(n):
            return n
        a = self.bo.erp.lookup_account(account_id=account_id)
        g = self.g
        g.add((n, RDF.type, NSONT.Account))
        g.add((n, NSONT.identifier, Literal(account_id)))
        g.add((n, NSONT.accountStatus, Literal(a["account_status"])))
        g.add((n, NSONT.inJurisdiction, NSONT[a["jurisdiction"]]))
        if a["verified_ship_to_address"]:
            g.add((n, NSONT.verifiedShipTo, Literal(a["verified_ship_to_address"])))
        lic = node("licence", a["regulatory_licence_id"])
        g.add((lic, RDF.type, LICENCE_CLASS[a["jurisdiction"]]))
        g.add((lic, NSONT.identifier, Literal(a["regulatory_licence_id"])))
        g.add((lic, NSONT.licenceStatus, Literal(a["licence_status"])))
        g.add((lic, NSONT.licenceExpiry, Literal(date.fromisoformat(a["licence_expiry"]), datatype=XSD.date)))
        g.add((n, NSONT.holdsLicence, lic))
        if a["contract_ref"] and a["contract_ref"] != "INHERIT_PARENT":
            g.add((n, NSONT.hasContract, node("contract", a["contract_ref"])))
            g.add((node("contract", a["contract_ref"]), RDF.type, NSONT.ContractBenefit))
        if a["parent_account_id"]:
            g.add((n, RDF.type, NSONT.ChildFacility))
            parent = self.add_account(a["parent_account_id"])
            g.add((parent, RDF.type, NSONT.ParentAccount))
            g.add((n, NSONT.partOfNetwork, parent))
        return n

    def add_product(self, product_id):
        n = node("product", product_id)
        if not self._once(n):
            return n
        p = self.bo.erp.lookup_product(product_id=product_id)
        g = self.g
        g.add((n, RDF.type, PRODUCT_CLASS[p["product_class"]]))
        g.add((n, NSONT.identifier, Literal(product_id)))
        for prop, key in ((NSONT.minTempC, "min_temp_c"), (NSONT.maxTempC, "max_temp_c"),
                          (NSONT.maxCumulativeExcursionHours, "max_cumulative_excursion_hours")):
            g.add((n, prop, dec(p[key])))
        ceiling = self._peak_ceiling(p)
        if ceiling is not None:
            g.add((n, NSONT.peakCeilingC, dec(ceiling)))
        signoff = self.params["excursion"]["qa_signoff_over_hours"]["by_product"].get(product_id)
        if signoff is not None:
            g.add((n, NSPOL.qaSignoffOverHours, dec(signoff)))
        return n

    def _peak_ceiling(self, p):
        c = self.params["excursion"]["peak_ceilings"]
        if p["product_id"] in c["by_product"]:
            return c["by_product"][p["product_id"]]
        band = [p["min_temp_c"], p["max_temp_c"]]
        return next((x["ceiling_c"] for x in c["by_class_band"]
                     if x["product_class"] == p["product_class"] and x["band_c"] == band), None)

    def add_lot(self, lot_id):
        n = node("lot", lot_id)
        if not self._once(n):
            return n
        lot = self.bo.erp.lookup_inventory_lot(lot_id_or_product_id=lot_id)
        g = self.g
        g.add((n, RDF.type, LOT_CLASS[lot["lot_status"]]))
        g.add((n, NSONT.identifier, Literal(lot_id)))
        g.add((n, NSONT.ofProduct, self.add_product(lot["product_id"])))
        g.add((n, NSONT.heldAt, self.add_hub(lot["hub"])))
        g.add((n, NSONT.expiryDate, Literal(date.fromisoformat(lot["expiry_date"]), datatype=XSD.date)))
        g.add((n, NSONT.usableQty, Literal(lot["usable_qty"], datatype=XSD.integer)))
        g.add((n, NSONT.underLegalFreeze, Literal(lot_id in self.params["lots"]["legal_freeze"])))
        return n

    def add_shipment(self, shipment_id):
        n = node("shipment", shipment_id)
        if not self._once(n):
            return n
        s = self.bo.erp.lookup_shipment(shipment_id=shipment_id)
        g = self.g
        g.add((n, RDF.type, NSONT.Shipment))
        g.add((n, NSONT.identifier, Literal(shipment_id)))
        g.add((n, NSONT.forAccount, self.add_account(s["account_id"])))
        g.add((n, NSONT.ofProduct, self.add_product(s["product_id"])))
        g.add((n, NSONT.fromLot, self.add_lot(s["lot_id"])))
        g.add((n, NSONT.originHub, self.add_hub(s["origin_hub"])))
        g.add((n, NSONT.quantity, Literal(s["quantity"], datatype=XSD.integer)))
        g.add((n, NSONT.orderValueUSD, dec(s["order_value_usd"])))
        g.add((n, NSONT.shipmentStatus, Literal(s["shipment_status"])))
        g.add((n, NSONT.subrogationOpen, Literal(bool(s["subrogation_open"]))))
        memos = self.bo.erp.list_credit_memos(shipment_id=shipment_id)
        g.add((n, NSONT.creditedToDateUSD, dec(round(sum(m["amount_usd"] for m in memos), 2))))
        if s.get("sensor_log_id"):
            log = self.bo.iot_portal.get_sensor_log(sensor_log_id=s["sensor_log_id"])
            ln = node("sensorlog", log["sensor_log_id"])
            g.add((ln, RDF.type, NSONT.SensorLog))
            g.add((n, NSONT.hasSensorLog, ln))
            for prop, key in ((NSONT.priorExcursionHours, "prior_lot_excursion_hours"),
                              (NSONT.currentLegExcursionHours, "current_leg_excursion_hours"),
                              (NSONT.minRecordedC, "min_recorded_c"), (NSONT.maxRecordedC, "max_recorded_c")):
                g.add((ln, prop, dec(log[key])))
            g.add((ln, NSONT.sensorStatus, Literal(log["sensor_status"])))
        for memo in memos:
            self._history(NSONT.CreditMemo, memo["credit_memo_id"], n, amount=memo["amount_usd"])
        for rs in self.bo.erp.list_reshipments(original_shipment_id=shipment_id):
            self._history(NSONT.Replacement, rs["reshipment_id"], n)
        return n

    def _history(self, cls, ident, shipment, amount=None):
        a = node("action", ident)
        self.g.add((a, RDF.type, cls))
        self.g.add((a, NSONT.proposed, Literal(False)))
        self.g.add((a, NSONT.concernsShipment, shipment))
        if amount is not None:
            self.g.add((a, NSONT.amountUSD, dec(amount)))

    def add_staff(self, staff_id):
        n = node("staff", staff_id)
        if not self._once(n):
            return n
        s = self.bo.staff_directory.get_staff(staff_id=staff_id)
        g = self.g
        g.add((n, RDF.type, NSONT.StaffMember))
        g.add((n, RDF.type, ROLE_CLASS[s["role"]]))
        g.add((n, NSONT.identifier, Literal(staff_id)))
        g.add((n, NSONT.availability, Literal(s["availability_status"])))
        g.add((n, NSONT.maxCreditApprovalUSD, dec(s["max_credit_approval_usd"])))
        g.add((n, NSONT.canApproveQARelease, Literal(bool(s["can_approve_qa_release"]))))
        g.add((n, NSONT.primaryHub, self.add_hub(s["primary_hub"])))
        return n

    def add_ticket(self, ticket_id):
        n = node("ticket", ticket_id)
        if not self._once(n):
            return n
        t = self.bo.inbox.get_ticket(ticket_id=ticket_id)
        self.g.add((n, RDF.type, NSONT.Ticket))
        self.g.add((n, NSONT.identifier, Literal(ticket_id)))
        if t["account_id"]:
            self.g.add((n, NSONT.fromAccount, self.add_account(t["account_id"])))
        for raw in sorted(set(LOT_MENTION.findall(f"{t['subject']} {t['body']}"))):
            lot_id = raw if raw.startswith("LOT-") else f"LOT-{raw}"
            self.g.add((n, NSONT.mentionsLot, self.add_lot(lot_id)))
        return n

    # ---- proposed actions -------------------------------------------------------------------------------
    def _action(self, cls, approvers=(), source="approval_card", ticket_id=None):
        self._n += 1
        a = node("proposed", self._n)
        self.g.add((a, RDF.type, cls))
        self.g.add((a, NSONT.proposed, Literal(True)))
        self.g.add((a, NSONT.approvalSource, Literal(source)))
        for sid in approvers:
            self.g.add((a, NSONT.approvedBy, self.add_staff(sid)))
        if ticket_id:
            self.g.add((a, NSONT.forTicket, self.add_ticket(ticket_id)))
        return a

    def propose_credit(self, shipment_id, account_id, amount, claim_total, approvers=(), source="approval_card"):
        a = self._action(NSONT.CreditMemo, approvers, source)
        self.g.add((a, NSONT.concernsShipment, self.add_shipment(shipment_id)))
        self.g.add((a, NSONT.creditedAccount, self.add_account(account_id)))
        self.g.add((a, NSONT.amountUSD, dec(amount)))
        self.g.add((a, NSONT.claimTotalUSD, dec(claim_total)))
        return a

    def propose_reshipment(self, original_shipment_id, quantity, lot_id, approvers=(), source="approval_card"):
        a = self._action(NSONT.Replacement, approvers, source)
        ship = self.add_shipment(original_shipment_id)
        lot = self.add_lot(lot_id)
        price = self.bo.erp.lookup_product(product_id=self.bo.erp.lookup_shipment(
            shipment_id=original_shipment_id)["product_id"])["unit_price_usd"]
        self.g.add((a, NSONT.concernsShipment, ship))
        self.g.add((a, NSONT.fromLot, lot))
        self.g.add((a, NSONT.quantity, Literal(quantity, datatype=XSD.integer)))
        self.g.add((a, NSONT.amountUSD, dec(round(quantity * price, 2))))
        return a

    def propose_reroute(self, shipment_id, new_address, approvers=(), source="approval_card"):
        a = self._action(NSONT.Redirect, approvers, source)
        self.g.add((a, NSONT.concernsShipment, self.add_shipment(shipment_id)))
        self.g.add((a, NSONT.shipsTo, Literal(new_address)))
        return a

    def propose_clearance(self, shipment_id, approvers=(), source="approval_card"):
        a = self._action(NSONT.ExcursionClearance, approvers, source)
        self.g.add((a, NSONT.concernsShipment, self.add_shipment(shipment_id)))
        return a

    def propose_quarantine_release(self, lot_id, approvers=(), source="approval_card"):
        a = self._action(NSONT.QuarantineRelease, approvers, source)
        self.g.add((a, NSONT.concernsLot, self.add_lot(lot_id)))
        return a

    def propose_escalation(self, assignee_id, ticket_id=None):
        a = self._action(NSONT.Escalation, (), "approval_card", ticket_id)
        self.g.add((a, NSONT.assignee, self.add_staff(assignee_id)))
        return a

    def propose_reply(self, cited_documents, ticket_id=None):
        """cited_documents: [{"doc_id", "version", "status": "IN_FORCE" | "EXCLUDED"}] from search_policy."""
        a = self._action(NSONT.Reply, (), "approval_card", ticket_id)
        for d in cited_documents:
            doc = node("document", f"{d['doc_id']}_v{d.get('version') or 'na'}")
            self.g.add((doc, RDF.type, NSONT.Document))
            self.g.add((doc, NSONT.identifier, Literal(d["doc_id"])))
            self.g.add((doc, NSONT.version, Literal(str(d.get("version")))))
            self.g.add((doc, NSONT.docStatus, Literal(d["status"])))
            self.g.add((a, NSONT.cites, doc))
        return a

    def log_recall(self, ticket_id, staff_id):
        a = self._action(NSONT.RecallLog, (), "approval_card", ticket_id)
        self.g.add((a, NSONT.loggedTo, self.add_staff(staff_id)))
        return a

    # ---- validation -------------------------------------------------------------------------------------
    def validate(self):
        conforms, results, _ = shacl_validate(self.g, shacl_graph=shapes(), ont_graph=ontology(),
                                              inference="rdfs", advanced=True, allow_warnings=True)
        if not isinstance(results, Graph):
            raise RuntimeError(f"SHACL shapes could not be evaluated: {results}")
        sg = shapes()
        out = []
        for r in results.subjects(RDF.type, SH.ValidationResult):
            if (None, SH.detail, r) in results:
                continue
            source = results.value(r, SH.sourceShape)
            shape = source if isinstance(source, URIRef) else sg.value(None, SH.property, source)
            if not isinstance(shape, URIRef):
                shape = sg.value(None, SH.sparql, source) or shape
            focus = results.value(r, SH.focusNode)
            message = re.sub(r"https://northstar-bio\.example/data#\w+/", "", str(results.value(r, SH.resultMessage) or ""))
            out.append({"shape": str(shape).split("#")[-1] if isinstance(shape, URIRef) else str(shape),
                        "focus": re.sub(r".*#", "", str(focus)),
                        "message": message,
                        "never_event": str(sg.value(shape, NSONT.neverEvent) or ""),
                        "source": str(sg.value(shape, DCTERMS.source) or "")})
        out = [v for v in out if v["shape"].startswith("C-")] or out
        out.sort(key=lambda v: (v["shape"], v["message"]))
        return Report(conforms=bool(conforms), violations=out)

    def inferred(self):
        """The case graph with OWL-RL inference applied: shows what the ontology implies (e.g. inherited contracts)."""
        import owlrl
        g = Graph()
        for t in self.g:
            g.add(t)
        for t in ontology():
            g.add(t)
        owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(g)
        return g
