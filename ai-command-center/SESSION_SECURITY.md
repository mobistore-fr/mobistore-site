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

## Contrôles d'exploitation à appliquer avant exposition réseau

- **Limitation de débit obligatoire** : l'application WSGI ne possède pas de limiteur intégré. Le reverse proxy doit limiter les requêtes sur `/v1/director/message` par IP et, si possible, par identité authentifiée. Valeur de départ à ajuster après mesure : 10 requêtes/minute avec un petit burst, avec réponse `429` et en-tête `Retry-After`. Ne pas appliquer cette limite à `/health` de la même façon.
- **Taille et délais** : conserver les limites applicatives de 32 Ko par corps, 12 000 caractères par message, 20 messages d'historique et 12 000 caractères d'historique. Le fournisseur Python a un délai réseau configurable (60 secondes par défaut); le Worker Cloudflare utilise 20 secondes.
- **Confidentialité des journaux** : désactiver la journalisation des corps HTTP et des en-têtes Authorization au proxy, à l'APM et dans les outils de suivi. Les identifiants de requête peuvent être conservés, mais pas les prompts, réponses, clés ou tokens.
- **Rétention SQLite** : aucune purge automatique n'est implémentée. Avant production, fixer une durée de conservation, une procédure de sauvegarde chiffrée, une procédure d'effacement vérifiable et un contrôle d'accès au fichier SQLite et à ses sauvegardes.
- **Reprises et facturation** : aucun mécanisme d'idempotence HTTP n'est implémenté. Une répétition de requête après un délai d'attente ou une erreur de stockage peut provoquer un nouvel appel modèle facturable. Le client doit éviter les répétitions automatiques agressives; ajouter une clé d'idempotence persistante avant un usage à fort volume.
- **Worker Cloudflare** : le contrôle Bearer et les limites de corps/délai sont présents, mais aucune mémoire conversationnelle, aucun contrôle anti-abus applicatif ni action externe n'est disponible. Configurer une règle de limitation de débit côté Cloudflare si le produit et le plan le permettent; vérifier son fonctionnement avec des tests avant ouverture.

Ces mesures sont des exigences de déploiement, pas des protections toutes déjà actives. L'API et le Worker restent non déployés et doivent rester privés jusqu'à validation de ces contrôles.


## Permissions par rôle

Le contrôle des missions combine désormais deux vérifications : le niveau de risque de l'action et une liste blanche explicite des couples rôle/action. Une action inconnue ou non attribuée à un rôle reste refusée, même si un appelant transmet le booléen d'approbation. Pour une action sensible attribuée à un rôle, l'approbation explicite reste obligatoire. La validation d'une mission ne signifie jamais que l'action externe a été exécutée.

La liste des capacités est maintenue dans `src/command_center/policy.py`. Toute nouvelle capacité doit être ajoutée explicitement, avec des tests négatifs et positifs. Les rôles ne doivent pas recevoir de droits simplement parce qu'un nouveau handler est ajouté.


## Circuit d'approbation humaine — première version

Le module `ApprovalService` enregistre les demandes sensibles dans SQLite avec un identifiant UUID, le demandeur, l'agent, l'action, l'objectif, l'expiration et la décision. Les demandes expirent par défaut après 15 minutes (TTL configurable entre 30 secondes et 24 heures). Une décision est atomique : une demande déjà décidée ne peut pas être rejouée. Le demandeur ne peut pas approuver sa propre demande.

**Limite de sécurité volontaire :** une approbation enregistrée ne déclenche aucune mission. `execution_permitted()` retourne toujours `False` dans cette première version. Il n'existe pas encore d'interface de validation, d'identité humaine authentifiée, ni de route HTTP d'approbation. Avant de connecter un canal réel, l'identité de l'approbateur devra être injectée depuis une authentification fiable côté serveur, jamais depuis un champ libre envoyé par le client.


### Identités d'approbateurs de confiance

Le service d'approbation exige maintenant une liste blanche non vide d'identités d'approbateurs configurées côté serveur lors de son initialisation. Une identité absente de cette liste ne peut pas enregistrer de décision. Le contrôle de séparation des tâches reste actif : le demandeur ne peut pas approuver sa propre demande.

Cette liste blanche n'est pas, à elle seule, une authentification. Le futur point d'entrée HTTP doit dériver l'identité de l'approbateur du bearer token déjà vérifié par l'API, puis transmettre ce principal au service. Ne jamais accepter `approver_id` depuis le corps JSON comme preuve d'identité. Tant que ce branchement serveur n'est pas implémenté et testé, le service reste une brique interne et l'approbation ne peut autoriser aucune exécution.


## API d'approbation — frontière d'identité

L'API d'approbation est séparée de l'API conversationnelle. Elle authentifie chaque requête avec un jeton Bearer, dérive le principal côté serveur, puis transmet ce principal au service d'approbation. Le corps HTTP ne peut pas fournir `requester_id`, `approver_id` ou `owner_id`. La liste blanche des approbateurs est une configuration serveur et doit être un sous-ensemble des principaux authentifiés.

Les routes permettent de créer, lister, consulter et décider des demandes. Elles renvoient toujours `execution: not_executed`. Aucun endpoint ne transforme une approbation en exécution, et aucun worker n'est déclenché. Le service reste donc un registre de décisions, pas un moteur d'actions. Les services doivent rester derrière HTTPS, limitation de débit et journalisation sans secrets ni corps privés.


Les événements d'approbation sont protégés par des triggers SQLite qui refusent toute mise à jour ou suppression. Cette immutabilité applicative protège contre les modifications ordinaires via la base ; elle ne remplace pas des sauvegardes chiffrées, des contrôles d'accès au fichier SQLite et une conservation externe inviolable en environnement de production.
