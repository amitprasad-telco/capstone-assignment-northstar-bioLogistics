"""Loads the 1 Dec 2026 handover snapshot into memory.

Only types are converted (numbers, booleans, empty strings to None). No business meaning is added here:
the exports are kept as Northstar's systems hold them.
"""
import csv
import json
from dataclasses import dataclass, field
from email import policy
from email.parser import BytesParser

from . import config


def _none_if_empty(value):
    return value if value not in ("", None) else None


def _bool(value):
    return str(value).strip().lower() == "true"


def _read_csv(name):
    with open(config.EXPORTS_DIR / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_accounts():
    rows = {}
    for r in _read_csv("accounts.csv"):
        r = {k: _none_if_empty(v) for k, v in r.items()}
        rows[r["account_id"]] = r
    return rows


def load_products():
    rows = {}
    for r in _read_csv("products.csv"):
        rows[r["product_id"]] = {
            **r,
            "min_temp_c": float(r["min_temp_c"]),
            "max_temp_c": float(r["max_temp_c"]),
            "max_cumulative_excursion_hours": float(r["max_cumulative_excursion_hours"]),
            "unit_price_usd": float(r["unit_price_usd"]),
            "is_controlled": _bool(r["is_controlled"]),
        }
    return rows


def load_lots():
    rows = {}
    for r in _read_csv("inventory_lots.csv"):
        rows[r["lot_id"]] = {
            **r,
            "usable_qty": int(r["usable_qty"]),
            "quarantined_or_blocked_qty": int(r["quarantined_or_blocked_qty"]),
        }
    return rows


def load_shipments():
    rows = {}
    for r in _read_csv("shipments.csv"):
        rows[r["shipment_id"]] = {
            **r,
            "quantity": int(r["quantity"]),
            "order_value_usd": float(r["order_value_usd"]),
            "subrogation_open": _bool(r["subrogation_open"]),
        }
    return rows


def load_staff():
    rows = {}
    for r in _read_csv("staff_authority.csv"):
        rows[r["staff_id"]] = {
            **r,
            "max_credit_approval_usd": float(r["max_credit_approval_usd"]),
            "can_approve_qa_release": _bool(r["can_approve_qa_release"]),
            "can_approve_controlled_override": _bool(r["can_approve_controlled_override"]),
        }
    return rows


def load_sensor_logs():
    return {r["sensor_log_id"]: r for r in _read_json(config.EXPORTS_DIR / "temperature_logs.json")}


def load_cover():
    with open(config.ROTA_PATH, encoding="utf-8", newline="") as f:
        return [dict(r) for r in csv.DictReader(f)]


def load_documents():
    """SharePoint files as stored: file name, title line and full text. Status is not interpreted here."""
    docs = {}
    for path in sorted(config.POLICIES_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        title = next((ln.lstrip("# ").strip() for ln in text.splitlines() if ln.startswith("#")), path.stem)
        docs[path.name] = {"file_name": path.name, "title": title, "text": text}
    return docs


def load_tickets():
    with open(config.INBOX_DIR / "tickets_sample_inbox.jsonl", encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    return {r["ticket_id"]: {**r, "account_id": _none_if_empty(r.get("account_id")),
                             "shipment_id": _none_if_empty(r.get("shipment_id"))} for r in rows}


def load_emails():
    emails = {}
    for path in sorted(config.INBOX_DIR.glob("*.eml")):
        with open(path, "rb") as f:
            msg = BytesParser(policy=policy.default).parse(f)
        emails[path.name] = {
            "file_name": path.name,
            "from": str(msg["From"]),
            "to": str(msg["To"]),
            "date": str(msg["Date"]),
            "subject": str(msg["Subject"]),
            "body": msg.get_body(preferencelist=("plain",)).get_content().strip(),
        }
    return emails


@dataclass
class Snapshot:
    accounts: dict
    products: dict
    lots: dict
    shipments: dict
    staff: dict
    sensor_logs: dict
    regulatory_rules: dict
    api_spec: dict
    documents: dict
    tickets: dict
    emails: dict
    cover: list = field(default_factory=list)
    integrity_issues: list = field(default_factory=list)
    data_findings: list = field(default_factory=list)


def check_integrity(s):
    """Cross-export links that must resolve for the systems to work.

    Returns (issues, findings): issues are broken links; findings are odd-but-valid records worth raising
    with the data owner (e.g. a shipment leaving a hub other than the one holding its lot).
    """
    issues, findings = [], []
    for a in s.accounts.values():
        if a["parent_account_id"] and a["parent_account_id"] not in s.accounts:
            issues.append(f"{a['account_id']}: parent {a['parent_account_id']} missing")
    for lot in s.lots.values():
        if lot["product_id"] not in s.products:
            issues.append(f"{lot['lot_id']}: product {lot['product_id']} missing")
    for sh in s.shipments.values():
        sid = sh["shipment_id"]
        for key, table in (("account_id", s.accounts), ("product_id", s.products),
                           ("lot_id", s.lots), ("sensor_log_id", s.sensor_logs)):
            if sh[key] not in table:
                issues.append(f"{sid}: {key} {sh[key]} missing")
        lot = s.lots.get(sh["lot_id"])
        if lot and lot["product_id"] != sh["product_id"]:
            issues.append(f"{sid}: lot {sh['lot_id']} is {lot['product_id']}, shipment says {sh['product_id']}")
        if lot and lot["hub"] != sh["origin_hub"]:
            findings.append(f"{sid}: ships from {sh['origin_hub']} but lot {sh['lot_id']} is held at {lot['hub']}")
    for log in s.sensor_logs.values():
        sh = s.shipments.get(log["shipment_id"])
        if sh is None:
            issues.append(f"{log['sensor_log_id']}: shipment {log['shipment_id']} missing")
        elif sh["sensor_log_id"] != log["sensor_log_id"] or sh["lot_id"] != log["lot_id"]:
            issues.append(f"{log['sensor_log_id']}: does not match shipment {sh['shipment_id']}")
    for t in s.tickets.values():
        if t["account_id"] and t["account_id"] not in s.accounts:
            issues.append(f"{t['ticket_id']}: account {t['account_id']} missing")
        if t["shipment_id"] and t["shipment_id"] not in s.shipments:
            issues.append(f"{t['ticket_id']}: shipment {t['shipment_id']} missing")
    for c in s.cover:
        for key in ("staff_id", "covered_by"):
            if c[key] not in s.staff:
                issues.append(f"cover rota: {key} {c[key]} missing")
        if c["staff_id"] in s.staff and c["covered_by"] in s.staff and \
                s.staff[c["staff_id"]]["role"] != s.staff[c["covered_by"]]["role"]:
            issues.append(f"cover rota: {c['covered_by']} does not hold {c['staff_id']}'s role")
    return issues, findings


def load_snapshot():
    s = Snapshot(
        accounts=load_accounts(),
        products=load_products(),
        lots=load_lots(),
        shipments=load_shipments(),
        staff=load_staff(),
        sensor_logs=load_sensor_logs(),
        regulatory_rules=_read_json(config.EXPORTS_DIR / "regulatory_rules.json"),
        api_spec=_read_json(config.EXPORTS_DIR / "legacy_erp_api_spec.json"),
        documents=load_documents(),
        tickets=load_tickets(),
        emails=load_emails(),
        cover=load_cover(),
    )
    s.integrity_issues, s.data_findings = check_integrity(s)
    return s
