from command_center import sync_cli


def test_cli_reports_missing_notion_secret_as_skipped(monkeypatch, tmp_path, capsys):
    summary = tmp_path / "github-summary.md"
    monkeypatch.delenv("NOTION_API_KEY", raising=False)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    assert sync_cli.main() == 0
    assert "SKIPPED" in capsys.readouterr().out
    report = summary.read_text(encoding="utf-8")
    assert "Status:** skipped" in report
    assert "No Notion request was made" in report


def test_cli_reports_successful_sync_counts(monkeypatch, tmp_path, capsys):
    summary = tmp_path / "github-summary.md"
    monkeypatch.setenv("NOTION_API_KEY", "test-token")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(sync_cli, "NotionClient", lambda: object())
    monkeypatch.setattr(
        sync_cli,
        "sync_sources",
        lambda client, store: {"projects": 3, "tasks": 5},
    )

    assert sync_cli.main() == 0
    assert '"projects": 3' in capsys.readouterr().out
    report = summary.read_text(encoding="utf-8")
    assert "Status:** completed" in report
    assert "Sources:** 2" in report
    assert "Rows read:** 8" in report


def test_cli_reports_sync_failure_without_exposing_credentials(monkeypatch, tmp_path, capsys):
    summary = tmp_path / "github-summary.md"
    monkeypatch.setenv("NOTION_API_KEY", "test-token")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(sync_cli, "NotionClient", lambda: object())

    def fail_sync(client, store):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(sync_cli, "sync_sources", fail_sync)
    assert sync_cli.main() == 1
    assert "RuntimeError" in capsys.readouterr().err
    report = summary.read_text(encoding="utf-8")
    assert "Status:** failed" in report
    assert "simulated failure" not in report
