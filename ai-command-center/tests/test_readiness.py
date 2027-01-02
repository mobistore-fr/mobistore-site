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


def test_readiness_detects_openai_provider_configuration_without_exposing_secret(tmp_path):
    secret = "not-a-real-api-key"
    report = build_readiness_report(
        MissionEngine(),
        MissionStore(tmp_path / "model-readiness.sqlite3"),
        environ={
            "COMMAND_CENTER_MODEL_PROVIDER": "openai",
            "OPENAI_API_KEY": secret,
            "OPENAI_MODEL": "model-name",
        },
    )

    model_check = next(check for check in report.checks if check.name == "model_provider")
    assert model_check.ready is True
    assert model_check.required is False
    assert "OpenAI provider settings are configured" in model_check.detail
    assert secret not in repr(report)


def test_readiness_supports_defaulted_ollama_configuration(tmp_path):
    report = build_readiness_report(
        MissionEngine(),
        MissionStore(tmp_path / "ollama-readiness.sqlite3"),
        environ={"COMMAND_CENTER_MODEL_PROVIDER": "ollama"},
    )

    model_check = next(check for check in report.checks if check.name == "model_provider")
    assert model_check.ready is True
    assert "Ollama provider settings are configured" in model_check.detail
    assert "network availability is not checked" in model_check.detail


def test_readiness_detects_incomplete_ollama_configuration(tmp_path):
    report = build_readiness_report(
        MissionEngine(),
        MissionStore(tmp_path / "ollama-incomplete.sqlite3"),
        environ={
            "COMMAND_CENTER_MODEL_PROVIDER": "ollama",
            "OLLAMA_MODEL": "",
            "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
        },
    )

    model_check = next(check for check in report.checks if check.name == "model_provider")
    assert model_check.ready is False
    assert "OLLAMA_MODEL" in model_check.detail


def test_readiness_rejects_unknown_model_provider(tmp_path):
    report = build_readiness_report(
        MissionEngine(),
        MissionStore(tmp_path / "unknown-provider.sqlite3"),
        environ={"COMMAND_CENTER_MODEL_PROVIDER": "unknown"},
    )

    model_check = next(check for check in report.checks if check.name == "model_provider")
    assert model_check.ready is False
    assert "must be 'ollama' or 'openai'" in model_check.detail
