# Organisation du dépôt GitHub

Le projet est actuellement regroupé dans `/home/tp/kvm-manager`. La création et la publication du dépôt restent à réaliser.

## Structure cible

```text
kvm-orbit/
├── README.md
├── .gitignore                         présent
├── .env.example                       modèle transféré
├── backend/
│   ├── app/
│   ├── tests/
│   ├── requirements.txt
│   └── host/                          sources hôte existantes
├── frontend/
│   ├── src/                           sources à réunir
│   ├── public/                        si présent dans le projet Windows
│   ├── package.json                   à récupérer
│   ├── fichier de verrouillage        à récupérer s’il existe
│   └── configurations Vite/TS/Vitest   à récupérer
├── deployment/                        script retenu et modèles
│   ├── systemd/
│   ├── nginx/
│   ├── sudoers/
│   └── helpers/
└── docs/
    ├── rapport-tp.md
    ├── architecture.md
    ├── installation-exploitation.md
    ├── exigences-validation.md
    ├── historique-et-limites.md
    ├── contributions.md
    ├── bilan-ia.md
    ├── organisation-depot.md
    └── video.md
```

Les guides sont regroupés pour limiter la répétition pendant cette première rédaction. Une séparation en plusieurs guides pourra suivre si leur volume le justifie. Les sources hôte restent dans `backend/host/`, chemin attendu par le packaging. Les scripts de déploiement et leurs modèles sont réunis dans `deployment/`.

## Récupération du frontend

Selon le retour d’Antigravity transmis par ENZO, les sources sont dans le dossier Windows suivant.

```text
C:\Users\enlav\.gemini\antigravity\scratch\kvm-manager\frontend
```

Le retour annonce 32 fichiers source avec `App.tsx`, `index.css`, `api/`, `components/`, `context/`, `pages/`, `types/` et `__tests__/`. Il mentionne également `package.json`, `vite.config.ts`, `vitest.config.ts`, `tsconfig.json` et `index.html`. Cet inventaire est déclaré et reste à vérifier lors du transfert.

Le script `deploy_to_vm.py` transférerait uniquement `dist/`, ce qui explique la présence des seuls fichiers compilés du frontend principal sur Ubuntu.

Pour réunir les sources, transférer les fichiers Windows vers une zone de réception, comparer les fichiers puis intégrer les sources en préservant `frontend/src/infrastructure/`. Récupérer aussi les configurations TypeScript complémentaires, les ressources publiques et le fichier de verrouillage réellement présents. Les corrections de topologie faites dans le JavaScript compilé sur Ubuntu doivent être reprises dans les composants source avant reconstruction. Conserver la version déployée comme référence de comparaison pendant cette opération.

## Contenu à publier

Inclure les sources, tests, dépendances, documentation, schéma Mermaid et modèles de configuration. L’exemple de journal demandé par le sujet doit être un extrait réel anonymisé, à collecter.

Exclure les secrets, `.env`, bases actives, logs bruts, clés SSH, environnements Python, caches, disques VM, ISO et sauvegardes. Une revue des sources et de l’historique Git doit précéder la publication.

Le dépôt GitHub est publié à l’adresse `https://github.com/enzolavauxsio/kvm-orbit` en **visibilité publique** (sur la branche `main`), afin que le formateur et les membres du groupe puissent y accéder directement sans identifiant GitHub préalable du formateur.

## Assemblage et publication effectués

Les sources reçues ont été copiées dans `frontend/` en conservant `src/infrastructure/`. Les configurations, le lockfile et les tests sont présents. Les corrections des débits inconnus et du chargement en erreur ont été reprises dans les composants React. Les commandes `npm ci`, `npm test` (`3` fichiers / `5` tests) et `npm run build` (`vite v6.4.6`, `5,79 s`) ont réussi localement sur Windows pour le commit `81383b4`.

`deployment/` contient `deploy_to_vm.py`, `remote_ops.py`, les tests, les modèles, les dépendances et le guide. La copie de réception reste dans `kvm-manager-import/` pour référence. Le dossier `deploy/` de l’arborescence initiale est remplacé par `deployment/`.

Le dépôt Git local sur `main` a été vérifié (contrôle des exclusions `.gitignore`, zéro secret réel détecté) puis poussé sur `https://github.com/enzolavauxsio/kvm-orbit`. Le `.gitignore` exclut notamment `frontend/dist/`, `node_modules/`, `.env`, les bases SQLite et les journaux.
