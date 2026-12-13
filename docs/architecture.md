# Architecture et composants

État documentaire du 13 décembre 2026. Le schéma décrit l’installation connue. Les paramètres du réseau externe dépendent de l’hyperviseur qui héberge Ubuntu.

```mermaid
flowchart TD
    Utilisateur[Navigateur utilisateur] --> Nginx[Nginx]
    Nginx --> App[FastAPI — KVM Orbit]
    App --> Front[Frontend React et extension Infrastructure]
    App --> DB[(SQLite)]
    App --> Libvirt[libvirt]
    Libvirt --> QEMU[QEMU et accélération KVM si disponible]
    QEMU --> VMs[VM invitées]
    App --> Helper[Helper réseau à privilèges limités]
    Helper --> NM[NetworkManager et règles NAT]
    App --> Console[Proxy console et NoVNC]
    Console --> QEMU
    App --> Stockage[Pools et volumes]
    Stockage --> RAID[RAID1 monté sur /kvm/raid1]
```

## Environnement

L’application est installée dans `/home/tp/kvm-manager` sur une VM Ubuntu. L’historique des contrôles indiquait un hyperviseur externe Microsoft et l’absence de `/dev/kvm` lors d’un contrôle, avec exécution QEMU en émulation logicielle. La disponibilité actuelle de l’accélération doit être vérifiée avant toute affirmation de performance.

Deux disques agrandis à environ 25 Gio alimentent un RAID1. Leur capacité utile correspond à un miroir. Les pools `default` et `tp` partagent le système de fichiers racine dans l’installation décrite. `KVM-RAID1` utilise le montage RAID.

## Composants réutilisés

| Composant | Rôle |
| --- | --- |
| Linux, QEMU/KVM et libvirt | Virtualisation et administration des ressources |
| FastAPI, Uvicorn, SQLAlchemy et SQLite | API, serveur et persistance |
| React, TypeScript et Vite | Interface principale et construction du frontend, sources Windows déclarées |
| NoVNC | Client de console dans le navigateur |
| Cloud-Init | Initialisation des VM |
| NetworkManager et iptables | Configuration réseau hôte et redirections |
| Nginx et systemd | Publication HTTP et gestion des services |

## Développements du projet

- API de gestion, pilotes, contrôles d’accès, audit et supervision dans `backend/app/`.
- Fonctions réseau, matériel et provisioning dans `backend/app/infrastructure/`.
- Interface Infrastructure dans `frontend/src/infrastructure/`.
- Topologie réseau dans le routeur réseau et dans le frontend principal compilé.
- Helper hôte dans `backend/host/kvm-orbit-network`.

L’affectation de ces réalisations aux membres sera complétée par l’équipe. La présence d’un fichier n’établit pas son auteur.

## Données et configurations

SQLite stocke les comptes, les données applicatives et les enregistrements Infrastructure. Libvirt conserve les définitions des VM, réseaux et pools. Les fichiers de disques et seeds résident dans les emplacements de stockage configurés. Le helper conserve son état dans `/var/lib/kvm-orbit-network/`.

Le point d’entrée `app.infrastructure.application:app` ajoute les routes et injecte les ressources de l’extension dans la page principale. Le service systemd utilise une surcharge pour sélectionner ce point d’entrée.
