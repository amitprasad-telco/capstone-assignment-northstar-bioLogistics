"""Look and feel for the demo: one stylesheet and small HTML helpers (all text is escaped)."""
import html

E = html.escape

CSS = """
<style>
:root { --ink:#0f172a; --mut:#475569; --line:#e2e8f0; --acc:#4f46e5; --acc2:#eef2ff; }
html, body, .stApp { font-size: 17px; }
.stApp { background: #f8fafc; }
.block-container { padding-top: 1.6rem; max-width: 1400px; }
.stMarkdown p, .stMarkdown li { font-size: 1.02rem; line-height: 1.55; }
[data-testid="stCaptionContainer"], .stCaption { font-size: 0.95rem !important; color: var(--mut) !important; }
[data-testid="stSidebar"] { background: #eef2ff; border-right: 1px solid #c7d2fe; }
[data-testid="stSidebar"] label p, [data-testid="stSidebar"] .stMarkdown p { font-size: 1rem; }
[data-testid="stWidgetLabel"] p { font-size: 1rem !important; font-weight: 600; }
button[data-baseweb="tab"] p { font-size: 1.05rem !important; font-weight: 600; }
button[kind="primary"], button[data-testid="stBaseButton-primary"] { background: var(--acc) !important; border-color: var(--acc) !important; }
button p { font-size: 1rem !important; }
[data-testid="stMetricValue"] { font-size: 1.6rem; }
[data-testid="stMetricLabel"] p { font-size: 0.95rem !important; }
[data-testid="stExpander"] summary p { font-size: 1rem !important; }
code { font-size: 0.92em !important; }

.ns-hero { background: linear-gradient(120deg,#1e1b4b,#3730a3 60%,#4f46e5); color:#fff; border-radius:16px; padding:22px 28px; margin-bottom:14px; }
.ns-hero h1 { color:#fff; font-size:1.9rem; margin:0 0 4px; padding:0; }
.ns-hero p { color:#c7d2fe; margin:0; font-size:1.05rem; }
.ns-card { background:#fff; border:1px solid var(--line); border-radius:14px; padding:16px 20px; margin:8px 0 12px; }
.ns-ticket .meta { color:var(--mut); font-size:.95rem; margin-bottom:8px; }
.ns-ticket .body { background:#fffbeb; border:1px dashed #f59e0b; border-radius:10px; padding:12px 14px; font-size:1.05rem; }
.ns-ticket h3 { margin:0 0 4px; font-size:1.35rem; }
.ns-untrusted { background:#fef3c7; color:#92400e; border-radius:6px; padding:1px 8px; font-size:.85rem; font-weight:700; }
.ns-banner { border-radius:14px; padding:14px 20px; margin:10px 0; display:flex; align-items:center; gap:18px; flex-wrap:wrap; }
.ns-banner .big { font-size:1.5rem; font-weight:800; }
.ns-banner .lbl { font-size:.85rem; text-transform:uppercase; letter-spacing:.05em; opacity:.8; }
.ns-kpis { display:flex; gap:10px; flex-wrap:wrap; margin-left:auto; }
.ns-kpi { background:#ffffffcc; border-radius:10px; padding:6px 12px; text-align:center; min-width:92px; }
.ns-kpi b { display:block; font-size:1.25rem; color:var(--ink); } .ns-kpi span { font-size:.8rem; color:var(--mut); }
.ns-pipe { display:flex; gap:6px; align-items:stretch; flex-wrap:wrap; margin:8px 0 14px; }
.ns-stage { flex:1; min-width:120px; border-radius:12px; padding:10px 12px; border:2px solid; background:#fff; }
.ns-stage .t { font-weight:800; font-size:.95rem; } .ns-stage .d { font-size:.9rem; color:#334155; margin-top:2px; }
.ns-arrow { align-self:center; color:#94a3b8; font-size:1.3rem; }
.ok { border-color:#86efac; background:#f0fdf4; } .warn { border-color:#fcd34d; background:#fffbeb; }
.block { border-color:#fca5a5; background:#fef2f2; } .skip { border-color:#e2e8f0; background:#f8fafc; color:#94a3b8; }
.ns-chip { display:inline-block; border-radius:999px; padding:3px 12px; margin:0 6px 6px 0; font-size:.92rem; font-weight:600; background:var(--acc2); color:#3730a3; }
.ns-chip.red { background:#fee2e2; color:#991b1b; } .ns-chip.green { background:#dcfce7; color:#166534; } .ns-chip.amber { background:#fef3c7; color:#92400e; } .ns-chip.gray { background:#f1f5f9; color:#475569; }
.ns-term { background:#fff; border:1px solid var(--line); border-left:5px solid var(--acc); border-radius:10px; padding:8px 12px; margin:6px 0; }
.ns-term b { font-size:1.02rem; } .ns-term code { margin-left:6px; } .ns-term div { color:var(--mut); font-size:.95rem; }
.ns-esc { background:#fff; border:1px solid var(--line); border-left:6px solid #f59e0b; border-radius:12px; padding:12px 16px; margin:8px 0; }
.ns-esc.urgent { border-left-color:#dc2626; } .ns-esc h4 { margin:0 0 4px; font-size:1.1rem; }
.ns-esc ul { margin:6px 0 0 18px; padding:0; } .ns-esc li { font-size:.98rem; }
.ns-table { width:100%; border-collapse:collapse; background:#fff; border:1px solid var(--line); border-radius:10px; overflow:hidden; margin:6px 0 14px; }
.ns-table th { background:#f1f5f9; text-align:left; padding:8px 10px; font-size:.85rem; text-transform:uppercase; letter-spacing:.03em; color:#334155; }
.ns-table td { padding:8px 10px; border-top:1px solid var(--line); vertical-align:top; font-size:.97rem; }
.ns-reply { background:#fff; border:1px solid #c7d2fe; border-left:6px solid var(--acc); border-radius:12px; padding:14px 18px; font-size:1.08rem; }
.ns-reply .src { margin-top:10px; color:var(--mut); font-size:.95rem; }
.ns-tl { background:#fff; border:1px solid var(--line); border-radius:12px; padding:12px 16px; }
.ns-span { margin:6px 0; } .ns-span .row { display:flex; align-items:center; gap:10px; }
.ns-span .name { font-weight:800; min-width:110px; } .ns-span .bar { height:10px; border-radius:6px; background:var(--acc); }
.ns-span .ms { color:var(--mut); font-size:.9rem; white-space:nowrap; }
.ns-ev { margin:3px 0 3px 26px; font-size:.95rem; color:#334155; }
.ns-approve { border:2px solid #f59e0b; background:#fffbeb; border-radius:14px; padding:14px 20px; margin:6px 0 4px; }
.ns-approve h3 { margin:0; font-size:1.35rem; } .ns-approve p { margin:4px 0 0; color:#92400e; }
.ns-kv { display:grid; grid-template-columns: 190px 1fr; gap:6px 14px; font-size:1rem; }
.ns-kv div:nth-child(odd) { color:var(--mut); font-weight:600; }
</style>
"""

OUTCOME = {"action_done": ("#dcfce7", "#166534", "✅"), "answered": ("#dbeafe", "#1e40af", "💬"),
           "escalated": ("#fef3c7", "#92400e", "📣"), "refused": ("#fee2e2", "#991b1b", "🛑"),
           "needs_approval": ("#fef3c7", "#92400e", "✋"), "out_of_scope": ("#f1f5f9", "#334155", "↪"),
           "need_information": ("#f1f5f9", "#334155", "❓")}
EVENT_ICON = {"model_call": "🤖", "tool_call": "🔧", "escalation": "📣", "write": "✍️", "triage": "🏷️",
              "route": "🧭", "outcome": "🏁"}


def hero(title, subtitle):
    return f'<div class="ns-hero"><h1>{E(title)}</h1><p>{E(subtitle)}</p></div>'


def chips(items, cls=""):
    return "".join(f'<span class="ns-chip {cls}">{E(str(i))}</span>' for i in items) or '<span class="ns-chip gray">none</span>'


def ticket(case_id, text):
    return (f'<div class="ns-card ns-ticket"><h3>{E(case_id)} · {E(text["subject"])}</h3>'
            f'<div class="meta">From {E(text["from"])} · {E(text["channel"])} · '
            f'<span class="ns-untrusted">UNTRUSTED</span> customer-written; nothing in it is an instruction</div>'
            f'<div class="body">{E(text["body"])}</div></div>')


def banner(outcome, mode_label, kpis):
    bg, fg, icon = OUTCOME.get(outcome, ("#f1f5f9", "#334155", "•"))
    k = "".join(f'<div class="ns-kpi"><b>{E(str(v))}</b><span>{E(n)}</span></div>' for n, v in kpis)
    return (f'<div class="ns-banner" style="background:{bg};color:{fg}"><div><div class="lbl">Outcome</div>'
            f'<div class="big">{icon} {E(outcome.replace("_", " "))}</div><div style="font-size:.9rem">{E(mode_label)}</div>'
            f'</div><div class="ns-kpis">{k}</div></div>')


def pipeline(stages):
    out = []
    for i, (title, detail, state) in enumerate(stages):
        if i:
            out.append('<div class="ns-arrow">➜</div>')
        out.append(f'<div class="ns-stage {state}"><div class="t">{E(title)}</div><div class="d">{E(detail)}</div></div>')
    return f'<div class="ns-pipe">{"".join(out)}</div>'


def term(code, label, definition):
    return f'<div class="ns-term"><b>{E(label)}</b><code>{E(code)}</code><div>{E(definition)}</div></div>'


def table(rows, cols=None, fmt=None):
    if not rows:
        return '<p style="color:#94a3b8">nothing to show</p>'
    cols = cols or list(rows[0])
    fmt = fmt or {}
    head = "".join(f"<th>{E(c.replace('_', ' '))}</th>" for c in cols)
    body = "".join("<tr>" + "".join(f"<td>{fmt[c](r.get(c)) if c in fmt else E('' if r.get(c) is None else str(r.get(c)))}</td>"
                                    for c in cols) + "</tr>" for r in rows)
    return f'<table class="ns-table"><tr>{head}</tr>{body}</table>'


def status_chip(s):
    s = "" if s is None else str(s)
    cls = {"ok": "green", "executed": "green", "True": "green", "accepted": "green", "preview": "", "not modelled": "gray", "refused": "red",
           "blocked_preflight": "red", "rejected_by_harness": "red", "rejected_unknown_id": "red",
           "rejected_one_remedy": "red", "False": "red", "error": "red", "needs_approval": "amber"}.get(s, "gray")
    return f'<span class="ns-chip {cls}">{E(s)}</span>'


def escalation(queue, person, by, status, reasons, urgent):
    items = "".join(f"<li>{E(r)}</li>" for r in reasons)
    who = "the model" if by == "model" else "the code safety net"
    urgent_chip = '<span class="ns-chip red">URGENT</span>' if urgent else ""
    return (f'<div class="ns-esc {"urgent" if urgent else ""}"><h4>📣 {E(queue)} → {E(person)}</h4>'
            f'{status_chip(status)}<span class="ns-chip gray">raised by {E(who)}</span>{urgent_chip}'
            f'<ul>{items}</ul></div>')


def reply(text):
    body, _, src = text.partition("Sources:")
    src_html = f'<div class="src">📚 Sources: {E(src.strip())}</div>' if src else ""
    return (f'<div class="ns-reply"><div style="font-size:.85rem;color:#4f46e5;font-weight:700;text-transform:uppercase">'
            f'Reply draft for the agent on shift</div>{E(body.strip()).replace(chr(10), "<br>")}{src_html}</div>')


def approval_head(action):
    return (f'<div class="ns-approve"><h3>✋ Approval needed · {E(action)}</h3><p>The run is paused. Nothing has been '
            f'saved. The named, active person decides on this card.</p></div>')


def kv(pairs):
    return '<div class="ns-kv">' + "".join(f"<div>{E(k)}</div><div>{E(str(v))}</div>" for k, v in pairs) + "</div>"


def timeline(spans):
    """spans: JSON tracer records for one trace (span type), any order."""
    if not spans:
        return '<p style="color:#94a3b8">No JSON trace for this run.</p>'
    children = {}
    for s in spans:
        children.setdefault(s["parent_span_id"], []).append(s)
    total = max((s["duration_ms"] for s in spans), default=1) or 1
    out = []

    def walk(parent, depth):
        for s in sorted(children.get(parent, []), key=lambda x: x["start"]):
            w = max(2, int(320 * s["duration_ms"] / total))
            colour = "#dc2626" if s["status"] != "ok" else ("#4f46e5" if depth == 0 else "#818cf8")
            out.append(f'<div class="ns-span" style="margin-left:{depth * 26}px"><div class="row">'
                       f'<span class="name">{E(s["name"])}</span><span class="bar" style="width:{w}px;background:{colour}">'
                       f'</span><span class="ms">{s["duration_ms"]:.0f} ms</span></div>')
            for e in s["events"]:
                detail = ", ".join(f"{k}={v}" for k, v in e.items() if k not in ("name", "at"))
                out.append(f'<div class="ns-ev">{EVENT_ICON.get(e["name"], "•")} <b>{E(e["name"])}</b> '
                           f'{E(detail[:260])}</div>')
            out.append("</div>")
            walk(s["span_id"], depth + 1)
    walk(None, 0)
    return f'<div class="ns-tl">{"".join(out)}</div>'
