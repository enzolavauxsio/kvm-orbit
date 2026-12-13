# KVM Orbit

Version **1.0.0**. [Voir la vidéo de présentation — 15 minutes](https://youtu.be/rztVNNmVIwA). [Historique des versions](CHANGELOG.md)

Plateforme web d’administration de machines virtuelles utilisant l’écosystème KVM, réalisée pour le parcours A du TP final « Développement d’une solution basée sur KVM ».

Contributeurs, Rèmi IROKO, Ahmed Ben othmene, ENZO LAVAUX et Suzy LANDOU DUSSAINT.

Ahmed, Enzo et Suzy ont travaillé avec leurs outils IA et partagé leurs livrables pour l’intégration.

Le dépôt est publié sur GitHub en visibilité publique, confirmée le 13 décembre 2026. Les sources backend, frontend et Infrastructure, les tests, les modèles de configuration et les scripts de déploiement y sont réunis. Le formateur dispose d’un accès public en lecture. [Dépôt du projet](https://github.com/enzolavauxsio/kvm-orbit)

## Documentation

- [Rapport suivant la structure du TP](docs/rapport-tp.md)
- [Architecture et composants réutilisés](docs/architecture.md)
- [Installation, configuration et exploitation](docs/installation-exploitation.md)
- [Exigences et preuves de validation](docs/exigences-validation.md)
- [Travaux réalisés et limites](docs/historique-et-limites.md)
- [Contributions individuelles](docs/contributions.md)
- [Bilan IA et outil documentaire](docs/bilan-ia.md)
- [Organisation du dépôt](docs/organisation-depot.md)
- [Présentation vidéo](docs/video.md)
- [Audit documentaire et validations attendues](docs/audit-documentation.md)

## Dépendances et installation

L’hôte cible utilise Linux, Python, libvirt/QEMU et, si disponible, l’accélération KVM. NetworkManager, les outils de stockage et le helper privilégié sont requis pour les fonctions Infrastructure concernées. Nginx et systemd correspondent au déploiement Ubuntu décrit.

Le frontend utilise React/TypeScript et Vite. Les versions utilisées sur le poste de construction sont Node.js 22.23.2 et npm 10.9.8. Depuis `frontend/`, préparer le build avec les commandes suivantes.

```bash
npm ci
npm test
npm run build
```

Sur Ubuntu, depuis `backend/`, un environnement utilisant les bindings libvirt installés par le système peut être préparé ainsi.

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -c "import libvirt"
```

Configurer les variables locales selon le [guide d’installation](docs/installation-exploitation.md), puis lancer l’application complète depuis `backend/`.

```bash
.venv/bin/python -m uvicorn app.infrastructure.application:app --host 0.0.0.0 --port 8000
```

Le frontend compilé doit exister sous `frontend/dist/`. Le chargement de la page par FastAPI ajoute les ressources de `frontend/src/infrastructure/`. Les configurations d’environnement doivent être préparées avant ce lancement. Le chemin de la base doit être explicite.

## Déploiement et état des validations

Le [guide du script de déploiement](deployment/GUIDE_DEPLOIEMENT_COMPLET.md) décrit les commandes `install`, `update`, `status`, `rollback` et la simulation. La version a été retenue par l’équipe. Le compte rendu d’Antigravity rapporte 14 tests simulés réussis sur Windows et Ubuntu. Le cycle réel d’installation, mise à jour et retour arrière reste à valider.

La présence des sources a été contrôlée sur GitHub. Les résultats disponibles concernent plusieurs étapes du projet et plusieurs environnements. Antigravity rapporte, pour le commit `81383b4` sur Windows avec Node.js `22.23.2` et npm `10.9.8`, la réussite de `npm ci` (138 paquets), `npm test` (3 fichiers, 5 tests réussis) et `npm run build` (Vite `6.4.6`, 5,79 secondes). Ces résultats sont déclarés dans son ajout du 13 décembre 2026 et n’ont pas été réexécutés par Codex pendant la fusion. [État des preuves](docs/exigences-validation.md)

Les contributions sont renseignées. Le bilan d’Enzo comporte désormais ses modèles, appels et tokens rapportés ainsi qu’un abonnement à 23 €/mois. Les données financières indisponibles et les limites techniques sont indiquées dans le bilan IA et la matrice de validation. Un [extrait anonymisé du journal d’audit](docs/exemple-journal.md) est joint. Le `.gitignore` exclut les données locales et les secrets usuels. La revue de la totalité de l’historique Git reste à établir.
