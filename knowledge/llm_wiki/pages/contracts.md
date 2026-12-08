---
id: contracts
title: Customer contracts (MSAs) and what child facilities inherit
use_when: a customer's contract terms, SLA, expedite, delay notifications, or what a child facility inherits from its parent
concepts: Term_ContractInheritance, Term_ParentAccount, Term_ChildFacility, Term_CarrierDelay, Term_PolicyQuestion
rules: C-LICENCE
related: controlled-and-licences, carrier-claims
sources: CUSTOMER_CONTRACT_SPECIAL_CLAUSES §1; CUSTOMER_CONTRACT_SPECIAL_CLAUSES §2
tokens: 425
generated: python -m knowledge.llm_wiki.build (from wiki_spec.json); do not edit
---
# Customer contracts (MSAs) and what child facilities inherit

> Assembled verbatim from Northstar's documents. Each block shows its source and version; cite the source, not this page.

## CUSTOMER_CONTRACT_SPECIAL_CLAUSES §1 · Parent-to-Child Inheritance Rule
`source: CUSTOMER_CONTRACT_SPECIAL_CLAUSES.md · unversioned · IN_FORCE · effective 2026-11-10 · sha256 735e99f99189`

When a hospital facility has `contract_ref = INHERIT_PARENT` and a non-empty `parent_account_id`:
- It **INHERITS** commercial SLA benefits (priority expedite shipping, dedicated escalation SLA, waiver of small restocking fees) from its parent MSA.
- It **DOES NOT INHERIT** regulatory licences (`DEA`, `EMA-GDP`, `CDSCO`). Each physical facility must hold its own active licence!

## CUSTOMER_CONTRACT_SPECIAL_CLAUSES §2 · Key Strategic MSAs
`source: CUSTOMER_CONTRACT_SPECIAL_CLAUSES.md · unversioned · IN_FORCE · effective 2026-11-10 · sha256 735e99f99189`

- **`MSA-APOLLO-2025` (`ACC-001` & all Apollo India facilities):** 4-hour response SLA on cold-chain excursions; free expedite on eligible replacements; zero-tolerance recall communication protocol.
- **`MSA-STJUDE-2024` (`ACC-002` & St. Jude US facilities):** Dedicated next-flight-out courier on eligible reshipments; automated delay notifications every 4 hours when in transit.
- **`MSA-CHARITE-2025` (`ACC-003` & Charite Berlin campuses):** Strictly governed by EU-GDP 4h QP rule (SOP-06); all excursion dispositions must include full cumulative lot history.
- **`MSA-BAYGENE-2025` (`ACC-029` Bay Area Gene Health):** White-glove cryogenic handling; immediate escalation to `STF-109` (Dr. Marcus Vance) + `STF-113` (VP Ops) on any Gene Therapy incident.
