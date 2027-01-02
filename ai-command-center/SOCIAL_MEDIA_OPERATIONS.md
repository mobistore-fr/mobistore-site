# Module réseaux sociaux — Directeur IA

## Objectif

Le Directeur IA dispose d'un spécialiste social_media chargé d'identifier,
concevoir et piloter des activités de création de contenu et de croissance
sur les réseaux sociaux. Ce module appartient au Directeur IA indépendant et
n'est pas un outil lié à une boutique ou à un marketplace.

## Périmètre du spécialiste

- Étudier les tendances, niches, audiences, formats et concurrents sur TikTok,
  Instagram Reels, YouTube Shorts, Facebook et les plateformes pertinentes.
- Détecter des opportunités économiques : média de niche, affiliation,
  partenariats, génération de prospects, produits numériques, services et
  monétisation native lorsque l'éligibilité est vérifiée.
- Évaluer les idées avec le responsable business et finance : coûts de production,
  temps, potentiel de revenus, dépendance à la plateforme, risques et scénarios.
- Construire une stratégie par compte : positionnement, audience, piliers
  éditoriaux, fréquence réaliste, objectifs et indicateurs.
- Préparer scripts vidéo, hooks, storyboards, plans de tournage, sous-titres,
  descriptions, hashtags raisonnés, miniatures et appels à l'action.
- Produire un calendrier éditorial, organiser les brouillons et analyser les
  résultats (vues, rétention, partages, sauvegardes, clics, leads et revenus).
- Proposer des tests A/B et réviser la stratégie à partir des données réelles.

## Cycle de travail

1. Veille et collecte de sources.
2. Sélection des niches et idées avec preuve de demande.
3. Validation de faisabilité, conformité et modèle économique.
4. Plan de contenu et scripts.
5. Création ou préparation des médias et métadonnées.
6. Contrôle qualité (droits, exactitude, confidentialité, publicité, musique,
   images, mentions commerciales et règles de plateforme).
7. Présentation du lot prêt à publier pour validation.
8. Publication par une intégration autorisée, si elle existe et si le compte
   est connecté ; sinon export manuel du contenu préparé.
9. Mesure des performances et recommandations d'optimisation.

## Niveaux d'autonomie

- Autorisé sans validation publication : veille, analyse, idées, scripts,
  calendriers, brouillons, rapports et recommandations.
- Validation requise : publication publique, programmation, réponses publiques,
  messages privés, campagnes payantes, partenariats, suppression de contenu,
  changements de profil ou engagement au nom de l'utilisateur.
- Interdit : faux abonnés ou engagement, spam, usurpation, contournement des
  protections, collecte abusive de données, contenus volés ou usage de musique,
  images et vidéos sans droits adaptés.

L'agent ne doit jamais prétendre qu'un post est publié sans confirmation
technique de la plateforme. Une connexion future devra utiliser les API
officielles et permissions OAuth minimales. Les possibilités varient selon
la plateforme, le type de compte, la région et les autorisations accordées ;
aucune capacité de publication n'est supposée disponible par défaut.

## Architecture prévue

- Agent logique social_media ajouté au registre et au runtime partagé.
- Connecteurs indépendants par plateforme, à construire séparément.
- Stockage des comptes, brouillons, médias, calendrier et métriques avec
  séparation des secrets et contrôle d'accès.
- File de validation avant toute action publique.
- Journal d'audit des actions et identifiants retournés par les plateformes.
- Mode simulation / brouillon tant que les identifiants et autorisations
  officielles ne sont pas configurés.

## Limites de l'état actuel

L'ajout du rôle et de ses instructions ne signifie pas que TikTok, Instagram
ou YouTube sont connectés. Les connecteurs OAuth, les écrans de calendrier,
le stockage des médias, la publication et la collecte de statistiques sont
des étapes de développement ultérieures. Aucun post ne sera publié par ce
module dans son état initial.
