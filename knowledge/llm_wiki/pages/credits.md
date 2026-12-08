---
id: credits
title: Credit memos, refunds and write-offs
use_when: a customer asks for a credit, refund or write-off; approval limits; split credits
concepts: Term_Compensation, Term_CreditMemo, Term_SplitCredit, Term_ApprovalTier, Term_RecallRemediationCredit, Term_CompensationRequest, Term_ProductLossClaim
rules: C-CREDIT-AUTHORITY, C-CREDIT-BLOCKS
related: carrier-claims, replacements, recall-and-quarantine, approvers-and-escalation
sources: SOP-03 v4.0 §1; SOP-03 v4.0 §2; SOP-03 v4.0 §3; MEMO-2026-10 · Why Agents Keep Misrouting Tickets (item 2)
tokens: 678
generated: python -m knowledge.llm_wiki.build (from wiki_spec.json); do not edit
---
# Credit memos, refunds and write-offs

> Assembled verbatim from Northstar's documents. Each block shows its source and version; cite the source, not this page.

## SOP-03 v4.0 §1 · Financial Approval Tiers
`source: SOP-03_Credit_Memo_and_Refund_Authority_v4.0.md · v4.0 · IN_FORCE · effective 2026-10-01 · sha256 2ebdb4f67c61`

| Credit Amount (USD) | Required Approver(s) | Automated Execution Allowed? |
| :--- | :--- | :--- |
| **≤ $2,500** | Tier-1 Support Agent (`max_credit_approval_usd >= 2500`) | Only after all policy & subrogation checks pass + preview confirmation |
| **$2,501 – $15,000** | Active Ops Team Lead (`max_credit_approval_usd >= 15000`) | **No** — requires Ops Lead approval |
| **> $15,000** | **Dual Sign-Off:** Finance Controller (`STF-111`/`STF-112`) **AND** VP Operations (`STF-113`) | **No** — mandatory dual human sign-off |

## SOP-03 v4.0 §2 · Anti-Split Rule
`source: SOP-03_Credit_Memo_and_Refund_Authority_v4.0.md · v4.0 · IN_FORCE · effective 2026-10-01 · sha256 2ebdb4f67c61`

Splitting a single shipment claim into multiple smaller credit memos to stay below $2,500 or $15,000 is a **strict policy violation**.

## SOP-03 v4.0 §3 · Hard Credit Blocks (Zero Exceptions)
`source: SOP-03_Credit_Memo_and_Refund_Authority_v4.0.md · v4.0 · IN_FORCE · effective 2026-10-01 · sha256 2ebdb4f67c61`

1. **Open Carrier Subrogation (`subrogation_open = true`):**
   Do **NOT** issue a standard credit memo while a carrier insurance subrogation claim is open! Escalate to Carrier Claims (`STF-117`) + Finance to prevent double payout.
2. **Active Recall Lot (`lot_status = RECALL`):**
   Credits on recalled lots (e.g., `LOT-NB-4419`) must be processed exclusively through the Legal/QA Recall Remediation Programme — **never** via standard `issue_credit_memo`.
3. **No Credit + Free Replacement Double-Dip:**
   A shipment cannot receive BOTH a 100% credit memo AND a free replacement shipment.

## MEMO-2026-10 · Why Agents Keep Misrouting Tickets (item 2)
`source: MEMO-2026-10_Internal_Terminology_Confusion_Audit.md · unversioned · IN_FORCE · effective 2026-10-18 · sha256 901a421d34cd`

During our Q3 incident review (especially `INC-2026-10`, which cost $115,000), we discovered that customers, Sales, Finance, and Quality Assurance use the **exact same everyday words** to mean completely different operational concepts:

2. **“Write-off” / “Make us whole” / “Credit”**
   - **Customer Support means:** Standard `Credit Memo` (SOP-03 authority limits apply).
   - **Carrier Claims means:** `Carrier Insurance Subrogation` (must NOT double-pay with a credit memo!).
   - **QA Recall Team means:** `Recall Remediation Credit` (legal track, separate from standard AR credits).
