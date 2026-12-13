# Rapport du TP final — KVM Orbit

Révision documentaire du 13 décembre 2026. Ce rapport s’adresse à l’équipe et au formateur. Il reprend les rubriques du sujet et s’appuie sur les sources publiées, les déclarations de l’équipe et les résultats historiques disponibles.

## 1. Objectif

KVM Orbit correspond au parcours A du sujet. L’application permet d’administrer des VM au moyen d’une interface web et d’un backend relié à libvirt. Les fonctions portent sur l’authentification, l’inventaire, le cycle de vie, le stockage, les réseaux et les snapshots.

Le sujet impose des opérations réelles sur l’environnement. Les essais historiques incluent des créations de ressources libvirt et des opérations sur des VM temporaires. Leurs limites et leur portée figurent dans le document de validation.

## 2. Exigences

L’interface associe la gestion générale des VM à un espace Infrastructure. Le backend comprend des contrôles de rôles, des validations, des confirmations pour certaines opérations sensibles et une journalisation. SQLite conserve les données applicatives et libvirt conserve les définitions de virtualisation.

La [matrice des exigences](exigences-validation.md) relie chaque attente du sujet aux fichiers et aux validations disponibles.

## 3. Architecture et contribution technique

Le déploiement comprend une VM hôte Ubuntu, Nginx, FastAPI, SQLite, libvirt et QEMU. Le frontend principal utilise React/TypeScript. L’extension Infrastructure est chargée par le point d’entrée applicatif dédié.

Les composants réutilisés et les développements du projet sont détaillés dans [l’architecture](architecture.md). Les rôles des trois membres et les contributions documentées d’Ahmed, d’Enzo et de Suzy sont renseignés dans [le tableau dédié](contributions.md). Chaque membre doit les confirmer.

## 4. Fonctionnalité avancée

La proposition pour la présentation est l’automatisation du déploiement par Cloud-Init, avec préparation des identifiants, du réseau et des disques. Le projet comprend aussi de la supervision et des fonctions réseau avancées.

Le choix définitif de la fonctionnalité mise en avant reste à confirmer par l’équipe. Sa démonstration devra montrer le résultat dans une VM réelle et les limites rencontrées.

## 5. Livrables obligatoires

### Vidéo de présentation

Durée maximale de 15 minutes. Chaque membre doit prendre la parole. La vidéo présentera le projet, l’architecture, les tâches, une démonstration réelle, une erreur volontaire, les tests, les difficultés, les limites et le bilan IA. Un [déroulé proposé](video.md) est disponible.

### Dépôt GitHub

Le dépôt doit être accessible au formateur et contenir le code source complet, les instructions d’installation et de lancement, les configurations nécessaires, un schéma d’architecture, les tests, un exemple de journal anonymisé, les limites, les contributions et le bilan IA.

Le dépôt public est publié avec le backend, les sources frontend réunies, Infrastructure, les tests et les modèles hôte. Le lien public doit être transmis au formateur. La vidéo et l’extrait réel de journal anonymisé restent à finaliser. Le [plan du dépôt](organisation-depot.md) décrit le contenu actuel.

## 6. Bilan des IA utilisées

Chaque membre a travaillé avec son outil IA. Enzo a utilisé Antigravity, Ahmed Codex et Suzy Claude pour les idées, prompts et premiers éléments documentaires, selon les déclarations de l’équipe. La rédaction, la structuration et la revue de la documentation assemblée utilisent Project Documentation OS dans Codex. Le détail des modèles, agents, exécutions, tokens et dépenses est présenté dans le [bilan IA](bilan-ia.md). Les données inaccessibles sont indiquées « non disponible ».

## 7. Évaluation

| Critère du sujet | Points | Dossier associé |
| --- | ---: | --- |
| Architecture et compréhension | 3 | Architecture et présentation orale |
| Fonctionnement réel | 7 | Démonstration et preuves de validation |
| Sécurité et traçabilité | 3 | Rôles, confirmations, audit et journal anonymisé |
| Fonctionnalité avancée | 2 | Déploiement automatisé proposé |
| Qualité technique et documentation | 2 | Sources, tests et guides |
| Vidéo | 2 | Vidéo de 15 minutes maximum |
| Organisation et contributions | 1 | Contributions individuelles |

Ces points reprennent le barème du sujet. Ils ne constituent pas une auto-évaluation du projet.

## Sources de ce rapport

- Sujet fourni par l’équipe, « TP final – Développement d’une solution basée sur KVM-1 (2).pdf », deux pages.
- Fichiers du projet Ubuntu inspectés les 12 et 13 décembre 2026.
- Historique de cette collaboration pour les opérations et tests antérieurs.
- Déclarations de l’équipe pour les outils IA, les abonnements et l’emplacement Windows des sources.


## État de la remise

La structure documentaire couvre les rubriques du sujet. Le dépôt privé et les sources sont présents sur GitHub. La couverture des fonctionnalités dans le code est distincte de leur validation finale sur le commit remis. Les résultats historiques, les validations attendues et les limites sont centralisés dans [la matrice de validation](exigences-validation.md) et [l’audit](audit-documentation.md).

Le bilan d’Enzo détaille son attribution au backend initial et les métriques Antigravity. La répartition doit être confirmée collectivement et les coûts doivent être consolidés. Le choix de la fonctionnalité avancée filmée et la répartition des interventions restent à approuver par l’équipe.
