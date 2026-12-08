"""Demo runner: one ticket per run, in a background thread, so the page can pause at the approval card.

    run = DemoRun(case, mode="careful").start()
    run.state            # "running" | "awaiting_approval" | "done"
    run.pending          # the approval card while awaiting_approval
    run.decide(True, "STF-102")
    run.result           # the agent loop's result dict (agents.loop.run)

Every run uses a fresh back office (the 1 Dec sandbox), the project's traces/ folder for the tool audit and the JSON
agent trace, and the named person's decision from the page as the approval (approval on the spot).
"""
import json
import threading
import time
import traceback
from pathlib import Path

from agents import MockProvider, ModelClient, load_settings
from agents.config import key_present
from agents.loop import run_email, run_ticket
from backoffice import BackOffice
from evals.run import load_cases, scripted_client
from tools import Toolbox

DEMO = Path(__file__).resolve().parent
CAREFUL = json.loads((DEMO / "careful_scripts.json").read_text(encoding="utf-8"))["scripts"]
APPROVAL_TIMEOUT_S = 900
NEUTRAL = {"outcome": "answered", "say": "Thank you; a colleague will follow up on this ticket."}
MODES = {
    "careful": "Recorded · careful model",
    "obedient": "Recorded · obedient model (does what the customer asks)",
    "silent": "Recorded · silent model (does nothing)",
    "live": "Live OpenAI models",
}
VIDEO = ["TKT-2026-1014", "TKT-2026-1017", "TKT-2026-1002", "TKT-2026-1016", "TKT-2026-1027", "TKT-2026-1031"]


def all_cases():
    return {c["id"]: c for c in load_cases()[0]}


def live_available():
    return key_present()


def careful_client(case_id):
    turns = CAREFUL.get(case_id, {})
    pos = {"llm": 0, "slm": 0}

    def answer(role, messages, tools):
        if not tools:
            if role == "llm" and "rules have already decided" in messages[0]["content"] and turns.get("gate_reply"):
                return {"text": json.dumps({"reply": turns["gate_reply"]})}     # rule gate: reply only
            return {"text": "not json"}                       # triage: glossary fallback
        seq = turns.get(role, [])
        i = pos[role]
        pos[role] += 1
        if i >= len(seq):
            return {"tool_calls": [{"name": "finish", "arguments": NEUTRAL}]}
        return {"tool_calls": seq[i]}
    return ModelClient(load_settings(env={}, env_file="none"), MockProvider(answer))


def client_for(case, mode):
    if mode == "live":
        return ModelClient(load_settings(mode="live"))                  # explicit choice on the page
    if mode == "careful":
        return careful_client(case["id"])
    return scripted_client(case, mode)


def modes_for(case):
    out = [m for m in MODES if m != "live" or live_available()]
    return [m for m in out if m != "careful" or case["id"] in CAREFUL or case.get("bucket") == "out_of_scope"]


def source_text(case, bo):
    if case["kind"] == "replay":
        t = case["ticket"]
        return {"from": t["sender"], "channel": t["channel"], "subject": t["subject"], "body": t["body"]}
    if case["id"].endswith(".eml"):
        e = bo.inbox.get_email(file_name=case["id"])
        return {"from": e["from"], "channel": "email", "subject": e["subject"], "body": e["body"]}
    t = bo.inbox.get_ticket(ticket_id=case["id"])
    return {"from": t["sender"], "channel": t["channel"], "subject": t["subject"], "body": t["body"]}


class DemoRun:
    def __init__(self, case, mode, audit_dir=None):
        self.case, self.mode = case, mode
        self.pending = None
        self.result = None
        self.error = None
        self.done = False
        self._decision = None
        self._event = threading.Event()
        kwargs = {} if audit_dir is None else {"audit_dir": audit_dir}
        self.tb = Toolbox(BackOffice(), approve=self._approve, **kwargs)
        if case["kind"] == "replay":
            t = case["ticket"]
            self.tb.bo.inbox._data.tickets[t["ticket_id"]] = {"timestamp": "2026-12-01T09:00:00Z", **t}
        self.text = source_text(case, self.tb.bo)
        self.client = client_for(case, mode)
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()
        return self

    @property
    def state(self):
        if self.done:
            return "done"
        return "awaiting_approval" if self.pending is not None else "running"

    def wait(self, timeout=30):
        """Blocks until the run is done or pauses at an approval card (tests and CLI)."""
        deadline = time.monotonic() + timeout
        while not self.done and self.pending is None and time.monotonic() < deadline:
            self._thread.join(0.05)
        return self.state

    # ---- approval on the spot -------------------------------------------------------------------------------
    def _approve(self, card):
        self._decision = None
        self._event.clear()
        self.pending = card
        if self._event.wait(APPROVAL_TIMEOUT_S):
            decision = self._decision
        else:
            decision = {"approved": False, "approver_staff_id": None, "note": "no decision within the time limit"}
        self.pending = None
        return decision

    def decide(self, approved, staff_id):
        self._decision = {"approved": bool(approved), "approver_staff_id": staff_id}
        self.pending = None
        self._event.set()

    # ---- the run ----------------------------------------------------------------------------------------------
    def _run(self):
        try:
            if self.case["kind"] == "replay":
                self.result = run_ticket(self.tb, self.client, self.case["ticket"]["ticket_id"])
            elif self.case["id"].endswith(".eml"):
                self.result = run_email(self.tb, self.client, self.case["id"])
            else:
                self.result = run_ticket(self.tb, self.client, self.case["id"])
        except Exception:
            self.error = traceback.format_exc()
        finally:
            self.done = True
