import pytest

from command_center.orchestrator import Mission, validate_mission


def test_sensitive_mission_is_blocked_without_approval():
    result = validate_mission(
        Mission("commercial", "publish_listing", "Publish a product listing")
    )
    assert result.status == "approval_required"


def test_low_risk_mission_is_validated_without_execution():
    result = validate_mission(
        Mission("research", "prepare_report", "Research suppliers")
    )
    assert result.status == "validated"
    assert "no external action was executed" in result.message


def test_unknown_agent_is_rejected():
    with pytest.raises(KeyError):
        validate_mission(Mission("unknown", "prepare_report", "Do work"))


@pytest.mark.parametrize(
    "mission",
    [
        Mission("", "prepare_report", "Objective"),
        Mission("research", "", "Objective"),
        Mission("research", "prepare_report", " "),
    ],
)
def test_empty_mission_fields_are_rejected(mission):
    with pytest.raises(ValueError):
        validate_mission(mission)


def test_non_mission_input_is_rejected():
    with pytest.raises(TypeError):
        validate_mission(None)


@pytest.mark.parametrize("field_name", ["agent", "action", "objective"])
@pytest.mark.parametrize("invalid_value", [None, 123, ["not", "text"]])
def test_non_string_mission_fields_are_rejected(field_name, invalid_value):
    values = {
        "agent": "research",
        "action": "prepare_report",
        "objective": "Research suppliers",
    }
    values[field_name] = invalid_value
    with pytest.raises(TypeError, match=f"Mission {field_name} must be a string"):
        validate_mission(Mission(**values))


def test_agent_cannot_use_another_role_internal_action():
    result = validate_mission(
        Mission("finance", "notion_read_sync", "Synchronize workspace data")
    )
    assert result.status == "approval_required"
    assert "nothing was executed" in result.message


def test_sensitive_approval_does_not_override_role_allowlist():
    result = validate_mission(
        Mission("finance", "publish_listing", "Publish a product listing"),
        approved=True,
    )
    assert result.status == "approval_required"


def test_sensitive_action_requires_approval_for_permitted_role():
    mission = Mission("finance", "make_purchase", "Purchase approved supplies")
    assert validate_mission(mission).status == "approval_required"
    assert validate_mission(mission, approved=True).status == "validated"
