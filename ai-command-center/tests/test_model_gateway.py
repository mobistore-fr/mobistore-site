import pytest

from command_center.model_gateway import (
    ModelGateway,
    ModelRequest,
    ModelResponse,
    StubModelProvider,
)


def test_stub_provider_generates_a_valid_response():
    gateway = ModelGateway(StubModelProvider("Plan ready"))
    response = gateway.generate(ModelRequest("You are a planner", "Plan a task"))

    assert response == ModelResponse("Plan ready", "stub", "deterministic")


@pytest.mark.parametrize("invalid_input", [None, "invalid"])
def test_gateway_rejects_invalid_requests(invalid_input):
    gateway = ModelGateway(StubModelProvider())
    with pytest.raises(TypeError, match="ModelRequest"):
        gateway.generate(invalid_input)


def test_gateway_rejects_empty_prompts():
    gateway = ModelGateway(StubModelProvider())
    with pytest.raises(ValueError, match="user_prompt"):
        gateway.generate(ModelRequest("System", "  "))


def test_gateway_rejects_invalid_provider_output():
    class InvalidProvider:
        def generate(self, request):
            return {"text": "not a ModelResponse"}

    gateway = ModelGateway(InvalidProvider())
    with pytest.raises(TypeError, match="ModelResponse"):
        gateway.generate(ModelRequest("System", "User"))


def test_stub_provider_rejects_empty_default_response():
    with pytest.raises(ValueError, match="response_text"):
        StubModelProvider(" ")
