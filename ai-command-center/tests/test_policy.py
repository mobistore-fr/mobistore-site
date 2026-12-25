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
