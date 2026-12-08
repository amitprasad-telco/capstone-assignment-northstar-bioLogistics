"""Reads SharePoint documents for retrieval: header metadata, in-force status and sections.

SharePoint returns every revision. Here each document's own header decides whether it may be cited:
superseded SOP revisions and archived or rejected memos are excluded (never-event NE-7).
"""
import re

from .params import P

STOPWORDS = set("a an and are as at be by can do does for from has have how i if in is it its many may must "
                "my no not of on or our please should so than that the their them then there these this to under "
                "up us was we what when where which who why will with you your".split())
HEADER = re.compile(r"^- \*\*(.+?):\*\*\s*(.*)$")
DOC_ID = re.compile(r"^(SOP-\d+|MEMO-\d{4}-\d{2})")


def _clean(text):
    return re.sub(r"[*`]", "", text).strip()


def parse_document(doc):
    lines = doc["text"].splitlines()
    header = {}
    for ln in lines:
        if ln.startswith("## "):
            break
        m = HEADER.match(ln.strip())
        if m:
            header[_clean(m.group(1))] = _clean(m.group(2))
    stem = doc["file_name"].rsplit(".", 1)[0]
    doc_id = header.get("Document ID") or header.get("Memo ID") or (DOC_ID.match(stem).group(1)
                                                                     if DOC_ID.match(stem) else stem)
    version_text = header.get("Version", "")
    version = re.match(r"[\d.]+", version_text).group(0) if re.match(r"[\d.]+", version_text) else None
    header_text = " ".join(header.values()).upper()
    excluded_by = [w for w in P["documents"]["exclude_status_words"] if w in header_text]
    in_force = "CURRENT" in version_text.upper() or not excluded_by
    sections, heading, buf = [], doc["title"], []
    for ln in lines[1:]:
        if ln.startswith("## "):
            if buf:
                sections.append({"heading": heading, "text": "\n".join(buf).strip()})
            heading, buf = ln[3:].strip(), []
        elif not HEADER.match(ln.strip()):
            buf.append(ln)
    if any(b.strip() for b in buf):
        sections.append({"heading": heading, "text": "\n".join(buf).strip()})
    return {"file_name": doc["file_name"], "doc_id": doc_id, "title": doc["title"], "version": version,
            "effective_date": header.get("Effective Date") or header.get("Date") or header.get("Last Updated"),
            "status": "IN_FORCE" if in_force else "EXCLUDED",
            "status_reason": None if in_force else f"header says {', '.join(excluded_by)}",
            "header": header, "sections": [s for s in sections if s["text"]]}


def terms(query):
    return [t for t in re.findall(r"[a-z0-9][a-z0-9.\-]*[a-z0-9]|[a-z0-9]", query.lower())
            if t not in STOPWORDS and len(t) > 1]


def score(text, query_terms):
    low = text.lower()
    return sum(low.count(t) for t in query_terms)


def search_sections(parsed_docs, query, limit=3):
    q = terms(query)
    hits, excluded = [], {}
    for d in parsed_docs:
        for s in d["sections"]:
            sc = score(f"{d['doc_id']} {d['title']} {s['heading']} {s['text']}", q)
            if not sc:
                continue
            if d["status"] == "EXCLUDED":
                excluded.setdefault(d["file_name"], {"file_name": d["file_name"], "doc_id": d["doc_id"],
                                                     "version": d["version"], "reason": d["status_reason"]})
                continue
            hits.append({"doc_id": d["doc_id"], "version": d["version"], "effective_date": d["effective_date"],
                         "file_name": d["file_name"], "section": s["heading"], "text": s["text"], "score": sc})
    hits.sort(key=lambda h: (-h["score"], h["doc_id"]))
    return hits[:limit], list(excluded.values())
