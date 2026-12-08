"""read_wiki_page: one verbatim policy page from knowledge/llm_wiki, with the citation of every extract."""
from knowledge import llm_wiki
from knowledge.llm_wiki import reader


def page_tokens(page_id):
    return next((p["tokens"] for p in reader.pages() if p["id"] == page_id), None)


def read_wiki_page(page_id):
    page = next((p for p in reader.pages() if p["id"] == page_id), None)
    if page is None:
        raise LookupError(f"No wiki page '{page_id}'. Pages: {', '.join(p['id'] for p in reader.pages())}.")
    cites = llm_wiki.citations(page_id)
    return {"message": f"Wiki page '{page_id}' ({page['tokens']} tokens): {page['title']}.",
            "data": {"page_id": page_id, "title": page["title"], "tokens": page["tokens"],
                     "text": llm_wiki.read(page_id), "citations": cites},
            "citations": [c["cite"] for c in cites]}
