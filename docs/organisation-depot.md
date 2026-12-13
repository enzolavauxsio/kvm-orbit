# Organisation du dépôt GitHub

Le dépôt public `enzolavauxsio/kvm-orbit` est publié sur la branche principale `main`. Le compte propriétaire est celui d’Enzo. Ahmed possède un accès collaborateur via `buzz-ctrl`, confirmé par la capture et la lecture via le connecteur. La visibilité publique permet au formateur de lire le dépôt directement. Le statut de collaboratrice de Suzy pour les écritures reste à confirmer. [Dépôt](https://github.com/enzolavauxsio/kvm-orbit)

## Arborescence publiée

```text
kvm-orbit/
├── README.md
├── VERSION
├── CHANGELOG.md
├── .gitignore
├── .env.example
├── backend/
│   ├── app/
│   │   ├── drivers/
│   │   ├── infrastructure/
│   │   ├── routers/
│   │   └── services/
│   ├── tests/
│   ├── host/
│   ├── requirements.txt
│   └── pytest.ini
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── infrastructure/
│   │   └── __tests__/
│   ├── package.json
│   ├── package-lock.json
│   ├── index.html
│   ├── tsconfig.json
│   ├── vite.config.ts
│   └── vitest.config.ts
├── deployment/
│   ├── deploy_to_vm.py
│   ├── remote_ops.py
│   ├── test_deploy_to_vm.py
│   ├── requirements-deploy.txt
│   ├── .env.deploy.example
│   ├── support/
│   ├── GUIDE_DEPLOIEMENT_COMPLET.md
│   └── COMPTE_RENDU_REVUE.md
└── docs/
```

`backend/host/` conserve les sources du helper et des services utilisés par le packaging. `deployment/support/` regroupe les modèles de configuration hôte. Le frontend principal et l’extension Infrastructure sont réunis dans `frontend/src/`. Le projet Windows fourni ne comportait aucun dossier `public/` selon le compte rendu de transfert.

## Origine et intégration

Le frontend principal a été transféré depuis le poste Windows d’Enzo. L’extension Infrastructure provenait du travail sur Ubuntu avec Codex. Les sources ont été réunies et les corrections de topologie reportées dans React. Le [compte rendu de transfert](transfert-sources.md) décrit l’étape historique de réception.

Le build `frontend/dist/` est généré par `npm run build` et exclu de Git. Le paquet de déploiement inclut ce build, le backend et les ressources Infrastructure nécessaires au serveur. Les sources complètes restent dans le dépôt.

## Publication et accès

Les fichiers `.env` réels, bases actives, logs bruts, environnements virtuels, clés privées, caches, images VM, ISO et sauvegardes sont exclus par les règles Git. Le contrôle initial de certains secrets connus ne constitue pas un audit complet de l’historique.

Transmettre au formateur l’URL du dépôt public pour l’accès en lecture. Les droits de modification des membres restent gérés par les collaborateurs GitHub.

## État de cette révision documentaire

La révision documentaire est réunie avec les sources publiées dans `main`. Le fichier `VERSION` identifie la version de remise `1.0.0` et `CHANGELOG.md` décrit son périmètre. La vidéo est réalisée et accessible depuis la page de présentation vidéo. Le [rapport d’audit](audit-documentation.md) recense les modifications et les validations restantes.

## Vérification de la copie assemblée

Antigravity rapporte, pour le commit `81383b4` sur Windows avec Node.js `22.23.2` et npm `10.9.8`, la réussite de `npm ci` (138 paquets), `npm test` (3 fichiers, 5 tests réussis) et `npm run build` (Vite `6.4.6`, 5,79 secondes). Ces résultats sont déclarés dans son ajout du 13 décembre 2026 et n’ont pas été réexécutés par Codex pendant la fusion.
