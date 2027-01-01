import hashlib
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



def test_director_api_bounds_history_context_before_model_call(tmp_path):
    class RecordingProvider:
        def __init__(self):
            self.request = None

        def generate(self, request):
            from command_center.model_gateway import ModelResponse
            self.request = request
            return ModelResponse("Réponse.", "test", "test-model")

    provider = RecordingProvider()
    store = MissionStore(tmp_path / "bounded-history.sqlite3")
    session_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    store.add_conversation_message(
        session_id=session_id, role="user", content="ancien-" + ("x" * 19_000)
    )
    store.add_conversation_message(
        session_id=session_id, role="assistant", content="récent-" + ("y" * 19_000)
    )
    app = DirectorAPI(
        api_token=TOKEN,
        runtime=AgentRuntime(ModelGateway(provider)),
        store=store,
    )

    result = call(app, payload={"message": "Question actuelle", "session_id": session_id})

    assert result["status"] == "200 OK"
    assert len(provider.request.user_prompt) < 25_000
    assert "Question actuelle" in provider.request.user_prompt
    assert "récent-" in provider.request.user_prompt


def test_director_api_returns_sanitized_error_when_history_storage_fails():
    import sqlite3

    class BrokenStore:
        def conversation_history(self, **kwargs):
            raise sqlite3.OperationalError("private database path")

        def add_conversation_message(self, **kwargs):
            raise AssertionError("must not write after history read fails")

    app = DirectorAPI(
        api_token=TOKEN,
        runtime=AgentRuntime(ModelGateway(StubModelProvider())),
        store=BrokenStore(),
    )
    result = call(
        app,
        payload={
            "message": "Bonjour",
            "session_id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
        },
    )

    assert result["status"] == "503 Service Unavailable"
    assert json.loads(result["body"])["error"] == "conversation_storage_unavailable"
    assert "private database path" not in result["body"].decode()


def test_director_api_returns_sanitized_error_when_assistant_history_cannot_be_saved():
    import sqlite3

    class StoreWithFailedAssistantWrite:
        def conversation_history(self, **kwargs):
            return []

        def add_conversation_message(self, *, role, **kwargs):
            if role == "assistant":
                raise sqlite3.OperationalError("private database path")

    app = DirectorAPI(
        api_token=TOKEN,
        runtime=AgentRuntime(ModelGateway(StubModelProvider())),
        store=StoreWithFailedAssistantWrite(),
    )
    result = call(
        app,
        payload={
            "message": "Bonjour",
            "session_id": "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
        },
    )

    assert result["status"] == "503 Service Unavailable"
    assert json.loads(result["body"])["error"] == "conversation_storage_unavailable"
    assert "private database path" not in result["body"].decode()



def test_api_bearer_tokens_scope_conversation_to_authenticated_owner(tmp_path):
    token_a = "client-a-token-with-at-least-32-characters"
    token_b = "client-b-token-with-at-least-32-characters"
    store = MissionStore(tmp_path / "api-owner-scope.sqlite3")
    app = DirectorAPI(
        api_token=TOKEN,
        api_tokens={
            "owner-a": hashlib.sha256(token_a.encode()).hexdigest(),
            "owner-b": hashlib.sha256(token_b.encode()).hexdigest(),
        },
        runtime=AgentRuntime(ModelGateway(StubModelProvider("Réponse."))),
        store=store,
    )
    shared_session = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"

    assert call(app, token=token_a, payload={
        "message": "Donnée privée A", "session_id": shared_session
    })["status"] == "200 OK"
    assert call(app, token=token_b, payload={
        "message": "Donnée privée B", "session_id": shared_session
    })["status"] == "200 OK"

    assert [m["content"] for m in store.conversation_history(
        owner_id="owner-a", session_id=shared_session
    )] == ["Donnée privée A", "Réponse.", "Donnée privée A", "Réponse."][:2]
    assert [m["content"] for m in store.conversation_history(
        owner_id="owner-b", session_id=shared_session
    )] == ["Donnée privée B", "Réponse."]
    assert store.conversation_history(
        owner_id="local-owner", session_id=shared_session
    ) == []


def test_api_rejects_owner_identity_in_client_payload():
    app = make_app()
    result = call(app, payload={
        "message": "Bonjour",
        "session_id": "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
        "owner_id": "owner-a",
    })
    assert result["status"] == "400 Bad Request"



def test_api_rejects_malformed_or_duplicate_token_digests():
    import pytest
    from command_center.director_api import DirectorAPIConfigError

    with pytest.raises(DirectorAPIConfigError, match="SHA-256"):
        DirectorAPI(
            api_token=TOKEN,
            api_tokens={"owner-a": "not-a-digest"},
            runtime=AgentRuntime(ModelGateway(StubModelProvider())),
        )

    digest = hashlib.sha256(b"a distinct long secret token for testing").hexdigest()
    with pytest.raises(DirectorAPIConfigError, match="unique"):
        DirectorAPI(
            api_token=None,
            api_tokens={"owner-a": digest, "owner-b": digest},
            runtime=AgentRuntime(ModelGateway(StubModelProvider())),
        )


def test_revoked_digest_is_rejected_after_configuration_rotation(tmp_path):
    token = "revoked-token-with-at-least-32-characters"
    digest = hashlib.sha256(token.encode()).hexdigest()
    store = MissionStore(tmp_path / "revoked-token.sqlite3")
    app = DirectorAPI(
        api_token=None,
        api_tokens={"owner-a": digest},
        runtime=AgentRuntime(ModelGateway(StubModelProvider())),
        store=store,
    )
    result = call(app, token=token, payload={"message": "Should fail"})
    assert result["status"] == "200 OK"

    revoked_app = DirectorAPI(
        api_token=None,
        api_tokens={"owner-b": hashlib.sha256(b"replacement token with enough entropy").hexdigest()},
        runtime=AgentRuntime(ModelGateway(StubModelProvider())),
        store=store,
    )
    rejected = call(revoked_app, token=token, payload={"message": "Must be rejected"})
    assert rejected["status"] == "401 Unauthorized"



def test_api_token_configuration_caps_count_and_reserves_local_owner():
    import pytest
    from command_center.director_api import DirectorAPIConfigError

    runtime = AgentRuntime(ModelGateway(StubModelProvider()))
    with pytest.raises(DirectorAPIConfigError, match="Too many"):
        DirectorAPI(
            api_token=None,
            api_tokens={
                f"owner-{i}": hashlib.sha256(f"high entropy test token number {i}".encode()).hexdigest()
                for i in range(101)
            },
            runtime=runtime,
        )

    with pytest.raises(DirectorAPIConfigError, match="non-reserved"):
        DirectorAPI(
            api_token=TOKEN,
            api_tokens={
                "local-owner": hashlib.sha256(b"another distinct high entropy token").hexdigest()
            },
            runtime=runtime,
        )


def test_api_rejects_oversized_bearer_and_non_string_content_type():
    app = make_app()
    oversized = call(app, token="x" * 513)
    assert oversized["status"] == "401 Unauthorized"

    body = b'{"message":"bonjour"}'
    environ = {
        "REQUEST_METHOD": "POST",
        "PATH_INFO": "/v1/director/message",
        "CONTENT_LENGTH": str(len(body)),
        "CONTENT_TYPE": None,
        "wsgi.input": io.BytesIO(body),
        "HTTP_AUTHORIZATION": "Bearer " + TOKEN,
    }
    result = {}
    def start_response(status, headers):
        result["status"] = status
    app(environ, start_response)
    assert result["status"] == "415 Unsupported Media Type"


def test_specialist_consultation_dispatches_only_allowlisted_roles():
    app = make_app("Analyse terminée.")
    body = json.dumps({
        "assignments": [
            {"agent": "finance", "prompt": "Évalue les coûts."},
            {"agent": "quality", "prompt": "Vérifie les risques."},
        ]
    }).encode()
    environ = {
        "REQUEST_METHOD": "POST",
        "PATH_INFO": "/v1/agents/consult",
        "CONTENT_LENGTH": str(len(body)),
        "CONTENT_TYPE": "application/json",
        "wsgi.input": io.BytesIO(body),
        "HTTP_AUTHORIZATION": "Bearer " + TOKEN,
    }
    result = {}
    def start_response(status, headers):
        result["status"] = status
    result["body"] = b"".join(app(environ, start_response))
    payload = json.loads(result["body"])
    assert result["status"] == "200 OK"
    assert [item["agent"] for item in payload["results"]] == ["finance", "quality"]
    assert all(item["response"] == "Analyse terminée." for item in payload["results"])
    assert payload["execution"] == "consultation_only_no_external_actions"


def test_specialist_consultation_rejects_director_and_duplicate_roles():
    app = make_app()
    for assignments in [
        [{"agent": "director", "prompt": "Planifie."}],
        [
            {"agent": "finance", "prompt": "Analyse."},
            {"agent": "finance", "prompt": "Analyse encore."},
        ],
        [{"agent": "unknown", "prompt": "Analyse."}],
    ]:
        body = json.dumps({"assignments": assignments}).encode()
        environ = {
            "REQUEST_METHOD": "POST",
            "PATH_INFO": "/v1/agents/consult",
            "CONTENT_LENGTH": str(len(body)),
            "CONTENT_TYPE": "application/json",
            "wsgi.input": io.BytesIO(body),
            "HTTP_AUTHORIZATION": "Bearer " + TOKEN,
        }
        result = {}
        def start_response(status, headers):
            result["status"] = status
        b"".join(app(environ, start_response))
        assert result["status"] == "400 Bad Request"


def test_specialist_plan_is_fully_validated_before_any_model_call():
    class RecordingProvider:
        def __init__(self):
            self.calls = 0
        def generate(self, request):
            self.calls += 1
            from command_center.model_gateway import ModelResponse
            return ModelResponse("Réponse.", "test", "test-model")

    provider = RecordingProvider()
    app = DirectorAPI(
        api_token=TOKEN,
        runtime=AgentRuntime(ModelGateway(provider)),
    )
    result = call(app, path="/v1/agents/consult", payload={
        "assignments": [
            {"agent": "finance", "prompt": "Analyse financière."},
            {"agent": "unknown", "prompt": "Ce rôle n'existe pas."},
        ]
    })
    assert result["status"] == "400 Bad Request"
    assert provider.calls == 0


def test_specialist_consultation_enforces_batch_and_prompt_limits():
    app = make_app()
    too_many = [
        {"agent": agent, "prompt": "Analyse."}
        for agent in ["business", "commercial", "technical", "finance", "research", "quality"]
    ] + [{"agent": "director", "prompt": "Non autorisé."}]
    assert call(app, path="/v1/agents/consult", payload={
        "assignments": too_many
    })["status"] == "400 Bad Request"
    assert call(app, path="/v1/agents/consult", payload={
        "assignments": [{"agent": "finance", "prompt": "x" * 4001}]
    })["status"] == "400 Bad Request"
