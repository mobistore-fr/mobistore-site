# Tableau de bord du centre de commande

## Fonctionnalités

L'interface web `web/dashboard.html` est servie par l'API de supervision à la racine `/`. Elle présente :
- les sept rôles configurés et leurs missions ;
- le nombre total de missions enregistrées ;
- les éléments en attente dans la file ;
- les missions terminées et celles bloquées ;
- les vingt dernières missions connues ;
- le nombre de demandes d'approbation par statut et les demandes en attente (lecture seule) ;
- un panneau de consultation de un à six spécialistes, qui affiche leurs analyses sans créer de mission ni exécuter d'action externe.

La supervision des missions et approbations reste en lecture seule. Le panneau spécialiste déclenche uniquement des appels au fournisseur de modèle configuré côté serveur ; il ne crée pas de mission, ne prend pas de décision d'approbation et n'exécute aucune action externe. Les appels au modèle peuvent être facturés.

## Modèle IA gratuit en local

Pour éviter toute facturation d'API, configure `COMMAND_CENTER_MODEL_PROVIDER=ollama` et démarre Ollama sur l'ordinateur hôte. Valeurs proposées : `OLLAMA_MODEL=qwen2.5:3b` et `OLLAMA_BASE_URL=http://127.0.0.1:11434` en exécution Python directe. Avec Docker, le Compose utilise `http://host.docker.internal:11434` pour joindre Ollama sur l'hôte. Installer Ollama et télécharger le modèle reste nécessaire ; la vitesse dépend du matériel. Aucun appel OpenAI n'est fait lorsque le fournisseur Ollama est sélectionné. Ne pas exposer le port Ollama sur Internet.

## Démarrage local

Depuis le dossier `ai-command-center` :

```bash
python -m pip install -e ".[dev,production]"
```

Configurer les variables d'environnement :
- `COMMAND_CENTER_API_TOKENS_JSON` : objet JSON qui associe chaque principal à son digest SHA-256 en minuscules (64 caractères hexadécimaux) ;
- `COMMAND_CENTER_DASHBOARD_IDS_JSON` : liste des principaux autorisés à ouvrir les données ;
- `COMMAND_CENTER_DB_PATH` : chemin SQLite, par défaut `data/command_center.sqlite3`.

Exemple fictif, à remplacer par des valeurs générées localement :

```bash
COMMAND_CENTER_API_TOKENS_JSON='{"human-supervisor":"<sha256-64-hex>","agent-worker":"<sha256-64-hex>"}'
COMMAND_CENTER_DASHBOARD_IDS_JSON='["human-supervisor"]'
COMMAND_CENTER_DB_PATH=data/command_center.sqlite3
gunicorn --bind 127.0.0.1:8092 'command_center.dashboard_api:create_app_from_environment()'
```

Le jeton brut correspondant au digest est saisi dans l'interface au moment de la connexion. Il reste en mémoire dans la page et n'est pas conservé dans le stockage navigateur. Ne pas mettre de jeton maître dans un frontend public. Cette interface est destinée à un usage local ou privé derrière une passerelle d'authentification fiable.

Ouvrir ensuite `http://127.0.0.1:8092/`.

## Démarrage Docker

Le profil est désactivé par défaut :

```bash
docker compose --profile dashboard-api up -d --build command-center-dashboard-api
docker compose logs -f command-center-dashboard-api
```

Le service est publié uniquement sur `127.0.0.1:8092` et utilise le volume SQLite partagé avec le worker et les autres API. `GET /health` est public et minimal ; `GET /v1/dashboard` exige un token Bearer et un principal autorisé.

## Sécurité et limites

- Le tableau de bord ne propose aucune route de mutation.
- Les digests SHA-256 sont des empreintes de tokens aléatoires à forte entropie, pas des mots de passe humains.
- Les principaux du tableau de bord doivent exister dans `COMMAND_CENTER_API_TOKENS_JSON`.
- Garder le service en loopback ou derrière un proxy HTTPS, une authentification fiable et une limitation de débit.
- Ne pas journaliser les en-têtes Authorization.
- Les données affichées sont un instantané à la demande, pas une mise à jour temps réel.
- Le stockage partagé ne remplace pas les sauvegardes chiffrées ni une politique de rétention.
