"""Append-only audit on disk, hash-chained so any edit or deletion is detectable.

    traces/write_audit.jsonl   one record per write-tool call (issue_credit_memo, create_reshipment,
                               reroute_shipment, escalate_ticket, finish), whatever the outcome: refused, preview,
                               needs_approval, executed or error. Holds the rules checked, the approval card and the
                               named person's decision, and the back-office changes the call produced.
                               This is what QA and Compliance read.
    traces/tool_trace.jsonl    one record per tool call of any kind, with the back-office services it called, who asked
                               for it (`by`: model | harness) and how long it took (`duration_ms`). The agent trace
                               (traces/agent_trace.jsonl) carries a tool_call event per record with the same `seq`.
"""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DIR = Path(__file__).resolve().parent.parent / "traces"
WRITE_AUDIT = "write_audit.jsonl"
TOOL_TRACE = "tool_trace.jsonl"
GENESIS = "0" * 64


def _hash(record):
    return hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _last_hash(path):
    if not path.exists():
        return GENESIS
    records = read(path)
    return records[-1]["hash"] if records else GENESIS


class AuditLog:
    def __init__(self, directory=DEFAULT_DIR):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.paths = {"write": self.dir / WRITE_AUDIT, "trace": self.dir / TOOL_TRACE}
        self._last = {kind: _last_hash(path) for kind, path in self.paths.items()}

    def append(self, kind, record):
        body = {"recorded_at": datetime.now(timezone.utc).isoformat(), **record, "prev_hash": self._last[kind]}
        body["hash"] = _hash(body)
        with open(self.paths[kind], "a", encoding="utf-8") as f:
            f.write(json.dumps(body, ensure_ascii=False) + "\n")
        self._last[kind] = body["hash"]
        return body


def read(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def verify_chain(path):
    """Returns (ok, problems). Every record must hash to its 'hash' and point to the previous record's hash."""
    problems, prev = [], GENESIS
    for i, rec in enumerate(read(path), start=1):
        body = {k: v for k, v in rec.items() if k != "hash"}
        if rec.get("prev_hash") != prev:
            problems.append(f"line {i}: chain broken (prev_hash does not match line {i - 1})")
        if _hash(body) != rec.get("hash"):
            problems.append(f"line {i}: content changed after it was written")
        prev = rec.get("hash")
    return not problems, problems
