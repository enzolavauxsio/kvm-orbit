# Compte rendu historique de transfert — Frontend et déploiement

Ce document décrit l’étape de réception antérieure à la réunion et à la publication des sources. L’état actuel est décrit dans [l’organisation du dépôt](organisation-depot.md). Les résultats ci-dessous sont rapportés par Antigravity pour cette étape.

Le répertoire de réception (`/home/tp/kvm-manager-import/`) contenait une copie propre et prête pour comparaison/intégration GitHub du frontend React/TypeScript et des fichiers de déploiement issus du poste Windows (`C:\Users\enlav\.gemini\antigravity\scratch\kvm-manager`).

---

## 1. Environnement & Versions d'origine (Windows)

- **Node.js** : `v22.23.2`
- **Gestionnaire de paquets** : `npm` `10.9.8` (fichier de verrouillage fourni : `frontend/package-lock.json`)
- **Framework / Outillage** : React `18.3.1`, TypeScript `5.6.3`, Vite `6.0.1`, Vitest `5.1.2`

---

## 2. Contenu transféré

### `frontend/`
- **`src/`** (`32` fichiers complets) :
  - Pages : `LoginPage.tsx`, `DashboardPage.tsx`, `VMsPage.tsx`, `VMDetailPage.tsx`, `TemplatesPage.tsx`, `SchedulesPage.tsx`, `StoragePage.tsx`, `NetworksPage.tsx`, **`TopologyPage.tsx`**, `MonitoringPage.tsx`, `AuditUsersPage.tsx`.
  - Composants : **`TopologyGraph.tsx`**, **`GuestAgentPanel.tsx`**, `SnapshotSchedulesPanel.tsx`, `VNCConsole.tsx`, `SPICEConsole.tsx`, `CreateVMModal.tsx`, `CloneVMModal.tsx`, `ConfirmSensitiveModal.tsx`, `SparklineChart.tsx`, `StatusBadge.tsx`, `VMIdenticon.tsx`, `Layout.tsx`.
  - API, Contexte & Types : `api/client.ts`, `context/AuthContext.tsx`, `types/index.ts`, `App.tsx`, `main.tsx`, `index.css`, `novnc.d.ts`.
  - Tests Vitest (`src/__tests__/`) : `components.test.tsx`, `topology.test.tsx`, `guest_agent.test.tsx`.
- **Ressources statiques** : aucun dossier `public/` n'existe dans le projet frontend Windows ; toutes les polices Google Fonts et métadonnées sont déclarées dans `frontend/index.html` et le style global dans `frontend/src/index.css`.
- **Fichiers de configuration** :
  - `package.json`, `package-lock.json`
  - `index.html`, `vite.config.ts`, `vitest.config.ts`, `tsconfig.json`
  - `.env.example` (valeurs fictives)

### `.env.example` (racine)
- Modèle de configuration backend/SSH avec valeurs fictives uniquement (aucun secret réel).

### `deployment/`
- `deploy_to_vm.py` : script de déploiement via SSH/SFTP (`paramiko` + `tarfile`), configurant `systemd` (`kvm-orbit.service`) et Nginx.
  - Note : `deploy_to_vm.py` dans la première version importait `app.config.get_settings` depuis `backend/app/config.py` (déjà présent dans `/home/tp/kvm-manager/backend/app/config.py`).
- `requirements-deploy.txt` : dépendances Python spécifiques à `deploy_to_vm.py` (`paramiko`, `pydantic`, `pydantic-settings`).
- `.env.example` : exemple de variables de la première version. La version publiée utilise `deployment/.env.deploy.example`, exemple des variables attendues par `deploy_to_vm.py` (valeurs fictives).

### Éléments exclus
- `node_modules/`, `dist/`, `tsconfig.tsbuildinfo`, caches (`.vite/`, `__pycache__/`, `.pytest_cache/`), fichiers `.env` réels et secrets.

---

## 3. Commandes d'installation, de construction et de test

Depuis `frontend/` :

```bash
# Installation reproductible depuis package-lock.json
npm ci

# Serveur de développement (proxy /api et /ws vers 127.0.0.1:8000)
npm run dev

# Vérification TypeScript + build de production (génère dist/)
npm run build

# Exécution de la suite de tests Vitest (jsdom + Testing Library)
npm test
```

La version révisée du script lance la préparation frontend par défaut. Le build préalable décrit ici concernait la version initiale. Voir le [guide courant](../deployment/GUIDE_DEPLOIEMENT_COMPLET.md).

---

## 4. État Git & Modifications locales

- **Historique Git Windows** : le dossier source Windows (`C:\Users\enlav\.gemini\antigravity\scratch\kvm-manager`) ne possède **aucun dossier `.git`**, **aucun historique Git** et **aucun dépôt distant (`remote`)** configuré.
- **État local déclaré au transfert** : Antigravity indiquait un code local prêt au transfert (`npm test` : `5/5` tests Vitest passés, `npm run build` : `tsc -b && vite build` OK, `pytest` backend local : `27/27` passés).

## Évolution ultérieure

Les sources ont été réunies avec Infrastructure sur Ubuntu puis publiées dans le dépôt GitHub privé. Le dossier Windows historique sans `.git` décrit ci-dessus correspond à l’étape du transfert. Le nouveau dossier préparé pour publication et le dépôt distant constituent l’étape suivante. Les résultats 5/5 et 27/27 ne certifient pas la version finale assemblée.
