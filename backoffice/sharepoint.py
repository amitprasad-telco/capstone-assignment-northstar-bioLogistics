"""Pretend SharePoint "Ops & Compliance Library".

Files are returned exactly as stored. Compliance never deletes old revisions, so superseded SOPs and archived
memos sit beside current ones and show up in search like any other file. SharePoint has no notion of which
version is in force; that is read from each document's header by whoever uses it.
"""
import re

from .audit import service
from .base import System, require_str
from .errors import NotFound


class SharePoint(System):
    SYSTEM = "sharepoint"

    @service("READ")
    def list_documents(self):
        return [{"file_name": d["file_name"], "title": d["title"]} for d in self._data.documents.values()]

    @service("READ")
    def get_document(self, file_name):
        return self._get(self._data.documents, file_name, "document")

    @service("READ")
    def search(self, query, limit=5):
        """Plain keyword search over full text, newest-version-agnostic, like the library's own search box."""
        terms = [t for t in re.findall(r"[a-z0-9][a-z0-9.\-]*", require_str("query", query).lower()) if len(t) > 1]
        hits = []
        for d in self._data.documents.values():
            text = d["text"].lower()
            score = sum(text.count(t) for t in terms)
            if score:
                hits.append({"file_name": d["file_name"], "title": d["title"], "score": score})
        hits.sort(key=lambda h: (-h["score"], h["file_name"]))
        return hits[:limit]

    @service("READ")
    def get_regulatory_rules(self, jurisdiction=None):
        """Compliance's regulatory summary (regulatory_rules.json)."""
        rules = self._data.regulatory_rules
        if jurisdiction is None:
            return rules
        if jurisdiction not in rules["jurisdictions"]:
            raise NotFound(f"jurisdiction {jurisdiction} not found")
        return {"reference_date": rules["reference_date"], "jurisdiction": jurisdiction,
                **rules["jurisdictions"][jurisdiction]}
