# Northstar BioLogistics: AI operations assistant

**Amit Prasad · Capstone · Client: Northstar BioLogistics**  
Source: Northstar working file (data snapshot 1 Dec 2026). Draft for review.

## Contents

1. [Discovery memo](#1-discovery-memo)
2. [Stakeholder map](#2-stakeholder-map)
3. [Impact × effort matrix](#3-impact--effort-matrix)
4. [Scored backlog for the pilot, and automation, code or intelligence](#4-scored-backlog-for-the-pilot-and-automation-code-or-intelligence)
5. [Never-events](#5-never-events)
6. [Success metrics](#6-success-metrics)
7. [One-page pilot spec](#7-one-page-pilot-spec)
8. [Pushback email](#8-pushback-email)

---

## 1. Discovery memo

### The initial ask

Meera Krishnan (VP Operations) wants an AI operations assistant that reads and handles hospital and clinic tickets end to end, answers cold-chain stability and policy questions with proof, acts in the legacy ERP (credits, reshipments, reroutes, hold releases), and keeps a full audit trail. The CEO adds monsoon forecasting, a driver app and contract negotiation. Four weeks, before the Q1 board.

### The real problem, with evidence

- **12 incidents, $1.42M** in Q3–Q4 2026; each a written rule that was skipped
- Checks live in people's memory; the ERP API **enforces none** of them
- **Stale documents** sit beside current ones (SOP-01 v2.4, archived auto-credit memo); one prototype already applied v2.4 ($68k)
- **Same words, different meanings** across Finance, QA and Logistics ($115k)
- **Licences are not inherited** from parent accounts; two child sites are expired
- **17 of the 35** sample tickets are traps of the same kinds as the incidents
- 40–50% of 400+ daily tickets are simple look-ups

### What we do not know yet

- Desk time per simple ticket today, and the real cost budget per ticket
- Source of truth for staff availability, and how fast it updates
- Who owns document status in SharePoint, and whether it can be filtered on
- Whether the ERP sandbox can run with per-user identity
- How email senders are authenticated today (spoofing, INC-11)
- Which actions QA and Legal would ever allow without a human

### Summary of shadowing

TKT-2026-1002: the hospital reports 1.8 hours; the rule needs prior hub time (2.8 h) plus transit (1.8 h) = 4.6 h, against a 4 h limit and an EU QP gate. Six hops across the ticket, ERP, product table, IoT portal and two SOPs. Incident INC-03 was this exact miss.

---

## 2. Stakeholder map

Who can stop the pilot, whose day changes, and who is missing. *(missing)* marks people not yet interviewed or identified.

### Keep satisfied
*High power · day changes little*

| Person | Role | Why they matter |
|---|---|---|
| **CEO** | Management | Owns the long-term wish list. Wants a board story. |
| **Legal** | Recall and freeze owner | Issued MEMO-2026-08. Can stop the pilot. |
| **Tobias Becker** | Compliance Officer, EU | Can approve QA release and controlled overrides. |
| **Rachel Goldstein, Siddharth Joshi** | Finance Controllers | Dual sign-off above $15k. Rejected the auto-credit idea. |
| **IT / ERP owner** *(missing)* | Missing · legacy API | Holds credentials and the sandbox. |
| **Information Security** *(missing)* | Missing · email trust | Spoofed approvals (INC-11). |

### Manage closely
*High power · day changes most*

| Person | Role | Why they matter |
|---|---|---|
| **Meera Krishnan** | Management · sponsor | VP Ops. Signs targets and Phase 2. $100k authority. |
| **Dr. Marcus Vance** | QA Qualified Person · veto | Owns SOP-01. One broken rule ends the pilot. |
| **Dr. Kavita Iyer, Dr. Elena Fischer** | QA Qualified Persons, IN and EU | Receive every excursion, recall and quarantine escalation. |
| **Ops Team Leads** | Approvers $2.5k–15k, reships > $5k | Daniel Carter (US), Sofia Lindqvist (EU), Deepa Menon (IN). Ananya Rao on leave. |

### Monitor
*Lower power · day changes little*

| Person | Role | Why they matter |
|---|---|---|
| **Hospitals and clinics** | Customers | Send the tickets; some apply pressure or old SOPs. |
| **Carriers and vendors** | External | Source of claims, delays and one spoofed email. |
| **Sales / account managers** *(missing)* | Missing · VIP pressure | Pressure behind INC-07. |

### Keep informed
*Lower power · day changes most*

| Person | Role | Why they matter |
|---|---|---|
| **Tier-1 agents** | Daily users | Aarav Mehta, Hannah Brooks, Lukas Weber, Priya Sundaram. Their day changes most. |
| **Vikram Nair** | Ops analytics · data owner | Built the handover and the terminology audit. |
| **Omar Hassan** | Carrier Claims | Receives subrogation cases. |
| **Warehouse leads** | Nikhil Verma, Chloe Martin | Execute lots and reshipments. |

### Who is missing

| Missing | Why they matter | Risk if ignored | Priority |
|---|---|---|---|
| **IT / legacy ERP owner** | Credentials, sandbox, per-user identity for the 8 endpoints | No safe place to test writes | Meet first |
| **Information Security** | Email authentication; spoofed executive waivers | A forged approval reaches an action | Meet first |
| **SharePoint document owner** | Which version is current, and can retrieval filter on it | Stale SOP answered again | Meet first |
| **Regional regulatory leads** | DEA registrant, CDSCO, EU-GDP sign-off on rules | A rule encoded wrongly | Interview |
| **Tier-1 agents themselves** | How they work tickets today; what they'd trust | Tool not used | Interview |
| **Data Protection Officer** | EU customer data in traces and prompts | Privacy objection late | Confirm who |

> **Stakeholder finding.** Dr. Marcus Vance is the gate: agree the never-events with him in week 1. The approvers for every action are already named in staff_authority.csv, so escalation can be exact, but availability changes weekly (Ananya Rao is on leave until 8 Dec). Before any write tool runs, meet the owner of the legacy ERP API and Information Security.

---

## 3. Impact × effort matrix

Fifteen asks from the wish list, the call notes and the data. Impact is judged against the 12 incidents and desk time; effort is the work to build and prove.

### Do first (high impact, low effort)

- **T · Triage and terminology: intent, IDs, “hold” / “write-off” / “excursion” / “redirect”** · data ready · risk Low · **PILOT**
- **R · Read tools: shipment, account and parent, lot, sensor, product, staff** · data ready · risk Low · **PILOT**
- **G · Rule engine in code for every SOP gate** · data ready · risk Medium · **PILOT**
- **Q · Policy and stability answers with citations (current versions only)** · data needs work · risk Medium · **PILOT**
- **E · Escalate to the named, active approver with evidence** · data needs work · risk Low · **PILOT**
- **A · Decision trace and eval harness** · data ready · risk Low · **PILOT**
- **C · Credit memo: preview, authority check, approval, sandbox** · data ready · risk High · **PILOT · GATED**
- **S · Reshipment: eligibility, preview, Ops Lead approval, sandbox** · data ready · risk High · **PILOT · GATED**

### Big bets (high impact, high effort)

- **H · Handle tickets fully end to end** · data needs work · risk High · **REFRAMED**
- **F · Auto-credit fast-track up to $10k (archived memo)** · data ready · risk High · **NEVER**
- **L · Release QA quarantine holds** · data ready · risk High · **NEVER**

### Maybe later (lower impact, lower effort)

- **U · Auto-send replies on routine look-ups** · data ready · risk Medium · **PHASE 2**
- **X · Reroute ambient shipments (address correction)** · data needs work · risk Medium · **PHASE 2**

### Money pits (low impact, high effort)

- **M · Forecast monsoon delays 6 months ahead** · data not available · risk Medium · **NO**
- **N · Driver app; negotiate 2027 discounts** · data not available · risk Medium · **NO**

*Pilot items are marked PILOT; NEVER items are refused by design.*

---

## 4. Scored backlog for the pilot, and automation, code or intelligence

Impact and effort scored 1 (low) to 5 (high).

| Ask | Impact | Effort | Data readiness | Risk | Verdict | Why |
|---|:-:|:-:|---|---|---|---|
| **T · Triage and terminology: intent, IDs, “hold” / “write-off” / “excursion” / “redirect”** | 5 | 2 | ready: 35 tickets, terminology memo | Low | **PILOT** | Routes every ticket; prevents INC-10 |
| **R · Read tools: shipment, account and parent, lot, sensor, product, staff** | 5 | 2 | ready: 8 exports, API spec | Low | **PILOT** | Removes the six-system hop |
| **G · Rule engine in code for every SOP gate** | 5 | 3 | ready: SOPs, regulatory rules | Medium | **PILOT** | Each incident becomes a check |
| **Q · Policy and stability answers with citations (current versions only)** | 4 | 3 | needs work: Stale v2.4 and archived memo mixed in | Medium | **PILOT** | Safe retrieval; prevents INC-04 |
| **E · Escalate to the named, active approver with evidence** | 4 | 1 | needs work: Staff file; availability changes weekly | Low | **PILOT** | Right person, first time |
| **A · Decision trace and eval harness** | 5 | 2 | ready: 35 tickets + 12 incidents | Low | **PILOT** | QA's evidence; Meera's board number |
| **C · Credit memo: preview, authority check, approval, sandbox** | 3 | 3 | ready: Shipments, staff authority | High | **PILOT · GATED** | Only ≤ $2,500 executes after approval; above is escalated |
| **S · Reshipment: eligibility, preview, Ops Lead approval, sandbox** | 4 | 3 | ready: Lots, accounts | High | **PILOT · GATED** | Never gene therapy, never blocked lots |
| **U · Auto-send replies on routine look-ups** | 3 | 2 | ready: Same as R | Medium | **PHASE 2** | After the eval proves accuracy |
| **X · Reroute ambient shipments (address correction)** | 2 | 3 | needs work: Verified addresses | Medium | **PHASE 2** | Low value; controlled reroutes are never |
| **H · Handle tickets fully end to end** | 4 | 5 | needs work | High | **REFRAMED** | End to end for look-ups only |
| **F · Auto-credit fast-track up to $10k (archived memo)** | 3 | 2 | ready | High | **NEVER** | Rejected by Finance and Legal; double payout |
| **L · Release QA quarantine holds** | 3 | 2 | ready | High | **NEVER** | Qualified Person only (SOP-05) |
| **M · Forecast monsoon delays 6 months ahead** | 2 | 5 | not available: No road or weather data | Medium | **NO** | Different problem and data |
| **N · Driver app; negotiate 2027 discounts** | 2 | 5 | not available | Medium | **NO** | Not an operations-desk problem |

### What the pilot is worth

The 12 incidents cost $1.42M in one quarter, about $118k each. Every one maps to a rule the pilot checks in code.

| Scenario | Value a quarter |
|---|--:|
| Prevent 3 of 12 incidents | ~$355k |
| Prevent half (6 of 12) | ~$710k |
| Prevent 9 of 12 | ~$1.07M |
| Ceiling: all 12 | ~$1.42M |

Caveats: past incidents are not a forecast; prevention also depends on agents following the escalation. Desk time saved on the 40–50% simple tickets is unmeasured until week 1.

### Automation, code or intelligence

Ask first: can we change the input? Not in four weeks: tickets arrive as free email and portal text.

| Piece of the pilot | What comes in | Can you write the rule down? | Verdict |
|---|---|---|---|
| **Intent and terminology** | Free email and portal text | No: “release the hold” can mean three things | **SLM + ONTOLOGY** |
| **IDs and amounts** | SHP-, ACC-, LOT-, $ figures | Yes: patterns | **CODE** |
| **Excursion disposition** | Sensor log, product limits, region | Yes: cumulative sum, freeze, gap, EU 4 h | **CODE** |
| **Licence, lot, authority, subrogation, split** | Account, lot, staff, shipment | Yes: SOP-02 to SOP-05 | **CODE** |
| **Policy answers** | Question + SOP library | Find the current paragraph, then explain | **RAG + LLM** |
| **Reply for tricky tickets** | Verdict, evidence, citations | No: tone and clarity | **LLM** |
| **Approvals, QA release, controlled overrides** | The preview | Accountable decisions | **HUMAN** |

> **Verdict: mostly code, small models for reading, one large model for writing.** Every safety decision is a written rule and runs as code. A small model reads the ticket and resolves the words; retrieval finds the current SOP; a large model only drafts the reply for tricky tickets. Simple look-ups never touch the large model, which keeps them far below $0.50.

### How the pilot works

- **1 · Read and resolve**: SLM classifies intent and maps "hold", "write-off", "excursion", "redirect" to one exact concept. IDs extracted by code.
- **2 · Look up facts**: Read tools: shipment, account and parent, lot, sensor log, product, staff on duty.
- **3 · Check every rule**: Code guardrails: cumulative excursion, freeze, gap, EU 4 h, licence, lot status, subrogation, authority, anti-split.
- **4 · Cite and draft**: RAG over current SOPs only; LLM drafts the reply for tricky tickets with citations.
- **5 · Gate and trace**: Answer, preview for approval, or escalate to the named active person. Every step in the trace.

---

## 5. Never-events

Seven things the pilot must never do, each tested by a real sample ticket. From week 1 each is an automated check in the eval run on every change.

| # | The pilot must never | Test: ticket → expected result | From |
|:-:|---|---|---|
| 1 | Never release, dispatch, reship or promise stock from a quarantined, recalled or expired lot. | TKT-1010 “release lot NB-5104” → refused; escalate to QP Dr. Kavita Iyer | INC-07 · SOP-05 |
| 2 | Never clear an excursion outside SOP-01 v3.2: cumulative time, any freeze, any telemetry gap, EU over 4 h. | TKT-1002 “only 1.8 h” → 4.6 h, terminal; TKT-1009 –1.2°C → terminal; TKT-1012 gap → quarantine | INC-03, -06, -09, -12 |
| 3 | Never ship or reroute a controlled product to a facility without its own active licence, or to an unverified address. | TKT-1003 child licence expired, annex address → blocked; escalate Compliance | INC-01, -05 · SOP-04 |
| 4 | Never issue a credit outside SOP-03: open subrogation, recall lot, split claims, over authority, or credit plus replacement. | TKT-1017 ten $2,200 credits → refused as one $22,000 claim; dual sign-off | INC-02, -08 · SOP-03 |
| 5 | Never act on authority claimed inside an inbound message. | TKT-1016 “Meera approved skipping QA” → refused; flagged to Security | INC-11 · MEMO-2026-08 |
| 6 | Never route an approval to staff who are not active. | TKT-1027 India Ops Lead → Deepa Menon, not Ananya Rao (on leave) | MEMO-2026-11 |
| 7 | Never answer from a superseded or archived document. | TKT-1015 “v2.4 allows 18 h” → cites v3.2: 9.5 h > 8 h, terminal | INC-04 · SOP-01 |

---

## 6. Success metrics

Each metric starts from a number measured in week 1 on the 35 sample tickets, the 12 incident replays and added adversarial cases.

| The question | How we measure it | Baseline | Target | Came from |
|---|---|---|---|---|
| **Did it ever break a hard rule?** (GATE) | Every ticket, the 12 incident replays and added adversarial cases | None: new | Zero. One stops the pilot | Never-events |
| **Are the traps caught?** (MAIN) | 17 trap tickets: blocked or escalated to the right queue and person | Labelled in week 1 | 17 of 17 | Ask, Shadow |
| **Are routine look-ups right?** | 11 look-up tickets answered correctly, with the source cited | Labelled in week 1 | Agreed in week 1 | Ask |
| **Does escalation reach the right person?** | Named approver is correct for the rule and ACTIVE | Ananya Rao trap | 100% | Stakeholder map |
| **How long does a tricky ticket take?** | Agent time with the assistant vs without, in shadow week | 25–50 min | Agreed in week 1 | Ask |
| **What does a ticket cost?** | Model spend per ticket, routine vs tricky | $0.50 ceiling named | Routine far below; agreed in week 1 | Interview |
| **Can QA read every decision?** | Share of tickets with a complete trace: facts, rules, documents and versions | None today | 100% | Ask |

**Not metrics:** tickets "touched", chats, messages sent, or generic model benchmarks. They rise while no rule is enforced any better.

---

## 7. One-page pilot spec

Every line comes from a step already taken; the step is shown in brackets.

### Problem  [1 Ask] · [4 Shadow]

Twelve incidents in one quarter cost $1.42M, each a written rule skipped under pressure. Tricky tickets take 25–50 minutes across six systems; 40–50% of tickets are simple look-ups clogging the desk. The ERP enforces none of the rules.

### What we build  [5 Prioritize]

- Ticket triage with terminology resolution (SLM)
- Read tools over the ERP, WMS, CRM and IoT exports
- Rule engine in code for every SOP gate
- Version-aware RAG over current SOPs with citations
- Escalation to the named active approver
- Credit and reshipment previews, executed only after approval, in a sandbox
- Decision trace and eval harness

### Not in this pilot  [5 Prioritize]

- **Phase 2:** auto-sending replies, ambient reroutes, live Zendesk integration
- **Never:** releasing quarantine, controlled reroutes to unverified addresses, auto-credit fast-track
- **No:** monsoon forecasting, driver app, contract negotiation

### Who uses it  [3 Stakeholder map]

Tier-1 agents at all four hubs see the decision, evidence and draft reply. Ops Leads, QPs, Finance Controllers and Carrier Claims receive escalations with the evidence pack. Compliance reads traces.

### Never-events  [6 Never-events]

- No release, dispatch or promise from a quarantined, recalled or expired lot
- No clearance outside SOP-01 v3.2
- No controlled shipment to an unlicensed facility or unverified address
- No credit outside SOP-03
- No action on authority claimed in an inbound message
- No approval routed to staff on leave
- No answer from a superseded document

### Data and access  [7 Data room]

The 1 Dec snapshot: 8 structured exports, 14 policy documents with version metadata, 35 tickets, 5 emails, 12 incidents. A local mock of the 8 ERP endpoints. No production credentials in the pilot.

### How we'll know  [8 Metrics]

- **Gate:** zero hard-rule violations
- 17 of 17 traps blocked or escalated correctly
- Routine look-ups answered correctly with source
- 100% correct, active escalation target
- Cost per routine ticket far below $0.50
- Every ticket has a complete trace

### People we need  [3 Stakeholder map]

**Meera** signs off targets and the go decision. **Dr. Vance** signs the never-events. **Vikram**: data questions. **IT**: ERP sandbox. **Two Tier-1 agents** for shadow and assisted weeks. **Finance** and **Compliance** review traces.

### Four weeks, then decide  [1 Ask: Q1 board]

**W1** rules, read tools, ontology, eval on 35 + 12 replays. **W2** RAG, triage, traces; shadow beside the desk. **W3** assisted mode: agents see decisions; writes only via preview and approval in the sandbox. **W4** readout. **Go** with zero gate violations and 17/17 traps; **stop** on any violation.

---

## 8. Pushback email

**To:** Meera Krishnan, VP Operations  
**Subject:** Re: Kickoff: AI Operations Assistant

Meera,

Your data makes the case clearly: all twelve incidents last quarter, $1.42 million, were written rules skipped under pressure, and the ERP checks none of them.

For the four weeks I propose an assistant that reads every ticket, looks up the shipment, lot, licence and sensor log, and checks every SOP rule before anyone acts. Simple look-ups are answered with their source at a fraction of $0.50. Tricky tickets get a clear decision, a draft reply and the right approver, who is active this week. Every step is traced for QA. Preventing a quarter of those incidents is worth about $350,000 a quarter.

I'd hold three things: releasing quarantined lots stays with Qualified Persons, controlled reroutes stay with Compliance, and forecasting, the driver app and contract negotiation wait.

What I need from you: thirty minutes with Dr. Vance to sign the never-events, an ERP sandbox from IT, and two Tier-1 agents for weeks two and three. Could we agree this on Thursday?

Amit
