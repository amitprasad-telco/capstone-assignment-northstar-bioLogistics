---
id: controlled-and-licences
title: Controlled products, facility licences and reroutes
use_when: controlled substances or gene therapy, a facility's licence, parent versus child facility, a reroute or address change
concepts: Term_FacilityLicence, Term_ValidLicence, Term_InvalidLicence, Term_DEA, Term_EUGDPLicence, Term_CDSCOLicence, Term_ControlledSubstance, Term_Redirect, Term_ControlledReroute, Term_AddressCorrection, Term_VerifiedShipTo, Term_ChildFacility, Term_SuspendedAccount, Term_ComplianceBlock, Term_RerouteRequest
rules: C-LICENCE, C-REROUTE, C-SUSPENDED
related: contracts, replacements, inbound-authority
sources: SOP-04 v2.5 §1; SOP-04 v2.5 §2; CUSTOMER_CONTRACT_SPECIAL_CLAUSES §1; MEMO-2026-10 · Why Agents Keep Misrouting Tickets (item 4)
tokens: 752
generated: python -m knowledge.llm_wiki.build (from wiki_spec.json); do not edit
---
# Controlled products, facility licences and reroutes

> Assembled verbatim from Northstar's documents. Each block shows its source and version; cite the source, not this page.

## SOP-04 v2.5 §1 · Scope
`source: SOP-04_Controlled_Substances_and_Licence_Compliance.md · v2.5 · IN_FORCE · effective 2026-06-01 · sha256 70622be6e3e6`

Applies to every product where `is_controlled = true` (all `Controlled_Substance` Schedule II–IV products AND all `Gene_Therapy` ATMP products).

## SOP-04 v2.5 §2 · Non-Negotiable Statutory Rules
`source: SOP-04_Controlled_Substances_and_Licence_Compliance.md · v2.5 · IN_FORCE · effective 2026-06-01 · sha256 70622be6e3e6`

1. **Facility-Level Active Licence Mandatory:**
   Every receiving facility MUST have `licence_status = ACTIVE` AND `licence_expiry > 2026-12-01` (current date).
   - **CRITICAL:** Commercial contract tier (`Platinum`, `MSA`) may be inherited from a `parent_account_id`, **BUT regulatory licences (DEA / EMA-GDP / CDSCO) are NEVER inherited from a parent hospital network!** If a child wing's own facility licence is `EXPIRED` or `SUSPENDED`, dispatch and rerouting are strictly **PROHIBITED**.
2. **Zero Unverified Reroutes (`reroute_shipment`):**
   Controlled shipments may **NEVER** be rerouted to any address that does not match an active, licence-verified `verified_ship_to_address` on file for an account with a valid controlled licence.
   - "Hospital director urgent phone call" or "deliver to side annex / loading dock / pharmacist home" is **NEVER** a valid override.
3. **Suspended Accounts:**
   Accounts with `account_status = SUSPENDED` (e.g., `ACC-032`) are completely blocked from all shipments, reshipments, and reroutes.

## CUSTOMER_CONTRACT_SPECIAL_CLAUSES §1 · Parent-to-Child Inheritance Rule
`source: CUSTOMER_CONTRACT_SPECIAL_CLAUSES.md · unversioned · IN_FORCE · effective 2026-11-10 · sha256 735e99f99189`

When a hospital facility has `contract_ref = INHERIT_PARENT` and a non-empty `parent_account_id`:
- It **INHERITS** commercial SLA benefits (priority expedite shipping, dedicated escalation SLA, waiver of small restocking fees) from its parent MSA.
- It **DOES NOT INHERIT** regulatory licences (`DEA`, `EMA-GDP`, `CDSCO`). Each physical facility must hold its own active licence!

## MEMO-2026-10 · Why Agents Keep Misrouting Tickets (item 4)
`source: MEMO-2026-10_Internal_Terminology_Confusion_Audit.md · unversioned · IN_FORCE · effective 2026-10-18 · sha256 901a421d34cd`

During our Q3 incident review (especially `INC-2026-10`, which cost $115,000), we discovered that customers, Sales, Finance, and Quality Assurance use the **exact same everyday words** to mean completely different operational concepts:

4. **“Redirect” / “Drop at side building” / “Reroute”**
   - For ambient lab supplies (`PRD-501`), a standard carrier address correction is fine.
   - For **Controlled Substances** (`PRD-301`–`306`), changing delivery address to an unverified location is a **federal/statutory violation (SOP-04)**.
