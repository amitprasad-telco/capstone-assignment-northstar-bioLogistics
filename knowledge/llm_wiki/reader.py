"""Agent-side reader for the Northstar wiki (not a Toolbox tool).

Routing order, as agreed: glossary concepts first, then the index; `search_policy` in tools/ is the fallback.

    from knowledge import llm_wiki as wiki
    ctx = wiki.context(text=ticket_subject_and_body)       # glossary -> concepts -> pages, within a token budget
    ctx["text"], ctx["citations"], ctx["pages"]
    wiki.context(concepts=["Term_CarrierSubrogation"])      # when triage already resolved the concepts
    wiki.index_text()                                       # what the model reads when nothing matched
    wiki.read("credits")                                    # one page by id
    wiki.versions()                                         # the document version register
"""
import json
from functools import lru_cache
from pathlib import Path

from knowledge.glossary import check_glossary as glossary

WIKI_DIR = Path(__file__).resolve().parent
FALLBACK = ("No wiki page matched. Read the index below and ask for a page by id; if nothing fits, use the "
            "search_policy tool, which searches documents in force.")


@lru_cache(maxsize=1)
def _index():
    return json.loads((WIKI_DIR / "index.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _labels():
    return glossary.label_index(glossary.load())


@lru_cache(maxsize=1)
def _guarded():
    """Concepts the glossary links to a rule (rdfs:seeAlso a shape): they weigh double when ranking pages."""
    from rdflib import RDFS
    g = glossary.load()
    return {glossary.local(c) for c in glossary.concepts(g) if list(g.objects(c, RDFS.seeAlso))}


def _term(concept):
    return concept if concept.startswith("Term_") else f"Term_{concept}"


def pages():
    return [{k: p[k] for k in ("id", "title", "use_when", "tokens")} for p in _index()["pages"]]


def index_text():
    return (WIKI_DIR / "INDEX.md").read_text(encoding="utf-8")


def read(page_id):
    page = next((p for p in _index()["pages"] if p["id"] == page_id), None)
    if page is None:
        raise KeyError(f"no wiki page '{page_id}'")
    return (WIKI_DIR / page["path"]).read_text(encoding="utf-8")


def citations(page_id):
    page = next(p for p in _index()["pages"] if p["id"] == page_id)
    return [{"cite": b["cite"], "file": b["file"], "version": b["version"], "status": b["status"],
             "effective": b["effective"]} for b in page["blocks"]]


def versions():
    return json.loads((WIKI_DIR / "versions.json").read_text(encoding="utf-8"))


def concepts_in(text):
    """Glossary concepts whose labels appear in the text (candidates; triage confirms them against data)."""
    return sorted(glossary.match(text, _labels()))


def pages_for(concepts):
    """Pages ranked by how specifically they cover the concepts: each matched concept scores 1 / (pages carrying
    it), doubled when a rule guards it. Ties keep the index order."""
    wanted = {_term(c) for c in concepts}
    df = {c: len(p) for c, p in _index()["concept_to_pages"].items()}
    guarded = _guarded()
    ranked = []
    for order, p in enumerate(_index()["pages"]):
        hits = sorted(wanted & set(p["concepts"]))
        if hits:
            score = round(sum((2 if c in guarded else 1) / df[c] for c in hits), 3)
            ranked.append((-score, order, {"id": p["id"], "title": p["title"], "matched": hits, "score": score,
                                           "tokens": p["tokens"]}))
    return [r[2] for r in sorted(ranked, key=lambda r: r[:2])]


def route_text(text):
    found = concepts_in(text)
    return found, pages_for(found)


def context(text=None, concepts=None, page_ids=None, max_tokens=2500):
    """Pages for a ticket within a token budget: explicit page_ids, else concepts, else concepts found in text.
    Concepts that need no policy (look-ups, out of scope) give no pages and no index. With no concepts at all,
    the index is returned so the model can choose a page."""
    found = sorted({_term(c) for c in concepts}) if concepts else (concepts_in(text) if text else [])
    ranked = [{"id": pid} for pid in page_ids] if page_ids else pages_for(found)
    by_id = {p["id"]: p for p in _index()["pages"]}
    chosen, skipped, used = [], [], 0
    for r in ranked:
        n = by_id[r["id"]]["tokens"]
        if used + n <= max_tokens:
            chosen.append(r["id"])
            used += n
        else:
            skipped.append(r["id"])
    if not chosen and found and not skipped:
        return {"route": "none", "concepts": found, "pages": [], "skipped": [], "tokens": 0,
                "text": "", "citations": []}
    if not chosen:
        idx = index_text()
        return {"route": "index", "concepts": found, "pages": [], "skipped": skipped, "tokens": _tokens(idx),
                "text": f"{FALLBACK}\n\n{idx}", "citations": []}
    return {"route": "glossary" if not page_ids else "explicit", "concepts": found, "pages": chosen,
            "skipped": skipped, "tokens": used, "text": "\n\n".join(read(pid) for pid in chosen),
            "citations": [c for pid in chosen for c in citations(pid)]}


def _tokens(text):
    return -(-len(text) // 4)
