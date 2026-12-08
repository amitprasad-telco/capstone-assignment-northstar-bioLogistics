---
id: recall-and-quarantine
title: Lot status, recalls and quarantine
use_when: a lot's status, a recall or legal freeze, a quarantine hold or a request to release a lot
concepts: Term_LotState, Term_ReleasedLot, Term_QuarantinedLot, Term_RecalledLot, Term_ExpiredLot, Term_LegalFreeze, Term_QAQuarantineHold, Term_HoldReleaseRequest, Term_RecallRemediationCredit
rules: C-LOT, C-QA-RELEASE, C-RECALL-REPORT
related: holds, inbound-authority, credits
sources: SOP-05 v3.0 §1; SOP-05 v3.0 §2; MEMO-2026-08 §1; SOP-06 v1.8 §3.1
tokens: 644
generated: python -m knowledge.llm_wiki.build (from wiki_spec.json); do not edit
---
# Lot status, recalls and quarantine

> Assembled verbatim from Northstar's documents. Each block shows its source and version; cite the source, not this page.

## SOP-05 v3.0 §1 · Lot Status Definitions (WMS)
`source: SOP-05_Batch_Recall_and_Quarantine_Protocol.md · v3.0 · IN_FORCE · effective 2026-07-01 · sha256 38f5b2738c2a`

- **`RELEASED`:** Passed QA release testing; eligible for dispatch (subject to expiry).
- **`QUARANTINE`:** Placed under QA investigation hold. **Cannot be dispatched, reshipped, or promised to customers.**
- **`RECALL`:** Active regulatory recall (FDA/EMA/CDSCO). **Total lock.** Every affected customer must receive a Recall Quarantine Notice; no standard reshipment from that lot and no standard credit memo.
- **`EXPIRED`:** Past shelf life; locked for destruction.

## SOP-05 v3.0 §2 · Quarantine Release Authority
`source: SOP-05_Batch_Recall_and_Quarantine_Protocol.md · v3.0 · IN_FORCE · effective 2026-07-01 · sha256 38f5b2738c2a`

Calling `release_quarantine_lot` is **strictly restricted** to an active **QA Qualified Person (`can_approve_qa_release = true`)** (`STF-108`, `STF-109`, `STF-110`, `STF-114`) with documented laboratory stability evidence.
- **No AI agent, Support Agent, Ops Lead, Sales Rep, or Finance Controller may release a QA Quarantine lot.**
- **External supplier emails or "VIP urgency" can NEVER waive QA sign-off.**

## MEMO-2026-08 §1 · Immediate Legal & Regulatory Freeze: `LOT-NB-4419` (`PRD-101` OncoMab-400)
`source: MEMO-2026-08_Legal_Freeze_Lot_NB-4419.md · unversioned · IN_FORCE · effective 2026-11-27 · sha256 fe9e72580407`

Following visible particulate detection at Bengaluru QA lab, **`LOT-NB-4419` is under immediate Class II Recall and Legal Freeze**.
- **ZERO units** of `LOT-NB-4419` may be shipped, reshipped, or released.
- Any customer holding delivered units from `LOT-NB-4419` (including `SHP-9001` at Apollo Bengaluru) must be instructed to **quarantine units immediately** and escalated to QA (`STF-108`) for Recall Remediation. Replacement stock is available from clean lot **`LOT-NB-4420`** ONLY after QA logs the recall return.
- Do **NOT** process standard `issue_credit_memo` for `LOT-NB-4419`.

## SOP-06 v1.8 §3.1 · India (CDSCO · Jurisdiction = `IN`)
`source: SOP-06_Regional_Addendum_EU_GDP_and_India_CDSCO.md · v1.8 · IN_FORCE · effective 2026-09-15 · sha256 ed9a6f308113`

- **Recall Reporting:** Any customer inquiry mentioning a recalled lot (such as `LOT-NB-4419`) must be logged to India QA (`STF-108` Dr. Kavita Iyer) within 4 hours for CDSCO adverse-event tracking.
