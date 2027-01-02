# Mise en route Windows — Directeur IA sur WhatsApp

Ce guide prépare le lancement local avec Ollama, Docker Compose et une URL HTTPS
Cloudflare Tunnel. Les scripts ne créent pas de compte Meta, ne génèrent pas de
numéro WhatsApp et n'envoient aucun message sans validation humaine.

## 1. Prérequis sur le PC Windows

- Windows 11 avec Docker Desktop démarré.
- Ollama installé et lancé.
- Un modèle local disponible, par défaut :

```powershell
ollama pull qwen2.5:3b
```

Le PC doit rester allumé et connecté pour traiter les messages avec Ollama.
Aucun serveur IA distant ni abonnement API n'est nécessaire avec cette option.

## 2. Préparer les secrets locaux

Depuis le dossier `ai-command-center` :

```powershell
Copy-Item .env.example .env
.\scripts\windows\new-owner-token.ps1
```

Le deuxième script affiche un jeton aléatoire et son empreinte SHA-256. Conserve
le jeton brut dans un gestionnaire de mots de passe. Place uniquement l'empreinte
dans `.env` :

- `COMMAND_CENTER_API_TOKENS_JSON` : la ligne affichée par le script.
- `COMMAND_CENTER_APPROVER_IDS_JSON=["owner"]`.

Complète ensuite les variables Meta dans `.env` :

- `WHATSAPP_ALLOWED_SENDER` : ton numéro personnel au format international,
  chiffres uniquement, sans `+`.
- `WHATSAPP_VERIFY_TOKEN` : valeur secrète de vérification que tu choisis.
- `WHATSAPP_APP_SECRET` : secret de l'application Meta.
- `WHATSAPP_ACCESS_TOKEN` : jeton Cloud API Meta.
- `WHATSAPP_PHONE_NUMBER_ID` : identifiant du numéro dédié de l'assistant.
- `WHATSAPP_GRAPH_API_VERSION` : version Graph API actuellement supportée par Meta.
- `COMMAND_CENTER_MODEL_PROVIDER=ollama`.
- `OLLAMA_MODEL=qwen2.5:3b`.
- `OLLAMA_BASE_URL=http://host.docker.internal:11434`.

Ne colle jamais les secrets dans Git, une capture d'écran ou une conversation.

## 3. Créer les ressources WhatsApp chez Meta

Il faut un portefeuille Meta Business, une application avec WhatsApp Cloud API,
un compte WhatsApp Business et un numéro dédié à l'assistant. Le numéro personnel
reste le numéro autorisé qui écrit à l'assistant ; il n'est pas utilisé comme
numéro Cloud API sortant.

Dans la configuration des webhooks Meta :
- URL de callback : `https://<URL-PUBLIQUE>/webhooks/whatsapp`.
- Jeton de vérification : la valeur `WHATSAPP_VERIFY_TOKEN` de `.env`.
- Abonne l'application aux notifications de messages du compte WhatsApp Business.
- Récupère le Phone Number ID et le jeton avec les permissions WhatsApp
  Business Messaging / Management requises par Meta.

Référence officielle : https://developers.facebook.com/docs/whatsapp/cloud-api/

## 4. Démarrer les services locaux

Dans PowerShell, depuis le dossier `ai-command-center` :

```powershell
.\scripts\windows\start-whatsapp.ps1
```

Le script vérifie Docker, le fichier `.env` et la disponibilité d'Ollama,
puis démarre le webhook, le worker, l'API d'approbation et le proxy local.

Adresses locales :
- Interface de validation : http://127.0.0.1:8088/
- Webhook Meta : http://127.0.0.1:8088/webhooks/whatsapp

## 5. Exposer le webhook en HTTPS pour un premier test

Installe `cloudflared`, ouvre un deuxième PowerShell et lance :

```powershell
cloudflared tunnel --url http://localhost:8088
```

Cloudflare affiche une URL HTTPS temporaire `trycloudflare.com`. Utilise cette
URL dans Meta en ajoutant `/webhooks/whatsapp`, puis ouvre la racine de cette
même URL pour accéder à l'interface d'approbation.

**Important :** Quick Tunnels sont destinés aux tests. Leur URL change à chaque
redémarrage, ils n'ont pas de garantie de disponibilité et ne constituent pas
une solution de production 24 h/24. Ils fournissent une URL HTTPS, mais ne
remplacent pas une protection contre les tentatives répétées ou le trafic abusif.
L'API de validation n'intègre pas de limitation de débit applicative : garde ce
tunnel temporaire ouvert uniquement pendant un test supervisé, puis arrête-le.
N'utilise pas ce montage comme service public permanent.

Pour une mise en service durable, configure un Cloudflare Tunnel nommé avec un
domaine que tu contrôles, puis ajoute une protection d'accès pour l'interface et
les routes API, ainsi qu'une limitation de débit en amont. La route webhook Meta
doit rester accessible à Meta et continuer à vérifier sa signature ; ne bloque
pas le webhook avec une règle d'accès destinée à l'interface. Vérifie les
fonctions et quotas disponibles dans ton compte Cloudflare avant de choisir la
règle. Documentation :
https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/

## 6. Parcours de test

1. Envoie un message depuis ton WhatsApp personnel au numéro dédié de l'assistant.
2. Le webhook l'enregistre et le worker local demande un brouillon à Ollama.
3. Ouvre l'interface web via l'URL HTTPS du tunnel.
4. Saisis le jeton brut généré à l'étape 2.
5. Le brouillon apparaît dans « Brouillons reçus ». Clique sur « Préparer pour validation ».
6. Dans « À valider », lis le texte, puis clique sur « Approuver » ou « Refuser ».
7. Après approbation, un bouton distinct « Envoyer maintenant » apparaît. L'envoi
   ne part qu'après ce deuxième clic et une confirmation du navigateur.

Le destinataire est imposé côté serveur. Un résultat réseau incertain bloque tout
renvoi automatique ; il doit être vérifié manuellement dans l'historique Meta.

## 7. Arrêter les services

```powershell
.\scripts\windows\stop-whatsapp.ps1
```

Le volume SQLite est conservé. Arrête également le processus `cloudflared` dans
son terminal avec Ctrl+C.

## Limites de disponibilité et de coût

- Ollama local évite une facturation d'API modèle, mais le PC doit rester allumé.
- Cloudflare Workers et D1 proposent des quotas gratuits, mais cette stack
  Docker locale ne devient pas un service hébergé permanent par magie.
- Le Quick Tunnel est temporaire ; un tunnel stable et un domaine configuré
  sont nécessaires pour une URL durable.
- Les règles et éventuels frais de messagerie WhatsApp de Meta s'appliquent.
- Aucun déploiement, compte Meta, numéro dédié, jeton ou message réel n'est
  configuré par ces scripts.
