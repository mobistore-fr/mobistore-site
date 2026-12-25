import pytest

from command_center.agent_runtime import AGENT_INSTRUCTIONS, AgentRuntime
from command_center.model_gateway import ModelGateway, StubModelProvider


def test_runtime_routes_all_seven_specialists_through_gateway():
    runtime = AgentRuntime(ModelGateway(StubModelProvider("Specialist response")))

    for agent_key in AGENT_INSTRUCTIONS:
        result = runtime.invoke(agent_key, "Analyze this task")
        assert result.agent == agent_key
        assert result.purpose
        assert result.response.text == "Specialist response"


def test_runtime_rejects_unknown_agent():
    runtime = AgentRuntime(ModelGateway(StubModelProvider()))
    with pytest.raises(KeyError, match="Unknown agent"):
        runtime.invoke("unknown", "Do work")


@pytest.mark.parametrize("prompt", ["", "  "])
def test_runtime_rejects_empty_prompt(prompt):
    runtime = AgentRuntime(ModelGateway(StubModelProvider()))
    with pytest.raises(ValueError, match="user_prompt"):
        runtime.invoke("research", prompt)


def test_runtime_rejects_non_string_prompt():
    runtime = AgentRuntime(ModelGateway(StubModelProvider()))
    with pytest.raises(TypeError, match="user_prompt"):
        runtime.invoke("research", 123)


def test_runtime_requires_model_gateway():
    with pytest.raises(TypeError, match="ModelGateway"):
        AgentRuntime(object())
