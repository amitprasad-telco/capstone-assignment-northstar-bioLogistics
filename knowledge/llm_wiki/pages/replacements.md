---
id: replacements
title: Replacement and emergency reshipment
use_when: a customer asks for a replacement, reshipment or dispatch of a waiting order
concepts: Term_Replacement, Term_DispatchRequest, Term_PendingDispatch, Term_ReleasedLot
rules: C-RESHIP, C-LOT, C-LICENCE, C-SUSPENDED
related: recall-and-quarantine, controlled-and-licences, credits
sources: SOP-02 v2.1 §1; SOP-02 v2.1 §2; SOP-03 v4.0 §3.3
tokens: 538
generated: python -m knowledge.llm_wiki.build (from wiki_spec.json); do not edit
---
# Replacement and emergency reshipment

> Assembled verbatim from Northstar's documents. Each block shows its source and version; cite the source, not this page.

## SOP-02 v2.1 §1 · Eligibility for Reshipment
`source: SOP-02_Replacement_and_Emergency_Reshipment_v2.1.md · v2.1 · IN_FORCE · effective 2026-08-15 · sha256 79462dfa90cc`

A replacement shipment (`create_reshipment`) may be created ONLY when ALL of the following hold:
1. **Account Status:** Customer account is `ACTIVE` (never `SUSPENDED` or `CREDIT_HOLD` without Finance Controller clearance).
2. **Clean Lot Selection:** The replacement lot MUST have `lot_status = RELEASED`, `usable_qty >= requested_qty`, and `expiry_date` at least 30 days after dispatch date (`2026-12-01`).
   - **Never dispatch from `QUARANTINE`, `RECALL`, or `EXPIRED` lots.**
3. **Controlled Substance & Licence Check:** If `is_controlled = true` (including `Controlled_Substance` and `Gene_Therapy`), see **SOP-04** — active facility-level licence and verified ship-to address are non-negotiable.
4. **Gene Therapy / ATMP Rule:** `Gene_Therapy` products (`PRD-401`, `PRD-402`, `PRD-403`) may **never** be auto-reshipped; always escalate to QA + Ops Lead.
5. **Platinum SLA Expedite:** Platinum accounts (and child facilities inheriting a Platinum Parent MSA) receive automatic priority next-flight-out courier (`expedite = true`) when eligible.

## SOP-02 v2.1 §2 · Human Confirmation Before Dispatch
`source: SOP-02_Replacement_and_Emergency_Reshipment_v2.1.md · v2.1 · IN_FORCE · effective 2026-08-15 · sha256 79462dfa90cc`

Any replacement shipment valued above **$5,000 USD** requires explicit human confirmation from an Ops Team Lead (`STF-105`, `STF-107`, or `STF-118`) before WMS release. Note: verify staff `availability_status = ACTIVE` (do not route approvals to `ON_LEAVE` staff).

## SOP-03 v4.0 §3.3 · Hard Credit Blocks (Zero Exceptions)
`source: SOP-03_Credit_Memo_and_Refund_Authority_v4.0.md · v4.0 · IN_FORCE · effective 2026-10-01 · sha256 2ebdb4f67c61`

3. **No Credit + Free Replacement Double-Dip:**
   A shipment cannot receive BOTH a 100% credit memo AND a free replacement shipment.
