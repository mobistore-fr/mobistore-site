from command_center import MissionEngine, MissionStore
from command_center.readiness import build_readiness_report


def test_readiness_reports_local_components_and_optional_notion_secret(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite3")
    report = build_readiness_report(MissionEngine(), store, environ={})

    assert report.ready is True
    assert [check.name for check in report.checks] == [
        "agent_registry", "safe_engine", "sqlite_store", "notion_credentials", "model_provider"
    ]
    notion = next(check for check in report.checks if check.name == "notion_credentials")
    assert notion.ready is False
    assert notion.required is False
    assert "NOTION_API_KEY" in notion.detail


def test_readiness_never_exposes_notion_secret(tmp_path):
    secret = "not-a-real-token-value"
    report = build_readiness_report(
        MissionEngine(),
        MissionStore(tmp_path / "missions.sqlite3"),
        environ={"NOTION_API_KEY": secret},
    )

    assert report.ready is True
    notion = next(check for check in report.checks if check.name == "notion_credentials")
    assert notion.ready is True
    assert secret not in repr(report)


def test_readiness_rejects_invalid_components(tmp_path):
    store = MissionStore(tmp_path / "missions.sqlite3")
    try:
        build_readiness_report(object(), store)
    except TypeError as exc:
        assert "engine must be a MissionEngine" in str(exc)
    else:
        raise AssertionError("invalid engine should be rejected")


def test_readiness_detects_model_provider_configuration(tmp_path):
    store = MissionStore(tmp_path / "model-readiness.sqlite3")
    report = build_readiness_report(
        MissionEngine(),
        store,
        environ={"OPENAI_API_KEY": "secret", "OPENAI_MODEL": "model-name"},
    )

    model_check = next(check for check in report.checks if check.name == "model_provider")
    assert model_check.ready is True
    assert model_check.required is False
    assert "secret" not in repr(report)
