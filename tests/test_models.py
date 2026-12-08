"""Model layer: settings and mode, OpenAI request/response handling (fake transport, no network), the offline
mock, cost accounting, the per-ticket budget, and the tool file handed to the model."""
import json

import httpx
import pytest

from agents import BudgetExceeded, ConfigError, MockProvider, ModelClient, ModelError, load_settings, tool_specs
from agents.models import OpenAIProvider

KEY = "sk-test-not-a-real-key"


def settings(**env):
    return load_settings(env=env, env_file="does-not-exist.env")


# ---- settings -------------------------------------------------------------------------------------------------
def test_without_a_key_the_default_runs_offline():
    s = settings()
    assert (s.mode, s.provider, s.api_key) == ("mock", "mock", "")
    assert ModelClient(s).mode == "mock"


def test_with_a_key_the_default_is_still_mock_until_live_is_asked_for():
    assert settings(OPENAI_API_KEY=KEY).mode == "mock"
    s = load_settings(env={"OPENAI_API_KEY": KEY}, env_file="does-not-exist.env", mode="live")
    assert (s.mode, s.provider) == ("live", "openai")
    assert KEY not in repr(s)


def test_auto_mode_goes_live_only_with_a_key():
    assert settings(OPENAI_API_KEY=KEY, NORTHSTAR_MODEL_MODE="auto").mode == "live"
    assert settings(NORTHSTAR_MODEL_MODE="auto").mode == "mock"


def test_forced_modes():
    assert settings(OPENAI_API_KEY=KEY, NORTHSTAR_MODEL_MODE="mock").mode == "mock"
    with pytest.raises(ConfigError):
        settings(NORTHSTAR_MODEL_MODE="live")
    with pytest.raises(ConfigError):
        settings(NORTHSTAR_MODEL_MODE="sometimes")


def test_roles_budget_and_overrides():
    s = settings()
    assert (s.role("slm").model, s.role("llm").model, s.ticket_budget_usd) == ("gpt-4o-mini", "gpt-4.1", 0.50)
    s = settings(NORTHSTAR_SLM_MODEL="gpt-4.1-nano", NORTHSTAR_TICKET_BUDGET_USD="0.10")
    assert (s.role("slm").model, s.ticket_budget_usd) == ("gpt-4.1-nano", 0.10)
    with pytest.raises(KeyError):
        s.role("planner")


def test_env_file_is_read_and_the_environment_wins(tmp_path):
    f = tmp_path / ".env"
    f.write_text("# comment\nOPENAI_API_KEY='from-file'\nNORTHSTAR_LLM_MODEL=gpt-4o\n", encoding="utf-8")
    s = load_settings(env={"NORTHSTAR_LLM_MODEL": "gpt-4.1-mini"}, env_file=f, mode="live")
    assert (s.mode, s.api_key, s.role("llm").model) == ("live", "from-file", "gpt-4.1-mini")


# ---- OpenAI provider, against a fake HTTP transport -------------------------------------------------------
def openai_client(handler, **env):
    s = settings(OPENAI_API_KEY=KEY, NORTHSTAR_MODEL_MODE="live", **env)
    return ModelClient(s, OpenAIProvider(s, transport=httpx.MockTransport(handler), sleep=lambda _: None))


def reply(content=None, tool_calls=None, prompt=1000, completion=200):
    msg = {"role": "assistant", "content": content}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    return {"choices": [{"message": msg, "finish_reason": "tool_calls" if tool_calls else "stop"}],
            "usage": {"prompt_tokens": prompt, "completion_tokens": completion}}


def test_openai_request_carries_model_role_settings_tools_and_auth():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["Authorization"]
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=reply("ok"))

    client = openai_client(handler)
    r = client.chat("llm", [{"role": "user", "content": "hi"}], tools=tool_specs(["lookup_shipment"]))
    assert seen["url"].endswith("/chat/completions") and seen["auth"] == f"Bearer {KEY}"
    assert (seen["body"]["model"], seen["body"]["temperature"], seen["body"]["max_tokens"]) == ("gpt-4.1", 0.0, 1500)
    assert seen["body"]["tools"][0]["function"]["name"] == "lookup_shipment"
    assert (r.text, r.provider, r.cost_estimated) == ("ok", "openai", False)


def test_openai_tool_calls_are_parsed():
    calls = [{"id": "call_1", "type": "function",
              "function": {"name": "assess_excursion", "arguments": '{"shipment_id": "SHP-9002"}'}},
             {"id": "call_2", "type": "function", "function": {"name": "lookup_lot", "arguments": "{not json"}}]
    r = openai_client(lambda req: httpx.Response(200, json=reply(tool_calls=calls))).chat(
        "llm", [{"role": "user", "content": "x"}])
    assert [(t.name, t.arguments) for t in r.tool_calls] == [("assess_excursion", {"shipment_id": "SHP-9002"}),
                                                            ("lookup_lot", None)]
    assert r.as_message()["tool_calls"][0]["function"]["arguments"] == '{"shipment_id": "SHP-9002"}'


def test_openai_cost_from_real_usage():
    r = openai_client(lambda req: httpx.Response(200, json=reply("ok", prompt=1_000_000, completion=1_000_000))).chat(
        "slm", [{"role": "user", "content": "x"}])
    assert r.cost_usd == pytest.approx(0.15 + 0.60)


def test_openai_retries_rate_limits_then_succeeds():
    attempts = []

    def handler(request):
        attempts.append(1)
        return httpx.Response(429, json={"error": {"message": "slow down"}}) if len(attempts) < 3 \
            else httpx.Response(200, json=reply("ok"))

    assert openai_client(handler).chat("slm", [{"role": "user", "content": "x"}]).text == "ok"
    assert len(attempts) == 3


def test_openai_gives_up_without_leaking_the_key():
    def handler(request):
        return httpx.Response(401, json={"error": {"message": "Incorrect API key provided"}})

    with pytest.raises(ModelError) as e:
        openai_client(handler).chat("slm", [{"role": "user", "content": "x"}])
    assert "401" in str(e.value) and KEY not in str(e.value)


def test_openai_persistent_server_errors_fail_after_retries():
    with pytest.raises(ModelError, match="after 4 attempts"):
        openai_client(lambda req: httpx.Response(503)).chat("slm", [{"role": "user", "content": "x"}])


# ---- mock provider, cost meter, call records -----------------------------------------------------------------
def test_mock_follows_a_script_and_estimates_cost():
    client = ModelClient(settings(), MockProvider([
        {"tool_calls": [{"name": "lookup_shipment", "arguments": {"shipment_id": "SHP-9021"}}]},
        {"text": "SHP-9021 is in transit."}]))
    first = client.chat("llm", [{"role": "user", "content": "where is SHP-9021"}], tools=tool_specs())
    second = client.chat("llm", [{"role": "user", "content": "..."}])
    assert first.tool_calls[0].arguments == {"shipment_id": "SHP-9021"} and second.text == "SHP-9021 is in transit."
    assert first.cost_estimated and first.cost_usd > 0


def test_mock_script_can_be_a_function_of_role():
    client = ModelClient(settings(), MockProvider(lambda role, messages, tools: {"text": f"role={role}"}))
    assert client.chat("slm", [{"role": "user", "content": "x"}]).text == "role=slm"


def test_ticket_budget_stops_further_calls():
    client = ModelClient(settings(), MockProvider())
    meter = client.new_meter(budget_usd=0.0001)
    client.chat("llm", [{"role": "user", "content": "x" * 400}], meter=meter)
    with pytest.raises(BudgetExceeded):
        client.chat("llm", [{"role": "user", "content": "again"}], meter=meter)
    assert meter.remaining_usd == 0


def test_call_records_hold_metrics_but_no_content():
    client = ModelClient(settings(), MockProvider())
    client.chat("slm", [{"role": "user", "content": "SECRET PATIENT NOTE"}])
    rec = client.calls[-1]
    assert {"role", "model", "input_tokens", "output_tokens", "cost_usd", "latency_ms"} <= set(rec)
    assert "SECRET" not in json.dumps(rec)


def test_unknown_model_price_is_an_error():
    s = settings(NORTHSTAR_LLM_MODEL="model-without-a-price")
    with pytest.raises(ModelError):
        ModelClient(s, MockProvider()).chat("llm", [{"role": "user", "content": "x"}])


# ---- tools handed to the model -------------------------------------------------------------------------------
def test_tool_specs_cover_every_tool_in_openai_format():
    specs = tool_specs()
    assert len(specs) == 18 and all(s["type"] == "function" for s in specs)      # 17 back-office + 1 agent tool
    assert all("$schema" not in s["function"]["parameters"] and "anyOf" not in s["function"]["parameters"]
               for s in specs)
    assert [s["function"]["name"] for s in tool_specs(["finish"])] == ["finish"]
