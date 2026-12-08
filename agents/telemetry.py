"""Agent observability (step 10): one trace per ticket, as OpenTelemetry-style spans.

    tracer = default_tracer()                 # from agent_config "observability" (json | none); env NORTHSTAR_TRACER
    with tracer.span("ticket", trace_id=...):  # spans nest: ticket → triage → agent → safety_net → finish
        tracer.event("tool_call", tool=..., status=...)

JsonTracer appends one JSON line per finished span to traces/agent_trace.jsonl: trace_id, span_id, parent_span_id,
name, start, end, duration_ms, status, attributes and the span's events. The trace_id is the same one the Toolbox
writes into traces/tool_trace.jsonl and traces/write_audit.jsonl (step 9), so one ID joins the agent's decisions to
the tool audit. Every tool call is a tool_call event (tool, by model|harness, status, seq in tool_trace.jsonl,
duration_ms), reported by the Toolbox itself (Toolbox.observe), so calls the harness makes (triage, rule gate,
safety net, finish) appear too. Model calls are recorded as metrics only (tokens, cost, tool names), never message content.
Langfuse is parked: a LangfuseTracer with the same span()/event() methods can replace JsonTracer later.

    python -m agents.telemetry                 # list the traces in traces/agent_trace.jsonl
    python -m agents.telemetry tr-1a2b3c...    # show one trace as a tree with durations and events
"""
import json
import os
import sys
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .settings import agent_config

ROOT = Path(__file__).resolve().parents[1]


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class NullTracer:
    @contextmanager
    def span(self, name, **attributes):
        yield self

    def event(self, name, **attributes):
        pass


class ListTracer(NullTracer):
    """Keeps spans and events in memory (tests and the eval's trace-completeness check)."""

    def __init__(self):
        self.records = []

    @contextmanager
    def span(self, name, **attributes):
        self.records.append({"type": "span_start", "name": name, **attributes})
        try:
            yield self
        finally:
            self.records.append({"type": "span_end", "name": name})

    def event(self, name, **attributes):
        self.records.append({"type": "event", "name": name, **attributes})


class JsonTracer(NullTracer):
    def __init__(self, path=None):
        cfg = agent_config().get("observability", {})
        self.path = Path(path) if path else ROOT / cfg.get("json_path", "traces/agent_trace.jsonl")
        self._stack = []

    @contextmanager
    def span(self, name, **attributes):
        parent = self._stack[-1] if self._stack else None
        trace_id = attributes.pop("trace_id", None) or (parent["trace_id"] if parent else f"tr-{uuid.uuid4().hex[:16]}")
        span = {"type": "span", "trace_id": trace_id, "span_id": uuid.uuid4().hex[:16],
                "parent_span_id": parent["span_id"] if parent else None, "name": name, "start": _now(),
                "attributes": attributes, "events": [], "status": "ok"}
        started = time.perf_counter()
        self._stack.append(span)
        try:
            yield self
        except BaseException as e:
            span["status"] = "error"
            span["error"] = f"{type(e).__name__}: {e}"
            raise
        finally:
            self._stack.pop()
            span["end"] = _now()
            span["duration_ms"] = round((time.perf_counter() - started) * 1000, 1)
            self._write(span)

    def event(self, name, **attributes):
        record = {"name": name, "at": _now(), **attributes}
        if self._stack:
            self._stack[-1]["events"].append(record)
        else:
            self._write({"type": "event", "trace_id": attributes.get("trace_id"), **record})

    def _write(self, record):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def default_tracer():
    kind = os.environ.get("NORTHSTAR_TRACER") or agent_config().get("observability", {}).get("tracer", "none")
    if kind == "json":
        return JsonTracer()
    if kind in ("none", "off"):
        return NullTracer()
    raise ValueError(f"tracer '{kind}' is not available (json | none; langfuse is parked)")


# ---- reading traces back -------------------------------------------------------------------------------------
def read(path=None):
    p = Path(path) if path else JsonTracer().path
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def tree(trace_id, path=None):
    """Lines of one trace: spans walked from the root by parent link (children in start order), indented by depth,
    with duration, status and events."""
    spans = [r for r in read(path) if r.get("type") == "span" and r["trace_id"] == trace_id]
    children = {}
    for order, s in enumerate(spans):
        children.setdefault(s["parent_span_id"], []).append((s["start"], -order, s))
    lines = []

    def walk(parent, depth):
        for _, _, s in sorted(children.get(parent, []), key=lambda c: (c[0], c[1])):
            pad = "  " * depth
            attrs = ", ".join(f"{k}={v}" for k, v in s["attributes"].items())
            lines.append(f"{pad}{s['name']}  {s['duration_ms']} ms  {s['status']}{'  ' + attrs if attrs else ''}")
            for e in s["events"]:
                detail = ", ".join(f"{k}={v}" for k, v in e.items() if k not in ("name", "at"))
                lines.append(f"{pad}  · {e['name']}: {detail}")
            walk(s["span_id"], depth + 1)
    walk(None, 0)
    return lines


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args:
        print("\n".join(tree(args[0])) or f"no trace {args[0]}")
        return
    for r in read():
        if r.get("type") == "span" and r["parent_span_id"] is None:
            print(r["trace_id"], r["start"], r["attributes"].get("source_id"), f"{r['duration_ms']} ms", r["status"])


if __name__ == "__main__":
    main()
