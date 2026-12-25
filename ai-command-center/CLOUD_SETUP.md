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


## Déploiement sécurisé de l'API du Directeur

Le service API est séparé du worker existant et reste désactivé par défaut. L'image Docker inclut Gunicorn ; Compose publie le port API uniquement sur `127.0.0.1:8090`.

Sur l'hôte, créer un fichier `.env` local non versionné contenant les variables requises :

- `COMMAND_CENTER_API_TOKEN` : secret aléatoire de 32 caractères ou plus.
- `OPENAI_API_KEY` : clé API du fournisseur, conservée côté serveur.
- `OPENAI_MODEL` : identifiant de modèle disponible sur le compte API.

Génération d'un token sur Linux : `openssl rand -hex 32`. Ne jamais transmettre ce secret dans Git, une issue ou une conversation.

Démarrage volontaire :

```bash
docker compose --profile director-api up -d --build command-center-director-api
docker compose logs -f command-center-director-api
```

Le reverse proxy HTTPS public doit acheminer les requêtes vers `127.0.0.1:8090`, activer TLS, limiter le débit, limiter la taille des corps et appliquer des délais raisonnables. Ne jamais exposer directement le port Gunicorn. Le health check `GET /health` ne révèle que `{"status":"ok"}`. Le schéma GPT Action est `openapi/director-api.yaml` ; remplacer son URL de serveur par le vrai domaine HTTPS avant import dans l'éditeur ChatGPT.

Pour lancer API et WhatsApp ensemble, après configuration des secrets Meta et OpenAI et du reverse proxy :

```bash
docker compose --profile director-api --profile whatsapp up -d --build command-center-director-api command-center-whatsapp-webhook command-center-whatsapp-worker
```

Le service WhatsApp écoute sur `127.0.0.1:8080` côté hôte et doit aussi être placé derrière le même reverse proxy HTTPS, sur le chemin webhook dédié. Le worker WhatsApp produit des brouillons seulement et n'envoie pas de réponses.

## Conditions d'hébergement et coût

Ces fichiers préparent le déploiement mais ne créent pas un serveur, un domaine, un certificat TLS, un compte Meta ou des secrets. Un hôte Docker avec stockage persistant est requis. Les offres gratuites peuvent suspendre les services ou effacer le stockage : elles ne garantissent pas un worker 24 h/24. Le coût zéro ne peut donc pas être garanti pour une disponibilité permanente. Les appels OpenAI sont facturés séparément.


## Hébergement gratuit envisagé : Oracle Cloud Always Free

Pour conserver Docker, les workers continus et le volume SQLite, le meilleur candidat gratuit identifié à ce stade est une VM Oracle Cloud Infrastructure (OCI) explicitement éligible **Always Free**. La documentation Oracle annonce jusqu'à 2 OCPU et 12 Go de mémoire sur Ampere A1, ainsi qu'un quota de stockage bloc gratuit dans la région principale du compte. La capacité peut toutefois manquer dans certaines régions.

Points de vigilance :
- choisir uniquement des ressources marquées **Always Free** dans la console ; toute ressource hors quota peut être facturée ;
- Oracle demande une carte de paiement pour la vérification du compte, avec une éventuelle autorisation temporaire ;
- Oracle peut récupérer une VM Always Free jugée inactive selon ses seuils d'utilisation sur sept jours ;
- garder les sauvegardes SQLite hors de la VM et vérifier régulièrement les alertes et consommations ;
- le domaine éventuel, l'usage OpenAI et les services Meta ne sont pas inclus dans l'hébergement.

Sources officielles à reconsulter au moment de créer le compte :
- https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm
- https://www.oracle.com/cloud/free/

Render Free n'est pas retenu pour les workers persistants : ses services gratuits s'endorment après 15 minutes sans trafic et leur système de fichiers local, dont SQLite, est éphémère. Fly.io propose un crédit mensuel de 5 USD sur son offre gratuite actuelle, mais l'usage au-delà de ce crédit devient payant. Ces offres ne garantissent donc pas un fonctionnement durable à coût nul.

Aucun compte cloud n'a été créé et aucune ressource n'a été provisionnée. L'inscription, la validation de la carte et le choix final du fournisseur restent à effectuer par le propriétaire du compte.


## Variante sans VM : Cloudflare Workers Free

Le dossier `cloudflare/worker/` contient une API edge JavaScript pour le Directeur. Elle peut être déployée sur le sous-domaine HTTPS `workers.dev` sans maintenir une machine virtuelle. Elle ne nécessite pas de carte bancaire pour démarrer sur le plan gratuit standard, sous réserve des vérifications éventuelles du compte Cloudflare.

Étapes :
1. Créer un compte Cloudflare et ouvrir Workers & Pages.
2. Depuis le tableau de bord, créer un Worker nommé `mobistore-director-api`, ou déployer le dossier local avec Wrangler.
3. Définir les secrets `COMMAND_CENTER_API_TOKEN` et `OPENAI_API_KEY`, ainsi que la variable `OPENAI_MODEL`.
4. Déployer avec `npx wrangler deploy` depuis `ai-command-center/cloudflare/worker`.
5. Vérifier `GET https://NOM.SOUS-DOMAINE.workers.dev/health`.
6. Remplacer le serveur fictif dans le schéma OpenAPI par l'URL réelle HTTPS avant de configurer la GPT Action.

Les tests locaux sont lancés avec `npm test` dans le même dossier. Node.js est requis pour les tests ; Wrangler est requis pour le déploiement.

Limites importantes :
- Ce Worker héberge uniquement le point d'entrée HTTP du Directeur. Il ne fait pas tourner les processus Python permanents ni les workers WhatsApp.
- Le plan gratuit Workers documente 100 000 requêtes par jour et 10 ms de CPU par invocation. Le temps d'attente réseau n'est pas du CPU ; toutefois le fournisseur de modèle peut facturer chaque appel.
- Le Worker ne stocke pas l'historique des conversations. Les clients doivent renvoyer le contexte dans leurs requêtes.
- Aucun serveur permanent, aucun stockage durable de missions et aucune disponibilité 24/7 des workers Python ne sont fournis par cette seule variante.
- Les quotas gratuits peuvent être atteints ; dans ce cas, les requêtes sont refusées jusqu'à la remise à zéro ou une évolution de plan.
- Ne pas y placer de secret dans le code ou les variables publiques. Les clés sont enregistrées dans la section Secrets du Worker.

La base Cloudflare D1 n'est pas provisionnée à ce stade : le point d'entrée est volontairement sans état et n'a pas besoin d'une base pour répondre. Elle pourra être ajoutée plus tard pour l'historique et les tâches durables, après définition du schéma et des règles de conservation.
