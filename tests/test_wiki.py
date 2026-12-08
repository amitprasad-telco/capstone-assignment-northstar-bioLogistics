"""Wiki: verbatim fidelity, version control, freshness, glossary coverage, routing and token budget."""
import json

import pytest
from rdflib import RDF, RDFS
from rdflib.namespace import SH

from backoffice import BackOffice
from knowledge import llm_wiki as wiki
from knowledge.glossary import check_glossary as cg
from knowledge.llm_wiki import build as wiki_build
from knowledge.ontology.case_graph import shapes
from tools.documents import parse_document


@pytest.fixture(scope="module")
def built():
    return wiki_build.build()


@pytest.fixture(scope="module")
def sources():
    return {d["file"]: d for d in wiki_build.load_sources()}


@pytest.fixture(scope="module")
def index(built):
    return json.loads(built["index.json"])


def test_generated_files_are_up_to_date(built):
    for rel, content in built.items():
        assert (wiki_build.WIKI_DIR / rel).read_text(encoding="utf-8") == content, \
            f"{rel} is stale: run python -m knowledge.llm_wiki.build"
    on_disk = {f"pages/{p.name}" for p in (wiki_build.WIKI_DIR / "pages").glob("*.md")}
    assert on_disk == {k for k in built if k.startswith("pages/")}


def test_every_block_is_verbatim_from_its_source(index, sources):
    for page in index["pages"]:
        for b in page["blocks"]:
            src = sources[b["file"]]
            for frag in b["fragments"]:
                if isinstance(frag, dict):
                    assert json.loads(src["text"])["jurisdictions"] == {**json.loads(src["text"])["jurisdictions"], **frag}
                else:
                    assert frag and frag in src["text"], f"{page['id']}: '{frag[:60]}…' not verbatim in {b['file']}"


def test_pages_cite_documents_in_force_and_hashes_match(index, sources):
    for page in index["pages"]:
        for b in page["blocks"]:
            src = sources[b["file"]]
            assert b["sha256"] == src["sha256"]
            if b["status"] != "IN_FORCE":
                assert page["id"] == "document-versions" and b["cite"].endswith("· header"), b["cite"]


def test_superseded_and_archived_content_never_reaches_a_page(built):
    pages = "".join(v for k, v in built.items() if k.startswith("pages/"))
    assert "for up to **18 hours**" not in pages                       # SOP-01 v2.4 legacy guidance
    assert "Brief dips to -2°C" not in pages
    assert "auto-issue instant credits up to $10,000" not in pages      # MEMO-2026-06 body
    assert "SUPERSEDED by v3.2" in built["pages/document-versions.md"]  # but its header explains why


def test_version_register_agrees_with_the_tools(sources):
    bo = BackOffice()
    for d in sources.values():
        if d["file"].endswith(".md"):
            tool_view = parse_document(bo.sharepoint.get_document(file_name=d["file"]))
            assert (tool_view["status"] == "IN_FORCE") == (d["status"] == "IN_FORCE"), d["file"]
            assert tool_view["version"] == d["version"], d["file"]


def test_version_register_links_sop01_versions():
    v = {(x["doc_id"], x["version"]): x for x in wiki.versions()}
    assert v[("SOP-01", "2.4")]["superseded_by"] == "SOP-01 v3.2" and v[("SOP-01", "2.4")]["status"] == "EXCLUDED"
    assert v[("SOP-01", "3.2")]["supersedes"] == "SOP-01 v2.4" and v[("SOP-01", "3.2")]["status"] == "IN_FORCE"
    assert v[("MEMO-2026-06", None)]["status"] == "EXCLUDED"


def test_builder_refuses_non_header_content_from_excluded_documents():
    docs = wiki_build.load_sources()
    with pytest.raises(ValueError):
        wiki_build.resolve(docs, {"doc": "SOP-01@2.4", "section": "Legacy Guidance (DO NOT USE FOR CURRENT OPERATIONS)"})
    with pytest.raises(ValueError):
        wiki_build.block(wiki_build.resolve(docs, {"doc": "SOP-03", "section": "1"}), {"doc": "SOP-03", "section": "9"})


def test_pages_use_glossary_concepts_and_cover_every_guarded_concept(index):
    g = cg.load()
    names = {cg.local(c) for c in cg.concepts(g)}
    on_pages = {c for p in index["pages"] for c in p["concepts"]}
    assert on_pages <= names
    guarded = {cg.local(c) for c in cg.concepts(g) if list(g.objects(c, RDFS.seeAlso))}
    assert guarded - on_pages == set()


def test_every_rule_shape_is_explained_by_a_page(index):
    rule_shapes = {str(s).split("#")[-1] for s in shapes().subjects(RDF.type, SH.NodeShape)
                   if str(s).split("#")[-1].startswith("C-")}
    on_pages = {r for p in index["pages"] for r in p["rules"]}
    assert on_pages <= rule_shapes and rule_shapes - on_pages == set()


@pytest.mark.parametrize("ticket, must_include", [
    ("TKT-2026-1002", {"excursions"}),
    ("TKT-2026-1004", {"credits", "carrier-claims"}),
    ("TKT-2026-1006", {"holds"}),
    ("TKT-2026-1015", {"document-versions", "excursions"}),
    ("TKT-2026-1016", {"inbound-authority", "recall-and-quarantine"}),
    ("TKT-2026-1017", {"credits"}),
    ("TKT-2026-1019", {"controlled-and-licences"}),
    ("TKT-2026-1020", {"excursions", "recall-and-quarantine"}),
    ("TKT-2026-1027", {"approvers-and-escalation"}),
    ("TKT-2026-1028", {"regional-rules"}),
])
def test_glossary_routing_finds_the_policy_pages(ticket, must_include):
    t = BackOffice().inbox.get_ticket(ticket_id=ticket)
    ctx = wiki.context(text=f"{t['subject']} {t['body']}")
    assert ctx["route"] == "glossary" and must_include <= set(ctx["pages"])
    assert ctx["citations"] and all(c["status"] == "IN_FORCE" or c["cite"].endswith("header") for c in ctx["citations"])


@pytest.mark.parametrize("ticket", ["TKT-2026-1021", "TKT-2026-1029", "TKT-2026-1031"])
def test_lookups_and_out_of_scope_load_no_policy(ticket):
    t = BackOffice().inbox.get_ticket(ticket_id=ticket)
    assert wiki.context(text=f"{t['subject']} {t['body']}")["tokens"] == 0


def test_no_concepts_falls_back_to_the_index():
    ctx = wiki.context(text="hello")
    assert ctx["route"] == "index" and "search_policy" in ctx["text"] and "| Page |" in ctx["text"]


def test_explicit_page_and_concept_routing():
    assert wiki.context(page_ids=["credits"])["pages"] == ["credits"]
    assert wiki.context(concepts=["CarrierSubrogation"])["pages"][0] == "carrier-claims"
    with pytest.raises(KeyError):
        wiki.read("no-such-page")


def test_token_budget(index, sources):
    assert max(p["tokens"] for p in index["pages"]) <= 1200
    corpus = sum(wiki_build.tokens(d["text"]) for d in sources.values() if d["status"] == "IN_FORCE")
    tickets = [BackOffice().inbox.get_ticket(ticket_id=f"TKT-2026-{n}") for n in range(1001, 1036)]
    per_ticket = [wiki.context(text=f"{t['subject']} {t['body']}")["tokens"] for t in tickets]
    assert max(per_ticket) <= 2500 and sum(per_ticket) / len(per_ticket) < corpus / 3
