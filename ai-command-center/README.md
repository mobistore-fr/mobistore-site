# Directeur IA — centre de commande multi-agents

Socle Python autonome du Directeur IA, conservé dans un sous-dossier et une
branche de travail isolés. Le projet est conçu pour évoluer par étapes, avec
une politique de refus par défaut et des intégrations externes limitées.

## État actuel

- Registre de sept rôles spécialisés : directeur, business, commercial,
  technique, finance, recherche et qualité.
- Validation déterministe des missions avant exécution.
- Moteur d'exécution limité aux handlers explicitement autorisés.
- Refus par défaut des actions inconnues et sensibles.
- Journal d'audit JSONL et stockage local SQLite.
- Synchronisation Notion en lecture seule, paginée, avec snapshots SQLite.
- Récepteur webhook WhatsApp Cloud API (challenge, signature, expéditeur autorisé,
  déduplication SQLite), processeur contrôlé vers le Directeur IA et client d'envoi
  sortant explicite ; aucun traitement ni envoi automatique n'est activé.
- Tests automatisés exécutés par GitHub Actions.

Les rôles sont actuellement des définitions logicielles : ce ne sont pas sept
processus IA autonomes déjà déployés. Le moteur actuel prépare et exécute
uniquement les handlers locaux enregistrés ; il ne réalise pas d'actions
commerciales externes.

## Utiliser un modèle local sans API payante

Le fournisseur `OllamaChatProvider` permet d'utiliser un modèle installé sur l'ordinateur, sans clé API ni facturation par requête. Configurer `COMMAND_CENTER_MODEL_PROVIDER=ollama`, `OLLAMA_MODEL=qwen2.5:3b` et, en exécution locale directe, `OLLAMA_BASE_URL=http://127.0.0.1:11434`. Ollama doit être installé, démarré et le modèle téléchargé au préalable. Pour les services Docker Compose, `OLLAMA_BASE_URL` est par défaut `http://host.docker.internal:11434` afin de joindre Ollama sur la machine hôte.

Cette option évite les frais d'API, mais elle n'est pas sans contraintes : le PC doit rester allumé, le modèle consomme de la mémoire et du CPU/GPU, et les performances dépendent du matériel. Ne pas publier le port Ollama sur Internet. Le fournisseur OpenAI reste disponible uniquement si `COMMAND_CENTER_MODEL_PROVIDER=openai` est explicitement sélectionné et ses identifiants configurés.

## Architecture

- `src/command_center/agents.py` : registre des rôles spécialisés.
- `orchestrator.py` : validation des missions et autorisations.
- `policy.py` : classification des risques, refus par défaut.
- `engine.py` : exécution des handlers autorisés et capture des erreurs.
- `coordinator.py` : liaison entre exécution des missions, historique et traitement de la file.
- `dashboard.py` : instantané de supervision en lecture seule (volumes, statuts et missions récentes).
- `readiness.py` : diagnostics locaux non intrusifs et contrôle de configuration des fournisseurs de modèle et des identifiants Notion.
- `model_gateway.py` : contrat indépendant du fournisseur de modèle et adaptateur simulé pour les tests.
- `openai_provider.py` : adaptateur OpenAI Responses API, configuré uniquement par variables d'environnement.
- `model_providers.py` : adaptateur Ollama et sélection explicite du fournisseur de modèle.
- `agent_runtime.py` : routage des sept rôles spécialisés vers le gateway de modèle.
- `whatsapp_webhook.py` : vérification Meta et réception sécurisée de messages texte dans une inbox SQLite.
- `director_api.py` : API Bearer-authentifiée pour le Directeur et la consultation coordonnée de six rôles spécialisés au maximum ; réponses d'analyse uniquement, aucune action externe.
- `whatsapp_worker.py` : worker strictement brouillon, reprise des messages bloqués, arrêt propre et journalisation sans contenu privé.
- `whatsapp_reply_approvals.py` / `whatsapp_reply_api.py` : approbation authentifiée du texte et du destinataire, puis envoi distinct déclenché explicitement ; les envois ambigus sont bloqués en réconciliation manuelle.
- `audit.py` : journal d'audit JSONL.
- `storage.py` : persistance SQLite, historique, file durable et snapshots Notion structurés.
- `notion_client.py` : client REST Notion minimal.
- `sync.py` / `sync_cli.py` : synchronisation Notion en lecture seule.
- `tests/` : tests unitaires et tests de régression.

## Sécurité et limites

- Ne pas modifier le site Mobistore existant ni la branche `main`.
- Aucun secret, jeton ou clé API dans le dépôt ou le frontend.
- Les actions inconnues sont sensibles par défaut.
- Les achats, paiements, publications, emails externes, suppressions,
  changements d'accès et acceptations de contrats ne sont pas exécutés.
- La synchronisation Notion actuelle ne fait aucune écriture dans Notion.
- Les intégrations cloud nécessitent leurs propres secrets et autorisations.
- GitHub Actions fournit une exécution planifiée best-effort, pas un serveur
  permanent 24 h/24.

## Développement local

Depuis ce dossier, avec Python 3.11 ou supérieur :

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
```

## Utiliser le coordinateur de missions

Le coordinateur relie le moteur sécurisé au stockage SQLite :

```python
from command_center import Mission, MissionCoordinator, MissionEngine, MissionStore

coordinator = MissionCoordinator(
    MissionEngine(), MissionStore("data/command_center.sqlite3")
)
result = coordinator.run(
    Mission("research", "prepare_report", "Review supplier options")
)
print(result.status)
print(coordinator.history(limit=10))
```

Les missions bloquées sont également enregistrées dans l'historique. Une mission
validée n'implique pas qu'une action externe a été exécutée. Le coordinateur
accepte aussi des lots séquentiels avec validation de la forme de toutes les
missions avant de commencer le lot.

## Instantané de supervision

Le module `dashboard.py` expose une vue synthétique et strictement en lecture
seule de l'historique local. Cet instantané prépare l'intégration d'une interface
de supervision ; il ne constitue pas encore un tableau de bord web et ne
déclenche aucune mission.

## Tableau de bord et consultation des spécialistes

Le service `command-center-dashboard-api` (profil Docker `dashboard-api`) sert l'interface `web/dashboard.html` et expose un instantané opérationnel protégé par jeton Bearer. L'interface permet aussi de consulter un à six spécialistes via `POST /v1/agents/consult`. Les consultations utilisent le fournisseur choisi par `COMMAND_CENTER_MODEL_PROVIDER` : Ollama local par défaut dans Docker Compose, ou OpenAI si explicitement sélectionné. Ollama n'entraîne pas de frais d'API, mais le PC hôte doit rester allumé et joignable ; OpenAI peut entraîner des coûts selon le modèle et le compte.

Les consultations sont des analyses uniquement : elles ne créent pas de mission, ne modifient pas la file, n'approuvent aucune demande et n'exécutent aucune action externe. Le jeton de supervision est conservé en mémoire dans la page et n'est pas stocké dans le navigateur. Le service reste limité à l'interface de supervision et aux principaux explicitement autorisés. Le contrat est décrit dans `openapi/dashboard-api.yaml`.

## Synchronisation Notion

La synchronisation nécessite `NOTION_API_KEY` configurée dans l'environnement
d'exécution ou dans les secrets GitHub Actions. Sans ce secret, le workflow
indique explicitement que la synchronisation est ignorée. Le connecteur Notion
de ChatGPT ne transmet pas automatiquement son accès au runner GitHub.

Voir [`NOTION_INTEGRATION.md`](NOTION_INTEGRATION.md) et
[`CLOUD_SETUP.md`](CLOUD_SETUP.md) avant toute activation.

## Diagnostic de disponibilité

Le diagnostic vérifie les composants locaux et signale l'absence éventuelle de
`NOTION_API_KEY` sans afficher sa valeur et sans effectuer d'appel réseau.
Il vérifie également la configuration du fournisseur sélectionné (Ollama ou
OpenAI), sans tester la disponibilité réseau du modèle. L'absence de Notion
reste une intégration optionnelle non prête, pas une panne du socle local.

## Contrat de connexion aux modèles IA

`ModelGateway` définit une interface commune pour les fournisseurs de modèles.
Un adaptateur simulé permet de tester les échanges sans réseau ; les adaptateurs
Ollama et OpenAI sont sélectionnés par `COMMAND_CENTER_MODEL_PROVIDER`. Les
identifiants OpenAI restent hors du dépôt.

## Routage des agents spécialisés

`AgentRuntime` associe chaque rôle à ses consignes spécialisées et transmet la
demande au `ModelGateway`. Les sept rôles sont routables avec l'adaptateur de
test. Le runtime peut aussi valider un plan de consultation multi-spécialistes
avant de lancer les appels séquentiellement ; un plan invalide ne déclenche aucun
appel partiel. Les rôles ne sont pas des processus autonomes permanents.

## Commande de diagnostic locale

Après installation du paquet, la commande suivante affiche un rapport JSON
avec l'état des composants locaux, les volumes de missions et les dernières
exécutions :

```bash
command-center-status --database data/command_center.sqlite3
```

La commande ne contacte aucun service externe, ne lance aucune mission et ne
modifie pas Notion.

## File de missions durable

Le coordinateur peut placer une mission en attente avec `enqueue()`, puis
traiter une seule mission à la fois avec `process_next()`. La prise en charge
est atomique dans SQLite pour éviter que deux workers ne revendiquent la même
mission. Les missions restées en cours plus de 15 minutes sont automatiquement
remises en attente lors du lancement d'un worker, pour récupérer après une
interruption. Chaque mission passe ensuite par le moteur de sécurité habituel :
les actions sensibles restent bloquées.

## Worker de missions

```bash
command-center-worker --database data/command_center.sqlite3 --audit-log data/audit.jsonl
```

Pour un worker en continu, ajoutez `--poll-seconds 30`. Le worker doit tourner
sur une machine ou un conteneur maintenu en fonctionnement.

Les données Notion synchronisées en lecture seule sont conservées dans une table
dédiée `notion_snapshots`, distincte de l'historique des missions.

## Activer le fournisseur OpenAI (facultatif)

Le fournisseur lit `OPENAI_API_KEY` et `OPENAI_MODEL` depuis l'environnement.
Un appel réel n'a lieu que lorsque `COMMAND_CENTER_MODEL_PROVIDER=openai` est
sélectionné et que les identifiants et le modèle sont configurés. Il peut
générer des coûts API selon le compte et le modèle choisis. Le worker de file
par défaut ne déclenche pas automatiquement des appels IA.

## Webhook WhatsApp — état de préparation

Le module `command_center.whatsapp_webhook` fournit un serveur WSGI standard
sans dépendance externe. Il vérifie le challenge GET de Meta, contrôle la
signature HMAC-SHA256 des notifications POST, limite la taille des requêtes,
n'accepte que le numéro configuré et enregistre les identifiants de messages
dans une inbox SQLite avec déduplication durable.

Configuration côté serveur (voir aussi `.env.example`) :

- `WHATSAPP_VERIFY_TOKEN`
- `WHATSAPP_APP_SECRET`
- `WHATSAPP_ALLOWED_SENDER`
- `WHATSAPP_INBOX_DATABASE` (facultatif)
- `WHATSAPP_WEBHOOK_HOST` et `WHATSAPP_WEBHOOK_PORT` (facultatifs)

Lancement local :

```bash
command-center-whatsapp-webhook
```

Le serveur écoute par défaut sur `127.0.0.1:8080` et doit être placé derrière
un proxy HTTPS public avant toute configuration dans Meta. Les secrets ne
doivent jamais être commités. Le module reçoit et stocke les messages. Le processeur `WhatsAppMessageProcessor`
peut être appelé explicitement pour obtenir et stocker un brouillon du Directeur ;
le client `WhatsAppCloudSender` permet un envoi uniquement sur appel explicite.
Le worker continu `command-center-whatsapp-worker` est disponible séparément et reste opt-in (profil Docker Compose `whatsapp`). Il produit uniquement des brouillons ; il n'envoie aucune réponse WhatsApp.

Voir [`WHATSAPP_INTEGRATION.md`](WHATSAPP_INTEGRATION.md) pour le plan complet.

## Envoi WhatsApp sortant

Le module `whatsapp_sender` fournit un client minimal WhatsApp Cloud API. Il n'envoie rien automatiquement : un appel explicite à `WhatsAppCloudSender.send_text()` est nécessaire. Les paramètres `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID` et `WHATSAPP_GRAPH_API_VERSION` restent côté serveur. Les tests simulent l'API et n'envoient aucun message réel. Le traitement de l'inbox vers le Directeur est disponible via `WhatsAppMessageProcessor` et peut tourner en continu avec le worker opt-in `command-center-whatsapp-worker`. Aucun envoi de réponse n'est automatique.

## Traitement contrôlé de l'inbox WhatsApp

Le module `whatsapp_processor.py` permet à un worker applicatif de réclamer un message en attente, de le transmettre au rôle Directeur via `AgentRuntime`, puis de sauvegarder un brouillon de réponse dans SQLite. Les états `pending`, `running`, `processed` et `failed` sont conservés dans l'inbox. Le traitement ne déclenche aucun envoi WhatsApp et n'exécute aucune action externe. Le texte entrant est explicitement traité comme une donnée non fiable ; les opérations sensibles restent soumises à une approbation par un canal de confiance.

Exemple d'utilisation locale avec un fournisseur déjà configuré :

```python
from command_center.agent_runtime import AgentRuntime
from command_center.model_gateway import ModelGateway
from command_center.model_providers import model_provider_from_environment
from command_center.whatsapp_webhook import WhatsAppInbox
from command_center.whatsapp_processor import WhatsAppMessageProcessor

inbox = WhatsAppInbox("data/command_center.sqlite3")
runtime = AgentRuntime(ModelGateway(model_provider_from_environment()))
processor = WhatsAppMessageProcessor(inbox, runtime)
result = processor.process_next()
print(result)
```

Cet exemple utilise le fournisseur choisi dans l'environnement : Ollama local
sans frais d'API, ou OpenAI avec les coûts éventuels associés. Le processeur ne
répond pas automatiquement sur WhatsApp.

## API sécurisée du Directeur IA

Le module `director_api.py` expose un endpoint Bearer-authentifié `POST /v1/director/message`. Il transmet le texte au rôle Directeur via le runtime et renvoie un brouillon, sans outil ni action externe. Le service exige `COMMAND_CENTER_API_TOKEN` ou `COMMAND_CENTER_API_TOKENS_JSON`, ainsi que la configuration du fournisseur de modèle sélectionné. Le serveur intégré est réservé au développement local : la production doit utiliser un serveur adapté derrière HTTPS. Le schéma OpenAPI préparatoire pour une GPT Action se trouve dans `openapi/director-api.yaml`. Le profil Docker `director-api` utilise Gunicorn et n'expose le port 8090 qu'en loopback ; un reverse proxy HTTPS et une limitation de débit restent obligatoires. Voir `DIRECTOR_API.md` et `CLOUD_SETUP.md` pour la configuration.

## Worker permanent du Directeur WhatsApp (opt-in)

Le worker `command-center-whatsapp-worker` surveille l'inbox SQLite, traite les messages en attente avec le rôle Directeur et enregistre les brouillons. Il récupère au démarrage les traitements abandonnés depuis plus de 15 minutes, journalise uniquement les identifiants et statuts (jamais le texte privé), et s'arrête proprement sur SIGINT/SIGTERM. Il ne répond jamais aux contacts et ne lance aucune action externe.

Configuration requise côté hôte : `COMMAND_CENTER_MODEL_PROVIDER=ollama`, `OLLAMA_MODEL` et `OLLAMA_BASE_URL` (ou les identifiants OpenAI si ce fournisseur est explicitement choisi), ainsi que le même chemin de base SQLite persistant que le webhook WhatsApp. Le modèle est appelé pour chaque message traité. Avec Ollama, le PC hôte doit rester allumé et joignable ; avec OpenAI, des coûts API peuvent s'appliquer.

Lancement direct après installation :

```bash
command-center-whatsapp-worker --poll-seconds 5 --stale-after-seconds 900
```

Le service Docker est volontairement désactivé par défaut et ne démarre qu'avec le profil explicite :

```bash
docker compose --profile whatsapp up -d --build command-center-whatsapp-webhook command-center-whatsapp-worker
docker compose logs -f command-center-whatsapp-worker
```

Le profil démarre le webhook et le worker sur le même volume SQLite. Le webhook écoute sur le port hôte 127.0.0.1:8080 : un reverse proxy HTTPS public doit acheminer les requêtes Meta vers ce port. Le profil ne crée pas le compte Meta et n'active aucun envoi sortant. Ne pas lancer avant d'avoir configuré les secrets côté hôte et vérifié le partage du volume de données.

## Préparation de déploiement de l'API

L'image Docker installe Gunicorn via l'extra facultatif `production`. Le service API est isolé dans le profil Compose `director-api` et n'est pas lancé par défaut. Après configuration des secrets dans le fichier `.env` local de l'hôte (jamais commité) :

```bash
docker compose --profile director-api up -d --build command-center-director-api
```

Le port hôte `127.0.0.1:8090` doit rester privé et être desservi par un reverse proxy HTTPS avec limitation de débit. La préparation du code ne réserve aucun hébergement, domaine ou certificat et ne garantit pas un fonctionnement 24 h/24.

## Option d'hébergement sans VM : Cloudflare Workers

Une version légère de l'API du Directeur est disponible dans `cloudflare/worker/`. Elle permet d'exposer le point d'entrée HTTPS sans serveur à maintenir. Lire `DIRECTOR_API.md` et `CLOUD_SETUP.md` avant déploiement.

Cette version ne remplace pas encore les workers Python permanents, SQLite ni WhatsApp. Le plan Cloudflare gratuit a des quotas ; les appels au modèle OpenAI peuvent entraîner des coûts distincts. Aucun déploiement ni secret n'est configuré automatiquement.

## API d'approbation humaine

Le module `approval_api.py` expose une API WSGI distincte, protégée par les mêmes jetons Bearer à forte entropie que les autres services. Les identifiants des approbateurs sont dérivés du principal authentifié côté serveur ; le client ne peut pas déclarer l'identité de la personne qui approuve.

Contrat OpenAPI : `openapi/approval-api.yaml`.

Routes disponibles :

- `POST /v1/approvals` : créer une demande pour un couple agent/action autorisé.
- `GET /v1/approvals/pending` : consulter les demandes en attente.
- `GET /v1/approvals/{request_id}` : consulter une demande et ses événements d'audit.
- `POST /v1/approvals/{request_id}/decision` : approuver ou refuser une demande.

La fabrique `create_app_from_environment()` exige `COMMAND_CENTER_API_TOKENS_JSON` (principaux vers empreintes SHA-256) et `COMMAND_CENTER_APPROVER_IDS_JSON` (liste explicite des principaux autorisés à approuver). Chaque approbateur doit posséder un jeton configuré. Le stockage utilise `COMMAND_CENTER_DB_PATH`, partagé avec le centre de commande.

Exemple de configuration fictive :

```bash
COMMAND_CENTER_API_TOKENS_JSON='{"agent-operator":"<sha256-64-hex>","human-supervisor":"<sha256-64-hex>"}'
COMMAND_CENTER_APPROVER_IDS_JSON='["human-supervisor"]'
COMMAND_CENTER_DB_PATH=data/command_center.sqlite3
```

Démarrage de développement/serveur WSGI, derrière un proxy HTTPS et une limitation de débit :

```bash
gunicorn --bind 127.0.0.1:8091 'command_center.approval_api:create_app_from_environment()'
```

Le service Docker est également préparé, mais reste désactivé par défaut. Après configuration des variables dans le fichier `.env` local de l'hôte :

```bash
docker compose --profile approval-api up -d --build command-center-approval-api
docker compose logs -f command-center-approval-api
```

Le conteneur utilise le volume SQLite partagé avec le centre de commande et n'expose que le port loopback 8091. Le reverse proxy HTTPS et la limitation de débit restent à configurer séparément.

**Important :** cette API enregistre et expose les décisions, mais ne déclenche jamais une mission. Les réponses indiquent `execution: not_executed`. L'approbation ne constitue pas encore une autorisation d'exécution. Ne pas exposer le service publiquement avant d'avoir configuré TLS, rate limiting, secrets serveur, contrôle des journaux et sauvegardes SQLite.

## API de supervision en lecture seule

Le module `dashboard_api.py` expose un instantané opérationnel via `GET /v1/dashboard` : sept rôles configurés, volumes de missions par statut, file d'attente, missions récentes et dernières synchronisations Notion. Il ne propose aucun endpoint d'écriture ou d'exécution. L'accès exige un jeton Bearer valide et un principal présent dans `COMMAND_CENTER_DASHBOARD_IDS_JSON`, lui-même obligatoirement défini dans `COMMAND_CENTER_API_TOKENS_JSON`.

Configuration serveur fictive :

```bash
COMMAND_CENTER_API_TOKENS_JSON='{"human-supervisor":"<sha256-64-hex>","agent-worker":"<sha256-64-hex>"}'
COMMAND_CENTER_DASHBOARD_IDS_JSON='["human-supervisor"]'
COMMAND_CENTER_DB_PATH=data/command_center.sqlite3
```

Démarrage WSGI :

```bash
gunicorn --bind 127.0.0.1:8092 'command_center.dashboard_api:create_app_from_environment()'
```

Ou service Docker facultatif :

```bash
docker compose --profile dashboard-api up -d --build command-center-dashboard-api
docker compose logs -f command-center-dashboard-api
```

Le service est limité à `127.0.0.1:8092`, partage le volume SQLite et doit rester derrière un proxy HTTPS et une limitation de débit si un accès distant est ajouté. La réponse est une photographie de l'état stocké, pas un flux temps réel.

Documentation du tableau de bord web, de sa configuration et de son démarrage : [`DASHBOARD.md`](DASHBOARD.md).

## Consultation coordonnée des agents

Le Directeur API propose `POST /v1/agents/consult` pour interroger plusieurs rôles spécialisés dans une même requête. Le plan complet est validé avant tout appel, les rôles sont uniques et le nombre d'affectations est limité à six. Les agents répondent séquentiellement via le fournisseur configuré. Cette consultation ne crée pas de mission, ne modifie pas la file, ne demande pas d'approbation et n'exécute aucune action externe. Voir [`DIRECTOR_API.md`](DIRECTOR_API.md) et [`openapi/director-api.yaml`](openapi/director-api.yaml).

## API de réponse WhatsApp avec approbation explicite

Le worker de réception/génération ne possède aucun chemin d'envoi. Le service
`whatsapp_reply_api.py` est séparé et disponible dans le profil Docker
`whatsapp-replies`, sur le port loopback 8093. Il exige les empreintes des
jetons Bearer dans `COMMAND_CENTER_API_TOKENS_JSON`, les principaux autorisés
dans `COMMAND_CENTER_APPROVER_IDS_JSON`, le destinataire propriétaire fixe dans
`WHATSAPP_ALLOWED_SENDER` et les identifiants Cloud API Meta.

Interface web : ouvrir `/` sur le service `whatsapp-stack`, saisir un jeton approbateur et traiter les brouillons depuis le navigateur. Le jeton reste en mémoire et l'interface sépare l'approbation du bouton d'envoi.

Routes :
- `GET /v1/whatsapp/inbox/processed` : afficher les brouillons générés pour le numéro propriétaire.
- `POST /v1/whatsapp/replies` : enregistrer un brouillon ; le destinataire est
  fixé côté serveur et ne peut pas être choisi par le client.
- `POST /v1/whatsapp/replies/from-inbox/{message_id}` : transformer le brouillon
  d'un message entrant déjà traité en demande d'approbation, sans envoyer.
- `GET /v1/whatsapp/replies/pending` : consulter les brouillons en attente
  (approbateurs uniquement).
- `GET /v1/whatsapp/replies/approved` : consulter les réponses approuvées
  qui attendent encore le clic d'envoi.
- `POST /v1/whatsapp/replies/{reply_id}/decision` : approuver ou refuser
  explicitement le texte exact.
- `POST /v1/whatsapp/replies/{reply_id}/dispatch` : envoyer un brouillon
  approuvé une seule fois.
- `GET /v1/whatsapp/replies/{reply_id}` : consulter le détail (approbateurs
  uniquement).

Démarrage après configuration des secrets sur l'hôte :

```bash
docker compose --profile whatsapp-stack up -d --build
```

Le service reste lié à `127.0.0.1:8093`. Tout accès distant doit passer par
un proxy HTTPS, une limitation de débit et une politique de secrets adaptée.
L'API n'intègre pas encore de limitation de débit applicative : le tunnel
temporaire ne doit être utilisé que pendant des tests supervisés, puis arrêté.
Avant toute exposition permanente, protéger l'interface et l'API en amont tout
en laissant le webhook Meta accessible et protégé par sa signature. Ne pas
considérer ce montage comme prêt pour une exploitation publique 24 h/24.
L'envoi n'est jamais automatique : il faut une requête authentifiée distincte
après l'approbation. Un résultat réseau ambigu passe en état `uncertain` et ne
peut pas être renvoyé automatiquement.

Guide de lancement Windows, scripts de démarrage/arrêt et génération du jeton propriétaire : [`WHATSAPP_WINDOWS_SETUP.md`](WHATSAPP_WINDOWS_SETUP.md). Détails : [`WHATSAPP_REPLY_SECURITY.md`](WHATSAPP_REPLY_SECURITY.md).
