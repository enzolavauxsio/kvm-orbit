# KVM Orbit

Plateforme web d’administration de machines virtuelles utilisant l’écosystème KVM. Projet du parcours A du TP final « Développement d’une solution basée sur KVM ».

Équipe composée de ENZO LAVAUX, Suzy LANDOU DUSSAINT et Ahmed Ben othmene.

Documentation initiale du 13 décembre 2026, à compléter avec la répartition des tâches, les données financières et les preuves finales de démonstration.

## Lire le projet

- [Rapport suivant le sujet du TP](docs/rapport-tp.md)
- [Architecture et composants](docs/architecture.md)
- [Installation, configuration et exploitation](docs/installation-exploitation.md)
- [Exigences et validation](docs/exigences-validation.md)
- [Travaux réalisés et limites](docs/historique-et-limites.md)
- [Contributions](docs/contributions.md)
- [Bilan IA](docs/bilan-ia.md)
- [Préparation du dépôt GitHub](docs/organisation-depot.md)
- [Préparation de la vidéo](docs/video.md)

## Dépendances et lancement

Le backend utilise Python, FastAPI, SQLAlchemy et les dépendances décrites dans `backend/requirements.txt`. Le mode réel nécessite libvirt et ses bindings Python, QEMU, les droits sur `qemu:///system` et un environnement de virtualisation fonctionnel. Les opérations du module Infrastructure utilisent également les outils décrits dans le guide d’exploitation.

Sur l’installation Ubuntu existante, le service démarre depuis `backend/` avec cette commande.

```bash
.venv/bin/uvicorn app.infrastructure.application:app --host 0.0.0.0 --port 8000
```

Cette commande sert à expliquer le point d’entrée. Le service systemd gère déjà le processus déployé. Les prérequis, variables et commandes de contrôle figurent dans le [guide](docs/installation-exploitation.md).

## État des sources

Les sources React/TypeScript transférées depuis Windows sont réunies avec le backend et l’extension Infrastructure. Les corrections de topologie ont été reprises dans les composants React et leurs types. Sur la copie locale assemblée (commit `81383b4`, Windows, Node `v22.23.2`, npm `10.9.8`), les commandes exécutées dans `frontend/` ont réussi : `npm ci` (`138` paquets), `npm test` (`3` fichiers de test Vitest, `5/5` tests passés) et `npm run build` (`vite v6.4.6`, build terminé en `5,79 s`). Le dossier compilé `frontend/dist/` reste exclu de Git par `.gitignore`.

Le script retenu et son guide sont dans [deployment/](deployment/GUIDE_DEPLOIEMENT_COMPLET.md). La version a été acceptée par l’équipe pour préparer le dépôt. Le compte rendu rapporte `14` tests simulés réussis sur Windows et Ubuntu. La suite complète `backend/tests/` sur la copie assemblée, le cycle réel de déploiement sur Ubuntu, l'extrait réel de journal anonymisé et la vidéo finale restent à exécuter ou produire.

Le dépôt est publié en **visibilité publique** sur GitHub (`https://github.com/enzolavauxsio/kvm-orbit`, branche `main`), permettant un accès direct en lecture au formateur. Les données applicatives et les secrets locaux sont exclus par `.gitignore`.
