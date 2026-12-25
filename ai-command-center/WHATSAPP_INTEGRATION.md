# Intégration WhatsApp — Directeur IA

## Objectif

Permettre au propriétaire autorisé d'envoyer des messages au Directeur IA depuis WhatsApp. Le service doit recevoir les messages via WhatsApp Business Platform (Cloud API), les authentifier, les placer dans la file durable du centre de commande, puis renvoyer les statuts et réponses via l'API Graph.

Cette intégration n'est pas encore activée. Ce document prépare le raccordement sans créer de compte Meta, sans utiliser de jeton et sans envoyer de message.

## État constaté dans le dépôt

- Le moteur Python existe sous `src/command_center/`.
- Le coordinateur sait enregistrer et traiter une file SQLite.
- Les rôles spécialisés et le contrat de passerelle IA existent.
- Le moteur d'exécution n'autorise actuellement qu'un handler local sûr (`prepare_report`). Les actions inconnues et sensibles sont refusées.
- Aucun serveur HTTP public, webhook WhatsApp, adaptateur d'envoi WhatsApp ou hébergement permanent n'est encore configuré.
- Le dépôt ne contient pas les identifiants Meta ou OpenAI, ce qui est volontaire.

## Architecture cible

1. **WhatsApp Cloud API** reçoit le message.
2. **Webhook HTTPS** valide le challenge Meta lors de l'abonnement et vérifie la signature HMAC-SHA256 des notifications POST avec le secret de l'application.
3. **Filtre d'expéditeur** n'accepte que les numéros explicitement autorisés. Les autres expéditeurs ne peuvent pas lancer de mission.
4. **Déduplication** à partir de l'identifiant du message WhatsApp pour éviter un double traitement lors des nouvelles tentatives de webhook.
5. **File SQLite** conserve la demande avant toute exécution.
6. **Directeur IA** analyse la demande, prépare un plan et délègue aux rôles spécialisés via `AgentRuntime` / `ModelGateway`.
7. **Moteur de politique** contrôle les actions proposées. Les opérations sensibles restent en attente d'une approbation explicite.
8. **Réponse WhatsApp** confirme la réception, communique l'avancement et transmet le résultat final.

## Paramètres Meta nécessaires

À configurer dans l'application Meta, dans le produit WhatsApp :

- `WHATSAPP_VERIFY_TOKEN` : chaîne aléatoire définie pour le challenge du webhook.
- `WHATSAPP_APP_SECRET` : secret de l'application utilisé pour vérifier la signature des notifications.
- `WHATSAPP_ACCESS_TOKEN` : jeton d'accès conservé côté serveur uniquement.
- `WHATSAPP_PHONE_NUMBER_ID` : identifiant du numéro WhatsApp Business de test ou de production.
- `WHATSAPP_ALLOWED_SENDER` : numéro autorisé au format international, sans espaces.
- `WHATSAPP_GRAPH_API_VERSION` : version Graph API validée au moment du déploiement.
- `WHATSAPP_WEBHOOK_URL` : URL HTTPS publique du webhook.

Les valeurs réelles ne doivent jamais être ajoutées au dépôt, à un ticket, à une capture d'écran publique ou à une conversation. Les stocker dans les variables d'environnement / secrets du service d'hébergement. Ne pas confondre le jeton de test temporaire Meta et un jeton de production durable.

## Sécurité et comportement requis

- HTTPS obligatoire ; refuser les requêtes non authentifiées.
- Vérifier la signature brute du corps POST avant de parser le JSON.
- Vérifier le jeton de challenge GET sans le journaliser.
- Autoriser uniquement le numéro propriétaire configuré.
- Ignorer les événements de statut et les types de message non pris en charge sans créer de mission.
- Dédupliquer les identifiants de message.
- Limiter la taille du corps et les délais réseau.
- Ne jamais exécuter une mission sensible sur simple réception d'un message.
- Demander une confirmation explicite pour achats, paiements, publications, envois externes, suppressions, changements d'accès et engagements contractuels.
- Ne jamais exposer les jetons ou le contenu sensible dans les journaux.
- Prévoir une commande d'arrêt et un mécanisme de reprise des missions après redémarrage.

## Séquence de mise en service

### Phase A — Compte Meta et numéro de test
1. Créer l'application Meta de type Business.
2. Ajouter le produit WhatsApp.
3. Utiliser le numéro de test fourni par Meta.
4. Ajouter le numéro personnel du propriétaire comme destinataire de test.
5. Conserver les identifiants nécessaires dans un gestionnaire de secrets, jamais dans Git.

### Phase B — Webhook de développement
1. Déployer un endpoint HTTPS de test.
2. Configurer l'URL de callback et le jeton de vérification.
3. S'abonner aux notifications de messages.
4. Vérifier la signature de chaque notification POST.
5. Tester réception, déduplication et rejet d'un expéditeur non autorisé.

### Phase C — Liaison au centre de commande
1. Convertir chaque message autorisé en demande enregistrée.
2. Accuser réception uniquement après persistance durable.
3. Faire analyser la demande par le Directeur IA.
4. Exécuter uniquement les tâches prises en charge par les handlers autorisés.
5. Envoyer le résultat ou le blocage à l'expéditeur autorisé.

### Phase D — Production
1. Choisir un hébergement HTTPS maintenu en fonctionnement.
2. Configurer les secrets côté hébergeur.
3. Vérifier les conditions Meta applicables au compte et au numéro.
4. Configurer la surveillance, les limites, la rétention et les coûts.
5. Ne passer au numéro réel qu'après les tests de sécurité et de bout en bout.

## Conditions de validation

La première version ne sera déclarée opérationnelle qu'après preuve de ces tests :

- Challenge webhook accepté.
- Notification signée valide acceptée.
- Signature invalide rejetée.
- Expéditeur non autorisé rejeté.
- Message dupliqué traité une seule fois.
- Mission enregistrée durablement avant l'accusé de réception.
- Réponse envoyée avec succès via Cloud API.
- Action sensible bloquée sans approbation.
- Redémarrage du worker sans perte de mission.

## Coûts et limites

Le code d'intégration peut être préparé sans frais, mais l'API WhatsApp, les exigences Meta, l'hébergement permanent et les appels à un fournisseur de modèle peuvent entraîner des coûts ou des conditions de compte. Ne pas promettre un service permanent et entièrement gratuit avant d'avoir vérifié les tarifs et les limites applicables au compte.

## Prochain blocage externe

La création et les validations de l'application Meta doivent être effectuées dans le compte du propriétaire. L'agent peut préparer le code et les contrôles, mais ne peut pas accepter les conditions Meta ni obtenir des autorisations de compte à la place du propriétaire.
