# Northstar wiki

Northstar's own documents, **rearranged by topic, never rewritten**. Each page is a set of verbatim blocks; each block
names its source file, version, status, effective date and content hash. Cite the source, not the page.

| File | Hand-written or generated | What it is |
|---|---|---|
| `wiki_spec.json` | **hand-written** | Which sections (or numbered items) of which documents go on which page, plus each page's glossary concepts and rule shapes |
| `pages/*.md` | generated | 13 topic pages, verbatim blocks with a `source:` line each |
| `INDEX.md` | generated | ~1,100-token index for the model: page, use-when, tokens, sources; plus the document version table |
| `index.json` | generated | Same, for code: blocks, fragments, hashes, `concept_to_pages` |
| `versions.json` | generated | Version register for every source: ID, version, status, effective date, sha256, supersedes / superseded by, pages that use it |

Build: `python -m knowledge.llm_wiki.build` (from the repo root). Never edit generated files; change the spec and rebuild.
`tests/test_wiki.py` fails if a generated file is stale.

## Versioning (the reported problem)

- Status comes from each document's own header (same rule as `tools/documents.py`, checked by a test).
- Only documents **in force** feed pages. A superseded or archived document can appear only as its **header block**
  on `document-versions`, so the agent can explain *why* it does not apply (e.g. a customer quoting SOP-01 v2.4).
- The builder refuses any other use of an excluded document.
- Every block stores the source's sha256: when an SOP changes, the wiki is flagged stale until it is rebuilt.
- Tests prove the v2.4 "18 hours" guidance and the archived auto-credit proposal never reach a page.

## How the agent uses it (agent-side, `knowledge/llm_wiki/reader.py`; not a Toolbox tool)

```python
from knowledge import llm_wiki as wiki
ctx = wiki.context(text=subject + " " + body)   # 1. glossary concepts -> pages, within 2,500 tokens
ctx["pages"], ctx["citations"], ctx["text"]
wiki.context(concepts=["CarrierSubrogation"])   #    or with concepts triage already resolved
wiki.index_text()                               # 2. no concept matched: the model picks a page from the index
wiki.read("credits")                            #    read one page by id
                                                # 3. last resort: the search_policy tool (documents in force)
```

Ranking: each matched concept scores 1 / (number of pages carrying it), doubled when a rule shape guards it, so
safety pages (inbound authority, document versions, recall reporting) are not crowded out. Look-up and
out-of-scope tickets load no policy at all.

On the 35 sample tickets: about 1,270 tokens per ticket on average (0 for look-ups), against about 6,000 for the
whole policy corpus.

## Pages

`excursions` · `product-stability` · `credits` · `carrier-claims` · `replacements` · `controlled-and-licences` ·
`recall-and-quarantine` · `holds` · `regional-rules` · `contracts` · `approvers-and-escalation` · `inbound-authority` ·
`document-versions`

Facts that change (lot status, licence status, staff availability, stock) are **not** in the wiki: the tools read
them live. The escalation contacts page quotes MEMO-2026-11 as written; who is active is checked with `find_approver`.
