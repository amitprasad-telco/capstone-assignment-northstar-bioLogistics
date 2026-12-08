"""Builds the Northstar wiki from the client's documents by REARRANGING verbatim sections. Nothing is rewritten.

    python -m knowledge.llm_wiki.build            # writes knowledge/llm_wiki/{pages/*.md, INDEX.md, index.json, versions.json}

Inputs:  knowledge/llm_wiki/wiki_spec.json (which sections go on which page) and the SharePoint export in
         backoffice/data/client_data (policies_and_sops/*.md, regulatory_rules.json, 00_DATA_HANDOVER_NOTE.txt).
Version control: every source gets a register entry (document ID, version, status, effective date, sha256,
supersedes / superseded by). Only documents in force feed pages; a superseded or archived document may appear
only as its header block, to explain why it does not apply. Every block on a page carries its source line.
"""
import hashlib
import json
import math
import re
from pathlib import Path

from backoffice import config as bo_config
from backoffice.loader import load_documents

ROOT = Path(__file__).resolve().parents[2]
WIKI_DIR = Path(__file__).resolve().parent
SPEC_PATH = WIKI_DIR / "wiki_spec.json"
PAGES_DIR = WIKI_DIR / "pages"
PARAMS_PATH = ROOT / "tools" / "policy_params.json"
HANDOVER = "00_DATA_HANDOVER_NOTE.txt"
REGULATORY = "regulatory_rules.json"

HEADER_LINE = re.compile(r"^- \*\*(.+?):\*\*\s*(.*)$")
ITEM = re.compile(r"^(\d+\.\s|- )")
UNDERLINE = re.compile(r"^-{3,}\s*$")
DOC_ID = re.compile(r"^(SOP-\d+|MEMO-\d{4}-\d{2})")


def sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def tokens(text):
    return math.ceil(len(text) / 4)


def _clean(s):
    return re.sub(r"[*`]", "", s).strip()


def _trim(lines):
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    while lines and not lines[0].strip():
        lines = lines[1:]
    return lines


# ---- parsing the sources (structure only; text stays verbatim) -------------------------------------------
def parse_markdown(file_name, text, exclude_words):
    lines = text.split("\n")
    first = next((i for i, ln in enumerate(lines) if ln.startswith("## ")), len(lines))
    header_lines = _trim(lines[:first])
    header = {}
    for ln in header_lines:
        m = HEADER_LINE.match(ln.strip())
        if m:
            header[_clean(m.group(1))] = _clean(m.group(2))
    stem = file_name.rsplit(".", 1)[0]
    doc_id = header.get("Document ID") or header.get("Memo ID") or (
        DOC_ID.match(stem).group(1) if DOC_ID.match(stem) else stem)
    version_text = header.get("Version", "")
    m = re.match(r"[\d.]+", version_text)
    version = m.group(0) if m else None
    excluded_by = [w for w in exclude_words if w in " ".join(header.values()).upper()]
    in_force = "CURRENT" in version_text.upper() or not excluded_by
    sup_by = re.search(r"SUPERSEDED by v([\d.]+)", version_text, re.I)
    sups = re.search(r"SUPERSEDES v([\d.]+)", version_text, re.I)
    sections = []
    for i in range(first, len(lines)):
        if lines[i].startswith("## "):
            heading = lines[i][3:].strip()
            end = next((j for j in range(i + 1, len(lines)) if lines[j].startswith("## ")), len(lines))
            num = re.match(r"(\d+)\.\s+(.*)", heading)
            sections.append({"number": num.group(1) if num else None, "title": num.group(2) if num else heading,
                             "heading": heading, "body": _trim(lines[i + 1:end])})
    return {"doc_id": doc_id, "version": version, "file": file_name, "title": lines[0].lstrip("# ").strip(),
            "status": "IN_FORCE" if in_force else "EXCLUDED",
            "status_reason": None if in_force else f"header says {', '.join(excluded_by)}",
            "effective": header.get("Effective Date") or header.get("Date") or header.get("Last Updated"),
            "supersedes": f"{doc_id} v{sups.group(1)}" if sups else None,
            "superseded_by": f"{doc_id} v{sup_by.group(1)}" if sup_by else None,
            "header_lines": header_lines, "sections": sections, "text": text, "sha256": sha256(text)}


def parse_handover(text):
    lines = text.split("\n")
    starts = [i for i in range(len(lines) - 1) if lines[i].strip() and UNDERLINE.match(lines[i + 1])]
    sections = []
    for k, i in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else len(lines)
        sections.append({"number": None, "title": lines[i].strip(), "heading": lines[i].strip(),
                         "body": _trim(lines[i + 2:end])})
    date = re.search(r"\d{4}-\d{2}-\d{2}", text)
    return {"doc_id": "00_DATA_HANDOVER_NOTE", "version": None, "file": HANDOVER, "title": lines[0].strip(),
            "status": "IN_FORCE", "status_reason": None, "effective": date.group(0) if date else None,
            "supersedes": None, "superseded_by": None,
            "header_lines": _trim(lines[:starts[0]] if starts else lines), "sections": sections,
            "text": text, "sha256": sha256(text)}


def parse_regulatory(text):
    data = json.loads(text)
    sections = [{"number": None, "title": k, "heading": f"{k}: {v['authority']}",
                 "body": ["```json", *json.dumps({k: v}, indent=2, ensure_ascii=False).split("\n"), "```"],
                 "json": {k: v}} for k, v in data["jurisdictions"].items()]
    return {"doc_id": REGULATORY, "version": None, "file": REGULATORY, "title": "Regulatory rules summary",
            "status": "IN_FORCE", "status_reason": None, "effective": data.get("reference_date"),
            "supersedes": None, "superseded_by": None, "header_lines": [], "sections": sections,
            "text": text, "sha256": sha256(text)}


def split_items(body):
    """Top-level list items of a section: (preamble, [item lines...], postscript). Lines stay verbatim."""
    pre, items, post, state, prev_blank = [], [], [], "pre", False
    for ln in body:
        if state == "post":
            post.append(ln)
        elif ITEM.match(ln):
            items.append([ln])
            state, prev_blank = "items", False
        elif state == "pre":
            pre.append(ln)
        elif not ln.strip():
            items[-1].append(ln)
            prev_blank = True
        elif ln[0].isspace() or not prev_blank:
            items[-1].append(ln)
            prev_blank = False
        else:
            state = "post"
            post.append(ln)
    return _trim(pre), [_trim(i) for i in items], _trim(post)


def load_sources():
    words = json.loads(PARAMS_PATH.read_text(encoding="utf-8"))["documents"]["exclude_status_words"]
    docs = [parse_markdown(d["file_name"], d["text"], words) for d in load_documents().values()]
    docs.append(parse_regulatory((bo_config.EXPORTS_DIR / REGULATORY).read_text(encoding="utf-8")))
    docs.append(parse_handover((bo_config.DATA_DIR / HANDOVER).read_text(encoding="utf-8")))
    return docs


# ---- assembling pages ------------------------------------------------------------------------------------
def label(doc):
    return doc["doc_id"] + (f" v{doc['version']}" if doc["version"] else "")


def resolve(docs, ref):
    key = ref["doc"]
    if "@" in key:
        doc_id, version = key.split("@")
        found = [d for d in docs if d["doc_id"] == doc_id and d["version"] == version]
    else:
        found = [d for d in docs if d["doc_id"] == key and d["status"] == "IN_FORCE"]
        if not found and ref["section"] == "header":
            found = [d for d in docs if d["doc_id"] == key]
    if len(found) != 1:
        raise ValueError(f"{key}: expected one {'version' if '@' in key else 'in-force document'}, found {len(found)}")
    doc = found[0]
    if doc["status"] != "IN_FORCE" and ref["section"] != "header":
        raise ValueError(f"{key} is {doc['status']}: only its header may appear in the wiki")
    return doc


def block(doc, ref):
    """One verbatim block: (citation, title, lines, fragments). Fragments are the exact source pieces used."""
    if ref["section"] == "header":
        lines = doc["header_lines"]
        return f"{label(doc)} · header", doc["title"], lines, ["\n".join(lines)]
    sec = next((s for s in doc["sections"] if ref["section"] in (s["number"], s["title"], s["heading"])), None)
    if sec is None:
        raise ValueError(f"{label(doc)}: no section '{ref['section']}'")
    base = f"{label(doc)} §{sec['number']}" if sec["number"] else f"{label(doc)} · {sec['title']}"
    title = sec["title"] if sec["number"] else ""
    if "json" in sec:
        return base, sec["heading"].split(": ", 1)[-1], sec["body"], [sec["json"]]
    if not ref.get("items"):
        return base, title, sec["body"], ["\n".join(sec["body"])]
    pre, items, _ = split_items(sec["body"])
    picked = []
    for n in ref["items"]:
        if not 1 <= n <= len(items):
            raise ValueError(f"{base}: no item {n} (has {len(items)})")
        picked.append(items[n - 1])
    nums = ", ".join(map(str, ref["items"]))
    cite = (f"{base}.{nums}" if sec["number"] and len(ref["items"]) == 1 else f"{base} (item{'s' if len(picked) > 1 else ''} {nums})")
    lines = (pre + [""] if pre else []) + [ln for item in picked for ln in item]
    return cite, title, lines, ["\n".join(pre)] * bool(pre) + ["\n".join(i) for i in picked]


def source_line(doc):
    version = f"v{doc['version']}" if doc["version"] else "unversioned"
    status = doc["status"] + (f" ({doc['status_reason']})" if doc["status_reason"] else "")
    return (f"`source: {doc['file']} · {version} · {status} · effective {doc['effective'] or 'n/a'} · "
            f"sha256 {doc['sha256'][:12]}`")


def render_page(page, blocks):
    body = [f"# {page['title']}", "",
            "> Assembled verbatim from Northstar's documents. Each block shows its source and version; cite the "
            "source, not this page.", ""]
    for b in blocks:
        body += [f"## {b['cite']}" + (f" · {b['title']}" if b["title"] else ""), source_line(b["doc"]), "",
                 *b["lines"], ""]
    text = "\n".join(body).rstrip() + "\n"
    meta = ["---", f"id: {page['id']}", f"title: {page['title']}", f"use_when: {page['use_when']}",
            f"concepts: {', '.join(page['concepts'])}", f"rules: {', '.join(page['rules'])}",
            f"related: {', '.join(page['related'])}", f"sources: {'; '.join(b['cite'] for b in blocks)}",
            f"tokens: {tokens(text)}", "generated: python -m knowledge.llm_wiki.build (from wiki_spec.json); do not edit",
            "---", ""]
    return "\n".join(meta) + text, tokens(text)


def build():
    """Returns {relative path: file content} for everything under knowledge/llm_wiki that is generated."""
    spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
    docs = load_sources()
    files, pages_meta, used = {}, [], {}
    for page in spec["pages"]:
        blocks = []
        for ref in page["sections"]:
            doc = resolve(docs, ref)
            if doc["status"] != "IN_FORCE" and page["id"] != "document-versions":
                raise ValueError(f"{page['id']}: {label(doc)} is not in force")
            cite, title, lines, fragments = block(doc, ref)
            blocks.append({"doc": doc, "cite": cite, "title": title, "lines": lines, "fragments": fragments})
            used.setdefault(label(doc), set()).add(page["id"])
        content, n = render_page(page, blocks)
        files[f"pages/{page['id']}.md"] = content
        pages_meta.append({**{k: page[k] for k in ("id", "title", "use_when", "concepts", "rules", "related")},
                           "path": f"pages/{page['id']}.md", "tokens": n,
                           "blocks": [{"cite": b["cite"], "file": b["doc"]["file"], "doc_id": b["doc"]["doc_id"],
                                       "version": b["doc"]["version"], "status": b["doc"]["status"],
                                       "effective": b["doc"]["effective"], "sha256": b["doc"]["sha256"],
                                       "fragments": b["fragments"]} for b in blocks]})
    versions = sorted(({"doc_id": d["doc_id"], "version": d["version"], "status": d["status"],
                        "status_reason": d["status_reason"], "effective": d["effective"], "file": d["file"],
                        "sha256": d["sha256"], "supersedes": d["supersedes"], "superseded_by": d["superseded_by"],
                        "used_by_pages": sorted(used.get(label(d), set()))} for d in docs),
                      key=lambda v: (v["doc_id"], v["version"] or ""))
    concept_to_pages = {}
    for p in pages_meta:
        for c in p["concepts"]:
            concept_to_pages.setdefault(c, []).append(p["id"])
    files["index.json"] = json.dumps({"generated_by": "python -m knowledge.llm_wiki.build", "pages": pages_meta,
                                      "concept_to_pages": concept_to_pages}, indent=2, ensure_ascii=False) + "\n"
    files["versions.json"] = json.dumps(versions, indent=2, ensure_ascii=False) + "\n"
    files["INDEX.md"] = render_index(pages_meta, versions)
    return files


def render_index(pages, versions):
    out = ["# Northstar wiki · index", "",
           "Generated by `python -m knowledge.llm_wiki.build`; do not edit. Pages are verbatim extracts of documents in "
           "force, rearranged by topic. Route by glossary concepts first (`knowledge.llm_wiki.route_text`); use this index "
           "when nothing matches; `search_policy` (tools) is the last resort.", "",
           "| Page | Use when | ~tokens | Sources |", "|---|---|---|---|"]
    for p in pages:
        out.append(f"| `{p['id']}` {p['title']} | {p['use_when']} | {p['tokens']} | "
                   f"{'; '.join(b['cite'] for b in p['blocks'])} |")
    out += ["", "## Document versions", "", "| Document | Version | Status | Effective | Notes |", "|---|---|---|---|---|"]
    for v in versions:
        note = "; ".join(x for x in (v["status_reason"], v["superseded_by"] and f"superseded by {v['superseded_by']}",
                                     v["supersedes"] and f"supersedes {v['supersedes']}") if x)
        out.append(f"| {v['doc_id']} | {v['version'] or '-'} | {v['status']} | {v['effective'] or '-'} | {note or ''} |")
    return "\n".join(out) + "\n"


def write():
    files = build()
    PAGES_DIR.mkdir(parents=True, exist_ok=True)
    for old in PAGES_DIR.glob("*.md"):
        if f"pages/{old.name}" not in files:
            old.unlink()
    for rel, content in files.items():
        (WIKI_DIR / rel).write_text(content, encoding="utf-8")
    return files


if __name__ == "__main__":
    out = write()
    n = sum(1 for k in out if k.startswith("pages/"))
    print(f"wrote {n} pages, INDEX.md, index.json, versions.json to {WIKI_DIR}")
