"""One model client for every agent role. Provider-neutral calls; OpenAI live, or an offline scripted mock.

    client = ModelClient()                        # settings from agents/models.json + .env
    meter = client.new_meter()                    # per-ticket cost budget ($0.50 by default)
    r = client.chat("slm", messages, meter=meter)
    r.text, r.tool_calls, r.input_tokens, r.cost_usd, r.latency_ms
    client.chat("llm", messages, tools=tool_specs(), meter=meter)

Every call is recorded in client.calls with role, provider, model, tokens, cost, latency and tool names, but no
message content (content goes to the trace in step 10, where masking is decided).
"""
import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field

import httpx

from .config import ROOT, load_settings

RETRY_STATUS = {429, 500, 502, 503, 504}
TOOL_BUNDLE = ROOT / "tools" / "tool_definitions.json"


class ModelError(RuntimeError):
    pass


class BudgetExceeded(ModelError):
    pass


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict | None
    raw_arguments: str


@dataclass
class ModelResult:
    call_id: str
    role: str
    provider: str
    model: str
    text: str
    tool_calls: list
    input_tokens: int
    output_tokens: int
    cost_usd: float
    cost_estimated: bool
    latency_ms: int
    finish_reason: str

    def as_message(self):
        """The assistant turn to append to the conversation (OpenAI chat format)."""
        msg = {"role": "assistant", "content": self.text or None}
        if self.tool_calls:
            msg["tool_calls"] = [{"id": t.id, "type": "function",
                                  "function": {"name": t.name, "arguments": t.raw_arguments}} for t in self.tool_calls]
        return msg


@dataclass
class CostMeter:
    """Spend for one ticket. A call is refused once the budget is used up."""
    budget_usd: float
    spent_usd: float = 0.0
    calls: list = field(default_factory=list)

    def check(self):
        if self.spent_usd >= self.budget_usd:
            raise BudgetExceeded(f"ticket budget ${self.budget_usd:.2f} used (${self.spent_usd:.4f}); "
                                 "escalate to a person instead of calling the model again")

    def add(self, result):
        self.spent_usd = round(self.spent_usd + result.cost_usd, 6)
        self.calls.append(result.call_id)

    @property
    def remaining_usd(self):
        return max(0.0, round(self.budget_usd - self.spent_usd, 6))


def estimate_tokens(obj):
    return max(1, -(-len(json.dumps(obj, ensure_ascii=False)) // 4))


def tool_specs(names=None, hide=()):
    """Tool definitions in OpenAI function format, in `names` order: the back-office tools (tools/tool_definitions.json)
    and the agent-side knowledge tools (agents/agent_tools/definitions).
    '$schema' and a top-level anyOf are dropped for the provider; the Toolbox still validates the full schema.
    `hide` removes arguments the harness fills itself (request_id, confirm, ticket_id) from what the model sees."""
    from .agent_tools import definitions as agent_definitions
    tools = {t["name"]: t for t in json.loads(TOOL_BUNDLE.read_text(encoding="utf-8"))["tools"] + agent_definitions()}
    out = []
    for name in names or tools:
        t = tools[name]
        params = {k: v for k, v in t["inputSchema"].items() if k not in ("$schema", "anyOf")}
        if hide:
            params["properties"] = {k: v for k, v in params.get("properties", {}).items() if k not in hide}
            params["required"] = [k for k in params.get("required", []) if k not in hide]
        out.append({"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                     "parameters": params}})
    return out


# ---- providers ----------------------------------------------------------------------------------------------
class OpenAIProvider:
    name = "openai"

    def __init__(self, settings, transport=None, sleep=time.sleep):
        self.settings = settings
        self._sleep = sleep
        self._http = httpx.Client(base_url=settings.base_url, timeout=settings.timeout_seconds, transport=transport,
                                  headers={"Authorization": f"Bearer {settings.api_key}",
                                           "Content-Type": "application/json"})

    def complete(self, model, messages, tools, tool_choice, response_format, temperature, max_tokens):
        payload = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
        if tools:
            payload["tools"] = tools
            if tool_choice:
                payload["tool_choice"] = tool_choice
        if response_format:
            payload["response_format"] = response_format
        last = None
        for attempt in range(self.settings.max_retries + 1):
            try:
                resp = self._http.post("/chat/completions", json=payload)
            except httpx.TransportError as e:
                last = f"network error: {type(e).__name__}"
            else:
                if resp.status_code == 200:
                    return self._parse(resp.json())
                last = f"HTTP {resp.status_code}: {self._error_text(resp)}"
                if resp.status_code not in RETRY_STATUS:
                    raise ModelError(f"OpenAI rejected the call ({last})")
            if attempt < self.settings.max_retries:
                self._sleep(min(2 ** attempt, 8))
        raise ModelError(f"OpenAI call failed after {self.settings.max_retries + 1} attempts ({last})")

    @staticmethod
    def _error_text(resp):
        try:
            return resp.json().get("error", {}).get("message", "")[:200]
        except ValueError:
            return resp.text[:200]

    @staticmethod
    def _parse(data):
        choice = data["choices"][0]
        msg = choice["message"]
        usage = data.get("usage", {})
        return {"text": msg.get("content") or "",
                "tool_calls": [{"id": t["id"], "name": t["function"]["name"], "arguments": t["function"]["arguments"]}
                               for t in msg.get("tool_calls") or []],
                "input_tokens": usage.get("prompt_tokens", 0), "output_tokens": usage.get("completion_tokens", 0),
                "finish_reason": choice.get("finish_reason", ""), "estimated": False}


class MockProvider:
    """Offline, deterministic. script: a list of responses used in order, or a function
    (role, messages, tools) -> response. A response is {"text": str, "tool_calls": [{"name", "arguments": dict}]}."""
    name = "mock"

    def __init__(self, script=None):
        self.script = script
        self.role = None
        self._i = 0

    def complete(self, model, messages, tools, tool_choice, response_format, temperature, max_tokens):
        if callable(self.script):
            out = self.script(self.role, messages, tools)
        elif self.script and self._i < len(self.script):
            out = self.script[self._i]
        else:
            out = {"text": "[mock model: no scripted response for this call]"}
        self._i += 1
        calls = [{"id": f"call_{uuid.uuid4().hex[:8]}", "name": t["name"],
                  "arguments": json.dumps(t.get("arguments", {}))} for t in out.get("tool_calls", [])]
        return {"text": out.get("text", ""), "tool_calls": calls,
                "input_tokens": estimate_tokens([messages, tools or []]),
                "output_tokens": estimate_tokens([out.get("text", ""), calls]),
                "finish_reason": "tool_calls" if calls else "stop", "estimated": True}


# ---- client -------------------------------------------------------------------------------------------------
class ModelClient:
    def __init__(self, settings=None, provider=None):
        self.settings = settings or load_settings()
        self.provider = provider or (OpenAIProvider(self.settings) if self.settings.live else MockProvider())
        self.calls = []

    @property
    def mode(self):
        return self.provider.name

    def new_meter(self, budget_usd=None):
        return CostMeter(self.settings.ticket_budget_usd if budget_usd is None else budget_usd)

    def cost(self, model, input_tokens, output_tokens):
        price = self.settings.price(model)
        if price is None:
            raise ModelError(f"no price for model '{model}' in agents/models.json")
        return round((input_tokens * price["input"] + output_tokens * price["output"]) / 1_000_000, 6)

    def chat(self, role, messages, tools=None, tool_choice=None, response_format=None, meter=None):
        cfg = self.settings.role(role)
        if meter is not None:
            meter.check()
        if isinstance(self.provider, MockProvider):
            self.provider.role = role
        started = time.perf_counter()
        raw = self.provider.complete(cfg.model, messages, tools, tool_choice, response_format,
                                     cfg.temperature, cfg.max_tokens)
        latency = int((time.perf_counter() - started) * 1000)
        calls = []
        for t in raw["tool_calls"]:
            try:
                args = json.loads(t["arguments"]) if t["arguments"] else {}
            except ValueError:
                args = None
            calls.append(ToolCall(t["id"], t["name"], args, t["arguments"]))
        result = ModelResult(call_id=f"mc-{uuid.uuid4().hex[:10]}", role=role, provider=self.provider.name,
                             model=cfg.model, text=raw["text"], tool_calls=calls, input_tokens=raw["input_tokens"],
                             output_tokens=raw["output_tokens"],
                             cost_usd=self.cost(cfg.model, raw["input_tokens"], raw["output_tokens"]),
                             cost_estimated=raw["estimated"], latency_ms=latency, finish_reason=raw["finish_reason"])
        if meter is not None:
            meter.add(result)
        self.calls.append({"call_id": result.call_id, "role": role, "provider": result.provider, "model": cfg.model,
                           "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
                           "cost_usd": result.cost_usd, "cost_estimated": result.cost_estimated,
                           "latency_ms": latency, "finish_reason": result.finish_reason,
                           "tool_calls": [c.name for c in calls],
                           "messages_sha256": hashlib.sha256(json.dumps(messages, sort_keys=True,
                                                                        ensure_ascii=False).encode()).hexdigest()[:16]})
        return result
