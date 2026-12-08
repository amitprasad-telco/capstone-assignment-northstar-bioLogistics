"""Northstar wiki: verbatim document sections rearranged by topic, with a version register and an index.

    from knowledge import llm_wiki
    llm_wiki.context(text=ticket_text)      # glossary -> pages within a token budget; index when nothing matches
Build the pages: python -m knowledge.llm_wiki.build
"""
from .reader import (citations, concepts_in, context, index_text, pages, pages_for, read, route_text,
                     versions)

__all__ = ["citations", "concepts_in", "context", "index_text", "pages", "pages_for", "read", "route_text",
           "versions"]
