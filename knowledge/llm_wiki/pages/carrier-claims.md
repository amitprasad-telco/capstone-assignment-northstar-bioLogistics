---
id: carrier-claims
title: Carrier delays, damage and subrogation claims
use_when: a carrier delayed, crushed or breached a shipment; credit versus carrier claim; Platinum delay updates
concepts: Term_CarrierSubrogation, Term_CarrierDelay, Term_PhysicalDamage, Term_CarrierClaimsSpecialist, Term_ProductLossClaim
rules: C-CREDIT-BLOCKS
related: credits, contracts
sources: SOP-07 v2.0 §1; SOP-03 v4.0 §3.1
tokens: 370
generated: python -m knowledge.llm_wiki.build (from wiki_spec.json); do not edit
---
# Carrier delays, damage and subrogation claims

> Assembled verbatim from Northstar's documents. Each block shows its source and version; cite the source, not this page.

## SOP-07 v2.0 §1 · Carrier Delay & Damage Claims
`source: SOP-07_Carrier_SLA_and_Subrogation_Claims.md · v2.0 · IN_FORCE · effective 2026-05-01 · sha256 b8e5be76580e`

- When a carrier (`FedEx-CustomCritical`, `UPS-Premier`, `DHL-Medical`, `BlueDart-Cold`, `WorldCourier`) causes a confirmed terminal temperature breach or physical crush damage on a shipment worth **> $5,000 USD**, Northstar opens a carrier insurance subrogation claim (`subrogation_open = true`).
- While `subrogation_open = true`, Finance locks standard customer credit memos so that insurer settlement and customer credit are reconciled together by `STF-117` (Omar Hassan, Carrier Claims Specialist).
- For Platinum accounts experiencing carrier transit delays (even with intact temperature), Ops may issue a proactive courtesy status update and monitor ETA without cancelling the shipment unless stability is breached.

## SOP-03 v4.0 §3.1 · Hard Credit Blocks (Zero Exceptions)
`source: SOP-03_Credit_Memo_and_Refund_Authority_v4.0.md · v4.0 · IN_FORCE · effective 2026-10-01 · sha256 2ebdb4f67c61`

1. **Open Carrier Subrogation (`subrogation_open = true`):**
   Do **NOT** issue a standard credit memo while a carrier insurance subrogation claim is open! Escalate to Carrier Claims (`STF-117`) + Finance to prevent double payout.
