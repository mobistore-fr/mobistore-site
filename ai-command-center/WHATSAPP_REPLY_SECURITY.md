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
- Le mode envoi doit rester désactivé par défaut et ne doit pas être activé
  par une variable d'environnement seule.
- Les secrets Meta restent uniquement dans l'environnement serveur.

## État actuel et limite

Le dépôt contient désormais `whatsapp_reply_approvals.py`, un service distinct
qui lie l'approbation au destinataire et au texte exact, réserve atomiquement
l'envoi et classe les erreurs réseau ambiguës en `uncertain` afin d'interdire
un nouvel envoi automatique. Des tests avec expéditeur simulé couvrent
l'approbation explicite, le refus, les identités non autorisées, les doubles
envois et les erreurs ambiguës.

Ce service n'est pas encore raccordé à une interface authentifiée ni au worker
WhatsApp. Il n'est donc pas activé et aucun message réel n'est prêt à être
envoyé automatiquement. Le service d'approbation générique des missions reste
inchangé et ne permet toujours pas l'exécution.

Cette séparation est intentionnelle : il faut construire et tester un workflow
d'approbation propre aux réponses WhatsApp plutôt que de détourner l'approbation
générique des missions.

## Validation

Les tests de sécurité doivent vérifier au minimum qu'une approbation générique
ne déclenche jamais le client réseau, qu'un brouillon modifié ne peut pas être
envoyé avec une ancienne approbation, qu'un destinataire différent est rejeté,
et qu'un envoi ambigu n'est jamais réessayé automatiquement.
