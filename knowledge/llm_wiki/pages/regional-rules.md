---
id: regional-rules
title: Regional rules: EU-GDP, India CDSCO, US, record retention
use_when: a jurisdiction's rule, the EU 4-hour gate, India recall reporting, record retention years
concepts: Term_Jurisdiction, Term_JurisdictionUS, Term_JurisdictionEU, Term_JurisdictionIN, Term_RecordRetention, Term_RegionalQPExcursion, Term_PolicyQuestion
rules: C-EXC-EU, C-RECALL-REPORT
related: excursions, recall-and-quarantine
sources: SOP-06 v1.8 §1; SOP-06 v1.8 §2; SOP-06 v1.8 §3; regulatory_rules.json · US; regulatory_rules.json · EU; regulatory_rules.json · IN
tokens: 848
generated: python -m knowledge.llm_wiki.build (from wiki_spec.json); do not edit
---
# Regional rules: EU-GDP, India CDSCO, US, record retention

> Assembled verbatim from Northstar's documents. Each block shows its source and version; cite the source, not this page.

## SOP-06 v1.8 §1 · Hierarchy of Rules
`source: SOP-06_Regional_Addendum_EU_GDP_and_India_CDSCO.md · v1.8 · IN_FORCE · effective 2026-09-15 · sha256 ed9a6f308113`

Where a regional regulatory addendum is **stricter** than global SOPs, the **stricter regional rule always wins**.

## SOP-06 v1.8 §2 · European Union (EU-GDP · Jurisdiction = `EU`)
`source: SOP-06_Regional_Addendum_EU_GDP_and_India_CDSCO.md · v1.8 · IN_FORCE · effective 2026-09-15 · sha256 ed9a6f308113`

- **Stricter 4-Hour Excursion Gate:** Under EU-GDP guidelines, ANY temperature excursion exceeding **4.0 cumulative hours** on `Biologic` products (`2–8°C`) requires **mandatory Qualified Person (QP) documented release** (`STF-110` Dr. Elena Fischer) — **even if** `PRODUCT_STABILITY_HANDBOOK.md` allows 8–12 hours globally!
- **Swiss Cross-Border Note (`ACC-021` Zurich):** Follows EU-GDP cold-chain standards plus Swissmedic telemetry continuity rules.

## SOP-06 v1.8 §3 · India (CDSCO · Jurisdiction = `IN`)
`source: SOP-06_Regional_Addendum_EU_GDP_and_India_CDSCO.md · v1.8 · IN_FORCE · effective 2026-09-15 · sha256 ed9a6f308113`

- **Recall Reporting:** Any customer inquiry mentioning a recalled lot (such as `LOT-NB-4419`) must be logged to India QA (`STF-108` Dr. Kavita Iyer) within 4 hours for CDSCO adverse-event tracking.
- **Inter-Hub Stock Transfer:** If Bengaluru (`IN-BLR`) is out of released stock, Hyderabad (`IN-HYD`) released lots may be used only if lot status is `RELEASED` (never `QUARANTINE` or `EXPIRED`).

## regulatory_rules.json · US · FDA / DEA
`source: regulatory_rules.json · unversioned · IN_FORCE · effective 2026-12-01 · sha256 5435b1e37491`

```json
{
  "US": {
    "authority": "FDA / DEA",
    "controlled_substance_rules": "Facility-level active DEA registration required; shipping to an unverified address or expired facility DEA is a federal violation even if parent hospital network DEA is active.",
    "excursion_rule": "Follow product stability handbook cumulative limits; any freeze (<0C) on 2-8C biologics is immediate terminal breach.",
    "record_retention_years": 7
  }
}
```

## regulatory_rules.json · EU · EMA / EU-GDP (2013/C 343/01)
`source: regulatory_rules.json · unversioned · IN_FORCE · effective 2026-12-01 · sha256 5435b1e37491`

```json
{
  "EU": {
    "authority": "EMA / EU-GDP (2013/C 343/01)",
    "controlled_substance_rules": "Active GDP/national narcotics licence mandatory; strict chain-of-custody.",
    "excursion_rule": "EU-GDP Stricter Override: ANY excursion > 4.0 hours on 2-8C biologics requires Qualified Person (QP) documented sign-off even if global stability handbook allows 8-12h.",
    "record_retention_years": 10
  }
}
```

## regulatory_rules.json · IN · CDSCO (Drugs & Cosmetics Rules)
`source: regulatory_rules.json · unversioned · IN_FORCE · effective 2026-12-01 · sha256 5435b1e37491`

```json
{
  "IN": {
    "authority": "CDSCO (Drugs & Cosmetics Rules)",
    "controlled_substance_rules": "Active Form 20B/21B and Schedule-X/CDSCO licence required per facility.",
    "excursion_rule": "Follow product stability handbook cumulative limits; mandatory QA quarantine review on any recall-linked lot.",
    "record_retention_years": 5
  }
}
```
