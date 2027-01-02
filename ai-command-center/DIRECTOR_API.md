# API du Directeur IA — préparation d'une GPT Action

## État

Le module `command_center.director_api` expose un endpoint WSGI authentifié par Bearer token. Il reçoit un message, le transmet au rôle `director` via `AgentRuntime` et renvoie un brouillon. Il ne dispose d'aucun outil d'exécution externe, n'envoie pas de WhatsApp et ne réalise aucune action métier.

- Endpoint: `POST /v1/director/message`
- Contrôle: `Authorization: Bearer <COMMAND_CENTER_API_TOKEN>`
- Corps JSON: `{"message":"..." }`
- Limite: 32 Ko par requête et 12 000 caractères par message.
- Santé minimale: `GET /health` (sans détails de configuration).
- Spécification OpenAPI: `openapi/director-api.yaml`.

## Configuration serveur

Configurer côté serveur uniquement:
- `COMMAND_CENTER_API_TOKEN`: secret aléatoire d'au moins 32 caractères pour le propriétaire local historique (facultatif si la table multi-principaux est configurée).\n- `COMMAND_CENTER_API_TOKENS_JSON`: facultatif, objet JSON `principal_id: sha256_digest`, avec un digest SHA-256 hexadécimal minuscule de 64 caractères pour chaque token aléatoire (au moins 32 caractères d'entropie). L'API ne conserve que les digests et compare les empreintes en temps constant. Pour révoquer ou renouveler un token, retirer ou remplacer son digest dans la configuration serveur puis redémarrer le service. Les tokens bruts ne doivent jamais être stockés dans ce JSON, Git ou un frontend. Si les deux variables sont utilisées, le token historique correspond à `local-owner`.
- `COMMAND_CENTER_API_HOST=127.0.0.1`
- `COMMAND_CENTER_API_PORT=8090`
- `COMMAND_CENTER_MODEL_PROVIDER=ollama` pour utiliser un modèle local gratuit, avec `OLLAMA_BASE_URL` (par défaut `http://127.0.0.1:11434`) et `OLLAMA_MODEL` (par défaut `qwen2.5:3b`) ; Ollama doit être installé et démarré sur la machine.
- Ou `COMMAND_CENTER_MODEL_PROVIDER=openai` avec `OPENAI_API_KEY` et `OPENAI_MODEL` pour utiliser l'API payante.

Le service refuse de démarrer si aucun token API valide ou si le fournisseur choisi n'est pas correctement configuré. Ne jamais déposer ces secrets dans Git, le frontend, une capture publique ou une conversation.

Lancer après installation du paquet:

    command-center-director-api

Le serveur WSGI intégré est prévu pour le développement local uniquement. L'image Docker installe Gunicorn comme serveur WSGI de production. Le service Compose écoute uniquement sur 127.0.0.1:8090 côté hôte et doit rester derrière un reverse proxy HTTPS maintenu à jour. Configurer aussi une limite de débit au proxy. Ne jamais exposer directement le serveur de développement à Internet.

## Connexion à une interface ChatGPT

Le fichier OpenAPI est un contrat préparatoire pour une GPT Action. Avant configuration:
1. Déployer l'API sur un domaine public HTTPS.
2. Remplacer `https://YOUR_PUBLIC_DOMAIN` dans le fichier OpenAPI par le domaine réellement déployé.
3. Générer un token aléatoire fort et le placer dans les secrets du serveur.
4. Dans l'éditeur de GPT compatible avec Actions, importer le schéma OpenAPI et configurer l'authentification API Key / Bearer avec le même token.
5. Tester uniquement des demandes sans action externe.

Cette documentation ne crée pas le GPT, ne crée pas de conversation dédiée et ne configure aucun compte ChatGPT à la place du propriétaire. La disponibilité des GPTs personnalisés / Actions dépend du plan et de l'interface du compte. Sur le service Python local, la mémoire conversationnelle SQLite est activée par défaut via `COMMAND_CENTER_DB_PATH` (par défaut `data/command_center.sqlite3`). Pour activer une session, le client envoie un `session_id` UUID dans le JSON avec `message`; l'API renvoie ce même identifiant. Le Directeur reçoit les 20 derniers messages de cette session. Sans `session_id`, la requête reste sans mémoire. Le client doit conserver un UUID distinct par conversation. La suppression d'une session est disponible dans la couche de stockage (`MissionStore.delete_conversation`) mais aucun endpoint HTTP de suppression n'est exposé. L'historique transmis au modèle est limité aux 20 derniers messages et à 12 000 caractères environ. Les erreurs SQLite sont renvoyées sous forme d'erreur générique `503`, sans détail interne. **Isolation actuelle :** chaque bearer token configuré est associé côté serveur à un `principal_id`; l'API dérive le propriétaire du token authentifié et ignore tout propriétaire fourni par le client. Les lectures et écritures SQLite sont filtrées par `owner_id` ET `session_id`. Les anciennes lignes sont migrées vers `local-owner`. Les tokens sont des secrets statiques à distribuer individuellement, pas un système complet de comptes, de connexion, de renouvellement ou de révocation. Ne jamais intégrer ces tokens dans un frontend public. Avant une ouverture à des utilisateurs externes, ajouter une authentification utilisateur et une gestion de cycle de vie des credentials, puis faire un audit de sécurité.

## Coûts et sécurité

Avec Ollama local, l'inférence ne facture pas d'API, mais nécessite un ordinateur compatible, de l'électricité et des ressources mémoire/CPU/GPU. Avec OpenAI, chaque appel peut entraîner des coûts API. L'API renvoie uniquement un brouillon. Les achats, paiements, publications, emails externes, suppressions, changements d'accès et engagements contractuels restent soumis à une approbation explicite par un canal de confiance. Le contenu utilisateur est traité comme donnée non fiable.


## Démarrage Docker en production

Après avoir créé un fichier `.env` non versionné sur l'hôte avec `COMMAND_CENTER_API_TOKEN` (au moins 32 caractères), `COMMAND_CENTER_MODEL_PROVIDER=ollama`, `OLLAMA_MODEL` et Ollama démarré localement (ou `COMMAND_CENTER_MODEL_PROVIDER=openai` avec `OPENAI_API_KEY` et `OPENAI_MODEL`) :

    docker compose --profile director-api up -d --build command-center-director-api

Le service Gunicorn est publié uniquement sur `127.0.0.1:8090`. Le reverse proxy HTTPS doit transmettre les requêtes vers ce port et appliquer une limitation de débit. L'endpoint de santé est `/health`. Ne pas exposer directement le port Gunicorn sur Internet.

Pour générer un secret sur un hôte Linux :

    openssl rand -hex 32

Ne jamais copier la valeur dans Git ou dans une conversation. Les appels au modèle OpenAI sont facturés séparément selon le compte et le modèle.


## Variante sans serveur ni carte bancaire : Cloudflare Workers

Une implémentation JavaScript compatible Cloudflare Workers est disponible dans `cloudflare/worker/`. Elle expose le même contrat HTTP (`GET /health`, `POST /v1/director/message`), appelle directement l'API OpenAI côté serveur et conserve le mode brouillon sans outils ni actions externes.

Configuration initiale dans le tableau de bord Cloudflare, section Workers & Pages > Settings > Variables and Secrets :
- `COMMAND_CENTER_API_TOKEN` : secret aléatoire de 32 caractères minimum.
- `OPENAI_API_KEY` : secret API OpenAI.
- `OPENAI_MODEL` : identifiant du modèle choisi.

Déploiement depuis le dossier `cloudflare/worker` avec Node.js et Wrangler installés :

```bash
npm test
npx wrangler deploy
```

Ne pas créer de fichier `.dev.vars` avec de vraies clés dans le dépôt. Utiliser les secrets du tableau de bord ou `npx wrangler secret put NOM_DU_SECRET` depuis un terminal privé. Le sous-domaine `workers.dev` fournit le point d'entrée HTTPS ; le domaine personnalisé est facultatif.

Cette variante ne migre pas encore les workers Python, la file de missions SQLite ni la boîte de réception WhatsApp. Elle constitue uniquement le pont HTTP du Directeur. Elle ne conserve pas l'historique conversationnel et n'accepte pas `session_id` : le client doit transmettre le contexte utile dans chaque requête. La mémoire SQLite décrite plus haut concerne uniquement le service Python local.

Le plan Workers Free documente actuellement 100 000 requêtes par jour et 10 ms de CPU par invocation. Le temps d'attente réseau vers OpenAI n'est pas compté dans le temps CPU, mais les appels au modèle restent facturés par OpenAI. En cas de dépassement des quotas gratuits, les requêtes peuvent être refusées. Aucune disponibilité 24 h/24 n'est garantie par cette offre.

Sécurité : garder le jeton long et privé, configurer une limite de débit adaptée dans Cloudflare si disponible sur le compte, surveiller les journaux sans y enregistrer les messages privés, et ne jamais activer de route d'action externe sans mécanisme d'approbation séparé.


## Consultation coordonnée des agents spécialisés

L'API Python expose également `POST /v1/agents/consult`. Elle accepte de 1 à 6 affectations distinctes parmi `business`, `commercial`, `technical`, `finance`, `research` et `quality`. Chaque affectation contient un rôle et une consigne de 4 000 caractères maximum.

Exemple de corps :

```json
{
  "assignments": [
    {"agent": "finance", "prompt": "Évalue les coûts et les risques financiers."},
    {"agent": "quality", "prompt": "Contrôle les risques et les critères de réussite."}
  ]
}
```

Le runtime valide toutes les affectations avant le premier appel, puis interroge les rôles séquentiellement. Un plan invalide ne déclenche aucun appel partiel. Les résultats sont des analyses de modèles ; cette route n'exécute aucune mission, aucun outil et aucune action externe. Les appels au fournisseur peuvent être facturés. Cette route appartient au service Python local : elle n'est pas implémentée dans le Worker Cloudflare JavaScript actuel.
