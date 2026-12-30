import pytest

from command_center.approvals import ApprovalService
from command_center.orchestrator import Mission


def test_sensitive_mission_creates_pending_approval_without_execution(tmp_path):
    service = ApprovalService(tmp_path / "approvals.sqlite3", approver_ids={"human-supervisor"})
    request = service.request(
        Mission("finance", "make_purchase", "Purchase approved supplies"),
        requester_id="agent-finance",
    )

    assert request["status"] == "pending"
    assert request["requester_id"] == "agent-finance"
    assert request["approver_id"] is None
    assert service.execution_permitted(request["request_id"]) is False


def test_approval_requires_different_human_and_records_decision(tmp_path):
    service = ApprovalService(tmp_path / "approvals.sqlite3", approver_ids={"human-supervisor"})
    request = service.request(
        Mission("commercial", "publish_listing", "Publish listing"),
        requester_id="agent-commercial",
    )

    with pytest.raises(ValueError, match="cannot approve their own"):
        service.decide(
            request["request_id"], approver_id="agent-commercial", decision="approved"
        )

    decided = service.decide(
        request["request_id"],
        approver_id="human-supervisor",
        decision="approved",
        note="Reviewed listing details",
    )
    assert decided["status"] == "approved"
    assert decided["approver_id"] == "human-supervisor"
    assert decided["decision_note"] == "Reviewed listing details"
    assert service.execution_permitted(request["request_id"]) is False


def test_rejected_request_cannot_be_approved_again(tmp_path):
    service = ApprovalService(tmp_path / "approvals.sqlite3", approver_ids={"human-supervisor"})
    request = service.request(
        Mission("finance", "accept_contract", "Review contract"),
        requester_id="agent-finance",
    )
    rejected = service.decide(
        request["request_id"], approver_id="human-supervisor", decision="rejected"
    )
    assert rejected["status"] == "rejected"
    assert service.decide(
        request["request_id"], approver_id="human-supervisor", decision="approved"
    ) is None


def test_expired_request_is_not_approved(tmp_path):
    import sqlite3
    from datetime import datetime, timedelta, timezone

    service = ApprovalService(tmp_path / "approvals.sqlite3", approver_ids={"human-supervisor"})
    request = service.request(
        Mission("finance", "make_purchase", "Purchase"),
        requester_id="agent-finance",
    )
    expired = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    with sqlite3.connect(service.path) as db:
        db.execute(
            "UPDATE approval_requests SET expires_at = ? WHERE request_id = ?",
            (expired, request["request_id"]),
        )

    result = service.decide(
        request["request_id"], approver_id="human-supervisor", decision="approved"
    )
    assert result["status"] == "expired"
    assert result["approver_id"] is None


def test_unassigned_role_cannot_create_approval_request(tmp_path):
    service = ApprovalService(tmp_path / "approvals.sqlite3", approver_ids={"human-supervisor"})
    with pytest.raises(ValueError, match="not assigned"):
        service.request(
            Mission("finance", "publish_listing", "Publish"),
            requester_id="agent-finance",
        )


def test_request_ttl_and_pending_limit_are_bounded(tmp_path):
    service = ApprovalService(tmp_path / "approvals.sqlite3", approver_ids={"human-supervisor"})
    mission = Mission("finance", "make_purchase", "Purchase")
    with pytest.raises(ValueError, match="ttl_seconds"):
        service.request(mission, requester_id="agent-finance", ttl_seconds=1)
    with pytest.raises(ValueError, match="limit"):
        service.pending(limit=True)


@pytest.mark.parametrize("objective", ["", " "])
def test_approval_request_rejects_empty_objective(tmp_path, objective):
    service = ApprovalService(tmp_path / "approvals.sqlite3", approver_ids={"human-supervisor"})
    with pytest.raises(ValueError, match="objective"):
        service.request(
            Mission("finance", "make_purchase", objective),
            requester_id="agent-finance",
        )


def test_approval_decision_rejects_non_string_decision(tmp_path):
    service = ApprovalService(tmp_path / "approvals.sqlite3", approver_ids={"human-supervisor"})
    request = service.request(
        Mission("finance", "make_purchase", "Purchase"),
        requester_id="agent-finance",
    )
    with pytest.raises(ValueError, match="decision"):
        service.decide(
            request["request_id"], approver_id="human-supervisor", decision=[]
        )


def test_untrusted_identity_cannot_decide_approval(tmp_path):
    service = ApprovalService(
        tmp_path / "approvals.sqlite3", approver_ids={"human-supervisor"}
    )
    request = service.request(
        Mission("finance", "make_purchase", "Purchase"),
        requester_id="agent-finance",
    )
    with pytest.raises(PermissionError, match="not authorized"):
        service.decide(
            request["request_id"], approver_id="untrusted-client", decision="approved"
        )
    assert service.get(request["request_id"])["status"] == "pending"


def test_approval_service_requires_nonempty_trusted_approver_allowlist(tmp_path):
    with pytest.raises(ValueError, match="approver_ids"):
        ApprovalService(tmp_path / "approvals.sqlite3", approver_ids=set())


def test_approval_decisions_have_append_only_event_history(tmp_path):
    service = ApprovalService(
        tmp_path / "approvals.sqlite3", approver_ids={"human-supervisor"}
    )
    request = service.request(
        Mission("finance", "make_purchase", "Purchase supplies"),
        requester_id="agent-finance",
    )
    service.decide(
        request["request_id"],
        approver_id="human-supervisor",
        decision="approved",
        note="Checked budget",
    )

    events = service.events(request["request_id"])
    assert [event["event_type"] for event in events] == ["requested", "approved"]
    assert [event["actor_id"] for event in events] == ["agent-finance", "human-supervisor"]
    assert events[1]["note"] == "Checked budget"


def test_approval_audit_events_cannot_be_updated_or_deleted(tmp_path):
    import sqlite3

    service = ApprovalService(
        tmp_path / "approvals.sqlite3", approver_ids={"human-supervisor"}
    )
    request = service.request(
        Mission("finance", "make_purchase", "Purchase supplies"),
        requester_id="agent-finance",
    )
    with sqlite3.connect(service.path) as db:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute(
                "UPDATE approval_events SET note = 'tampered' WHERE request_id = ?",
                (request["request_id"],),
            )
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute(
                "DELETE FROM approval_events WHERE request_id = ?",
                (request["request_id"],),
            )
