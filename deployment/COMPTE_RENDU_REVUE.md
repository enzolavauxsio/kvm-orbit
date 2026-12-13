# Compte rendu Antigravity et complément de revue documentaire

Le compte rendu Antigravity ci-dessous est conservé comme trace de livraison. Ses résultats sont déclarés par Antigravity. Les rectifications suivantes décrivent l’état connu après intégration et revue du 13 décembre 2026.

- Le dépôt privé est publié, et les sources frontend, Infrastructure et scripts sont réunis.
- Les corrections de topologie sont reportées dans les sources React. Les résultats du commit assemblé restent à archiver.
- La revue Codex du script est effectuée. La version a été retenue par l’équipe avec ses réserves.
- La bascule `current` est atomique après préparation. La première migration déplace plusieurs chemins actifs successivement.
- La protection de concurrence est limitée par la reprise automatique d’un verrou expiré.
- Les remplacements de configurations système se font fichier par fichier avec un mécanisme de restauration.
- La sonde vérifie la résolution du module applicatif et les dépendances. Elle ne constitue pas un démarrage complet de l’application.
- Le chargement du `.env` et la confiance SSH nécessitent les contrôles décrits dans le guide courant.
- Les résultats « 14 passed » concernent des scénarios simulés. Le cycle réel de déploiement reste à valider.
- L’espace disque mentionné dans la livraison est une mesure historique et doit être contrôlé à nouveau avant une opération.

Les détails actuels sont centralisés dans [le guide du script](GUIDE_DEPLOIEMENT_COMPLET.md) et [l’audit documentaire](../docs/audit-documentation.md). Les formulations générales du compte rendu historique doivent être lues avec ces réserves.

---

# Compte rendu — Révision v2 du déploiement KVM Orbit (pour revue Codex)

Ce compte rendu présente les corrections apportées dans `/home/tp/kvm-manager-import/deployment-review/` suite aux retours de revue, les résultats des tests simulés réellement exécutés sur dossiers temporaires et mocks, ainsi que les validations réelles qui restent à effectuer sur Ubuntu après la revue de Codex.

> **Engagement strict d'isolation** : aucun déploiement réel n'a été lancé et aucune modification n'a été apportée au service actif `kvm-orbit.service`, à `/home/tp/kvm-manager/`, à Nginx, aux VM, au stockage ou au réseau.

---

## 1. Corrections apportées dans la version révisée

### A. Activation sécurisée sans suppression préalable et bascule atomique ([remote_ops.py](remote_ops.py))
- Suppression complète des `shutil.rmtree` destructifs sur les dossiers actifs (`backend/app`, `frontend/dist`, etc.) avant remplacement.
- Construction d'une release autonome complète dans `<remote_dir>/releases/<release_id>/` avant toute bascule.
- Bascule atomique POSIX du lien symbolique `<remote_dir>/current` (`os.symlink` sur lien temporaire + `os.replace`) avec liens de compatibilité (`backend/app`, `backend/.venv`, `backend/tests`, `backend/host`, `backend/requirements.txt`, `backend/pytest.ini`, `frontend/dist`, `frontend/src/infrastructure`).
- Première migration depuis l'arborescence historique par **déplacement transactionnel** vers `releases/<prev_id>/` (annulé en ordre inverse si une étape échoue).
- Conservation stricte de `.env`, `backend/kvm_manager.db` (fichier réel permanent, jamais remplacé par un lien symbolique), `backend/logs/`, des VM, disques, pools et réseaux.
- Purge des anciennes releases (`--keep-releases`) déclenchée uniquement **après** succès du redémarrage et du contrôle de santé, sans jamais supprimer la release active ni `previous_release_id`.

### B. Gestion des dépendances backend par release et contrôle `libvirt` ([remote_ops.py](remote_ops.py))
- Création d'un environnement virtuel dédié par release dans `releases/<release_id>/backend/.venv` avec `--system-site-packages` (indispensable sur Ubuntu où `libvirt` provient de `/usr/lib/python3/dist-packages/libvirt.py`) **avant** toute bascule de `current`.
- Installation de `backend/requirements.txt` (support optionnel `--pip-find-links` et `--pip-no-index`) suivie d'une sonde de vérification dans le `.venv` de la nouvelle release : présence effective de `libvirt.open`, `libvirt.openReadOnly`, `libvirt.getVersion()`, imports FastAPI/Uvicorn/SQLAlchemy/Pydantic/JWT/Paramiko et résolution de `app.infrastructure.application`.
- En cas d'échec, la release incomplète est nettoyée, le code actif et le `.venv` actif restent intacts, et le déploiement s'arrête avec le code `7`. Un `rollback` ultérieur restaure du même coup le code et le `.venv` exact qui l'accompagnait.

### C. Retour arrière automatique étendu et explicite ([deploy_to_vm.py](deploy_to_vm.py), [remote_ops.py](remote_ops.py))
- Couverture complète des pannes :
  1. Interruption ou erreur pendant la migration/activation (`activate_release`),
  2. Échec d'application des changements système (`--apply-system-changes`),
  3. Échec de `systemctl restart kvm-orbit.service`,
  4. Échec du contrôle de santé HTTP/systemd (`check_remote_health`).
- Restauration automatique de la release précédente **et** des configurations système sauvegardées, puis redémarrage du service et contrôle de santé post-rollback.
- Si une étape du rollback échoue, `RollbackFailedError` (code de sortie `10`) remonte explicitement l'erreur d'origine **et** le détail exact des erreurs de restauration.
- Aucune restauration automatique de `kvm_manager.db` afin d'éviter d'effacer de nouvelles données créées après la bascule ; une sauvegarde en ligne `sqlite3.backup()` est préparée dans `backups/` avec procédure de restauration manuelle documentée dans [GUIDE_DEPLOIEMENT_COMPLET.md](GUIDE_DEPLOIEMENT_COMPLET.md).

### D. Sécurisation des changements système et prise en compte de `infrastructure.conf` ([support/](support/), [remote_ops.py](remote_ops.py))
- Ajout du template explicite [support/kvm-orbit-infrastructure.conf.template](support/kvm-orbit-infrastructure.conf.template) et mise à jour de [support/kvm-orbit.service.template](support/kvm-orbit.service.template) sur `__REMOTE_DIR__/current/backend` et `app.infrastructure.application:app`.
- Avant toute écriture dans `/etc/` ou `/usr/local/sbin/` : validation de la section `[Service]` et de `app.infrastructure.application:app` dans l'unité **et** dans le drop-in `infrastructure.conf`, contrôle `visudo -cf`, pré-test Nginx sur fichier wrapper isolé (`nginx -t -c ...`) et vérification syntaxique du helper réseau.
- Sauvegarde préalable complète (`backups/system-<release_id>/manifest.json` + fichiers + permissions + cibles exactes des symlinks, y compris `sites-enabled/kvm-orbit`, `sites-enabled/default` et l'absence ou présence préalable de `infrastructure.conf`).
- Restauration complète des unités, du drop-in (ou suppression s'il n'existait pas avant), des fichiers/liens Nginx, de la règle sudoers et du helper réseau si l'activation système ou le redémarrage échoue.

### E. Protection contre deux déploiements simultanés ([remote_ops.py](remote_ops.py), [deploy_to_vm.py](deploy_to_vm.py))
- Verrou atomique `<remote_dir>/.deploy.lock` créé via `os.open(..., os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)` avec `lock_id` unique et expiration TTL.
- Un second déploiement concurrent est refusé immédiatement (code `8`) sans pouvoir libérer le verrou du déploiement en cours (`release_deploy_lock` vérifie `lock_id`).

---

## 2. Distinction claire : tests simulés exécutés vs validations réelles restantes

### A. Tests simulés et vérifications locales réellement exécutés (données temporaires et mocks uniquement)

Tous les tests de [test_deploy_to_vm.py](test_deploy_to_vm.py) utilisent uniquement `tmp_path` et des mocks SSH/commandes (`venv`/`pip`/`visudo`/`nginx`/`systemctl`). Sur Ubuntu Linux (`Python 3.10.12`), les opérations de liens symboliques utilisent le vrai `PosixLinkBackend` (`os.symlink` + `os.replace`) dans `/tmp` ; sur poste Windows restreint sans privilège symlink, les tests utilisent `SimulatedLinkBackend`.

Les **14 scénarios ciblés** couverts et vérifiés sont :
1. `test_secret_masking_and_dry_run_redacts_credentials` — masquage des secrets et simulation `--dry-run` sans connexion SSH.
2. `test_release_archive_contents_manifest_and_exclusions` — packaging complet avec `MANIFEST.sha256`, inclusion `infrastructure/` + `host/` et exclusions strictes (`node_modules`, `.env`, `*.db`, `__pycache__`, `*.log`, `*.tsbuildinfo`).
3. `test_missing_infrastructure_aborts_unless_explicit_flag` — rejet par défaut si `infrastructure/` manque localement.
4. `test_frontend_build_failure_aborts_before_ssh` — arrêt code `2` avant SSH si `npm run build` échoue.
5. `test_incomplete_transfer_sha256_mismatch_aborts_cleanly` — rejet code `4` si SHA-256 divergent, libération du verrou et release active intacte.
6. `test_backend_dependency_install_failure_keeps_active_release` — échec `pip install` et échec binding `libvirt` arrêtés en code `7` avec conservation de la release active et suppression de la release avortée.
7. `test_backend_per_release_venv_and_libvirt_verification` — création du `.venv` dans `releases/<id>/backend/.venv` avec `--system-site-packages` et contrôle `import libvirt` + `app.infrastructure.application`.
8. `test_atomic_activation_and_rollback_preserves_persistent_data` — migration depuis layout historique, backup SQLite, ajout d'une nouvelle ligne en DB après V2, puis rollback V1 conservant `.env`, logs et la donnée DB insérée après V2.
9. `test_interrupted_activation_restores_previous_version` — panne simulée après bascule `current` ET panne en cours de migration historique : restauration intégrale confirmée.
10. `test_invalid_system_config_aborts_before_modifying_live_files` — rejet d'un drop-in redirigeant vers `app.main:app` et d'un sudoers refusé par `visudo -cf` sans toucher aux fichiers existants.
11. `test_system_apply_failure_restores_units_dropin_nginx_sudoers_and_helper` — échec simulé `nginx -t` après écriture : restauration exacte des unités, suppression du drop-in nouvellement créé, restauration des liens Nginx (`default` inclus), sudoers et helper.
12. `test_failed_service_restart_triggers_full_rollback` — échec de `systemctl restart kvm-orbit.service` après `--apply-system-changes` : rollback coordonné du code (`current`) et des fichiers système.
13. `test_failed_healthcheck_triggers_full_rollback_and_reports_rollback_failure` — rollback réussi sur échec healthcheck (code `6`) ET signalement explicite `RollbackFailedError` (code `10`) si le rollback échoue.
14. `test_concurrent_deployment_blocked_by_lock` — blocage d'un second déploiement concurrent (code `8`) sans altérer ni le verrou détenu par le premier ni la release active.

Résultats observés après la dernière modification :
- **Windows (`Python 3.13.3`)** : `14 passed` (tests sur `tmp_path` et mocks).
- **Ubuntu (`Python 3.10.12`, `/home/tp/kvm-manager/backend/.venv/bin/python`)** : `14 passed` (avec vrais symlinks POSIX `os.symlink` / `os.replace` et verrou `O_CREAT | O_EXCL` dans `/tmp`).
- **Simulation `--dry-run` réelle** sur `C:\Users\enlav\.gemini\antigravity\scratch\kvm-manager` : code sortie `0`, mot de passe SSH masqué, aucune écriture distante.
- **Scan anti-secrets** sur `/home/tp/kvm-manager-import/deployment-review/` : `0` occurrence des secrets `.env` réels Ubuntu ou Windows.

### B. Validations réelles restant à effectuer sur Ubuntu après la revue de Codex

1. **Revue finale par Codex** de `deploy_to_vm.py`, `remote_ops.py`, `support/*.template` (notamment `kvm-orbit-infrastructure.conf.template` face au drop-in existant `/etc/systemd/system/kvm-orbit.service.d/infrastructure.conf`).
2. **Réconciliation frontend & unification Git** : intégrer les corrections de topologie appliquées sur Ubuntu dans les sources React (`/home/tp/kvm-manager-import/frontend/`) et réunifier le dépôt complet avec `backend/app/infrastructure/`, `frontend/src/infrastructure/` et `backend/host/`.
3. **Libération d'espace disque sur `/dev/sda1`** : la partition racine disposant d'environ `143 Mo` libres (`99 %`), libérer de l'espace avant tout essai réel (`--min-free-mb 300`, et d'autant plus que chaque release aura son propre `.venv`).
4. **Cycle réel sur Ubuntu (post-revue uniquement)** :
   - Exécuter un vrai `update --apply-system-changes` (migration depuis les dossiers actuels vers `releases/<id>/` + `current`) et vérifier `uvicorn` réel, `libvirt`, Nginx, `kvm-orbit-network` et les écrans topologie/VM/console.
   - Exécuter un vrai `rollback` puis ré-activation pour valider le basculement des deux `.venv` réels en conditions d'exploitation.
   - Tester ultérieurement un `install --apply-system-changes` complet sur une VM Ubuntu vierge.
