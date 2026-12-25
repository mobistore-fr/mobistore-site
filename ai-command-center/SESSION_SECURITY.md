# Isolation et sécurité des conversations — conception cible

## État actuel

La mémoire SQLite est adaptée à un client de confiance unique. Le jeton Bearer actuel authentifie l'application, pas une personne distincte. Le champ `session_id` est un identifiant de conversation fourni par le client : il ne prouve ni l'identité ni la propriété de la session.

**Ne pas exposer cette API comme service multi-utilisateur** et ne jamais placer le jeton Bearer maître dans un navigateur, une application mobile distribuée ou un dépôt public.

## Modèle cible avant ouverture multi-utilisateur

1. **Authentification en amont** : chaque utilisateur doit être authentifié par un fournisseur d'identité ou par une passerelle serveur fiable. L'identité (`principal_id`) est extraite du contexte d'authentification vérifié, jamais du JSON envoyé par le client.
2. **Autorisation par propriétaire** : chaque conversation possède un `owner_id` immuable. Toutes les lectures, insertions et suppressions filtrent simultanément sur `owner_id` et `session_id`. Un UUID seul ne donne aucun droit d'accès.
3. **Stockage** : ajouter `owner_id` non nul à chaque message, indexer `(owner_id, session_id, id)`, et migrer les anciennes données vers un propriétaire local explicite. La migration doit être testée sur une copie et ne doit pas supprimer les conversations existantes.
4. **Création de session** : générer les identifiants côté serveur. Si un client fournit un identifiant, vérifier qu'il appartient au principal authentifié avant toute lecture ou écriture.
5. **Suppression** : exposer une route de suppression seulement après authentification et contrôle de propriété ; exiger une méthode HTTP non idempotente protégée contre les requêtes intersites si une session navigateur est utilisée. Ne jamais permettre la suppression par simple connaissance d'un UUID.
6. **Jetons** : ne pas partager le jeton d'administration entre utilisateurs. Préférer des jetons courts, révocables et à portée limitée ou une passerelle backend qui convertit l'identité utilisateur en principal interne.
7. **Journalisation et confidentialité** : ne jamais journaliser les messages, clés ou jetons. Limiter les données conservées, définir une durée de rétention et documenter la procédure d'effacement avant mise en production.
8. **Tests obligatoires** : deux propriétaires ne peuvent ni lire, ni ajouter, ni supprimer les conversations de l'autre ; identifiant de session forgé refusé ; principal absent/refusé ; migration ancienne base ; concurrence et erreurs SQLite ; aucune fuite de contenu dans les réponses d'erreur.

## Ordre d'implémentation

- Étape A : choisir le mécanisme d'identité et la passerelle d'authentification (décision d'architecture requise).
- Étape B : migration additive SQLite et méthodes de stockage systématiquement scoppées par propriétaire.
- Étape C : injecter le principal vérifié dans l'API et appliquer les contrôles d'accès sur chaque route.
- Étape D : ajouter les tests d'isolation négatifs et la documentation de déploiement.
- Étape E : audit de sécurité et validation avant toute ouverture réseau multi-utilisateur.

## Garde-fous

La version actuelle ne met pas encore en œuvre ce modèle. Cette note est une spécification, pas une preuve de conformité ni une autorisation de déploiement. Tant que les étapes A à E ne sont pas terminées, conserver un accès privé à un seul client de confiance.
