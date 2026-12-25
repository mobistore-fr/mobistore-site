# Isolation et sécurité des conversations

## État actuel

La mémoire SQLite possède maintenant un `owner_id` par message. L'API peut associer plusieurs bearer tokens distincts à des `principal_id` configurés côté serveur. Le principal est déduit du token validé, jamais du JSON client. Chaque lecture, insertion et suppression interne est scoppée par propriétaire et session. Les anciennes lignes SQLite sont migrées vers `local-owner`.

**Ne pas exposer cette API comme service multi-utilisateur** et ne jamais placer le jeton Bearer maître dans un navigateur, une application mobile distribuée ou un dépôt public.

## Limites restantes avant ouverture publique

1. **Comptes et cycle de vie** : les bearer tokens statiques par principal fournissent une séparation technique, mais ne remplacent pas un vrai système de comptes. Ajouter provisionnement, rotation, révocation, expiration et récupération sécurisée des accès.
2. **Authentification utilisateur** : pour un service public, préférer une passerelle serveur ou un fournisseur d'identité avec sessions utilisateur vérifiées.
3. **Stockage** : réalisé — colonne `owner_id`, index `(owner_id, session_id, id)` et migration additive des anciennes données vers `local-owner`.
4. **Création de session** : le client peut fournir un UUID, mais l'accès est toujours limité au principal authentifié; une session étrangère apparaît vide et ne peut pas être lue ou supprimée. Prévoir ultérieurement une création de session côté serveur.
5. **Suppression** : la suppression reste une méthode interne SQLite scoppée par propriétaire; aucune route HTTP n'est exposée.
6. **Jetons** : réalisé partiellement — tokens Bearer uniques par principal via `COMMAND_CENTER_API_TOKENS_JSON`; seuls leurs digests SHA-256 sont conservés en mémoire par l'API. Rotation/révocation par remplacement ou retrait du digest dans la configuration puis redémarrage. Pas encore d'expiration automatique ni de console d'administration.
7. **Journalisation et confidentialité** : ne jamais journaliser les messages, clés ou jetons. Limiter les données conservées, définir une durée de rétention et documenter la procédure d'effacement avant mise en production.
8. **Tests obligatoires** : deux propriétaires ne peuvent ni lire, ni ajouter, ni supprimer les conversations de l'autre ; identifiant de session forgé refusé ; principal absent/refusé ; migration ancienne base ; concurrence et erreurs SQLite ; aucune fuite de contenu dans les réponses d'erreur.

## Ordre d'implémentation

- Étape A : choisir le mécanisme d'identité et la passerelle d'authentification (décision d'architecture requise).
- Étape B : migration additive SQLite et méthodes de stockage systématiquement scoppées par propriétaire.
- Étape C : injecter le principal vérifié dans l'API et appliquer les contrôles d'accès sur chaque route.
- Étape D : ajouter les tests d'isolation négatifs et la documentation de déploiement.
- Étape E : audit de sécurité et validation avant toute ouverture réseau multi-utilisateur.

## Garde-fous

La séparation par propriétaire est implémentée pour les conversations API, mais les tokens statiques ne constituent pas une authentification complète des utilisateurs. Garder l'API privée jusqu'à l'ajout du cycle de vie des comptes/tokens, à l'audit et à la validation complète. Aucun déploiement n'est autorisé par cette modification.
