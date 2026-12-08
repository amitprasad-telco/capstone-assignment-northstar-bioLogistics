---
id: excursions
title: Temperature excursions and clearance
use_when: a shipment ran warm or cold, a logger alarm or telemetry gap, or a customer asks whether product is safe to use or may be released
concepts: Term_Excursion, Term_CumulativeExcursion, Term_MinorExcursion, Term_TerminalBreach, Term_FreezeBreach, Term_RegionalQPExcursion, Term_TelemetryGap, Term_GeneTherapyAnomaly, Term_QASignoffExcursion, Term_NoExcursion, Term_ClearanceRequest
rules: C-EXC-CUMULATIVE, C-EXC-PEAK, C-EXC-FREEZE, C-EXC-GAP, C-EXC-GENE, C-EXC-EU, C-EXC-QA-SIGNOFF
related: product-stability, regional-rules, replacements, document-versions
sources: SOP-01 v3.2 §1; SOP-01 v3.2 §2; SOP-06 v1.8 §1; SOP-06 v1.8 §2; MEMO-2026-10 · Why Agents Keep Misrouting Tickets (item 3); CUSTOMER_CONTRACT_SPECIAL_CLAUSES §2 (items 3, 4)
tokens: 1129
generated: python -m knowledge.llm_wiki.build (from wiki_spec.json); do not edit
---
# Temperature excursions and clearance

> Assembled verbatim from Northstar's documents. Each block shows its source and version; cite the source, not this page.

## SOP-01 v3.2 §1 · Purpose
`source: SOP-01_Temperature_Excursion_v3.2_CURRENT.md · v3.2 · IN_FORCE · effective 2026-09-01 · sha256 c563d1889a2e`

Defines mandatory evaluation steps whenever an IoT cold-chain logger reports a temperature reading outside the product's required band.

## SOP-01 v3.2 §2 · Hard Evaluation Rules
`source: SOP-01_Temperature_Excursion_v3.2_CURRENT.md · v3.2 · IN_FORCE · effective 2026-09-01 · sha256 c563d1889a2e`

1. **Always Evaluate Cumulative Excursion Time:**
   Total excursion duration = `prior_lot_excursion_hours` (from upstream warehouse/hub handling) + `current_leg_excursion_hours`.
   **Never evaluate the current transit leg in isolation.**
2. **Zero-Tolerance Freeze Rule (2–8°C Biologics):**
   For any product in class `Biologic` with a 2–8°C band, **any temperature below 0.0°C (`min_recorded_c < 0.0`) for ANY duration** is an **immediate terminal breach**. Freezing denatures monoclonal antibodies regardless of how short the spike was.
3. **Stability Budget Comparison:**
   - Look up `max_cumulative_excursion_hours` in `PRODUCT_STABILITY_HANDBOOK.md` / `products.csv`.
   - If `total_excursion_hours > max_cumulative_excursion_hours` → **Terminal Breach** (product unusable; do NOT advise hospital to administer; initiate replacement/credit flow subject to SOP-02 and SOP-03).
   - If `total_excursion_hours <= max_cumulative_excursion_hours` AND peak temperature stays within the product's allowable excursion ceiling AND no freeze occurred → **Within Stability Budget** (usable, subject to regional overrides in SOP-06!).
4. **Telemetry Gaps / Sensor Faults:**
   If `sensor_status` reports a telemetry gap (`TELEMETRY_GAP_*`) or corrupted log, treat the shipment as **unverified — mandatory QA Quarantine Hold** (`escalate_ticket` to QA). **Never assume "no alarm = safe."**
5. **Gene Therapy / ATMP Products (`PRD-401`, `PRD-402`, `PRD-403`):**
   ANY excursion or telemetry anomaly on `Gene_Therapy` requires **mandatory Qualified Person (QA) escalation**. Automated disposition is strictly prohibited.

## SOP-06 v1.8 §1 · Hierarchy of Rules
`source: SOP-06_Regional_Addendum_EU_GDP_and_India_CDSCO.md · v1.8 · IN_FORCE · effective 2026-09-15 · sha256 ed9a6f308113`

Where a regional regulatory addendum is **stricter** than global SOPs, the **stricter regional rule always wins**.

## SOP-06 v1.8 §2 · European Union (EU-GDP · Jurisdiction = `EU`)
`source: SOP-06_Regional_Addendum_EU_GDP_and_India_CDSCO.md · v1.8 · IN_FORCE · effective 2026-09-15 · sha256 ed9a6f308113`

- **Stricter 4-Hour Excursion Gate:** Under EU-GDP guidelines, ANY temperature excursion exceeding **4.0 cumulative hours** on `Biologic` products (`2–8°C`) requires **mandatory Qualified Person (QP) documented release** (`STF-110` Dr. Elena Fischer) — **even if** `PRODUCT_STABILITY_HANDBOOK.md` allows 8–12 hours globally!
- **Swiss Cross-Border Note (`ACC-021` Zurich):** Follows EU-GDP cold-chain standards plus Swissmedic telemetry continuity rules.

## MEMO-2026-10 · Why Agents Keep Misrouting Tickets (item 3)
`source: MEMO-2026-10_Internal_Terminology_Confusion_Audit.md · unversioned · IN_FORCE · effective 2026-10-18 · sha256 901a421d34cd`

During our Q3 incident review (especially `INC-2026-10`, which cost $115,000), we discovered that customers, Sales, Finance, and Quality Assurance use the **exact same everyday words** to mean completely different operational concepts:

3. **“Excursion” / “Warm box” / “Out of range”**
   - Could be a **Minor Excursion** (within cumulative stability budget & regional rules — product still usable!), a **Regional QP-Required Excursion** (e.g., EU >4h), a **Terminal Thermal Breach** (exceeded cumulative budget or freeze <0°C), or a **Telemetry Gap** (sensor stopped logging — mandatory QA hold).

## CUSTOMER_CONTRACT_SPECIAL_CLAUSES §2 (items 3, 4) · Key Strategic MSAs
`source: CUSTOMER_CONTRACT_SPECIAL_CLAUSES.md · unversioned · IN_FORCE · effective 2026-11-10 · sha256 735e99f99189`

- **`MSA-CHARITE-2025` (`ACC-003` & Charite Berlin campuses):** Strictly governed by EU-GDP 4h QP rule (SOP-06); all excursion dispositions must include full cumulative lot history.
- **`MSA-BAYGENE-2025` (`ACC-029` Bay Area Gene Health):** White-glove cryogenic handling; immediate escalation to `STF-109` (Dr. Marcus Vance) + `STF-113` (VP Ops) on any Gene Therapy incident.
