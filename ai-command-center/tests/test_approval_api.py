import hashlib
import io
import json

from command_center.approval_api import ApprovalAPI
from command_center.approvals import ApprovalService


TOKEN = "approval-api-token-with-at-least-32-characters"
AGENT_TOKEN = "approval-agent-token-with-at-least-32-characters"
PRINCIPAL = "human-supervisor"
AGENT_PRINCIPAL = "agent-operator"


def make_app(tmp_path):
    service = ApprovalService(
        tmp_path / "approvals.sqlite3", approver_ids={PRINCIPAL}
    )
    api = ApprovalAPI(
        service=service,
        token_digests={
            PRINCIPAL: hashlib.sha256(TOKEN.encode()).hexdigest(),
            AGENT_PRINCIPAL: hashlib.sha256(AGENT_TOKEN.encode()).hexdigest(),
        },
    )
    return api, service


def call(app, *, path="/v1/approvals", method="POST", token=AGENT_TOKEN, payload=None):
    raw = b"" if payload is None else json.dumps(payload).encode()
    environ = {
        "PATH_INFO": path,
        "REQUEST_METHOD": method,
        "CONTENT_TYPE": "application/json",
        "CONTENT_LENGTH": str(len(raw)),
        "HTTP_AUTHORIZATION": "Bearer " + token,
        "wsgi.input": io.BytesIO(raw),
    }
    result = {}

    def start_response(status, headers):
        result["status"] = status

    result["body"] = b"".join(app(environ, start_response))
    result["payload"] = json.loads(result["body"])
    return result


def test_api_creates_request_and_never_executes(tmp_path):
    api, _ = make_app(tmp_path)
    result = call(api, payload={
        "agent": "finance",
        "action": "make_purchase",
        "objective": "Prepare supplier purchase",
    })
    assert result["status"] == "201 Created"
    assert result["payload"]["request"]["status"] == "pending"
    assert result["payload"]["execution"] == "not_executed"


def test_api_derives_approver_identity_from_bearer_not_request_body(tmp_path):
    api, _ = make_app(tmp_path)
    created = call(api, payload={
        "agent": "finance", "action": "make_purchase", "objective": "Purchase proposal"
    })
    request_id = created["payload"]["request"]["request_id"]
    decision = call(
        api,
        path=f"/v1/approvals/{request_id}/decision",
        token=TOKEN,
        payload={"decision": "approved", "approver_id": "attacker"},
    )
    assert decision["status"] == "400 Bad Request"

    decision = call(
        api,
        path=f"/v1/approvals/{request_id}/decision",
        token=TOKEN,
        payload={"decision": "approved"},
    )
    assert decision["status"] == "200 OK"
    assert decision["payload"]["request"]["approver_id"] == PRINCIPAL
    assert decision["payload"]["execution"] == "not_executed"


def test_api_rejects_unknown_bearer_before_routes(tmp_path):
    api, _ = make_app(tmp_path)
    result = call(api, token="wrong", payload={
        "agent": "finance", "action": "make_purchase", "objective": "Purchase"
    })
    assert result["status"] == "401 Unauthorized"


def test_api_pending_and_event_history(tmp_path):
    api, _ = make_app(tmp_path)
    created = call(api, payload={
        "agent": "finance", "action": "make_purchase", "objective": "Purchase"
    })
    request_id = created["payload"]["request"]["request_id"]
    pending = call(api, path="/v1/approvals/pending", method="GET", token=TOKEN)
    assert pending["status"] == "200 OK"
    assert len(pending["payload"]["requests"]) == 1
    detail = call(api, path=f"/v1/approvals/{request_id}", method="GET", token=TOKEN)
    assert detail["status"] == "200 OK"
    assert [event["event_type"] for event in detail["payload"]["events"]] == ["requested"]


def test_api_rejects_unknown_payload_fields_and_unsupported_actions(tmp_path):
    api, _ = make_app(tmp_path)
    extra = call(api, payload={
        "agent": "finance", "action": "make_purchase", "objective": "Purchase",
        "owner_id": "forged",
    })
    assert extra["status"] == "400 Bad Request"
    denied = call(api, payload={
        "agent": "finance", "action": "publish_listing", "objective": "Publish"
    })
    assert denied["status"] == "400 Bad Request"


def test_environment_factory_requires_approvers_and_token_mapping(tmp_path, monkeypatch):
    from command_center.approval_api import create_app_from_environment
    monkeypatch.setenv("COMMAND_CENTER_API_TOKENS_JSON", json.dumps({
        PRINCIPAL: hashlib.sha256(TOKEN.encode()).hexdigest()
    }))
    monkeypatch.setenv("COMMAND_CENTER_APPROVER_IDS_JSON", json.dumps([PRINCIPAL]))
    monkeypatch.setenv("COMMAND_CENTER_DB_PATH", str(tmp_path / "factory.sqlite3"))
    app = create_app_from_environment()
    assert call(app, path="/health", method="GET", token=TOKEN)["status"] == "200 OK"


def test_environment_factory_rejects_approver_without_token(tmp_path, monkeypatch):
    import pytest
    from command_center.approval_api import create_app_from_environment
    monkeypatch.setenv("COMMAND_CENTER_API_TOKENS_JSON", json.dumps({
        "agent-operator": hashlib.sha256(AGENT_TOKEN.encode()).hexdigest()
    }))
    monkeypatch.setenv("COMMAND_CENTER_APPROVER_IDS_JSON", json.dumps([PRINCIPAL]))
    monkeypatch.setenv("COMMAND_CENTER_DB_PATH", str(tmp_path / "factory-invalid.sqlite3"))
    with pytest.raises(ValueError, match="trusted approver"):
        create_app_from_environment()


def test_non_approver_cannot_list_global_pending_queue(tmp_path):
    api, _ = make_app(tmp_path)
    result = call(api, path="/v1/approvals/pending", method="GET")
    assert result["status"] == "403 Forbidden"


def test_request_visibility_is_limited_to_requester_or_approver(tmp_path):
    api, _ = make_app(tmp_path)
    created = call(api, payload={
        "agent": "finance", "action": "make_purchase", "objective": "Private purchase"
    })
    request_id = created["payload"]["request"]["request_id"]
    other_token = "another-agent-token-with-at-least-32-characters"
    other_principal = "other-agent"
    api.token_digests[other_principal] = hashlib.sha256(other_token.encode()).hexdigest()
    hidden = call(
        api, path=f"/v1/approvals/{request_id}", method="GET", token=other_token
    )
    assert hidden["status"] == "404 Not Found"
    visible = call(
        api, path=f"/v1/approvals/{request_id}", method="GET", token=TOKEN
    )
    assert visible["status"] == "200 OK"


def test_health_check_is_minimal_and_does_not_require_authentication(tmp_path):
    api, _ = make_app(tmp_path)
    result = call(api, path="/health", method="GET", token="not-a-valid-token")
    assert result["status"] == "200 OK"
    assert result["payload"] == {"status": "ok"}
