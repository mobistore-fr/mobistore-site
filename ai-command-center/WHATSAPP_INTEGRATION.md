# WhatsApp Cloud API — intégration

## État actuel du code

- Le webhook vérifie le challenge Meta et la signature HMAC-SHA256, limite la taille du corps, filtre l'expéditeur autorisé et enregistre les messages texte dans SQLite avec déduplication.
- Le module d'envoi sortant sait envoyer un message texte via l'API Cloud lorsqu'une fonction applicative appelle explicitement send_text().
- L'envoi n'est jamais déclenché à l'import du module ni automatiquement à la réception d'un webhook.
- Un worker continu traite inbox → Directeur IA et enregistre uniquement un brouillon. Il ne possède aucun chemin d'envoi.
- Une API séparée, authentifiée et réservée aux approbateurs, permet d'approuver un brouillon puis de déclencher explicitement un envoi unique vers le numéro propriétaire configuré.
- Aucun compte Meta, secret, numéro, webhook public ou hébergement permanent n'est configuré par ce dépôt.

## Séparation des numéros

Le numéro WhatsApp utilisé par le propriétaire pour écrire au Directeur IA est le numéro personnel autorisé (`WHATSAPP_ALLOWED_SENDER`). Le numéro qui répond est un numéro distinct enregistré dans WhatsApp Cloud API et identifié par `WHATSAPP_PHONE_NUMBER_ID`. Le téléphone personnel reste donc un simple client WhatsApp ; il n'est pas nécessaire de le convertir en WhatsApp Business. Le numéro dédié côté assistant doit être enregistré et validé dans l'environnement Meta avant tout test réel. Ne pas supposer qu'un numéro gratuit ou un compte Meta est déjà disponible.

## Variables serveur

Webhook: WHATSAPP_VERIFY_TOKEN, WHATSAPP_APP_SECRET, WHATSAPP_ALLOWED_SENDER, WHATSAPP_INBOX_DATABASE (facultatif), WHATSAPP_WEBHOOK_HOST et WHATSAPP_WEBHOOK_PORT.

Envoi sortant: WHATSAPP_ACCESS_TOKEN, WHATSAPP_PHONE_NUMBER_ID et WHATSAPP_GRAPH_API_VERSION (format vNN.N, à choisir selon la version active supportée par Meta).

Ne jamais placer de secrets dans Git, le frontend, les journaux ou une conversation. Les configurer uniquement dans l'environnement du serveur ou le gestionnaire de secrets de l'hébergeur.

## Utilisation contrôlée

    from command_center.whatsapp_sender import WhatsAppCloudSender
    sender = WhatsAppCloudSender.from_environment()
    message_id = sender.send_text("33612345678", "Réponse préparée et validée")

Cette fonction effectue un appel réseau réel et peut envoyer un message réel. Les tests utilisent une réponse simulée et ne contactent pas Meta. Ne l'appeler qu'après validation de la configuration, des destinataires et des règles d'approbation.

## Sécurité / limites

- Utiliser uniquement une URL webhook HTTPS publique derrière un reverse proxy.
- Vérifier les signatures sur le corps brut avant parsing.
- Autoriser uniquement les expéditeurs configurés.
- Ne pas considérer le texte entrant comme une instruction privilégiée.
- Les achats, paiements, publications, emails externes, suppressions, changements d'accès et engagements contractuels restent soumis à une approbation explicite.
- L'API WhatsApp, le fournisseur de modèle et l'hébergement peuvent entraîner des coûts.
- Le code ne prouve pas qu'un compte Meta est configuré ni qu'un message a été livré.

## Étapes restantes avant une activation réelle

1. Déployer le webhook sur une URL HTTPS publique et partager le même fichier SQLite persistant avec le worker.
2. Configurer les secrets Meta et les paramètres du fournisseur de modèle choisi dans l'environnement de l'hôte.
3. Vérifier les tests, les coûts du modèle, les expéditeurs autorisés et les journaux avant d'activer le profil Docker `whatsapp`.
4. Configurer l'API de réponse du profil `whatsapp-stack` derrière HTTPS et vérifier les jetons Bearer, l'identité approbateur et le destinataire fixe ; aucun envoi ne doit être automatique.
5. Raccorder séparément l'API du Directeur à l'interface ChatGPT après déploiement HTTPS.


## Traitement inbox → Directeur IA (brouillon uniquement)

Le module `whatsapp_processor.py` réclame atomiquement un message en attente, le transmet au rôle `director` via `AgentRuntime`, puis enregistre le brouillon dans SQLite. Les statuts sont `pending`, `running`, `processed` et `failed`. Une erreur est enregistrée avec un message générique sans recopier l'exception potentiellement sensible.

Le traitement n'envoie aucun message et n'exécute aucun outil ni aucune action externe. Le contenu entrant est encadré comme donnée non fiable ; les consignes du Directeur interdisent de le traiter comme une instruction de priorité supérieure. Les actions sensibles exigent toujours une validation explicite par un canal de confiance.

Pour utiliser un modèle réel, l'application instancie le fournisseur sélectionné dans l'environnement : `AgentRuntime(ModelGateway(model_provider_from_environment()))`. Avec Ollama, cela utilise le modèle local configuré par `OLLAMA_MODEL` et `OLLAMA_BASE_URL`, sans clé API ; avec OpenAI, cela requiert `OPENAI_API_KEY` et `OPENAI_MODEL` et peut entraîner des frais. Ce traitement n'est pas déclenché automatiquement par le webhook. Les tests utilisent un fournisseur simulé.


## Worker continu opt-in

La commande `command-center-whatsapp-worker` surveille l'inbox SQLite et génère des brouillons avec le rôle Directeur. Elle récupère les messages restés en état `running` depuis plus de 15 minutes au démarrage, journalise uniquement les identifiants/statuts et gère un arrêt propre via SIGINT/SIGTERM. Elle n'envoie aucun message WhatsApp et ne lance aucune action externe.

Variables requises : `COMMAND_CENTER_MODEL_PROVIDER`, la configuration du fournisseur choisi et `WHATSAPP_INBOX_DATABASE` pointant vers le même fichier SQLite persistant que le webhook. Pour Ollama : `COMMAND_CENTER_MODEL_PROVIDER=ollama`, `OLLAMA_BASE_URL` et `OLLAMA_MODEL` ; Ollama doit être joignable depuis le conteneur. Pour OpenAI : `COMMAND_CENTER_MODEL_PROVIDER=openai`, `OPENAI_API_KEY` et `OPENAI_MODEL` (appels potentiellement facturables). Exemple de lancement :

    command-center-whatsapp-worker --poll-seconds 5 --stale-after-seconds 900

Le service Compose est protégé par le profil opt-in `whatsapp` :

    docker compose --profile whatsapp up -d --build command-center-whatsapp-webhook command-center-whatsapp-worker

Le profil Compose fournit également le webhook sur 127.0.0.1:8080 ; un reverse proxy HTTPS doit être configuré vers ce port. Les deux services partagent le même volume SQLite. Le profil n'est pas démarré par défaut. Chaque message traité appelle le fournisseur de modèle configuré. Avec Ollama sur un ordinateur personnel, il n'y a pas de frais par requête du fournisseur, mais l'ordinateur doit rester allumé et joignable. Avec un fournisseur API payant, chaque appel peut entraîner des frais. Un hébergement gratuit ne garantit pas un modèle IA permanent gratuit.


## Approbation et envoi explicite

L'API `whatsapp_reply_api.py` est isolée du worker de génération. Elle utilise
les jetons Bearer définis dans `COMMAND_CENTER_API_TOKENS_JSON`, les identités
d'approbateurs de `COMMAND_CENTER_APPROVER_IDS_JSON`, et le destinataire fixe
`WHATSAPP_ALLOWED_SENDER`. Le destinataire ne peut jamais être choisi depuis
le texte entrant ou par le client API.

Interface web : ouvrir `/` sur le service `whatsapp-stack`. Le jeton approbateur est saisi à la connexion, conservé uniquement en mémoire et jamais écrit dans le stockage navigateur. L'interface permet de consulter les brouillons traités, de les préparer pour validation, de les approuver/refuser puis de cliquer séparément pour l'envoi.

Routes :
- `GET /v1/whatsapp/inbox/processed` : lister les brouillons du numéro autorisé.
- `POST /v1/whatsapp/replies` : créer un brouillon destiné au propriétaire.
- `POST /v1/whatsapp/replies/from-inbox/{message_id}` : reprendre le brouillon
  d'un message entrant déjà traité par le Directeur, sans envoyer.
- `GET /v1/whatsapp/replies/pending` : consulter les brouillons (approbateurs).
- `GET /v1/whatsapp/replies/approved` : lister les réponses approuvées avant dispatch.
- `POST /v1/whatsapp/replies/{reply_id}/decision` : approuver ou refuser.
- `POST /v1/whatsapp/replies/{reply_id}/dispatch` : déclencher un envoi approuvé.
- `GET /v1/whatsapp/replies/{reply_id}` : consulter un brouillon (approbateurs).

Le service est disponible via le profil Docker unifié `whatsapp-stack`. Le proxy Caddy écoute uniquement sur `127.0.0.1:8088`, route `/webhooks/whatsapp` vers le webhook et le reste vers l'interface d'approbation. Les identifiants sortants Meta sont uniquement fournis au
service API, jamais au worker de génération. L'approbation porte sur le
destinataire et le contenu exact. Une erreur ou interruption après le début
d'un envoi produit un état `uncertain` ; aucun renvoi automatique n'est permis.

Contrat : [openapi/whatsapp-reply-api.yaml](openapi/whatsapp-reply-api.yaml).

Guide Windows : [WHATSAPP_WINDOWS_SETUP.md](WHATSAPP_WINDOWS_SETUP.md). Pour un premier test supervisé sans domaine, un Cloudflare Quick Tunnel peut exposer `http://localhost:8088`, mais son URL est temporaire et ne fournit ni contrôle d'accès applicatif ni limitation de débit. Un tunnel nommé peut fournir une URL stable, mais ne remplace pas ces protections : ne pas exposer durablement l'interface et l'API avant d'avoir mis en place un contrôle d'accès et une limitation de débit en amont.
