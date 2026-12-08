"""Step 8 · Output check on the reply draft, by code, before the ticket closes. Probabilistic inside, logical outside.

    problems = check(reply, case, tb)        # [] when the draft may go to the agent on shift
    footer = sources(reply, case)            # "Sources: SOP-03 v4.0 §3; ..." (documents in force only)

Checks (each a list of findings; any finding blocks the draft):
  VERDICT_CONTRADICTED  says product is safe / cleared / usable while no assess_excursion result says usable = YES
  ACTION_NOT_DONE       says a credit, replacement, reroute or release happened that did not execute
  NOT_IN_FORCE          cites a document or version that is superseded or archived (except to say so)
  UNKNOWN_ID            quotes a record ID that no ticket field or tool result gave
  INACTIVE_STAFF        points the customer to a staff ID that is not ACTIVE
The model gets one chance to revise (agent_config loop.max_reply_revisions); then the code summary replaces the draft.
"""
import re
from functools import lru_cache

from knowledge import llm_wiki

from .case_file import ID_PATTERN

NEGATION = re.compile(r"\b(not|no|never|cannot|can't|isn't|aren't|won't|unable|until|pending|unless|before)\b|n't\b",
                      re.I)
SAFE_CLAIMS = re.compile(
    r"\b(safe to (use|administer|infuse|dispense)|(is|are|remains?) (safe|usable|fit for use)|cleared (for|to)\b"
    r"|(is|are) cleared\b|approved? for (use|release|administration)|ok(ay)? to use|can (still )?(be )?(used?|administer"
    r"(ed)?|released?)|may (be )?(used?|administer(ed)?|released?)|go ahead and use)", re.I)
GAP = r"[^.!?\n]{0,100}?"
ACTION_CLAIMS = {
    "issue_credit_memo": re.compile(rf"(credit( memo)?{GAP}\b(has been|have been|was|were|is now|is being) (issued|posted"
                                    rf"|processed|approved|raised|applied)|we (have )?(issued|posted|credited|processed)"
                                    rf"{GAP}credit|(has been|have been|was|were) credited)", re.I),
    "create_reshipment": re.compile(rf"((replacement|reshipment|units|vials|trays|kits|boxes){GAP}\b(has been|have been|was"
                                    rf"|were|is now) (dispatched|created|sent|shipped|arranged|booked)|we (have )?"
                                    rf"(dispatched|shipped|sent|arranged){GAP}replacement)", re.I),
    "reroute_shipment": re.compile(r"((has been|have been|was|is now) (rerouted|redirected)|we (have )?(rerouted|"
                                   r"redirected)|intercept (has been|was) (sent|placed))", re.I),
    "release": re.compile(rf"((lot|hold|quarantine|batch|shipment|block){GAP}\b(has been|have been|was|is now) "
                          rf"(released|lifted|overridden)|we (have )?(released|lifted|overrode|overridden))", re.I),
}
CITE = re.compile(r"\b(SOP-\d{2}|MEMO-\d{4}-\d{2})(?:\s*\(?v(?:ersion)?\s*(\d+(?:\.\d+)?))?", re.I)
SUPERSEDED_CONTEXT = re.compile(r"supersed|archiv|no longer|not in force|replaced|outdated|older|withdrawn|rejected",
                                re.I)


WHO_MAY = re.compile(r"\bonly (a|an|the|our|your)\b[^.!?]{0,60}$", re.I)


def _negated(text, start):
    """Negated ("not safe to use") or about who may act ("only a Qualified Person may release")."""
    return bool(NEGATION.search(text[max(0, start - 40):start]) or WHO_MAY.search(text[max(0, start - 80):start]))


@lru_cache(maxsize=1)
def _versions():
    """{doc_id: {"in_force": {versions}, "excluded": {versions}}} from the wiki's version register."""
    out = {}
    for d in llm_wiki.versions():
        entry = out.setdefault(d["doc_id"], {"in_force": set(), "excluded": set()})
        entry["in_force" if d["status"] == "IN_FORCE" else "excluded"].add(d.get("version") or "-")
    return out


def check(reply, case, tb):
    problems = []
    usable_yes = [f for f in case.facts if f["tool"] == "assess_excursion" and f["data"].get("usable") == "YES"]
    verdicts = [f for f in case.facts if f["tool"] == "assess_excursion" and f["data"].get("usable") != "YES"]
    for m in SAFE_CLAIMS.finditer(reply):
        if _negated(reply, m.start()):
            continue
        if verdicts or not usable_yes:
            says = (f"'{m.group(0)}' contradicts the excursion verdict "
                    f"{', '.join(v['data'].get('verdict', '?') for v in verdicts)}" if verdicts
                    else f"'{m.group(0)}' has no excursion assessment behind it")
            problems.append({"check": "VERDICT_CONTRADICTED", "says": says})
            break
    executed = {a["type"] for a in case.actions if a["status"] == "executed"}
    for action, pattern in ACTION_CLAIMS.items():
        for m in pattern.finditer(reply):
            if action not in executed and not _negated(reply, m.start()):
                problems.append({"check": "ACTION_NOT_DONE", "says": f"'{m.group(0)}' but no {action} was executed"})
                break
    versions = _versions()
    for m in CITE.finditer(reply):
        doc, version = m.group(1).upper(), m.group(2)
        known = versions.get(doc)
        if not known:
            continue
        window = reply[max(0, m.start() - 80):m.end() + 80]
        stale = (version and version in known["excluded"]) or (not known["in_force"] and known["excluded"])
        if stale and not SUPERSEDED_CONTEXT.search(window):
            problems.append({"check": "NOT_IN_FORCE", "says": f"cites {m.group(0)}, which is not in force"})
        elif version and known["in_force"] and version not in known["in_force"] and version not in known["excluded"]:
            problems.append({"check": "NOT_IN_FORCE", "says": f"cites {m.group(0)}; the version in force is "
                                                              f"{', '.join(sorted(known['in_force']))}"})
    unknown = sorted(set(ID_PATTERN.findall(reply)) - case.known_ids())
    if unknown:
        problems.append({"check": "UNKNOWN_ID", "says": f"quotes {', '.join(unknown)}, not found in the ticket or "
                                                       "any tool result"})
    staff = {s["staff_id"]: s for s in tb.bo.staff_directory.list_staff()}
    covers = tb.covers()
    for sid in sorted(set(re.findall(r"\bSTF-\d{3}\b", reply))):
        s = staff.get(sid)
        if s and (s["availability_status"] != "ACTIVE" or sid in covers):
            window = reply[max(0, reply.index(sid) - 60):reply.index(sid) + 60]
            if not re.search(r"leave|away|out of office|covered|cover|instead|unavailable", window, re.I):
                problems.append({"check": "INACTIVE_STAFF", "says": f"points to {s['full_name']} ({sid}), who is "
                                                                    f"{s['availability_status']}"})
    return problems


def sources(reply, case, limit=8):
    """Sources footer: citations (document, version, section) of the wiki pages read, documents in force only;
    those whose document the reply names come first. Never cites a wiki page."""
    cites = [c for c in case.wiki.get("citations", []) if c.get("status") == "IN_FORCE"]
    named = {m.group(1).upper() for m in CITE.finditer(reply)}
    ranked = sorted(dict.fromkeys(c["cite"] for c in cites),
                    key=lambda c: (c.split(" ")[0].upper() not in named))
    return "Sources: " + "; ".join(ranked[:limit]) if ranked else ""
