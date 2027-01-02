# Sécurité du circuit de réponse WhatsApp

## Décision d'architecture

Le worker WhatsApp reste strictement en mode brouillon. Il ne doit jamais appeler
`WhatsAppCloudSender.send_text()`, même si un message est marqué `processed`.

Une décision d'approbation enregistrée par `ApprovalService` ne constitue pas
une autorisation d'exécution : `execution_permitted()` retourne explicitement
`False`. L'API d'approbation indique également `execution: not_executed`.
Il serait donc incorrect de raccorder directement un statut `approved` à un
envoi réseau.

## Circuit cible

1. Réception du message entrant et déduplication par identifiant Meta.
2. Génération et conservation d'un brouillon par le rôle Directeur.
3. Présentation du brouillon complet à l'utilisateur authentifié.
4. Approbation explicite liée à l'identifiant du brouillon, au destinataire,
   au contenu exact (empreinte SHA-256), à l'approbateur et à une expiration.
5. Envoi uniquement par une action distincte, authentifiée et explicitement
   déclenchée par l'utilisateur.
6. Conservation du résultat Meta et de l'identifiant de message sortant.

## Garanties requises avant le premier envoi

- L'approbation doit être liée au texte et au destinataire exacts ; toute
  modification du brouillon invalide l'approbation.
- L'approbateur doit être une identité de confiance authentifiée, différente
  du demandeur si le modèle de séparation des tâches l'exige.
- Un enregistrement doit être atomiquement réservé avant l'appel réseau afin
  d'empêcher deux workers d'envoyer simultanément le même brouillon.
- Les états ambigus (arrêt du processus après acceptation Meta mais avant
  écriture locale) doivent passer en réconciliation manuelle, jamais en
  renvoi automatique : l'API distante peut avoir accepté le message.
- Le worker de génération ne doit pas posséder de chemin d'envoi automatique.
- Le mode envoi n'est accessible que par une route API authentifiée, distincte
  de la génération ; aucun paramètre d'environnement ne déclenche un envoi.
- Les secrets Meta restent uniquement dans l'environnement serveur.

## État actuel et limite

Le dépôt contient désormais `whatsapp_reply_approvals.py`, un service distinct
qui lie l'approbation au destinataire et au texte exact, réserve atomiquement
l'envoi et classe les erreurs réseau ambiguës en `uncertain` afin d'interdire
un nouvel envoi automatique. Des tests avec expéditeur simulé couvrent
l'approbation explicite, le refus, les identités non autorisées, les doubles
envois et les erreurs ambiguës.

Le service est maintenant raccordé à une API WSGI distincte,
`whatsapp_reply_api.py`, protégée par les empreintes de jetons Bearer et une
liste serveur d'approbateurs. Le destinataire est imposé par
`WHATSAPP_ALLOWED_SENDER` ; le client ne peut pas en choisir un autre.
L'API expose la création du brouillon, la liste des brouillons en attente, la
décision explicite, puis une route d'envoi distincte. Le worker de génération
reste strictement incapable d'envoyer.

Le profil Docker `whatsapp-replies` expose le service uniquement sur
`127.0.0.1:8093` et sert une interface web de revue. Le jeton est gardé en
mémoire côté page ; les actions d'approbation et d'envoi sont des clics séparés.
Le service n'est pas activé par défaut. Les tests utilisent un expéditeur
simulé et ne transmettent aucun message réel. La configuration Meta
et l'hébergement public HTTPS restent à réaliser.

## Validation

Les tests de sécurité couvrent l'authentification, la restriction des routes
aux approbateurs, l'impossibilité de choisir un destinataire depuis le client,
l'approbation avant envoi, le caractère unique de l'envoi et le blocage des
renvois après un résultat réseau ambigu.
