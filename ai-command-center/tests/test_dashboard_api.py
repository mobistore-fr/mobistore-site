import hashlib
import io
import json

from command_center.dashboard_api import DashboardAPI
from command_center.storage import MissionStore


OWNER_TOKEN = "dashboard-owner-token-with-at-least-32-characters"
OTHER_TOKEN = "dashboard-other-token-with-at-least-32-characters"
OWNER = "human-supervisor"
OTHER = "agent-worker"


def make_app(tmp_path):
    store = MissionStore(tmp_path / "dashboard.sqlite3")
    store.save(
        agent="finance", action="prepare_report", objective="Monthly report",
        status="completed", result="Report prepared",
    )
    store.enqueue(agent="research", action="prepare_report", objective="Research suppliers")
    api = DashboardAPI(
        store=store,
        token_digests={
            OWNER: hashlib.sha256(OWNER_TOKEN.encode()).hexdigest(),
            OTHER: hashlib.sha256(OTHER_TOKEN.encode()).hexdigest(),
        },
        dashboard_ids={OWNER},
    )
    return api, store


def call(app, *, path="/v1/dashboard", method="GET", token=OWNER_TOKEN, payload=None):
    body = json.dumps(payload).encode() if payload is not None else b""
    environ = {
        "PATH_INFO": path,
        "REQUEST_METHOD": method,
        "HTTP_AUTHORIZATION": "Bearer " + token,
        "wsgi.input": io.BytesIO(body),
        "CONTENT_LENGTH": str(len(body)),
        "CONTENT_TYPE": "application/json",
    }
    result = {}

    def start_response(status, headers):
        result["status"] = status

    result["body"] = b"".join(app(environ, start_response))
    result["payload"] = json.loads(result["body"])
    return result


def test_dashboard_api_returns_read_only_operational_snapshot(tmp_path):
    api, _ = make_app(tmp_path)
    result = call(api)
    assert result["status"] == "200 OK"
    assert result["payload"]["metrics"]["total_runs"] == 1
    assert result["payload"]["metrics"]["pending_queue_items"] == 1
    assert len(result["payload"]["agents"]) == 7
    assert result["payload"]["execution"] == "read_only"
    assert result["payload"]["recent_runs"][0]["objective"] == "Monthly report"


def test_dashboard_api_rejects_unauthenticated_and_non_dashboard_principals(tmp_path):
    api, _ = make_app(tmp_path)
    assert call(api, token="wrong")["status"] == "401 Unauthorized"
    assert call(api, token=OTHER_TOKEN)["status"] == "403 Forbidden"


def test_dashboard_api_is_get_only_and_has_public_health_probe(tmp_path):
    api, _ = make_app(tmp_path)
    assert call(api, method="POST")["status"] == "405 Method Not Allowed"
    assert call(api, path="/health", method="GET", token="not-valid")["status"] == "200 OK"


def test_dashboard_allowlist_must_be_subset_of_token_principals(tmp_path):
    import pytest
    store = MissionStore(tmp_path / "dashboard-invalid.sqlite3")
    with pytest.raises(ValueError, match="configured API token"):
        DashboardAPI(
            store=store,
            token_digests={OWNER: hashlib.sha256(OWNER_TOKEN.encode()).hexdigest()},
            dashboard_ids={"missing-principal"},
        )


def test_dashboard_root_serves_local_html_without_auth(tmp_path):
    api, _ = make_app(tmp_path)
    environ = {
        "PATH_INFO": "/",
        "REQUEST_METHOD": "GET",
        "HTTP_AUTHORIZATION": "",
        "wsgi.input": io.BytesIO(b""),
        "CONTENT_LENGTH": "0",
    }
    result = {}
    headers = {}

    def start_response(status, response_headers):
        result["status"] = status
        headers.update(dict(response_headers))

    body = b"".join(api(environ, start_response))
    assert result["status"] == "200 OK"
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert headers["Cache-Control"] == "no-store"
    assert b"Centre de commande" in body
    assert b"v1/dashboard" in body


def test_dashboard_includes_pending_human_approvals_read_only(tmp_path):
    from command_center.approvals import ApprovalService
    from command_center.orchestrator import Mission

    api, store = make_app(tmp_path)
    approvals = ApprovalService(store.path, approver_ids={OWNER})
    approvals.request(
        Mission("finance", "prepare_report", "Review the quarterly budget"),
        requester_id=OTHER,
    )

    result = call(api)
    assert result["status"] == "200 OK"
    summary = result["payload"]["approvals"]
    assert summary["counts_by_status"] == {"pending": 1}
    assert len(summary["pending"]) == 1
    assert summary["pending"][0]["objective"] == "Review the quarterly budget"
    assert summary["pending"][0]["agent"] == "finance"
    assert result["payload"]["execution"] == "read_only"
    assert approvals.pending()[0]["status"] == "pending"

def test_dashboard_specialist_consultation_is_authenticated_and_draft_only(tmp_path):
    from command_center.agent_runtime import AgentRuntime
    from command_center.model_gateway import ModelGateway, StubModelProvider

    store = MissionStore(tmp_path / "consult-dashboard.sqlite3")
    runtime = AgentRuntime(ModelGateway(StubModelProvider("Analyse spécialiste.")))
    api = DashboardAPI(
        store=store,
        token_digests={OWNER: hashlib.sha256(OWNER_TOKEN.encode()).hexdigest(),
                       OTHER: hashlib.sha256(OTHER_TOKEN.encode()).hexdigest()},
        dashboard_ids={OWNER},
        runtime=runtime,
    )
    result = call(api, path="/v1/agents/consult", method="POST", payload={
        "assignments": [{"agent": "finance", "prompt": "Analyse le budget."},
                        {"agent": "quality", "prompt": "Contrôle les risques."}]
    })
    assert result["status"] == "200 OK"
    assert [item["agent"] for item in result["payload"]["results"]] == ["finance", "quality"]
    assert result["payload"]["execution"] == "consultation_only_no_external_actions"
    assert call(api, path="/v1/agents/consult", method="POST", token=OTHER_TOKEN,
                payload={"assignments": [{"agent": "finance", "prompt": "Analyse."}]})["status"] == "403 Forbidden"


def test_dashboard_specialist_consultation_rejects_invalid_plans(tmp_path):
    from command_center.agent_runtime import AgentRuntime
    from command_center.model_gateway import ModelGateway, StubModelProvider

    store = MissionStore(tmp_path / "invalid-consult-dashboard.sqlite3")
    api = DashboardAPI(
        store=store,
        token_digests={OWNER: hashlib.sha256(OWNER_TOKEN.encode()).hexdigest()},
        dashboard_ids={OWNER},
        runtime=AgentRuntime(ModelGateway(StubModelProvider())),
    )
    for assignments in [
        [{"agent": "director", "prompt": "Do it."}],
        [{"agent": "finance", "prompt": "A"}, {"agent": "finance", "prompt": "B"}],
        [{"agent": "unknown", "prompt": "A"}],
        [{"agent": "finance", "prompt": " "}],
    ]:
        result = call(api, path="/v1/agents/consult", method="POST",
                      payload={"assignments": assignments})
        assert result["status"] == "400 Bad Request"
