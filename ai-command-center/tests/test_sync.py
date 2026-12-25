from command_center.sync import _fetch_all, sync_sources
from command_center.storage import MissionStore


class FakeNotionClient:
    def __init__(self):
        self.called = []

    def query_data_source(self, source_id, *, page_size=50, start_cursor=None):
        self.called.append((source_id, start_cursor))
        return {"results": [{"id": source_id}], "has_more": False}


def test_sync_reads_all_sources_and_persists_snapshots(tmp_path):
    from command_center.notion_sources import DATA_SOURCES
    client = FakeNotionClient()
    store = MissionStore(tmp_path / "sync.sqlite3")
    result = sync_sources(client, store)
    assert set(result) == set(DATA_SOURCES)
    assert len(client.called) == len(DATA_SOURCES)
    rows = store.recent(100)
    assert len(rows) == len(DATA_SOURCES)
    assert all(row["action"] == "notion_read_sync" for row in rows)
    snapshots = store.latest_snapshots()
    assert set(snapshots) == set(DATA_SOURCES)
    assert all(item["row_count"] == 1 for item in snapshots.values())
    assert all(item["partial"] == 0 for item in snapshots.values())


class PaginatedFakeClient:
    def __init__(self):
        self.cursors = []

    def query_data_source(self, source_id, *, page_size=100, start_cursor=None):
        self.cursors.append(start_cursor)
        if start_cursor is None:
            return {
                "results": [{"id": "first"}],
                "has_more": True,
                "next_cursor": "cursor-2",
            }
        return {
            "results": [{"id": "second"}],
            "has_more": False,
            "next_cursor": None,
        }


def test_fetch_all_follows_notion_cursor_until_complete():
    client = PaginatedFakeClient()
    rows, partial = _fetch_all(client, "source")
    assert [row["id"] for row in rows] == ["first", "second"]
    assert partial is False
    assert client.cursors == [None, "cursor-2"]


def test_fetch_all_marks_max_page_limit_as_partial():
    class EndlessClient:
        def query_data_source(self, source_id, *, page_size=100, start_cursor=None):
            return {
                "results": [{"id": start_cursor or "first"}],
                "has_more": True,
                "next_cursor": "next-" + (start_cursor or "first"),
            }

    rows, partial = _fetch_all(EndlessClient(), "source", max_pages=2)
    assert len(rows) == 2
    assert partial is True


def test_fetch_all_rejects_missing_cursor():
    import pytest

    class BrokenClient:
        def query_data_source(self, source_id, *, page_size=100, start_cursor=None):
            return {"results": [], "has_more": True, "next_cursor": None}

    with pytest.raises(RuntimeError, match="next_cursor"):
        _fetch_all(BrokenClient(), "source")


import pytest


@pytest.mark.parametrize("max_pages", [0, -1, True, 1.5])
def test_fetch_all_rejects_invalid_page_limit(max_pages):
    with pytest.raises(ValueError, match="max_pages"):
        _fetch_all(PaginatedFakeClient(), "source", max_pages=max_pages)


def test_fetch_all_rejects_malformed_response():
    class BrokenClient:
        def query_data_source(self, source_id, *, page_size=100, start_cursor=None):
            return {"results": "not-a-list", "has_more": False}

    with pytest.raises(TypeError, match="results must be a list"):
        _fetch_all(BrokenClient(), "source")


def test_fetch_all_rejects_non_object_rows():
    class BrokenClient:
        def query_data_source(self, source_id, *, page_size=100, start_cursor=None):
            return {"results": ["not-an-object"], "has_more": False}

    with pytest.raises(TypeError, match="Each Notion query result"):
        _fetch_all(BrokenClient(), "source")


def test_fetch_all_stops_when_cursor_repeats():
    class RepeatingCursorClient:
        def query_data_source(self, source_id, *, page_size=100, start_cursor=None):
            return {
                "results": [],
                "has_more": True,
                "next_cursor": "same-cursor",
            }

    with pytest.raises(RuntimeError, match="cursor repeated"):
        _fetch_all(RepeatingCursorClient(), "source")
