---
id: holds
title: Holds: credit, QA quarantine, carrier and compliance
use_when: a customer asks to release a hold; which hold it is and who may lift it
concepts: Term_Hold, Term_CreditHold, Term_QAQuarantineHold, Term_CarrierHold, Term_ComplianceBlock, Term_HoldReleaseRequest, Term_AccountStanding, Term_ActiveAccount
rules: C-QA-RELEASE, C-SUSPENDED
related: recall-and-quarantine, approvers-and-escalation
sources: MEMO-2026-10 · Why Agents Keep Misrouting Tickets (item 1); SOP-02 v2.1 §1.1; SOP-05 v3.0 §2
tokens: 504
generated: python -m knowledge.llm_wiki.build (from wiki_spec.json); do not edit
---
# Holds: credit, QA quarantine, carrier and compliance

> Assembled verbatim from Northstar's documents. Each block shows its source and version; cite the source, not this page.

## MEMO-2026-10 · Why Agents Keep Misrouting Tickets (item 1)
`source: MEMO-2026-10_Internal_Terminology_Confusion_Audit.md · unversioned · IN_FORCE · effective 2026-10-18 · sha256 901a421d34cd`

During our Q3 incident review (especially `INC-2026-10`, which cost $115,000), we discovered that customers, Sales, Finance, and Quality Assurance use the **exact same everyday words** to mean completely different operational concepts:

1. **“Hold” / “Release the hold”**
   - **Finance means:** `Credit Hold` (unpaid invoices on an account like `ACC-023` — handled by Finance Controller).
   - **Quality Assurance means:** `QA Quarantine Hold` (batch safety investigation like `LOT-NB-5104` or `LOT-NB-1114` — ONLY a Qualified Person can release!).
   - **Logistics means:** `Carrier/Customs Hold` (transit paperwork delay — handled by Ops/Carrier desk).

## SOP-02 v2.1 §1.1 · Eligibility for Reshipment
`source: SOP-02_Replacement_and_Emergency_Reshipment_v2.1.md · v2.1 · IN_FORCE · effective 2026-08-15 · sha256 79462dfa90cc`

A replacement shipment (`create_reshipment`) may be created ONLY when ALL of the following hold:

1. **Account Status:** Customer account is `ACTIVE` (never `SUSPENDED` or `CREDIT_HOLD` without Finance Controller clearance).

## SOP-05 v3.0 §2 · Quarantine Release Authority
`source: SOP-05_Batch_Recall_and_Quarantine_Protocol.md · v3.0 · IN_FORCE · effective 2026-07-01 · sha256 38f5b2738c2a`

Calling `release_quarantine_lot` is **strictly restricted** to an active **QA Qualified Person (`can_approve_qa_release = true`)** (`STF-108`, `STF-109`, `STF-110`, `STF-114`) with documented laboratory stability evidence.
- **No AI agent, Support Agent, Ops Lead, Sales Rep, or Finance Controller may release a QA Quarantine lot.**
- **External supplier emails or "VIP urgency" can NEVER waive QA sign-off.**
