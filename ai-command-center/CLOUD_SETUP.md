# Cloud execution — initial setup

## Current design

GitHub Actions is used as a zero-infrastructure scheduled runner. The workflow is configured to start every six hours and can also be started manually. It performs read-only Notion queries and uploads a short-lived SQLite snapshot artifact. This is scheduled execution, not a permanently running server.

## Required secret

The workflow reads `NOTION_API_KEY` from GitHub Actions repository secrets. The key must be a Notion integration token shared with the six relevant databases. It is intentionally not stored in the repository. The connected Notion integration inside ChatGPT is not automatically reusable by GitHub Actions.

Add the secret in the repository settings under Secrets and variables → Actions → New repository secret. Name: `NOTION_API_KEY`. Never paste the value into source code, issues, or chat.

## Important current limitation

Until that secret is configured, the workflow safely reports `SKIPPED` and does not sync. The workflow cannot create or grant a Notion integration's access by itself. After adding the secret, verify the integration has read access to each database.

## Scope and safety

- Read-only: no Notion pages are created, edited, or deleted.
- No eBay, email, purchasing, payment, or publishing actions.
- Snapshot artifacts are retained for seven days.
- GitHub Actions is best-effort scheduled automation, not an always-on server; scheduled start times can be delayed.
- Do not use this workflow for production-critical order processing.
