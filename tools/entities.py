"""Name -> record ID, resolved live against the back office every time. Nothing is cached or copied.

Returns IDs, names and how they matched; never statuses (licence, availability, lot status). Those are read by
the lookup tools at decision time. When more than one record fits, every candidate is returned and nothing is
chosen: the agent asks the customer or uses the ticket's own account_id.
"""
import re

from backoffice import NotFound

from .params import P

STOPWORDS = {"dr", "the", "of", "and", "hub", "our", "at", "from", "for"}
ID_PATTERNS = [("shipment", r"\bSHP-\d{4}\b"), ("account", r"\bACC-\d{3}\b"), ("product", r"\bPRD-\d{3}\b"),
               ("staff", r"\bSTF-\d{3}\b"), ("lot", r"\b(?:LOT-)?NB-\d{4}\b")]
TYPES = ("product", "account", "staff", "hub", "lot", "shipment")


def tokens(text):
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOPWORDS]


def _score(query_tokens, variants):
    """Best match of the query against a record's name variants: exact, all_words, partial or None."""
    best = (None, 0.0)
    for v in variants:
        cand = tokens(v)
        if not cand:
            continue
        if query_tokens == cand:
            return "exact", 1.0
        hit = [q for q in query_tokens if any(c.startswith(q) for c in cand)]
        if len(hit) == len(query_tokens):
            score = 0.5 + 0.4 * len(query_tokens) / len(cand)
            if score > best[1]:
                best = ("all_words", round(score, 3))
        elif hit and best[0] != "all_words":
            score = 0.3 * len(hit) / len(query_tokens)
            if score > best[1]:
                best = ("partial", round(score, 3))
    return best


def _by_id(tb, entity_type, raw):
    ident = raw if not raw.startswith("NB-") else f"LOT-{raw}"
    fetch = {"shipment": lambda: tb.bo.erp.lookup_shipment(shipment_id=ident),
             "account": lambda: tb.bo.erp.lookup_account(account_id=ident),
             "product": lambda: tb.bo.erp.lookup_product(product_id=ident),
             "staff": lambda: tb.bo.staff_directory.get_staff(staff_id=ident),
             "lot": lambda: tb.bo.erp.lookup_inventory_lot(lot_id_or_product_id=ident)}[entity_type]
    try:
        rec = fetch()
    except NotFound:
        return None
    name = rec.get("product_name") or rec.get("account_name") or rec.get("full_name") or ident
    return {"entity_type": entity_type, "id": ident, "name": name, "match": "id", "score": 1.0}


def _candidates(tb, entity_type, text):
    want = lambda t: entity_type in ("any", t)
    if want("product"):
        for p in tb.bo.erp.search_products(text=text):
            name = p["product_name"]
            yield "product", p["product_id"], name, [name, name.split(" (")[0], name.split(" ")[0]], {}
    if want("account"):
        for a in tb.bo.erp.search_accounts(text=text):
            yield "account", a["account_id"], a["account_name"], [a["account_name"]], \
                {"parent_account_id": a["parent_account_id"]}
    if want("staff"):
        for s in tb.bo.staff_directory.search_staff(text=text):
            yield "staff", s["staff_id"], s["full_name"], [s["full_name"]], {"role": s["role"]}
    if want("hub"):
        for hub, names in P["regions"]["hub_names"].items():
            yield "hub", hub, hub, [hub, *names], {}


def resolve(tb, name, entity_type="any"):
    found = []
    for t, pattern in ID_PATTERNS:
        if entity_type in ("any", t):
            for raw in sorted(set(re.findall(pattern, name))):
                hit = _by_id(tb, t, raw)
                if hit:
                    found.append(hit)
    if found:
        resolved = found[0] if len(found) == 1 else None
        return {"resolved": resolved, "ambiguous": len(found) > 1, "candidates": found}

    q = tokens(name)
    for t, ident, label, variants, extra in (_candidates(tb, entity_type, name) if q else []):
        match, score = _score(q, variants)
        if match:
            found.append({"entity_type": t, "id": ident, "name": label, "match": match, "score": score, **extra})
    found.sort(key=lambda c: (-c["score"], c["id"]))
    exact = [c for c in found if c["match"] == "exact"]
    all_words = [c for c in found if c["match"] == "all_words"]
    if len(exact) == 1:
        resolved, ambiguous = exact[0], False
    elif len(exact) > 1:
        resolved, ambiguous = None, True
    elif len(all_words) == 1:
        resolved, ambiguous = all_words[0], False
    else:
        resolved, ambiguous = None, len(all_words) > 1
    return {"resolved": resolved, "ambiguous": ambiguous, "candidates": found[:10]}
