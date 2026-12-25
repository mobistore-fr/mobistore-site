# AI Command Center

Espace de travail isolé pour le système d'agents IA.

## Objectif
Construire progressivement un centre de commande cloud, avec exécution planifiée, journalisation, contrôles et intégrations.

## Principes
- Ne pas modifier le site Mobistore existant.
- Aucun secret, jeton ou clé API dans le dépôt.
- Configuration par variables d'environnement / secrets de plateforme.
- Actions externes sensibles soumises à validation.
- Chaque automatisation doit être testable, journalisée et réversible lorsque possible.

## Architecture initiale
- `orchestrator/` : orchestration des missions.
- `agents/` : modules spécialisés.
- `integrations/` : connecteurs externes.
- `automation/` : tâches planifiées et workflows cloud.
- `docs/` : architecture, décisions et procédures.
- `tests/` : tests automatisés.

## État
Socle documentaire initial. Aucun déploiement ni aucune action externe n'est activé.
