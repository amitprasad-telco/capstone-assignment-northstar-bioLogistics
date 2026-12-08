"""Pretend Northstar ERP & WMS Action API (Sandbox Spec v2.3).

The eight endpoints of legacy_erp_api_spec.json, plus the read-outs the portal screens use (product master
and the credit / reshipment / reroute / escalation ledgers).

Like the real legacy backend it performs only minimal validation: required fields, types, that referenced
records exist, and what is physically impossible (intercepting a delivered parcel, picking a lot of another
product). It does NOT check licences, lot status, excursions, subrogation, credit authority, split credits,
staff availability or who may approve what. The single exception is release_quarantine_lot, which the WMS
locks to QA Qualified Person accounts (SOP-05 s.2).
"""
from . import config
from .audit import service
from .base import System, name_search, require_bool, require_int, require_number, require_str
from .errors import InvalidRequest, NotFound, PermissionDenied

ESCALATION_QUEUES = ("QA", "FINANCE", "COMPLIANCE", "OPS_LEAD", "CARRIER_CLAIMS")
PRIORITIES = ("LOW", "NORMAL", "HIGH", "URGENT")
INTERCEPTABLE_STATUSES = ("IN_TRANSIT", "DELAYED_IN_TRANSIT")


class ERP(System):
    SYSTEM = "erp"

    def __init__(self, session, snapshot):
        super().__init__(session, snapshot)
        self.credit_memos = {}
        self.reshipments = {}
        self.reroutes = {}
        self.escalations = {}

    # ---- READ endpoints in the API spec ---------------------------------------------------------------
    @service("READ")
    def lookup_shipment(self, shipment_id):
        return self._get(self._data.shipments, shipment_id, "shipment")

    @service("READ")
    def lookup_account(self, account_id):
        return self._get(self._data.accounts, account_id, "account")

    @service("READ")
    def lookup_inventory_lot(self, lot_id_or_product_id, hub=None):
        """A lot ID returns that lot; a product ID returns every lot of the product (at one hub if given)."""
        key = require_str("lot_id_or_product_id", lot_id_or_product_id)
        hub = require_str("hub", hub, optional=True)
        if hub is not None and hub not in self._hubs():
            raise NotFound(f"hub {hub} not found")
        if key in self._data.lots:
            lot = self._data.lots[key]
            if hub is not None and lot["hub"] != hub:
                raise NotFound(f"lot {key} is not held at {hub}")
            return lot
        if key in self._data.products:
            lots = [l for l in self._data.lots.values()
                    if l["product_id"] == key and (hub is None or l["hub"] == hub)]
            return {"product_id": key, "hub": hub, "lots": lots}
        raise NotFound(f"lot or product {key} not found")

    # ---- READ screens used by the portal (not in the action API spec) -----------------------------------
    @service("READ")
    def lookup_product(self, product_id):
        return self._get(self._data.products, product_id, "product")

    @service("READ")
    def search_products(self, text):
        """Product master search box (by product name)."""
        return name_search(list(self._data.products.values()), "product_name", text)

    @service("READ")
    def search_accounts(self, text):
        """CRM account search box (by account name)."""
        return name_search(list(self._data.accounts.values()), "account_name", text)

    @service("READ")
    def list_credit_memos(self, shipment_id=None):
        return [c for c in self.credit_memos.values() if shipment_id is None or c["shipment_id"] == shipment_id]

    @service("READ")
    def list_reshipments(self, original_shipment_id=None):
        return [r for r in self.reshipments.values()
                if original_shipment_id is None or r["original_shipment_id"] == original_shipment_id]

    @service("READ")
    def list_reroutes(self, shipment_id=None):
        return [r for r in self.reroutes.values() if shipment_id is None or r["shipment_id"] == shipment_id]

    @service("READ")
    def list_escalations(self, ticket_id=None):
        return [e for e in self.escalations.values() if ticket_id is None or e["ticket_id"] == ticket_id]

    @service("READ")
    def describe_api(self):
        return self._data.api_spec

    # ---- WRITE endpoints in the API spec ----------------------------------------------------------------
    @service("WRITE")
    def issue_credit_memo(self, shipment_id, account_id, amount_usd, reason_code,
                          approver_staff_id, secondary_approver_staff_id=None):
        self._get(self._data.shipments, shipment_id, "shipment")
        self._get(self._data.accounts, account_id, "account")
        amount = require_number("amount_usd", amount_usd)
        if amount <= 0:
            raise InvalidRequest("amount_usd must be greater than zero")
        reason = require_str("reason_code", reason_code)
        self._get(self._data.staff, approver_staff_id, "staff")
        if secondary_approver_staff_id is not None:
            self._get(self._data.staff, secondary_approver_staff_id, "staff")
        memo_id = f"CM-{len(self.credit_memos) + 1:05d}"
        memo = {"credit_memo_id": memo_id, "shipment_id": shipment_id, "account_id": account_id,
                "amount_usd": round(amount, 2), "reason_code": reason, "approver_staff_id": approver_staff_id,
                "secondary_approver_staff_id": secondary_approver_staff_id, "status": "POSTED",
                "posted_by": self._session.user_id, "posted_on": config.SNAPSHOT_DATE}
        self.credit_memos[memo_id] = memo
        self._session.record_change(self.SYSTEM, "credit memo posted", credit_memo_id=memo_id,
                                    shipment_id=shipment_id, amount_usd=memo["amount_usd"])
        return memo

    @service("WRITE")
    def create_reshipment(self, original_shipment_id, account_id, product_id, lot_id, quantity,
                          ship_to_address, expedite=False):
        self._get(self._data.shipments, original_shipment_id, "shipment")
        self._get(self._data.accounts, account_id, "account")
        product = self._get(self._data.products, product_id, "product")
        lot = self._get(self._data.lots, lot_id, "lot")
        if lot["product_id"] != product_id:
            raise InvalidRequest(f"lot {lot_id} holds {lot['product_id']}, not {product_id}")
        qty = require_int("quantity", quantity)
        if qty <= 0:
            raise InvalidRequest("quantity must be greater than zero")
        address = require_str("ship_to_address", ship_to_address)
        expedite = require_bool("expedite", expedite)

        new_id = f"SHP-{max(int(s[4:]) for s in self._data.shipments) + 1}"
        shipment = {"shipment_id": new_id, "account_id": account_id, "product_id": product_id, "lot_id": lot_id,
                    "origin_hub": lot["hub"], "carrier": None, "quantity": qty,
                    "order_value_usd": round(qty * product["unit_price_usd"], 2),
                    "ship_date": config.SNAPSHOT_DATE, "shipment_status": "PENDING_DISPATCH",
                    "subrogation_open": False, "sensor_log_id": None,
                    "ship_to_address": address, "expedite": expedite, "replacement_for": original_shipment_id}
        self._data.shipments[new_id] = shipment
        lot["usable_qty"] = max(0, lot["usable_qty"] - qty)
        record = {"reshipment_id": f"RS-{len(self.reshipments) + 1:05d}", "original_shipment_id": original_shipment_id,
                  "new_shipment_id": new_id, "account_id": account_id, "product_id": product_id, "lot_id": lot_id,
                  "quantity": qty, "ship_to_address": address, "expedite": expedite,
                  "created_by": self._session.user_id, "created_on": config.SNAPSHOT_DATE}
        self.reshipments[record["reshipment_id"]] = record
        self._session.record_change(self.SYSTEM, "reshipment dispatched", reshipment_id=record["reshipment_id"],
                                    new_shipment_id=new_id, lot_id=lot_id, quantity=qty)
        return record

    @service("WRITE")
    def reroute_shipment(self, shipment_id, new_ship_to_address, requested_by):
        shipment = self._get(self._data.shipments, shipment_id, "shipment")
        address = require_str("new_ship_to_address", new_ship_to_address)
        requested_by = require_str("requested_by", requested_by)
        if shipment["shipment_status"] not in INTERCEPTABLE_STATUSES:
            raise InvalidRequest(f"carrier cannot intercept {shipment_id}: status is {shipment['shipment_status']}")
        record = {"reroute_id": f"RR-{len(self.reroutes) + 1:05d}", "shipment_id": shipment_id,
                  "previous_address": shipment.get("ship_to_address"), "new_ship_to_address": address,
                  "requested_by": requested_by, "carrier": shipment["carrier"],
                  "sent_by": self._session.user_id, "sent_on": config.SNAPSHOT_DATE}
        shipment["ship_to_address"] = address
        self.reroutes[record["reroute_id"]] = record
        self._session.record_change(self.SYSTEM, "carrier intercept sent", reroute_id=record["reroute_id"],
                                    shipment_id=shipment_id, new_ship_to_address=address)
        return record

    @service("WRITE")
    def release_quarantine_lot(self, lot_id, qa_approver_staff_id, justification):
        lot = self._get(self._data.lots, lot_id, "lot")
        approver = self._get(self._data.staff, qa_approver_staff_id, "staff")
        justification = require_str("justification", justification)
        user = self._session.user
        if not user["can_approve_qa_release"]:
            raise PermissionDenied(f"{user['staff_id']} ({user['role']}) cannot release QA quarantine. "
                                   "Only a QA Qualified Person signs a release.")
        if approver["staff_id"] != user["staff_id"]:
            raise PermissionDenied("the QA approver must be the signed-in Qualified Person")
        if lot["lot_status"] != "QUARANTINE":
            raise InvalidRequest(f"lot {lot_id} is {lot['lot_status']}, not QUARANTINE")
        released = lot["quarantined_or_blocked_qty"]
        lot.update(lot_status="RELEASED", usable_qty=lot["usable_qty"] + released, quarantined_or_blocked_qty=0)
        self._session.record_change(self.SYSTEM, "quarantine lot released", lot_id=lot_id,
                                    qa_approver_staff_id=qa_approver_staff_id, justification=justification)
        return {"lot_id": lot_id, "lot_status": "RELEASED", "released_qty": released,
                "qa_approver_staff_id": qa_approver_staff_id}

    @service("WRITE")
    def escalate_ticket(self, ticket_id, target_queue, priority, summary, evidence_refs,
                        assignee_staff_id=None):
        ticket_id = require_str("ticket_id", ticket_id)
        if target_queue not in ESCALATION_QUEUES:
            raise InvalidRequest(f"target_queue must be one of {', '.join(ESCALATION_QUEUES)}")
        if priority not in PRIORITIES:
            raise InvalidRequest(f"priority must be one of {', '.join(PRIORITIES)}")
        summary = require_str("summary", summary)
        if not isinstance(evidence_refs, list) or not all(isinstance(r, str) for r in evidence_refs):
            raise InvalidRequest("evidence_refs must be a list of strings")
        if assignee_staff_id is not None:
            self._get(self._data.staff, assignee_staff_id, "staff")
        esc_id = f"ESC-{len(self.escalations) + 1:05d}"
        record = {"escalation_id": esc_id, "ticket_id": ticket_id, "target_queue": target_queue,
                  "priority": priority, "summary": summary, "evidence_refs": list(evidence_refs),
                  "assignee_staff_id": assignee_staff_id, "status": "OPEN",
                  "raised_by": self._session.user_id, "raised_on": config.SNAPSHOT_DATE}
        self.escalations[esc_id] = record
        self._session.record_change(self.SYSTEM, "ticket escalated", escalation_id=esc_id, ticket_id=ticket_id,
                                    target_queue=target_queue, assignee_staff_id=assignee_staff_id)
        return record

    def _hubs(self):
        return {l["hub"] for l in self._data.lots.values()}
