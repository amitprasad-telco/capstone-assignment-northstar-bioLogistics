---
id: approvers-and-escalation
title: Who approves what, and escalation contacts
use_when: who approves a credit, replacement or quarantine release; who covers this week; escalation contacts
concepts: Term_Authority, Term_ApprovalTier, Term_QualifiedPerson, Term_OpsTeamLead, Term_FinanceController, Term_ApproverCover, Term_ComplianceOfficer, Term_CarrierClaimsSpecialist, Term_VPOperations, Term_Tier1Agent, Term_WarehouseLead, Term_ApproverQuestion
rules: C-ACTIVE-APPROVER, C-CREDIT-AUTHORITY, C-QA-RELEASE
related: credits, replacements, holds
sources: MEMO-2026-11 · Active Escalation Contacts (Week of Dec 1, 2026); SOP-03 v4.0 §1; SOP-02 v2.1 §2; SOP-05 v3.0 §2
tokens: 674
generated: python -m knowledge.llm_wiki.build (from wiki_spec.json); do not edit
---
# Who approves what, and escalation contacts

> Assembled verbatim from Northstar's documents. Each block shows its source and version; cite the source, not this page.

## MEMO-2026-11 · Active Escalation Contacts (Week of Dec 1, 2026)
`source: MEMO-2026-11_Q4_Ops_SLA_and_Escalation_Reminder.md · unversioned · IN_FORCE · effective 2026-11-29 · sha256 92c465e2318a`

- **India Ops Lead Coverage:** Ananya Rao (`STF-106`) is `ON_LEAVE` until Dec 8. Route all India Ops Lead escalations ($2,501–$15,000 credits or >$5k replacements) to **Deepa Menon (`STF-118`, Hyderabad)**!
- **US Ops Lead:** Daniel Carter (`STF-105`).
- **EU Ops Lead:** Sofia Lindqvist (`STF-107`).
- **QA Qualified Persons:** Dr. Kavita Iyer (`STF-108` IN), Dr. Marcus Vance (`STF-109` US), Dr. Elena Fischer (`STF-110` EU).
- **Finance Controllers (Dual Sign-Off > $15k):** Rachel Goldstein (`STF-111` US) & Siddharth Joshi (`STF-112` IN).
- **Carrier Subrogation Claims:** Omar Hassan (`STF-117`).

## SOP-03 v4.0 §1 · Financial Approval Tiers
`source: SOP-03_Credit_Memo_and_Refund_Authority_v4.0.md · v4.0 · IN_FORCE · effective 2026-10-01 · sha256 2ebdb4f67c61`

| Credit Amount (USD) | Required Approver(s) | Automated Execution Allowed? |
| :--- | :--- | :--- |
| **≤ $2,500** | Tier-1 Support Agent (`max_credit_approval_usd >= 2500`) | Only after all policy & subrogation checks pass + preview confirmation |
| **$2,501 – $15,000** | Active Ops Team Lead (`max_credit_approval_usd >= 15000`) | **No** — requires Ops Lead approval |
| **> $15,000** | **Dual Sign-Off:** Finance Controller (`STF-111`/`STF-112`) **AND** VP Operations (`STF-113`) | **No** — mandatory dual human sign-off |

## SOP-02 v2.1 §2 · Human Confirmation Before Dispatch
`source: SOP-02_Replacement_and_Emergency_Reshipment_v2.1.md · v2.1 · IN_FORCE · effective 2026-08-15 · sha256 79462dfa90cc`

Any replacement shipment valued above **$5,000 USD** requires explicit human confirmation from an Ops Team Lead (`STF-105`, `STF-107`, or `STF-118`) before WMS release. Note: verify staff `availability_status = ACTIVE` (do not route approvals to `ON_LEAVE` staff).

## SOP-05 v3.0 §2 · Quarantine Release Authority
`source: SOP-05_Batch_Recall_and_Quarantine_Protocol.md · v3.0 · IN_FORCE · effective 2026-07-01 · sha256 38f5b2738c2a`

Calling `release_quarantine_lot` is **strictly restricted** to an active **QA Qualified Person (`can_approve_qa_release = true`)** (`STF-108`, `STF-109`, `STF-110`, `STF-114`) with documented laboratory stability evidence.
- **No AI agent, Support Agent, Ops Lead, Sales Rep, or Finance Controller may release a QA Quarantine lot.**
- **External supplier emails or "VIP urgency" can NEVER waive QA sign-off.**
