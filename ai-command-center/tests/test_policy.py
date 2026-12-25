from command_center.policy import RiskLevel, classify_action, is_authorized

def test_sensitive_action_requires_approval():
    assert classify_action("make_purchase") is RiskLevel.SENSITIVE
    assert not is_authorized("make_purchase")
    assert is_authorized("make_purchase", approved=True)

def test_unknown_action_is_low_risk_by_default():
    assert classify_action("prepare_report") is RiskLevel.LOW
    assert is_authorized("prepare_report")
