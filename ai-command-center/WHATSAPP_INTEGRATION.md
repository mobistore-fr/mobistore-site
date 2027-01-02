# WhatsApp Cloud API — intégration

## État actuel du code

- Le webhook vérifie le challenge Meta et la signature HMAC-SHA256, limite la taille du corps, filtre l'expéditeur autorisé et enregistre les messages texte dans SQLite avec déduplication.
- Le module d'envoi sortant sait envoyer un message texte via l'API Cloud lorsqu'une fonction applicative appelle explicitement send_text().
- L'envoi n'est jamais déclenché à l'import du module ni automatiquement à la réception d'un webhook.
- Un worker continu opt-in traite inbox → Directeur IA et enregistre un brouillon. Une réponse automatique est disponible séparément, désactivée par défaut (`WHATSAPP_AUTO_REPLY_ENABLED=false`) et limitée au numéro propriétaire autorisé.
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
2. Configurer les secrets Meta et OpenAI dans le gestionnaire de secrets de l'hébergeur.
3. Vérifier les tests, les coûts du modèle, les expéditeurs autorisés et les journaux avant d'activer le profil Docker `whatsapp`.
4. Garder l'envoi sortant désactivé tant qu'un circuit d'approbation explicite n'est pas défini.
5. Raccorder séparément l'API du Directeur à l'interface ChatGPT après déploiement HTTPS.


## Traitement inbox → Directeur IA (brouillon uniquement)

Le module `whatsapp_processor.py` réclame atomiquement un message en attente, le transmet au rôle `director` via `AgentRuntime`, puis enregistre le brouillon dans SQLite. Les statuts sont `pending`, `running`, `processed` et `failed`. Une erreur est enregistrée avec un message générique sans recopier l'exception potentiellement sensible.

Le traitement n'envoie aucun message et n'exécute aucun outil ni aucune action externe. Le contenu entrant est encadré comme donnée non fiable ; les consignes du Directeur interdisent de le traiter comme une instruction de priorité supérieure. Les actions sensibles exigent toujours une validation explicite par un canal de confiance.

Pour utiliser un modèle réel, l'application doit instancier explicitement `AgentRuntime(ModelGateway(OpenAIResponsesProvider()))`. Cela requiert `OPENAI_API_KEY` et `OPENAI_MODEL`, déclenche des appels API facturables selon le compte et le modèle, et n'est pas activé automatiquement par le webhook. Les tests utilisent un fournisseur simulé.


## Worker continu opt-in

La commande `command-center-whatsapp-worker` surveille l'inbox SQLite et génère des brouillons avec le rôle Directeur. Elle récupère les messages restés en état `running` depuis plus de 15 minutes au démarrage, journalise uniquement les identifiants/statuts et gère un arrêt propre via SIGINT/SIGTERM. Elle n'envoie aucun message WhatsApp et ne lance aucune action externe.

Variables requises : `COMMAND_CENTER_MODEL_PROVIDER`, la configuration du fournisseur choisi et `WHATSAPP_INBOX_DATABASE` pointant vers le même fichier SQLite persistant que le webhook. Pour Ollama : `COMMAND_CENTER_MODEL_PROVIDER=ollama`, `OLLAMA_BASE_URL` et `OLLAMA_MODEL` ; Ollama doit être joignable depuis le conteneur. Pour OpenAI : `COMMAND_CENTER_MODEL_PROVIDER=openai`, `OPENAI_API_KEY` et `OPENAI_MODEL` (appels potentiellement facturables). Exemple de lancement :

    command-center-whatsapp-worker --poll-seconds 5 --stale-after-seconds 900

Le service Compose est protégé par le profil opt-in `whatsapp` :

    docker compose --profile whatsapp up -d --build command-center-whatsapp-webhook command-center-whatsapp-worker

Le profil Compose fournit également le webhook sur 127.0.0.1:8080 ; un reverse proxy HTTPS doit être configuré vers ce port. Les deux services partagent le même volume SQLite. Le profil n'est pas démarré par défaut. Chaque message traité appelle le fournisseur de modèle configuré. Avec Ollama sur un ordinateur personnel, il n'y a pas de frais par requête du fournisseur, mais l'ordinateur doit rester allumé et joignable. Avec un fournisseur API payant, chaque appel peut entraîner des frais. Un hébergement gratuit ne garantit pas un modèle IA permanent gratuit.


## Réponse automatique au propriétaire (opt-in)

La réponse automatique est désactivée par défaut. Après avoir vérifié l'application Meta, le numéro assistant, les identifiants, la fenêtre de service WhatsApp et les coûts éventuels, l'administrateur peut définir `WHATSAPP_AUTO_REPLY_ENABLED=true` dans l'environnement du worker. Les identifiants d'envoi sont `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID` et `WHATSAPP_GRAPH_API_VERSION`.

Le worker envoie uniquement le brouillon généré au numéro `WHATSAPP_ALLOWED_SENDER`, défini côté serveur. Il ne lit jamais un destinataire à partir du texte entrant. Si l'envoi échoue, le brouillon reste disponible dans SQLite ; aucun secret, contenu privé ni détail d'exception n'est journalisé. Pour désactiver immédiatement l'envoi, remettre `WHATSAPP_AUTO_REPLY_ENABLED=false` et redémarrer le worker.

Ce mécanisme ne donne pas au Directeur le droit d'exécuter des achats, paiements, publications, suppressions ou autres actions sensibles. Ces opérations restent soumises à une approbation explicite distincte.
