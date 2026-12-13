# Guide de déploiement complet — KVM Orbit (v2 pour revue Codex)

Ce guide décrit l'utilisation du script révisé [deploy_to_vm.py](deploy_to_vm.py) et de son moteur serveur [remote_ops.py](remote_ops.py) pour **simuler**, **installer**, **mettre à jour**, **contrôler** et **restaurer (rollback)** la plateforme **KVM Orbit** avec son extension **Infrastructure** (`app.infrastructure.application:app`).

---

## 1. Architecture cible et principes de sécurité

- **Poste de construction** (Windows ou CI) : dispose de Node.js (`npm ci`, `npm run build`, `npm test`) et de Python + `paramiko` (`requirements-deploy.txt`).
- **Serveur Ubuntu KVM cible** (`/home/<user>/kvm-manager`) :
  ```text
  /home/<user>/kvm-manager/
  ├── .deploy.lock                        # Verrou atomique O_CREAT|O_EXCL anti-concurrence
  ├── .env                                # Secrets locaux préservés (chmod 600)
  ├── backups/
  │   ├── kvm_manager.<release_id>.db.bak # Sauvegarde SQLite en ligne (restauration manuelle uniquement)
  │   └── system-<release_id>/            # Sauvegarde complète + manifest.json des fichiers/liens système
  ├── releases/<release_id>/              # Release autonome complète préparée AVANT toute bascule
  │   ├── .env -> ../../.env
  │   ├── backend/.venv/                  # Environnement Python dédié (--system-site-packages + libvirt vérifié)
  │   ├── backend/app/, tests/, host/
  │   ├── backend/kvm_manager.db -> ../../../backend/kvm_manager.db
  │   ├── backend/logs -> ../../../backend/logs
  │   └── frontend/dist/, src/infrastructure/
  ├── current -> releases/<active_id>     # Bascule atomique POSIX via lien temporaire + os.replace()
  ├── backend/
  │   ├── kvm_manager.db                  # Fichier persistant réel (jamais déplacé ni supprimé)
  │   ├── logs/                           # Dossier réel persistant
  │   └── app, .venv, tests, host ... -> ../current/backend/...
  └── frontend/
      ├── dist -> ../current/frontend/dist
      └── src/infrastructure -> ../../current/frontend/src/infrastructure
  ```
- **Zéro suppression destructive avant activation** : aucun répertoire actif n'est supprimé par `rmtree` avant bascule. Lors de la première migration depuis l'arborescence historique, les dossiers existants sont déplacés transactionnellement vers `releases/<prev_id>/` et remis en place automatiquement en cas d'échec.
- **Environnement Python isolé par release** : chaque release construit son propre `backend/.venv` avec `--system-site-packages`, installe `backend/requirements.txt` et vérifie `import libvirt` (`open`, `openReadOnly`, `getVersion`), `uvicorn` et `app.infrastructure.application` **avant** de toucher `current`.
- **Verrou de déploiement simultané** : `.deploy.lock` bloque tout second `install`, `update` ou `rollback` concurrent avec le code retour `8` (`--lock-ttl-seconds`, défaut `1800s`, contournement explicite uniquement via `--force-unlock`).
- **Changements système explicites et réversibles (`--apply-system-changes`)** : pré-validation (`visudo -cf`, `nginx -t` sur configuration stagée, contrôle d'`ExecStart` dans l'unité ET le drop-in `infrastructure.conf`), sauvegarde complète (`backups/system-<release_id>/`), puis application atomique et restauration automatique si `nginx -t` ou `systemctl reload-or-restart nginx` échoue.

---

## 2. Prérequis & Configuration

1. Installer les dépendances Python de déploiement sur le poste client :
   ```bash
   pip install -r requirements-deploy.txt
   ```
2. Copier `.env.deploy.example` vers votre fichier `.env` local (non versionné) ou exporter les variables `KVM_SSH_HOST`, `KVM_SSH_USER`, `KVM_SSH_KEY_PATH` ou `KVM_SSH_PASSWORD`.
3. Vérifier la réconciliation des sources :
   - Réconcilier les corrections de topologie appliquées sur Ubuntu avec les sources React de `/home/tp/kvm-manager-import/frontend/` avant toute reconstruction destinée au serveur.
   - Si `infrastructure/` n'est pas encore fusionné dans `--project-root`, passer `--allow-preserve-remote-infra`.

---

## 3. Commandes principales

### A. Simulation (`--dry-run`, secrets masqués)

Affiche le plan complet (build frontend, cible SSH avec mot de passe masqué, verrou `.deploy.lock`, venv isolé + libvirt, bascule `current`, changements système ou non, politique de rollback) sans modifier le poste local ni le serveur :

```bash
python deploy_to_vm.py update --dry-run --project-root /chemin/vers/kvm-manager
```

Si les sources React et `infrastructure/` ne sont pas encore unifiées :

```bash
python deploy_to_vm.py update --dry-run --skip-frontend-build --allow-preserve-remote-infra --project-root /chemin/vers/kvm-manager
```

### B. Première installation (`install`)

Crée `.env` (`chmod 600`, `JWT_SECRET_KEY` aléatoire) uniquement s'il est absent, prépare la release + `.venv` isolé + check `libvirt`, active `current`, et applique explicitement les fichiers système (`kvm-orbit.service`, drop-in `infrastructure.conf`, `kvm-orbit-forwarding.service`, Nginx, `sudoers`, helper réseau) :

```bash
python deploy_to_vm.py install --apply-system-changes --project-root /chemin/vers/kvm-manager
```

### C. Mise à jour applicative (`update`)

1. Exécute `npm ci`, `npm run build` et `npm test` (arrêt immédiat code `2` avant SSH si échec).
2. Vérifie l'archive (`MANIFEST.sha256`, présence `infrastructure/` sauf `--allow-preserve-remote-infra`).
3. Acquiert `.deploy.lock`, contrôle l'espace disque (`--min-free-mb 300`) et `.env`, transfère et vérifie `sha256sum`.
4. Prépare `releases/<release_id>/` (extraction sécurisée, `MANIFEST.sha256`, `py_compile`, venv isolé + `libvirt`, backup en ligne SQLite). En cas d'échec d'installation de dépendances, la version active et son `.venv` restent intacts.
5. Bascule atomiquement `current` vers `releases/<release_id>/`, redémarre `kvm-orbit.service` et exécute le contrôle de santé (`/api/v1/health`, `/`, `/infrastructure-assets/workspace.js`).
6. En cas d'erreur pendant l'activation, `--apply-system-changes`, le redémarrage ou le contrôle de santé, déclenche le retour arrière automatique complet (code + configurations système modifiées + redémarrage) et signale explicitement si ce rollback échoue (`code 10`).
7. Purge les anciennes releases au-delà de `--keep-releases` uniquement après validation de santé.

```bash
python deploy_to_vm.py update --project-root /chemin/vers/kvm-manager
```

Options utiles :
- `--apply-system-changes` : met aussi à jour les unités systemd, le drop-in `infrastructure.conf`, Nginx, sudoers et le helper.
- `--no-auto-rollback` : désactive le retour arrière automatique après bascule.
- `--pip-find-links <dossier>` / `--pip-no-index` : permet d'installer les dépendances depuis un cache local de wheels sur un serveur isolé.
- `--force-unlock` : force la reprise si un verrou `.deploy.lock` obsolète bloque (à n'utiliser qu'après vérification).

### D. Vérification d'état (`status`)

```bash
python deploy_to_vm.py status --project-root /chemin/vers/kvm-manager
```

### E. Retour à la version précédente (`rollback`)

```bash
# Lister les releases disponibles
python deploy_to_vm.py rollback --list --project-root /chemin/vers/kvm-manager

# Revenir atomiquement à la release précédente (code + .venv associés)
python deploy_to_vm.py rollback --project-root /chemin/vers/kvm-manager

# Revenir à une release précise
python deploy_to_vm.py rollback --to 20261213-200000 --project-root /chemin/vers/kvm-manager
```

---

## 4. Limites liées aux changements de schéma SQLite

Par choix de sécurité des données, **ni le rollback automatique ni `deploy_to_vm.py rollback` ne restaurent automatiquement `backend/kvm_manager.db`**. Restaurer automatiquement un ancien fichier `.db.bak` après un échec tardif ou une mise à jour en production risquerait d'effacer silencieusement des utilisateurs, journaux d'audit, plannings de snapshots ou métadonnées créés après la mise à jour.

Deux situations se présentent lorsque le code est restauré vers une version antérieure :

1. **Évolution additive** (ajout de nouvelles tables comme `infrastructure_records`, `snapshot_schedules`, `webhook_endpoints`, ou ajout de colonnes avec valeur par défaut non lues par l'ancien ORM) :
   - Le retour arrière atomique vers `releases/<prev_id>/` et son `.venv` fonctionne sans restauration manuelle de la base.
2. **Évolution destructive ou incompatible** (colonne `NOT NULL` sans valeur par défaut ajoutée à une table existante, suppression/renommage de colonne, modification de contrainte lue par l'ancien code SQLAlchemy) :
   - Le service peut échouer au démarrage ou lors des requêtes SQL après rollback du code.
   - **Procédure manuelle explicite** (avec perte assumée des écritures postérieures à la mise à jour) :
     ```bash
     sudo systemctl stop kvm-orbit.service
     cp /home/<user>/kvm-manager/backend/kvm_manager.db /home/<user>/kvm-manager/backups/kvm_manager.avant-restore.db
     cp /home/<user>/kvm-manager/backups/kvm_manager.<release_id>.db.bak /home/<user>/kvm-manager/backend/kvm_manager.db
     sudo systemctl start kvm-orbit.service
     ```
