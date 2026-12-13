# Contributions de l’équipe

Déclarations de l’équipe et historique de collaboration examinés le 13 décembre 2026. Le projet réunit quatre contributeurs. Ahmed, Enzo et Suzy ont travaillé avec leurs outils IA, puis réuni leurs livrables. L’outil assiste le travail du membre responsable.

Contributeurs, Rèmi IROKO, Ahmed Ben othmene, ENZO LAVAUX et Suzy LANDOU DUSSAINT.

## Contributions documentées

| Membre | Compte GitHub connu | Outil IA | Contribution documentée |
| --- | --- | --- | --- |
| Ahmed Ben othmene | `buzz-ctrl` | Codex | Diagnostic et évolution de l’installation Ubuntu, stockage, provisioning, réseau Infrastructure, intégration et revue technique, préparation et audit documentaire |
| ENZO LAVAUX | `enzolavauxsio` | Antigravity | Socle backend/frontend Parcours A, consoles, Cloud-Init, topologie, QGA, déploiement, tests de la copie assemblée et publication |
| Suzy LANDOU DUSSAINT | `HolyDove` indiqué dans la capture d’invitation | Claude | Idées, préparation des prompts, orientation et préparation de la documentation, premiers contenus assistés par Claude |

Les contributions sont organisées par domaine et par livrable. Le statut actuel des droits d’écriture de Suzy reste à confirmer.

## Ahmed et Codex

Ahmed a réalisé les interventions suivantes avec l’assistance de Codex.

- Diagnostic du serveur Ubuntu, des interfaces et de l’accès aux services.
- Extension du RAID1 existant après agrandissement des disques, correction du montage et explication des pools partageant un système de fichiers.
- Réparation de l’initialisation et de comptes Debian, adaptation Cloud-Init, seeds VirtIO et comportement selon les distributions.
- Ajout de VNC à la VM concernée pour l’accès console.
- Développement et intégration de l’espace Infrastructure, réseaux, DHCP et réservations, cartes multiples et profils d’adressage, disques supplémentaires et déploiement personnalisé.
- Helper réseau restreint, checkpoint de bridge, redirections et intégration systemd.
- Revue et correction de la topologie, notamment interfaces directes, débits par lien et remontée des erreurs.
- Revue du script de déploiement produit avec Antigravity, demandes de corrections et consignation des limites acceptées.
- Réunion des sources Windows et Ubuntu, préparation des exclusions Git et de la documentation liée au TP.
- Structuration, rédaction et revue des documents avec Project Documentation OS dans Codex.

Les fichiers principaux concernés sont `backend/app/infrastructure/`, `frontend/src/infrastructure/`, `backend/host/`, les corrections dans le routeur et les composants de topologie, puis les documents. Les résultats historiques et leurs limites sont décrits dans [la validation](exigences-validation.md).

## Enzo et Antigravity

Les éléments reçus comprennent les sources du frontend principal, le guide de transfert, le script de déploiement révisé, son moteur serveur, ses modèles et les comptes rendus de tests. Enzo a également créé le dépôt et effectué le premier push. Le dépôt a ensuite été rendu public.

Enzo a développé le socle backend et frontend, les pilotes KVM, JWT/RBAC, l’audit, les fonctions de réseau et de stockage, les snapshots, la télémétrie, les alertes, les consoles et l’intégration QGA. Ahmed a complété ce socle avec les interventions et corrections détaillées ci-dessus.

### Bilan détaillé transmis par Enzo

| Membre | Outil IA | Tâches et livrables | Preuves associées |
| --- | --- | --- | --- |
| ENZO LAVAUX | Antigravity | Pilotage technique et développement du socle Parcours A (backend FastAPI/SQLAlchemy, pilotes KVM, authentification JWT/RBAC, audit, stockage, réseaux, snapshots, télémétrie, alertes), consoles noVNC AZERTY et SPICE, interface React/TypeScript (direction artistique Vice City), provisioning Cloud-Init/templates, clonage/édition matérielle, planification des snapshots, topologie réseau SVG et intégration QEMU Guest Agent ; mise à disposition et administration de la VM KVM de test ; refonte du déploiement sécurisé (`deployment/`) ; transfert des sources Windows, vérification locale de la copie assemblée (`npm ci`, `npm test`, `npm run build`) et publication du dépôt GitHub `kvm-orbit` | Commit `81383b4` sur `https://github.com/enzolavauxsio/kvm-orbit` (`backend/app/`, `frontend/src/`, `deployment/`), tests frontend `5/5` (`3` fichiers Vitest) et build Vite sur Windows (`13/12/2026`), `14/14` tests simulés de `deployment/test_deploy_to_vm.py` (Windows & Ubuntu) ; réalisations intégrées au travail collectif avec Suzy et Ahmed |

Antigravity rapporte, pour le commit `81383b4` sur Windows avec Node.js `22.23.2` et npm `10.9.8`, la réussite de `npm ci` (138 paquets), `npm test` (3 fichiers, 5 tests réussis) et `npm run build` (Vite `6.4.6`, 5,79 secondes). Ces résultats sont déclarés dans son ajout du 13 décembre 2026 et n’ont pas été réexécutés par Codex pendant la fusion.

Le [document de suivi](collecte-contributions.md) recense les informations complémentaires à recueillir.

## Suzy et Claude

Suzy a participé à la formulation des idées, à la préparation des prompts et à l’organisation de la documentation. Claude a servi à la préparation et à la génération de premiers éléments documentaires. Le modèle exact, les documents concernés et la consommation restent à renseigner si disponibles.

La création, la structuration, l’écriture et la revue de la documentation assemblée ont été réalisées dans Codex en appliquant les workflows du plugin Project Documentation OS. La relecture collective assure la cohérence des informations. [Méthode et source du plugin](bilan-ia.md)

## Validation individuelle

Les fichiers et livrables associés permettent de retracer les contributions. Les informations encore manquantes sur les modèles et les dépenses sont recensées dans le bilan IA. Le premier commit d’import regroupe des réalisations de plusieurs origines et ne suffit pas à attribuer toutes les lignes à son auteur Git.
