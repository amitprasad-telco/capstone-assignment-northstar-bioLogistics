"""The tool definitions are valid JSON Schema, match the handlers, and the bundle given to the agent is current."""
import json

from jsonschema import Draft202012Validator

from tools.build_definitions import BUNDLE_PATH, bundle, to_anthropic, to_openai

EXPECTED = {"read_ticket", "read_email", "lookup_shipment", "lookup_account", "lookup_product", "lookup_lot",
            "check_stock", "assess_excursion", "find_approver", "search_policy", "lookup_regulatory_rules",
            "resolve_entity", "issue_credit_memo", "create_reshipment", "reroute_shipment", "escalate_ticket",
            "finish"}


def test_every_definition_is_a_valid_mcp_style_tool():
    tools = bundle()
    assert {t["name"] for t in tools} == EXPECTED
    for t in tools:
        assert set(t) >= {"name", "title", "description", "inputSchema", "outputSchema", "annotations"}
        Draft202012Validator.check_schema(t["inputSchema"])
        Draft202012Validator.check_schema(t["outputSchema"])
        assert t["inputSchema"]["additionalProperties"] is False
        assert set(t["annotations"]) == {"readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"}


def test_forbidden_actions_have_no_tool():
    names = {t["name"] for t in bundle()}
    assert not names & {"release_quarantine_lot", "override_compliance_block", "auto_credit_fast_track"}


def test_bundle_file_given_to_the_agent_is_up_to_date():
    on_disk = json.loads(BUNDLE_PATH.read_text(encoding="utf-8"))
    assert on_disk["tools"] == bundle(), "run: python -m tools.build_definitions"


def test_adapters_keep_the_same_input_schema():
    tools = bundle()
    assert [a["input_schema"] for a in to_anthropic(tools)] == [t["inputSchema"] for t in tools]
    assert [o["function"]["parameters"] for o in to_openai(tools)] == [t["inputSchema"] for t in tools]


def test_input_schema_rejects_bad_ids_and_extra_fields(h):
    bad = h.run("lookup_shipment", {"shipment_id": "9002"})
    assert bad["status"] == "error" and bad["error"]["code"] == "INVALID_INPUT"
    extra = h.run("lookup_shipment", {"shipment_id": "SHP-9002", "force": True})
    assert extra["status"] == "error"
    short_lot = h.run("lookup_lot", {"lot_id": "NB-5104"})
    assert short_lot["status"] == "error"
    assert h.bo.calls == []


def test_unknown_tool_is_an_error_not_an_exception(h):
    env = h.tb.run("release_quarantine_lot", {"lot_id": "LOT-NB-1114"})
    assert env["status"] == "error" and env["error"]["code"] == "UNKNOWN_TOOL"
    assert h.bo.changes == []
