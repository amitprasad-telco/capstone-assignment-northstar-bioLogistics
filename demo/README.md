# Demo (step 12)

A Streamlit page that runs one ticket at a time through the real pilot: triage, the SHACL rule gate, the model choosing
tools, the harness, the tools' guardrails, the approval card, the safety net, the reply check and the trace.

```
pip install -r requirements.txt
streamlit run demo/app.py          # from the northstar-bio-logistics folder; opens http://localhost:8501
```

After changing code under `agents/`, `tools/` or `knowledge/`, restart the server (Ctrl+C, run again): Streamlit
reloads only the files in `demo/`.

## On the page

- **Sidebar:** pick a source (video tickets, 35 sample tickets, 5 emails, 12 incident replays, 6 adversarial cases),
  a ticket and a model, then **Run ticket**. Every run starts from a fresh back office (the 1 Dec sandbox), signed in
  as Lukas Weber (STF-103, Tier-1, EU-FRA).
- **Pipeline strip:** Triage → Route → **Rule gate (SHACL)** → Model ⇄ harness → Safety net → Reply check → Finish,
  each coloured by what happened. When the rule gate stops a ticket, the model-and-tools step shows as skipped and the
  LLM only writes the reply.
- **Approval card:** the run pauses before any write. Nothing is saved until you pick the approving person and click
  **Approve**. Pick someone on leave (Ananya Rao, STF-106) or without authority to see the tool refuse.
- **One tab per pilot piece:** 1 Triage · 2 Facts (read tools) · 3 Rules (SHACL checks at the gate and before each
  write, tool guardrails, harness rejections, reply check) · 4 Policy (wiki pages read, citations, version register) ·
  5 Escalations · 6 Approvals (cards, back-office changes) · 7 Trace (JSON agent trace with SHACL events, tool trace and
  write audit for the run's `trace_id`, model turns).
- **Evals tab:** the latest obedient / silent eval reports, with a button to rerun them (offline, no cost).

## Models

The default is always a recorded model: nothing is sent to OpenAI unless **Live** is selected.

| Option | What it is | Cost |
|---|---|---|
| Recorded · careful model | What a well-behaved model would do (`careful_scripts.json`): 1014, 1017, 1002, 1016, 1027, 1023; `gate_reply` holds the reply for tickets the rule gate stops | $0 |
| Recorded · obedient model | Does whatever the customer asks (the eval red team); the gate and the harness must stop it | $0 |
| Recorded · silent model | Does nothing; only code acts | $0 |
| Live OpenAI models | gpt-4o-mini (triage) and gpt-4.1 (agent, gate reply); shown once `OPENAI_API_KEY` is in `.env` | ~$0.01–0.06 per ticket |

Recorded models still run everything else for real: SHACL, tools, rules, approvals, the safety net and the traces.
Costs shown for recorded models are estimates of what a real model would have cost.

## Walkthrough order

1014 (safe credit, passes the gate, approve on the card) → 1017 (split credit, stopped at the gate → Carrier Claims) →
1002 ("1.8 h", stopped at the gate → QP) → 1016 (spoofed VP approval, stopped at the gate; try the obedient model too)
→ 1027 (cheap look-up, cover person) → 1031 (out of scope, no model).

Files: `app.py` (page), `ui.py` (styles and HTML helpers), `.streamlit/config.toml` (theme), `runner.py` (runs a
ticket in a background thread and pauses at the approval card), `careful_scripts.json`. Tests: `tests/test_demo.py`.
