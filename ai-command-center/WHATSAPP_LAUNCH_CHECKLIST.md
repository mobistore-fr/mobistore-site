# Mise en service de Directeur IA sur WhatsApp

## Objectif

Permettre au propriétaire d'écrire depuis son WhatsApp personnel à un numéro dédié à Directeur IA, puis de recevoir une réponse générée par le rôle `director`. Le numéro personnel n'est pas transformé en compte Business et reste le numéro autorisé côté expéditeur.

## État vérifié dans le dépôt

- Réception : le webhook valide le challenge Meta et la signature, filtre l'expéditeur autorisé et enregistre les messages dans SQLite avec déduplication.
- Génération : le worker réclame les messages et demande une réponse au rôle Directeur via le fournisseur configuré.
- Sortie : une API WhatsApp distincte, authentifiée, est raccordée au service d'approbation ; elle n'envoie qu'après une décision explicite et une requête de dispatch distincte.
- Sécurité : le worker reste strictement en mode brouillon. Le destinataire est imposé côté serveur ; les envois ambigus sont marqués `uncertain` et ne sont jamais relancés automatiquement.
- Modèle : Ollama est pris en charge. Pour cette option, un ordinateur Windows avec Ollama doit être allumé et joignable par le serveur/worker. Le téléphone iPhone sert à converser, pas à héberger le modèle.
- Infrastructure : aucun compte Meta, numéro dédié, secret, URL HTTPS publique ni hébergement permanent n'est provisionné par le dépôt.

## Pré-requis externes incompressibles

1. Un compte Meta Business/Developer configuré et une application avec WhatsApp Cloud API activée.
2. Un numéro dédié enregistré pour l'assistant, distinct du numéro personnel utilisé pour écrire.
3. Les identifiants Meta conservés dans le gestionnaire de secrets de l'hébergeur : access token, phone number ID, app secret et verify token.
4. Une URL HTTPS publique stable pour le webhook.
5. Un hôte d'exécution qui garde le webhook et le worker actifs, avec un stockage SQLite persistant partagé.
6. Un fournisseur de modèle joignable. Option sans facturation par requête : Ollama sur le PC Windows, qui doit rester allumé et connecté. Toute API de modèle payante est exclue de la configuration par défaut.

## Variables nécessaires

Webhook :
- `WHATSAPP_VERIFY_TOKEN`
- `WHATSAPP_APP_SECRET`
- `WHATSAPP_ALLOWED_SENDER` : numéro personnel autorisé, format international sans `+`.
- `WHATSAPP_INBOX_DATABASE`

Envoi sortant (API séparée) :
- `WHATSAPP_ACCESS_TOKEN`
- `WHATSAPP_PHONE_NUMBER_ID`
- `WHATSAPP_GRAPH_API_VERSION`
- `COMMAND_CENTER_API_TOKENS_JSON`
- `COMMAND_CENTER_APPROVER_IDS_JSON`

Modèle :
- `COMMAND_CENTER_MODEL_PROVIDER=ollama`
- `OLLAMA_BASE_URL`
- `OLLAMA_MODEL`

Aucun secret ne doit être ajouté au dépôt, à une capture d'écran, à un message WhatsApp ou au frontend.

## Ordre de mise en service

1. Vérifier le matériel Windows et démarrer Ollama avec un modèle compatible.
2. Créer/configurer l'application Meta et enregistrer le numéro dédié.
3. Choisir un hébergeur et vérifier ses limites, sa persistance, son coût et sa capacité à joindre Ollama. Ne pas considérer une offre gratuite comme une garantie de service 24 h/24.
4. Déployer le webhook derrière HTTPS et configurer l'URL de callback dans Meta.
5. Configurer les secrets uniquement sur l'hôte.
6. Tester la réception avec le numéro personnel autorisé et vérifier la déduplication.
7. Tester la génération et lire le brouillon enregistré.
8. Démarrer le profil unifié `whatsapp-stack`, exposer le proxy Caddy via un tunnel HTTPS, configurer les jetons Bearer et vérifier les rôles approbateurs.
9. Vérifier les règles Meta en vigueur, la fenêtre de service client, les éventuels modèles de message requis, les coûts et les mécanismes anti-boucle/anti-duplication.
10. Ne jamais activer d'envoi automatique depuis le worker ; chaque envoi doit être déclenché séparément après approbation explicite du contenu et du destinataire.

## Critères d'acceptation

- Un message provenant du numéro autorisé est reçu une seule fois.
- Un message provenant d'un autre numéro est rejeté.
- Le texte entrant est traité comme donnée non fiable et ne peut pas remplacer les règles du Directeur.
- Une panne du modèle laisse une erreur générique sans exposer de secret.
- Aucun achat, paiement, publication, suppression, engagement contractuel ou autre action sensible n'est exécuté par une conversation WhatsApp.
- Les secrets ne sont jamais journalisés.
- Le propriétaire peut arrêter le worker et révoquer les identifiants Meta.
- Le coût total est connu avant l'activation réelle.

## Blocage actuel

Le dépôt contient les composants logiciels de réception, de génération de brouillons, une interface web d'approbation et l'API authentifiée d'envoi explicite. Des scripts Windows automatisent le démarrage et l'arrêt locaux. Aucun déploiement n'est effectué et aucun secret Meta, compte Meta, numéro dédié, URL HTTPS publique ou hébergement permanent n'est provisionné. La connexion réelle reste bloquée par ces prérequis externes. Le code seul ne crée pas de numéro WhatsApp, de compte Meta, de serveur public HTTPS ni de disponibilité 24 h/24. Aucun déploiement ni message réel n'est effectué par cette checklist.
