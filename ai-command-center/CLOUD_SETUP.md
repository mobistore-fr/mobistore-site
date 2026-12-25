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

## Persistent worker with Docker

A Docker image and Compose service are provided for a host that can run
containers. From this directory:

```bash
docker compose up -d --build
docker compose logs -f command-center-worker
```

The service runs as an unprivileged user, stores SQLite and audit data in a
named persistent volume, restarts after process or host restarts, and polls
the local queue every 30 seconds. It still needs an actual server/host with
Docker; these files do not create hosting or guarantee uptime on their own.

The default image does not connect to an external model provider or Notion.
Do not place credentials in the Compose file. Supply any future secrets using
the host's secret-management mechanism.

## Optional model provider credentials

The OpenAI adapter reads `OPENAI_API_KEY` and `OPENAI_MODEL` from the worker
environment. For Docker Compose, export both variables on the host before
starting the service. Never commit a populated `.env` file or paste API keys
into chat. Model API usage may incur separate charges; the worker's default
queue handler does not call the model automatically.


## Worker WhatsApp → Directeur (activation séparée)

Un second worker est disponible mais reste désactivé par défaut. Il traite les messages de l'inbox WhatsApp en brouillons du Directeur, avec reprise des messages bloqués et arrêt propre. Il n'envoie aucune réponse WhatsApp.

Pour l'activer volontairement après configuration de `OPENAI_API_KEY` et `OPENAI_MODEL` dans l'environnement du serveur :

```bash
docker compose --profile whatsapp up -d --build command-center-whatsapp-webhook command-center-whatsapp-worker
docker compose logs -f command-center-whatsapp-worker
```

Le profil Compose démarre aussi le webhook, les deux services partageant le volume `command-center-data`. Le webhook est publié uniquement sur `127.0.0.1:8080` ; configurer un reverse proxy HTTPS public vers ce port avant de renseigner l'URL dans Meta. Chaque message traité déclenche un appel au modèle OpenAI, susceptible d'être facturé. Le worker ne fait aucun envoi sortant.
