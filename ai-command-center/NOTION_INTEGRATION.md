# Notion integration baseline

The connected Notion workspace was inspected in read-only mode on 2026-12-25. No pages or database properties were changed.

## Registered data sources

| Key | Notion database | Data source UUID |
|---|---|---|
| projects | Projets | 43c02161-6d62-8154-b079-000b642bd9e5 |
| tasks | Tâches | 43c02161-6d62-8141-a98b-000bafc49d49 |
| objectives | Objectifs | 43c02161-6d62-8160-bd6e-000bb2279bde |
| decisions | Décisions | 43c02161-6d62-813c-bc4a-000bd0abec19 |
| incidents | Incidents | 43c02161-6d62-8157-bd46-000b94958552 |
| agents | Agents | 43c02161-6d62-8194-a409-000b1e3d04af |

## Observed workspace snapshot

- Projets: 1 active project, Mobistore.
- Tâches: 5 tasks; one in progress and four not started.
- Objectifs: 2 objectives; one in progress and one to define.
- Décisions: no rows.
- Incidents: no rows.
- Agents: 7 agent records, all currently marked À concevoir.

## Safety and integration boundary

The connected ChatGPT Notion connector was used to inspect data. This does not provide a reusable API token to a separate cloud runtime. The NotionClient module therefore requires a separately provisioned NOTION_API_KEY secret before a hosted process can call the Notion REST API. Never place that token in Git or frontend code.

The first integration milestone should remain read-only: fetch and normalize records, store a timestamped local snapshot, and log synchronization outcomes. Writes back to Notion must be implemented as explicit, narrowly-scoped operations with audit records. Do not update the current databases automatically as part of bootstrap.
