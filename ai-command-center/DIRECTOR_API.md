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
- `COMMAND_CENTER_API_TOKEN`: secret aléatoire d'au moins 32 caractères.
- `COMMAND_CENTER_API_HOST=127.0.0.1`
- `COMMAND_CENTER_API_PORT=8090`
- `OPENAI_API_KEY` et `OPENAI_MODEL` pour activer le modèle réel.

Le service refuse de démarrer si le token API ou les paramètres du fournisseur OpenAI sont absents. Ne jamais déposer ces secrets dans Git, le frontend, une capture publique ou une conversation.

Lancer après installation du paquet:

    command-center-director-api

Le serveur WSGI intégré est prévu pour le développement local uniquement. En production, le garder lié à localhost et le placer derrière un serveur WSGI/HTTP de production et un reverse proxy HTTPS maintenu à jour. Ne jamais exposer directement le serveur de développement à Internet.

## Connexion à une interface ChatGPT

Le fichier OpenAPI est un contrat préparatoire pour une GPT Action. Avant configuration:
1. Déployer l'API sur un domaine public HTTPS.
2. Remplacer `https://YOUR_PUBLIC_DOMAIN` dans le fichier OpenAPI par le domaine réellement déployé.
3. Générer un token aléatoire fort et le placer dans les secrets du serveur.
4. Dans l'éditeur de GPT compatible avec Actions, importer le schéma OpenAPI et configurer l'authentification API Key / Bearer avec le même token.
5. Tester uniquement des demandes sans action externe.

Cette documentation ne crée pas le GPT, ne crée pas de conversation dédiée et ne configure aucun compte ChatGPT à la place du propriétaire. La disponibilité des GPTs personnalisés / Actions dépend du plan et de l'interface du compte. L'API ne conserve pas l'historique conversationnel: l'interface appelante doit fournir le contexte utile dans chaque message, ou une couche de sessions explicitement conçue devra être ajoutée.

## Coûts et sécurité

Chaque appel avec OpenAI activé peut entraîner des coûts API selon le modèle et le compte. L'API renvoie uniquement un brouillon. Les achats, paiements, publications, emails externes, suppressions, changements d'accès et engagements contractuels restent soumis à une approbation explicite par un canal de confiance. Le contenu utilisateur est traité comme donnée non fiable.
