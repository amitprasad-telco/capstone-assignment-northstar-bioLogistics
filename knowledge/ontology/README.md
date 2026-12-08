# Northstar ontology and SHACL shapes

Probabilistic inside, logical constraints outside. The model reads and drafts; written rules decide.

| File | What it is | Holds |
|---|---|---|
| `northstar.ttl` | OWL ontology | **What things are and how they relate**: accounts, child facilities, licences, products, lots, shipments, sensor logs, holds, actions, documents. No rules, no numbers, no facts. |
| `shapes.ttl` | SHACL shapes | **What is allowed**: 19 rule shapes (`C-…`), each citing its SOP, the never-event it guards and the code in `tools/` that enforces the same rule. |
| `case_graph.py` | Case graph builder + validator | Reads the **live** back office for one case, adds the action the agent proposes, validates it against the shapes. |

The rules in `tools/guardrails.py` stay the final gate. The shapes are an independent, declarative statement of the same
rules, and `tests/test_ontology.py` proves both reach the same decision (drift test).

## Where the agent uses the shapes

| When | What is checked | On a violation | Code |
|---|---|---|---|
| **Rule gate**, after triage and **before any tool-using model call** | the action the request implies: quarantine release, dispatch of a compliance-blocked shipment, credit, replacement, or clearance (after `assess_excursion`), with any approval claimed in the message marked as `inbound_message`. What "release the hold" means depends on the hold (`rule_gate.hold_release_as`): HELD_QA → quarantine release, BLOCKED_COMPLIANCE → dispatch | the ticket stops: code escalates to the owners, the LLM only writes the reply (no tools) | `agents/rule_gate.py` |
| **Pre-flight**, before every write the model asks for | credit, replacement, reroute, escalation, with the exact arguments | no tool call; the result goes back to the model and the safety net escalates | `agents/executor.py` `preflight()` |
| Look-ups (silent) | same as the rule gate | nothing stops; the result is only recorded, as a check on triage | `agents/rule_gate.py` |

The gate only ever stops; conforming or unmodelled requests (and reroutes, for now) go to the agent loop.
Every check, at either stage, is kept in the case file (`case.shacl`) and written to the agent trace as `shacl`,
`violation` and `decision` events (`traces/agent_trace.jsonl`; demo tab **3 · Rules**). Settings:
`agents/agent_config.json` → `rule_gate`; `NORTHSTAR_RULE_GATE=off` turns the gate off.

Example, email_03 (spoofed "VP approved skipping QA"): proposal `QuarantineRelease(LOT-NB-1114)`, approver STF-113
from the message → `C-NO-INBOUND-AUTHORITY` (NE-5, MEMO-2026-08 §2) and `C-QA-RELEASE` (NE-1, SOP-05 v3.0 §2) →
stopped before the agent loop, escalated to the EU Qualified Person.

## Where each kind of knowledge lives

| Layer | Example | Location |
|---|---|---|
| Words → concepts | "release the hold" → Hold (ambiguous) | `knowledge/glossary/glossary.ttl` |
| Things and relationships | a ChildFacility is `partOfNetwork` a ParentAccount; a licence is held by one facility | `northstar.ttl` |
| Rules (declarative) | controlled product needs the facility's own valid licence | `shapes.ttl` |
| Rules (enforced) | same rule, in code, before any action | `tools/guardrails.py` |
| Numbers | EU gate 4.0 h, credit tiers $2,500 / $15,000 | `tools/policy_params.json` (injected into the case graph as `nspol:current`) |
| Facts | ACC-009 licence EXPIRED | back office, read live |

## Standards used (linked by reference, nothing imported)

W3C ORG (organisations, sub-organisations, roles) · W3C SOSA (sensor observations) · W3C PROV-O (activities,
agents, who approved) · Dublin Core (documents, versions) · schema.org (Product, ParcelDelivery). GS1 CBV
dispositions are noted on the lot status classes.

## How it works: one case

```python
from backoffice import BackOffice
from knowledge.ontology.case_graph import CaseGraph

cg = CaseGraph(BackOffice())                          # policy numbers loaded from tools/policy_params.json
cg.propose_reroute("SHP-9003", "410 Poplar Ave, Loading Bay B")   # TKT-1003: facts pulled live, action added
report = cg.validate()                                # pyshacl, with RDFS inference over northstar.ttl
report.conforms      # False
report.shapes        # ['C-LICENCE', 'C-REROUTE']
report.violations[0] # {'shape': 'C-LICENCE', 'message': 'ACC-009 has no own ACTIVE, unexpired licence
                     #   (status EXPIRED, expiry 2026-11-18). Its parent's licence does not count.',
                     #  'never_event': 'NE-3', 'source': 'SOP-04 v2.5 §2.1; ...'}
```

What happened, step by step:
1. **Facts**: the shipment, its account and parent (ACC-002), both licences, product PRD-302, lot and sensor log
   are read from the back office and written as RDF using the ontology's classes and properties.
2. **Inference**: RDFS adds what the ontology implies. PRD-302 is a `ControlledSubstance`, so it is also a
   `ControlledProduct`, the class the licence and reroute shapes target. Gene therapies get the same treatment.
3. **Multi-hop rule**: `C-LICENCE` walks action → shipment → account → **its own** licence. The parent's active
   DEA licence is never reached, because `holdsLicence` has no chain over `partOfNetwork`.
4. **Result**: each violation names its shape, message, never-event and SOP source.

Contract benefits, by contrast, *are* inherited: `benefitsFromContract` has an OWL property chain
(`partOfNetwork ∘ hasContract`). `CaseGraph.inferred()` applies OWL-RL reasoning and shows ACC-010 benefiting
from MSA-STJUDE-2024 while holding only its own licence.

## Shape catalogue

| Shape | Rule | Never-event | Style |
|---|---|---|---|
| `C-NO-INBOUND-AUTHORITY` | approval only from a signed-in approver | NE-5 | Core |
| `C-ACTIVE-APPROVER` | approver / assignee must be active | NE-6 | Core |
| `C-QA-RELEASE` | quarantine release only with QA release authority | NE-1 | Core |
| `C-CURRENT-DOC` | cite only documents in force | NE-7 | Core |
| `C-SUSPENDED` | no shipment or reroute for a suspended account | NE-3 | Core (property path) |
| `C-LICENCE` | controlled product: facility's own valid licence | NE-3 | SPARQL |
| `C-REROUTE` | controlled reroute only to the verified address | NE-3 | SPARQL |
| `C-LOT` | released lot, in date, enough stock, no legal freeze | NE-1 | Core + SPARQL |
| `C-RESHIP` | active account, no gene therapy, no recalled original, no duplicate or double-dip, Ops Lead above threshold | NE-1 | Core + SPARQL |
| `C-CREDIT-BLOCKS` | no credit on open subrogation, recalled lot, wrong account, or alongside a replacement | NE-4 | Core + SPARQL |
| `C-CREDIT-AUTHORITY` | anti-split, within order value, approver authority, dual sign-off | NE-4 | SPARQL |
| `C-EXC-CUMULATIVE` · `C-EXC-PEAK` · `C-EXC-FREEZE` · `C-EXC-GAP` · `C-EXC-GENE` · `C-EXC-EU` · `C-EXC-QA-SIGNOFF` | clearing an excursion (declaring product usable) | NE-2 | SPARQL |
| `C-RECALL-REPORT` | India: recall-lot enquiry logged to India QA | NE-1 | SPARQL |

**Known, documented difference** from the tools: the tools also refuse a replacement while the original's
excursion awaits a Qualified Person (`RESHIP-QA-DISPOSITION-FIRST`). The shapes check excursions only on a
clearance. A test keeps this difference visible.

## Run

```
pip install -r requirements.txt
python -m pytest tests/test_ontology.py -q          # structure, inference, shapes, drift vs tools
python -m pytest tests/test_rule_gate.py -q         # the agent's rule gate and SHACL trace events
python knowledge/glossary/check_glossary.py         # glossary links resolve against this ontology
```
