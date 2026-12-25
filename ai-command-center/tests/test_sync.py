from command_center.sync import sync_sources
from command_center.storage import MissionStore


class FakeNotionClient:
    def __init__(self):
        self.called = []

    def query_data_source(self, source_id, *, page_size=50, start_cursor=None):
        self.called.append(source_id)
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
