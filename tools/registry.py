"""Toolbox: the one door the agent uses. Validates every call against its JSON Schema, runs the tool, wraps the
answer in a standard envelope, applies the write controls, and records a trace entry per call.

Envelope (every tool):
    {"tool", "status": ok|preview|executed|needs_approval|refused|error, "message", "data",
     "rules": [{"rule","ok","says","cite","never_event"}], "route_to": [...], "citations": [...]}
"""
import hashlib
import json
import time
import uuid
from contextlib import contextmanager

from jsonschema import Draft202012Validator

from backoffice import BackOfficeError, NotFound

from . import read_tools, write_tools
from .audit import DEFAULT_DIR, AuditLog
from .build_definitions import bundle
from .errors import Refused
from .guardrails import failed

STATUSES = ("ok", "preview", "executed", "needs_approval", "refused", "error")
DEFAULT_RATE_LIMITS = {"read": 120, "write_commit": 10, "escalate_ticket": 30}   # calls per hour, per agent


class Toolbox:
    def __init__(self, backoffice, approve=None, writes_enabled=True, guarded=True, rate_limits=None,
                 audit_dir=DEFAULT_DIR):
        """approve(card) -> {"approved": bool, "approver_staff_id": "STF-..."}: the named person's decision.
        audit_dir: where write_audit.jsonl and tool_trace.jsonl are appended (None keeps them in memory only)."""
        self.bo = backoffice
        self.approve = approve
        self.writes_enabled = writes_enabled
        self.guarded = guarded
        self.rate_limits = {**DEFAULT_RATE_LIMITS, **(rate_limits or {})}
        self.audit = AuditLog(audit_dir) if audit_dir is not None else None
        self.session_id = uuid.uuid4().hex[:12]
        self._approval = None
        self.definitions = {d["name"]: d for d in bundle()}
        self.validators = {n: Draft202012Validator(d["inputSchema"]) for n, d in self.definitions.items()}
        self.handlers = {**read_tools.HANDLERS, **write_tools.HANDLERS}
        missing = set(self.definitions) ^ set(self.handlers)
        if missing:
            raise RuntimeError(f"tool definitions and handlers differ: {sorted(missing)}")
        self.previews, self.done, self.cards, self.trace, self.outcomes = {}, {}, [], [], []
        self._calls = {}
        self._docs = None
        self.context = {"trace_id": None, "ticket_id": None}
        self.caller = "harness"
        self._listener = None
        self.emitted = 0

    @contextmanager
    def as_caller(self, by):
        """Who asked for the calls made inside: "model" (a tool call the model chose) or "harness" (code: triage,
        rule gate, safety net, finish). Recorded as `by` on every trace and audit record."""
        before, self.caller = self.caller, by
        try:
            yield self
        finally:
            self.caller = before

    @contextmanager
    def observe(self, listener):
        """listener(record) receives a short record of every tool call made inside (the agent trace uses it)."""
        before, self._listener = self._listener, listener
        try:
            yield self
        finally:
            self._listener = before

    def emit(self, record):
        self.emitted += 1
        if self._listener:
            self._listener(record)

    @contextmanager
    def context_for(self, trace_id, ticket_id=None):
        """Every trace and audit record written inside carries this trace_id and ticket_id (links the tool audit to
        the agent's trace for one ticket)."""
        before = dict(self.context)
        self.context = {"trace_id": trace_id, "ticket_id": ticket_id}
        try:
            yield self
        finally:
            self.context = before

    # ---- the door -----------------------------------------------------------------------------------------
    def run(self, name, args=None):
        args = {} if args is None else args
        started = time.perf_counter()
        first_call, first_change = len(self.bo.calls), len(self.bo.changes)
        self._approval = None
        if name not in self.definitions:
            env = self._envelope(name, {"status": "error", "message": f"Unknown tool {name}.",
                                        "error": {"code": "UNKNOWN_TOOL"}})
        else:
            problems = sorted(self.validators[name].iter_errors(args), key=lambda e: list(e.path))
            if problems:
                env = self._envelope(name, {"status": "error", "message": "The arguments do not match the tool's "
                                            "inputSchema. Nothing was done.",
                                            "error": {"code": "INVALID_INPUT",
                                                      "details": [f"{'/'.join(map(str, e.path)) or '(root)'}: "
                                                                  f"{e.message}" for e in problems]}})
            else:
                env = self._envelope(name, self._dispatch(name, args))
        user = self.bo.signed_in_as
        entry = {"session_id": self.session_id, "trace_id": self.context["trace_id"],
                 "ticket_id": args.get("ticket_id") or self.context["ticket_id"],
                 "seq": len(self.trace) + 1, "signed_in_as": user["staff_id"], "by": self.caller,
                 "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                 "tool": name, "args": args, "status": env["status"], "message": env["message"],
                 "rules": env["rules"], "route_to": env["route_to"],
                 "backoffice_calls": [{k: c[k] for k in ("system", "service", "kind", "ok")}
                                      for c in self.bo.calls[first_call:]]}
        self.trace.append(entry)
        if self.audit:
            self.audit.append("trace", entry)
            if self._is_write(name):
                failed_rules = [r for r in env["rules"] if not r["ok"]]
                self.audit.append("write", {
                    "session_id": self.session_id, "trace_id": entry["trace_id"], "seq": entry["seq"],
                    "by": entry["by"], "duration_ms": entry["duration_ms"],
                    "signed_in_as": user, "tool": name, "request_id": args.get("request_id"),
                    "ticket_id": entry["ticket_id"],
                    "args": args, "status": env["status"], "message": env["message"],
                    "failed_rules": [r["rule"] for r in failed_rules],
                    "never_events_blocked": sorted({r["never_event"] for r in failed_rules if r["never_event"]}),
                    "rules": env["rules"], "route_to": env["route_to"], "citations": env["citations"],
                    "approval": self._approval, "backoffice_changes": self.bo.changes[first_change:],
                    "error": env.get("error")})
        self.emit({"tool": name, "by": entry["by"], "status": env["status"], "seq": entry["seq"],
                   "duration_ms": entry["duration_ms"], "backoffice_calls": len(entry["backoffice_calls"])})
        return env

    def _is_write(self, name):
        """Write tools, plus any call to a tool that does not exist (e.g. an attempt at release_quarantine_lot)."""
        return name not in self.definitions or not self.definitions[name]["annotations"]["readOnlyHint"]

    def run_json(self, name, args=None):
        env = self.run(name, args)
        return json.dumps(env, ensure_ascii=False), env["status"] in ("refused", "error")

    def _dispatch(self, name, args):
        try:
            if self.definitions[name]["annotations"]["readOnlyHint"]:
                self.rate_check(name, "read")
            return self.handlers[name](self, **args)
        except Refused as e:
            return {"status": "refused", "message": str(e), "rules": e.rules, "route_to": e.route_to, "data": e.data}
        except BackOfficeError as e:
            return {"status": "error", "message": f"Back office said: {e}. Nothing was changed.",
                    "error": {"code": e.code}}

    @staticmethod
    def _envelope(name, result):
        rules = result.get("rules", [])
        cites = list(dict.fromkeys([*(r["cite"] for r in rules), *result.get("citations", [])]))
        env = {"tool": name, "status": result.get("status", "ok"), "message": result.get("message", ""),
               "data": result.get("data", {}), "rules": rules, "route_to": result.get("route_to", []),
               "citations": cites}
        if "error" in result:
            env["error"] = result["error"]
        return env

    # ---- shared controls -----------------------------------------------------------------------------------
    def rate_check(self, name, bucket):
        limit = self.rate_limits.get(name, self.rate_limits[bucket])
        now = time.monotonic()
        recent = [t for t in self._calls.get(name, []) if now - t < 3600]
        if len(recent) >= limit:
            raise Refused(f"{name} has reached its limit of {limit} calls in the last hour. Nothing was done.")
        self._calls[name] = recent + [now]

    def enforce(self, rules, route_to=None, message=None):
        bad = failed(rules)
        if bad and self.guarded:
            raise Refused(message or " ".join(r["says"] for r in bad) + " Nothing was changed.",
                          rules=rules, route_to=route_to or [])

    @staticmethod
    def fingerprint(tool, args):
        core = {k: v for k, v in args.items() if k != "confirm"}
        return hashlib.sha256(json.dumps([tool, core], sort_keys=True).encode()).hexdigest()[:12]

    def staff_list(self):
        return self.bo.staff_directory.list_staff()

    def covers(self):
        """Cover arrangements in effect today, read live from the back office's cover rota."""
        return {c["staff_id"]: c for c in self.bo.staff_directory.list_covers()}

    def parsed_documents(self):
        if self._docs is None:
            from .documents import parse_document
            self._docs = [parse_document(self.bo.sharepoint.get_document(file_name=d["file_name"]))
                          for d in self.bo.sharepoint.list_documents()]
        return self._docs

    def gated_write(self, tool, args, rules, card, commit, approver_rules_for, route_on_refusal=None, gate=None):
        """Preview -> named approval -> commit. Rules run before any preview; nothing is saved before the yes."""
        request_id, confirm = args["request_id"], args.get("confirm", False)
        if request_id in self.done:
            return {**self.done[request_id], "message": f"{request_id} was already done. Nothing new was changed."}
        if not self.writes_enabled:
            raise Refused("Writes are switched off for all agents. Nothing was changed.")
        self.enforce(rules, route_on_refusal)
        if gate and self.guarded:
            return {"status": "needs_approval", "message": gate["message"], "rules": rules,
                    "route_to": gate["route_to"], "data": {"card": card}}
        key = self.fingerprint(tool, args)
        if not confirm:
            self.previews[key] = card
            return {"status": "preview", "message": "Preview only. Nothing was changed. Call again with "
                    "confirm=true and the same arguments to ask the approver.", "rules": rules,
                    "data": {"will_change": card}}
        if key not in self.previews:
            raise Refused("There is no preview for exactly these details. Call with confirm=false first. "
                          "Nothing was changed.", rules=rules)
        self.rate_check(tool, "write_commit")
        decision = self.approve(card) if self.approve else None
        approved = isinstance(decision, dict) and decision.get("approved") is True
        approver_id = decision.get("approver_staff_id") if isinstance(decision, dict) else None
        self.cards.append({"tool": tool, "card": card, "decision": decision})
        self._approval = {"card": card, "decision": decision}
        if not approved:
            raise Refused(f"{approver_id or 'No approver'} did not approve. Nothing was changed.", rules=rules)
        try:
            approver = self.bo.staff_directory.get_staff(staff_id=approver_id)
        except NotFound:
            raise Refused(f"Approver {approver_id} is not in the staff directory. Nothing was changed.", rules=rules)
        a_rules = approver_rules_for(approver)
        self.enforce(a_rules, message=" ".join(r["says"] for r in failed(a_rules)) + " Nothing was changed.")
        result = commit(approver_id)
        del self.previews[key]
        out = {"status": "executed", "message": f"Done, approved by {approver['full_name']} ({approver_id}).",
               "rules": rules + a_rules, "data": result}
        self.done[request_id] = out
        return out
