import json
from unittest.mock import patch

import pytest
from app.services.research_tools import FIELDS, generate_tool
from app.services.errors import IntegrationError


class Response:
    ok = True

    def __init__(self, data):
        self.data = data

    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(self.data)}]}}]}


@pytest.fixture
def report():
    return {"research_idea": "Sleep and memory", "papers_analyzed": 1,
            "references": [{"title": "Example paper"}],
            "knowledge_graph": {"nodes": [{"type": "research_gap", "label": "Follow-up"}]}}


@pytest.mark.parametrize("action", list(FIELDS))
@pytest.mark.parametrize("provider", ["claude", "gemini"])
def test_tools_use_shared_transport(action, provider, report):
    output = {field: "Draft" for field in FIELDS[action]}
    output["reference_titles"] = ["Example paper", "Invented paper"]
    config = {"AI_PROVIDER": provider, "ANTHROPIC_API_KEY": "test",
              "GEMINI_API_KEY": "test", "GEMINI_MODEL": "test"}
    with patch("app.services.research_tools.generate_response", return_value=Response(output)) as transport:
        result = generate_tool(action, report, config, {"label": "Follow-up"})
    assert set(result["sections"]) == set(FIELDS[action])
    assert result["references"] == report["references"]
    assert transport.call_args.args[0]["AI_PROVIDER"] == provider
    assert "Follow-up" in transport.call_args.args[3]["contents"][0]["parts"][0]["text"]


def test_rejects_missing_evidence(report):
    report["papers_analyzed"] = 0
    with pytest.raises(IntegrationError):
        generate_tool("hypotheses", report, {})


def test_rejects_unknown_action(report):
    with pytest.raises(IntegrationError):
        generate_tool("unknown", report, {})


def test_rejects_incomplete_output(report):
    with patch("app.services.research_tools.generate_response", return_value=Response({})):
        with pytest.raises(IntegrationError):
            generate_tool("critic", report, {"AI_PROVIDER": "gemini", "GEMINI_API_KEY": "test"})


def test_provider_failure(report):
    response = Response({})
    response.ok = False
    with patch("app.services.research_tools.generate_response", return_value=response):
        with pytest.raises(IntegrationError):
            generate_tool("methodology", report, {"AI_PROVIDER": "claude", "ANTHROPIC_API_KEY": "test"})
