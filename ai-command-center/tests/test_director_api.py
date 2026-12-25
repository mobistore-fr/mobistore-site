import io
import json
from command_center.agent_runtime import AgentRuntime
from command_center.director_api import DirectorAPI
from command_center.model_gateway import ModelGateway, StubModelProvider
from command_center.storage import MissionStore

TOKEN = "test-api-token-that-is-at-least-32-chars"


def make_app(response="Réponse du Directeur."):
    return DirectorAPI(api_token=TOKEN, runtime=AgentRuntime(ModelGateway(StubModelProvider(response))))


def call(app, *, method="POST", path="/v1/director/message", token=TOKEN, payload=None):
    body = json.dumps(payload if payload is not None else {"message": "Bonjour"}).encode()
    environ = {
        "REQUEST_METHOD": method, "PATH_INFO": path, "CONTENT_LENGTH": str(len(body)), "CONTENT_TYPE": "application/json",
        "wsgi.input": io.BytesIO(body), "HTTP_AUTHORIZATION": "Bearer " + token,
    }
    result = {}
    def start_response(status, headers):
        result["status"] = status
        result["headers"] = dict(headers)
    result["body"] = b"".join(app(environ, start_response))
    return result


def test_health_endpoint_is_minimal_and_read_only():
    result = call(make_app(), method="GET", path="/health")
    assert result["status"] == "200 OK"
    assert json.loads(result["body"]) == {"status": "ok"}


def test_director_endpoint_returns_draft_without_external_actions():
    result = call(make_app())
    payload = json.loads(result["body"])
    assert result["status"] == "200 OK"
    assert payload["agent"] == "director"
    assert payload["response"] == "Réponse du Directeur."
    assert payload["execution"] == "draft_only_no_external_actions"
    assert payload["request_id"]


def test_invalid_bearer_token_is_rejected():
    result = call(make_app(), token="wrong")
    assert result["status"] == "401 Unauthorized"
    assert json.loads(result["body"]) == {"error": "unauthorized"}


def test_unknown_route_and_wrong_method_are_rejected():
    assert call(make_app(), path="/other")["status"] == "404 Not Found"
    assert call(make_app(), method="GET")["status"] == "405 Method Not Allowed"


def test_invalid_payloads_are_rejected():
    app = make_app()
    assert call(app, payload={"message": ""})["status"] == "400 Bad Request"
    assert call(app, payload={"message": "hello", "execute": True})["status"] == "400 Bad Request"
    assert call(app, payload={"message": "x" * 12001})["status"] == "400 Bad Request"


def test_authentication_is_required_before_body_parsing():
    app = make_app()
    body = b"{bad json"
    environ = {"REQUEST_METHOD": "POST", "PATH_INFO": "/v1/director/message",
               "CONTENT_LENGTH": str(len(body)), "CONTENT_TYPE": "application/json", "wsgi.input": io.BytesIO(body),
               "HTTP_AUTHORIZATION": "Bearer invalid"}
    result = {}
    def start_response(status, headers): result["status"] = status
    app(environ, start_response)
    assert result["status"] == "401 Unauthorized"


def test_api_token_must_be_long_enough():
    import pytest
    with pytest.raises(ValueError):
        DirectorAPI(api_token="short", runtime=AgentRuntime(ModelGateway(StubModelProvider())))


def test_rejects_non_json_content_type():
    app = make_app()
    body = b'{"message":"hello"}'
    environ = {"REQUEST_METHOD": "POST", "PATH_INFO": "/v1/director/message",
               "CONTENT_LENGTH": str(len(body)), "CONTENT_TYPE": "text/plain",
               "wsgi.input": io.BytesIO(body), "HTTP_AUTHORIZATION": "Bearer " + TOKEN}
    result = {}
    def start_response(status, headers): result["status"] = status
    app(environ, start_response)
    assert result["status"] == "415 Unsupported Media Type"


def test_rejects_oversized_body_before_reading():
    app = make_app()
    environ = {"REQUEST_METHOD": "POST", "PATH_INFO": "/v1/director/message",
               "CONTENT_LENGTH": "32001", "CONTENT_TYPE": "application/json",
               "wsgi.input": io.BytesIO(b""), "HTTP_AUTHORIZATION": "Bearer " + TOKEN}
    result = {}
    def start_response(status, headers): result["status"] = status
    app(environ, start_response)
    assert result["status"] == "413 Payload Too Large"


def test_provider_failure_returns_sanitized_gateway_error():
    class BrokenProvider:
        def generate(self, request):
            raise RuntimeError("private credential must never be exposed")
    runtime = AgentRuntime(ModelGateway(BrokenProvider()))
    app = DirectorAPI(api_token=TOKEN, runtime=runtime)
    result = call(app)
    payload = json.loads(result["body"])
    assert result["status"] == "502 Bad Gateway"
    assert payload["error"] == "director_unavailable"
    assert "private credential" not in result["body"].decode()
    assert "request_id" in payload


def test_director_api_persists_session_history_and_returns_session_id(tmp_path):
    store = MissionStore(tmp_path / "director.sqlite3")
    app = DirectorAPI(
        api_token=TOKEN,
        runtime=AgentRuntime(ModelGateway(StubModelProvider("Réponse mémorisée."))),
        store=store,
    )
    session_id = "12345678-1234-5678-1234-567812345678"
    first = call(app, payload={"message": "Je travaille sur le centre IA.", "session_id": session_id})
    second = call(app, payload={"message": "Que faisais-je ?", "session_id": session_id})

    assert first["status"] == "200 OK"
    assert second["status"] == "200 OK"
    assert json.loads(second["body"])["session_id"] == session_id
    history = store.conversation_history(session_id=session_id)
    assert [item["role"] for item in history] == ["user", "assistant", "user", "assistant"]
    assert history[0]["content"] == "Je travaille sur le centre IA."


def test_director_api_rejects_invalid_session_id(tmp_path):
    store = MissionStore(tmp_path / "director-invalid.sqlite3")
    app = DirectorAPI(
        api_token=TOKEN,
        runtime=AgentRuntime(ModelGateway(StubModelProvider())),
        store=store,
    )
    result = call(app, payload={"message": "Bonjour", "session_id": "not-a-uuid"})
    assert result["status"] == "400 Bad Request"
    assert json.loads(result["body"]) == {"error": "invalid_session_id"}


def test_conversation_can_be_deleted_by_session(tmp_path):
    store = MissionStore(tmp_path / "director-delete.sqlite3")
    store.add_conversation_message(session_id="session-a", role="user", content="secret")
    store.add_conversation_message(session_id="session-b", role="user", content="keep")
    assert store.delete_conversation(session_id="session-a") == 1
    assert store.conversation_history(session_id="session-a") == []
    assert store.conversation_history(session_id="session-b")[0]["content"] == "keep"
