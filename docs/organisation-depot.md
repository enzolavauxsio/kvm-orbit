# Organisation du dépôt GitHub

Le dépôt privé `enzolavauxsio/kvm-orbit` est publié sur la branche principale `main`. Le compte propriétaire est celui d’Enzo. Ahmed possède un accès collaborateur via `buzz-ctrl`, confirmé par la capture et la lecture via le connecteur. La confirmation actuelle de l’accès de Suzy et l’invitation du formateur restent à recueillir. [Dépôt](https://github.com/enzolavauxsio/kvm-orbit)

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

Pour le formateur, transmettre l’URL et une invitation GitHub acceptée avant remise. Le lien du dépôt privé nécessite un compte autorisé. Le niveau d’accès souhaité est à confirmer selon les possibilités du dépôt personnel. Cette documentation ne certifie pas un accès exclusivement en lecture.

## État de cette révision documentaire

La révision documentaire est réunie avec les sources publiées dans `main`. Le fichier `VERSION` identifie l’état candidat `1.0.0-rc.1` et `CHANGELOG.md` décrit son périmètre. La vidéo reste à fournir. Le [rapport d’audit](audit-documentation.md) recense les modifications et les validations restantes.
