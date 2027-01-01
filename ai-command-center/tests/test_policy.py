from command_center.policy import RiskLevel, classify_action, is_authorized


def test_sensitive_action_requires_approval():
    assert classify_action("make_purchase") is RiskLevel.SENSITIVE
    assert not is_authorized("make_purchase")
    assert is_authorized("make_purchase", approved=True)


def test_reviewed_internal_action_is_low_risk():
    assert classify_action("prepare_report") is RiskLevel.LOW
    assert is_authorized("prepare_report")


def test_unknown_action_is_sensitive_by_default():
    assert classify_action("send_money_to_unknown") is RiskLevel.SENSITIVE
    assert not is_authorized("send_money_to_unknown")


def test_agent_action_permissions_are_explicit():
    from command_center.policy import is_agent_authorized

    assert is_agent_authorized("research", "notion_read_sync")
    assert is_agent_authorized("director", "prepare_report")
    assert not is_agent_authorized("finance", "notion_read_sync")
    assert not is_agent_authorized("unknown-agent", "prepare_report")


def test_approval_does_not_grant_an_agent_an_unassigned_capability():
    from command_center.policy import is_agent_authorized

    assert not is_agent_authorized("finance", "publish_listing", approved=True)
    assert not is_agent_authorized("commercial", "send_external_email", approved=True)


def test_role_assignment_is_separate_from_sensitive_approval():
    from command_center.policy import is_agent_assigned, is_agent_authorized

    assert is_agent_assigned("finance", "make_purchase")
    assert not is_agent_authorized("finance", "make_purchase")
    assert is_agent_authorized("finance", "make_purchase", approved=True)
    assert not is_agent_assigned("finance", "publish_listing")
