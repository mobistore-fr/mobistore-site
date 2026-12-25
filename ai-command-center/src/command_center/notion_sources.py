"""Canonical Notion data-source registry. No credentials are stored here."""
DATA_SOURCES = {
    "projects": "43c02161-6d62-8154-b079-000b642bd9e5",
    "tasks": "43c02161-6d62-8141-a98b-000bafc49d49",
    "objectives": "43c02161-6d62-8160-bd6e-000bb2279bde",
    "decisions": "43c02161-6d62-813c-bc4a-000bd0abec19",
    "incidents": "43c02161-6d62-8157-bd46-000b94958552",
    "agents": "43c02161-6d62-8194-a409-000b1e3d04af",
}


def data_source_id(name: str) -> str:
    """Return a known data-source UUID or raise a clear error."""
    try:
        return DATA_SOURCES[name]
    except KeyError as exc:
        raise ValueError(f"Unknown Notion data source: {name}") from exc
