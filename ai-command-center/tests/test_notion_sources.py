from command_center.notion_sources import DATA_SOURCES, data_source_id


def test_all_operational_notion_sources_are_registered():
    assert set(DATA_SOURCES) == {
        "projects", "tasks", "objectives", "decisions", "incidents", "agents"
    }
    assert len(set(DATA_SOURCES.values())) == 6


def test_unknown_source_is_rejected():
    try:
        data_source_id("unknown")
    except ValueError as exc:
        assert "Unknown Notion data source" in str(exc)
    else:
        raise AssertionError("unknown source should be rejected")
