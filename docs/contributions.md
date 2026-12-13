# Contributions de l’équipe

Déclarations de l’équipe et historique de collaboration examinés le 13 décembre 2026. Les trois membres travaillent chacun avec un outil IA, puis réunissent leurs livrables. L’outil assiste le travail du membre responsable.

| Membre | Compte GitHub connu | Outil IA | Contribution documentée |
| --- | --- | --- | --- |
| Ahmed Ben othmene | `buzz-ctrl` | Codex | Diagnostic et évolution de l’installation Ubuntu, stockage, provisioning, réseau Infrastructure, intégration et revue technique, préparation et audit documentaire |
| ENZO LAVAUX | `enzolavauxsio` | Antigravity | Socle backend/frontend Parcours A, consoles, Cloud-Init, topologie, QGA, déploiement, tests de la copie assemblée et publication, selon son bilan |
| Suzy LANDOU DUSSAINT | `HolyDove` indiqué dans la capture d’invitation | Claude | Idées, préparation des prompts, orientation et préparation de la documentation, premiers contenus assistés par Claude |

Le statut actuel d’accès de Suzy et l’attribution des tâches fines sont à confirmer par l’équipe. L’orthographe retenue est celle fournie initialement et visible dans la capture de réunion.

## Ahmed et Codex

Les réalisations ci-dessous sont rattachées à cette conversation. Elles décrivent le travail mené avec Codex sous la direction d’Ahmed.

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

Les éléments reçus comprennent les sources du frontend principal, le guide de transfert, le script de déploiement révisé, son moteur serveur, ses modèles et les comptes rendus de tests. Enzo a également créé le dépôt privé et effectué le premier push, selon le retour transmis.

Le bilan transmis par Antigravity complète son attribution au socle backend et frontend, aux pilotes KVM, à JWT/RBAC, à l’audit, aux réseaux, au stockage, aux snapshots, à la télémétrie, aux alertes, aux consoles et à QGA. Cette attribution est déclarée côté Enzo et doit être confirmée collectivement. Les interventions et corrections d’Ahmed décrites ci-dessus sont conservées.

### Bilan détaillé transmis par Enzo

| Membre | Outil IA déclaré | Tâches et livrables | Preuves associées |
| --- | --- | --- | --- |
| ENZO LAVAUX | Antigravity | Pilotage technique et développement du socle Parcours A (backend FastAPI/SQLAlchemy, pilotes KVM, authentification JWT/RBAC, audit, stockage, réseaux, snapshots, télémétrie, alertes), consoles noVNC AZERTY et SPICE, interface React/TypeScript (direction artistique Vice City), provisioning Cloud-Init/templates, clonage/édition matérielle, planification des snapshots, topologie réseau SVG et intégration QEMU Guest Agent ; mise à disposition et administration de la VM KVM de test ; refonte du déploiement sécurisé (`deployment/`) ; transfert des sources Windows, vérification locale de la copie assemblée (`npm ci`, `npm test`, `npm run build`) et publication du dépôt GitHub `kvm-orbit` | Commit `81383b4` sur `https://github.com/enzolavauxsio/kvm-orbit` (`backend/app/`, `frontend/src/`, `deployment/`), tests frontend `5/5` (`3` fichiers Vitest) et build Vite sur Windows (`13/12/2026`), `14/14` tests simulés de `deployment/test_deploy_to_vm.py` (Windows & Ubuntu) ; répartition fine avec Suzy et Ahmed validée côté Enzo et à finaliser avec l'équipe |

Antigravity rapporte, pour le commit `81383b4` sur Windows avec Node.js `22.23.2` et npm `10.9.8`, la réussite de `npm ci` (138 paquets), `npm test` (3 fichiers, 5 tests réussis) et `npm run build` (Vite `6.4.6`, 5,79 secondes). Ces résultats sont déclarés dans son ajout du 13 décembre 2026 et n’ont pas été réexécutés par Codex pendant la fusion.

Le [message de collecte](collecte-contributions.md) sert désormais à confirmer les attributions et les informations encore manquantes.

## Suzy et Claude

Selon la déclaration d’Ahmed, Suzy a participé à la formulation des idées, à la préparation des prompts et à l’organisation de la documentation. Claude a servi à la préparation et à la génération de premiers éléments documentaires. Le modèle exact, les documents concernés et la consommation restent à renseigner si disponibles.

La création, la structuration, l’écriture et la revue de la documentation assemblée ont été réalisées dans Codex en appliquant les workflows du plugin Project Documentation OS. Les membres relisent et valident les informations les concernant. [Méthode et source du plugin](bilan-ia.md)

## Validation individuelle

Chaque membre doit confirmer ses tâches, les fichiers ou livrables associés, les modèles et les dépenses déclarées. Le premier commit d’import regroupe des réalisations de plusieurs origines et ne suffit pas à attribuer toutes les lignes à son auteur Git.
