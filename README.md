# KVM Orbit

Version candidate **1.0.0-rc.1**. La vidéo de présentation reste à fournir. [Historique des versions](CHANGELOG.md)

Plateforme web d’administration de machines virtuelles utilisant l’écosystème KVM, réalisée pour le parcours A du TP final « Développement d’une solution basée sur KVM ».

Équipe composée d’Ahmed Ben othmene, ENZO LAVAUX et Suzy LANDOU DUSSAINT. Chaque membre a travaillé avec son outil IA et partagé ses livrables pour l’intégration.

Le dépôt privé est publié sur GitHub. Les sources backend, frontend et Infrastructure, les tests, les modèles de configuration et les scripts de déploiement y sont réunis. L’accès du formateur reste à organiser. [Dépôt du projet](https://github.com/enzolavauxsio/kvm-orbit)

## Documentation

- [Rapport suivant la structure du TP](docs/rapport-tp.md)
- [Architecture et composants réutilisés](docs/architecture.md)
- [Installation, configuration et exploitation](docs/installation-exploitation.md)
- [Exigences et preuves de validation](docs/exigences-validation.md)
- [Travaux réalisés et limites](docs/historique-et-limites.md)
- [Contributions individuelles](docs/contributions.md)
- [Bilan IA et outil documentaire](docs/bilan-ia.md)
- [Organisation du dépôt](docs/organisation-depot.md)
- [Préparation de la vidéo](docs/video.md)
- [Audit documentaire et validations attendues](docs/audit-documentation.md)

## Dépendances et installation

L’hôte cible utilise Linux, Python, libvirt/QEMU et, si disponible, l’accélération KVM. NetworkManager, les outils de stockage et le helper privilégié sont requis pour les fonctions Infrastructure concernées. Nginx et systemd correspondent au déploiement Ubuntu décrit.

Le frontend utilise React/TypeScript et Vite. Les versions déclarées sur le poste de construction sont Node.js 22.23.2 et npm 10.9.8. Depuis `frontend/`, préparer le build avec les commandes suivantes.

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

La présence des sources a été contrôlée sur GitHub. Les résultats disponibles concernent plusieurs étapes du projet et plusieurs environnements. La validation de la version assemblée doit être rattachée à un commit et à des sorties de tests archivées. [État des preuves](docs/exigences-validation.md)

Les contributions déclarées sont renseignées. Les dépenses IA, les preuves finales, un extrait réel de journal anonymisé et la vidéo restent à compléter. Le `.gitignore` exclut les données locales et les secrets usuels. La revue de la totalité de l’historique Git reste à établir.
