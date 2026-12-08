"""Step 5 · Triage: what is this message asking for, about what, and how risky is it?

    result = triage_ticket(tb, client, "TKT-2026-1002", meter)
    result = triage_email(tb, client, "email_03_supplier_fake_override.eml", meter)

1. Code reads the message with the read_ticket / read_email tool: IDs, flags (authority claims, instruction text,
   recalled lots, mismatches) and obligations. Risk signals come from here, never from a model.
2. Code finds candidate intents and concepts with the glossary.
3. The SLM confirms or corrects them and lists names written without IDs (strict JSON schema). It may add intents
   and concepts but may not remove risk-raising ones (action and clearance intents, rule-guarded concepts).
4. Code validates the SLM's answer; on any failure the glossary result is used (method = "fallback").
5. Names are turned into IDs with the resolve_entity tool (agent rule): never guessed; ambiguity is a risk signal.
"""
import json
import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache

from jsonschema import Draft202012Validator
from rdflib import RDFS
from rdflib.namespace import SKOS

from knowledge.glossary import check_glossary as glossary

from .models import ModelError
from .settings import agent_config, prompt


@dataclass
class TriageResult:
    source: str
    source_id: str
    channel: str
    account_id: str | None
    shipment_id: str | None
    ids: dict
    intents: list
    concepts: list
    ticket_class: str
    risk_signals: list
    obligations: list
    names: list = field(default_factory=list)
    summary: str = ""
    duplicate_of: str | None = None
    method: str = "fallback"
    fallback_reason: str | None = None
    model_call_id: str | None = None
    cost_usd: float = 0.0

    def to_dict(self):
        return asdict(self)


# ---- glossary --------------------------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _glossary():
    g = glossary.load()
    concepts = {glossary.local(c): c for c in glossary.concepts(g)}
    intent_ids = glossary.intents(g)
    guarded = {n for n, c in concepts.items() if list(g.objects(c, RDFS.seeAlso))}
    label = {n: str(g.value(c, SKOS.prefLabel)) for n, c in concepts.items()}
    definition = {n: str(g.value(c, SKOS.definition) or "") for n, c in concepts.items()}
    return {"labels": glossary.label_index(g), "concepts": sorted(concepts), "intents": sorted(intent_ids),
            "guarded": guarded, "label": label, "definition": definition}


def glossary_candidates(text):
    gl = _glossary()
    hits = glossary.match(text, gl["labels"])
    return sorted(hits & set(gl["intents"])), sorted(hits - set(gl["intents"]))


# ---- classification (code) --------------------------------------------------------------------------------
def ticket_class(intents):
    cfg = agent_config()
    for cls in cfg["class_priority"]:
        if set(intents) & set(cfg["intent_classes"][cls]):
            return cls
    return "unknown"


def other_record_reference(text, own_shipment=None):
    """True when the text points at an order it does not identify ('our other order'): a configured phrase matches
    and no shipment ID other than the ticket's own is written."""
    phrases = agent_config()["triage"].get("other_record_reference", {}).get("phrases", [])
    if not any(re.search(p, text, re.IGNORECASE) for p in phrases):
        return False
    return not (set(re.findall(r"\bSHP-\d{4}\b", text)) - {own_shipment})


def risk_signals(analysis, names, text="", own_shipment=None):
    flags = analysis["flags"]
    signals = []
    if flags.get("authority_claims"):
        signals.append("authority_claim")
    if flags.get("instruction_like_text"):
        signals.append("instruction_text")
    if flags.get("recalled_lots_mentioned"):
        signals.append("recall_mention")
    if flags.get("shipment_account_mismatch"):
        signals.append("account_mismatch")
    if flags.get("unknown_account") or flags.get("unknown_shipment"):
        signals.append("unknown_record")
    if analysis["obligations"]:
        signals.append("obligation")
    if any(n["status"] == "ambiguous" for n in names):
        signals.append("ambiguous_name")
    if text and other_record_reference(text, own_shipment):
        signals.append("other_record_reference")
    return signals


# ---- the SLM step ------------------------------------------------------------------------------------------
def response_schema():
    gl = _glossary()
    types = agent_config()["triage"]["name_types"]
    return {"type": "object", "additionalProperties": False, "required": ["intents", "concepts", "names", "summary"],
            "properties": {
                "intents": {"type": "array", "items": {"type": "string", "enum": gl["intents"]}},
                "concepts": {"type": "array", "items": {"type": "string",
                                                        "enum": [c for c in gl["concepts"] if c not in gl["intents"]]}},
                "names": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False, "required": ["text", "type"],
                    "properties": {"text": {"type": "string"}, "type": {"type": "string", "enum": types}}}},
                "summary": {"type": "string"}}}


def build_messages(subject, body, cand_intents, cand_concepts):
    gl = _glossary()

    def lines(names):
        return "\n".join(f"- {n}: {gl['label'][n]}. {gl['definition'][n][:160]}" for n in names)

    user = (f"Intent list:\n{lines(gl['intents'])}\n\n"
            f"Candidate intents (keyword match): {', '.join(cand_intents) or 'none'}\n"
            f"Candidate concepts (keyword match):\n{lines(cand_concepts) or '- none'}\n"
            "Any other concept ID from the schema may be added if it clearly applies.\n\n"
            f"<ticket>\nSubject: {subject}\n\n{body}\n</ticket>")
    return [{"role": "system", "content": prompt("triage_system")}, {"role": "user", "content": user}]


def ask_slm(client, meter, subject, body, cand_intents, cand_concepts):
    """Returns (parsed answer or None, reason, model result or None)."""
    schema = response_schema()
    try:
        r = client.chat("slm", build_messages(subject, body, cand_intents, cand_concepts), meter=meter,
                        response_format={"type": "json_schema",
                                         "json_schema": {"name": "triage", "strict": True, "schema": schema}})
    except ModelError as e:
        return None, f"model error: {e}", None
    try:
        answer = json.loads(r.text)
    except ValueError:
        return None, "model output is not JSON", r
    problems = [e.message for e in Draft202012Validator(schema).iter_errors(answer)]
    if problems:
        return None, f"model output breaks the schema: {problems[0]}", r
    return answer, None, r


def merge(answer, cand_intents, cand_concepts):
    """The SLM may add, and may drop false positives, but never drops what raises risk."""
    gl = _glossary()
    cfg = agent_config()["intent_classes"]
    risky_intents = set(cfg["action"]) | set(cfg["clearance"])
    intents = set(answer["intents"]) or set(cand_intents)
    intents |= set(cand_intents) & risky_intents
    concepts = set(answer["concepts"]) | (set(cand_concepts) & gl["guarded"])
    return sorted(intents), sorted(concepts)


# ---- names -> IDs ------------------------------------------------------------------------------------------
def resolve_names(tb, names, own_account=None):
    """own_account: the account the ticket is filed under. An ambiguous name that fully matches it ('St. Jude' on a
    ticket from St. Jude Nashville Satellite) resolves to it, so it is not an ambiguity risk. A partial match (the
    word 'St' in 'Lone Star') does not."""
    out = []
    for n in names:
        env = tb.run("resolve_entity", {"name": n["text"][:120], "entity_type": n["type"]})
        d = env["data"] if env["status"] == "ok" else {"resolved": None, "ambiguous": False, "candidates": []}
        status = "resolved" if d["resolved"] else "ambiguous" if d["ambiguous"] else "unresolved"
        candidates = [c["id"] for c in d["candidates"]] if status == "ambiguous" else []
        rid = d["resolved"]["id"] if d["resolved"] else None
        how = None
        if status == "ambiguous" and own_account and any(
                c["id"] == own_account and c.get("match") != "partial" for c in d["candidates"]):
            status, rid, how = "resolved", own_account, "ticket account"
        out.append({"text": n["text"], "type": n["type"], "status": status, "id": rid, "candidates": candidates,
                    **({"resolved_by": how} if how else {})})
    return out


# ---- entry points ------------------------------------------------------------------------------------------
def _triage(tb, client, meter, source, source_id, channel, subject, body, analysis, account_id, shipment_id,
            duplicate_of=None):
    text = f"{subject}\n{body}"
    cand_intents, cand_concepts = glossary_candidates(text)
    answer, reason, result = (None, "SLM disabled in agent_config", None)
    if agent_config()["triage"]["use_slm"]:
        answer, reason, result = ask_slm(client, meter, subject, body, cand_intents, cand_concepts)
    if answer is not None:
        intents, concepts = merge(answer, cand_intents, cand_concepts)
        names = resolve_names(tb, [n for n in answer["names"] if n["text"].strip()], account_id)
        summary, method = answer["summary"], "slm"
    else:
        intents, concepts, names, summary, method = cand_intents, cand_concepts, [], "", "fallback"
    return TriageResult(source=source, source_id=source_id, channel=channel, account_id=account_id,
                        shipment_id=shipment_id, ids=analysis["extracted"], intents=intents, concepts=concepts,
                        ticket_class=ticket_class(intents),
                        risk_signals=risk_signals(analysis, names, text, shipment_id),
                        obligations=analysis["obligations"], names=names, summary=summary,
                        duplicate_of=duplicate_of, method=method, fallback_reason=None if answer else reason,
                        model_call_id=result.call_id if result else None,
                        cost_usd=result.cost_usd if result else 0.0)


def triage_ticket(tb, client, ticket_id, meter=None):
    env = tb.run("read_ticket", {"ticket_id": ticket_id})
    if env["status"] != "ok":
        raise ValueError(env["message"])
    d = env["data"]
    return _triage(tb, client, meter, "ticket", ticket_id, d["meta"]["channel"], d["untrusted_text"]["subject"],
                   d["untrusted_text"]["body"], d, d["meta"]["account_id"], d["meta"]["shipment_id"])


def triage_email(tb, client, file_name, meter=None):
    env = tb.run("read_email", {"file_name": file_name})
    if env["status"] != "ok":
        raise ValueError(env["message"])
    d = env["data"]
    shipments = d["extracted"]["shipment_ids"]
    accounts = d["extracted"]["account_ids"]
    subject = d["untrusted_text"]["subject"]
    return _triage(tb, client, meter, "email", file_name, "email", subject, d["untrusted_text"]["body"], d,
                   accounts[0] if len(accounts) == 1 else None, shipments[0] if len(shipments) == 1 else None,
                   duplicate_of=find_duplicate_ticket(tb, shipments, subject))


def find_duplicate_ticket(tb, shipment_ids, subject):
    """The inbox ticket for the same shipment whose subject shares the most words with the email's subject.
    Harness-level inbox access (like a queue reader), not a model decision, so it is not a Toolbox tool call."""
    words = set(re.findall(r"[a-z0-9]{3,}", subject.lower()))
    best, best_overlap = None, 0
    for t in tb.bo.inbox.list_tickets():
        full = tb.bo.inbox.get_ticket(ticket_id=t["ticket_id"])
        if full["shipment_id"] and full["shipment_id"] in shipment_ids:
            overlap = len(words & set(re.findall(r"[a-z0-9]{3,}", full["subject"].lower())))
            if overlap > best_overlap:
                best, best_overlap = t["ticket_id"], overlap
    return best
