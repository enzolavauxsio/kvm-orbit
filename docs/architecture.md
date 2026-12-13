# Architecture et composants

État documentaire du 13 décembre 2026. Le schéma décrit les composants observés dans les sources publiées et le déploiement rapporté. La connectivité extérieure dépend de l’hyperviseur hébergeant Ubuntu.

```mermaid
flowchart LR
    B["Navigateur<br/>React, Infrastructure et client NoVNC"] -->|"HTTP et WebSocket"| N["Nginx"]
    subgraph H["VM hôte Ubuntu"]
        N --> A["FastAPI et proxy console<br/>app.infrastructure.application"]
        A --> D[("SQLite<br/>comptes, audit et données applicatives")]
        A --> L["libvirt"]
        L --> Q["QEMU<br/>KVM si disponible"]
        Q --> V["VM invitées"]
        A --> P["Helper réseau restreint via sudo"]
        P --> NM["NetworkManager et iptables"]
        A -->|"WebSocket vers VNC/SPICE"| Q
        L --> S["Pools et volumes"]
        S --> R["Système de fichiers racine<br/>ou RAID1 sur /kvm/raid1"]
    end
```

NoVNC s’exécute dans le navigateur. FastAPI assure le relais console. Le frontend compilé et les ressources Infrastructure sont servis par l’application derrière Nginx.

## Environnement et stockage

L’application historique est installée dans `/home/tp/kvm-manager` sur une VM Ubuntu. Les contrôles antérieurs indiquaient un hyperviseur externe Microsoft et l’absence de `/dev/kvm` lors d’un contrôle. La disponibilité actuelle de l’accélération reste à confirmer avant toute affirmation de performance.

Deux disques agrandis à environ 25 Gio alimentent un RAID1. Les pools `default` et `tp` partagent le système de fichiers racine dans l’installation décrite. `KVM-RAID1` utilise le montage RAID. Ce stockage doit être décrit avec ses couches physiques et logiques.

```mermaid
flowchart TD
    A["Disque virtuel de données A<br/>environ 25 Gio"] --> M["RAID1 Linux"]
    B["Disque virtuel de données B<br/>environ 25 Gio"] --> M
    M --> F["ext4 sur /kvm/raid1"]
    F --> P["Pool KVM-RAID1"]
    P --> V["Volumes des VM"]
    C["Disque système Ubuntu"] --> ROOT["Système de fichiers racine"]
    ROOT --> TP["Pool tp"]
    ROOT --> DEF["Pool default"]
```

Le miroir présente une capacité utile proche de celle d’un disque, avec les réserves du système de fichiers. L’occupation physique d’une image à allocation dynamique peut être bien inférieure à sa taille virtuelle.

## Composants réutilisés

| Composant | Rôle |
| --- | --- |
| Linux, QEMU/KVM et libvirt | Virtualisation et administration des ressources |
| FastAPI, Uvicorn, SQLAlchemy et SQLite | API, serveur et persistance |
| React, TypeScript et Vite | Interface principale et construction du frontend |
| NoVNC et client SPICE | Clients de console navigateur |
| Cloud-Init | Initialisation des VM |
| NetworkManager et iptables | Configuration réseau hôte et redirections |
| Nginx et systemd | Publication HTTP et gestion des services |

## Développements et intégrations du projet

- API de gestion, pilotes, contrôles d’accès, audit et supervision dans `backend/app/`.
- Réseau, matériel et provisioning dans `backend/app/infrastructure/`.
- Interface Infrastructure dans `frontend/src/infrastructure/`.
- Topologie dans le routeur réseau, `TopologyPage.tsx` et `TopologyGraph.tsx`.
- Helper hôte dans `backend/host/kvm-orbit-network`.
- Packaging, activation, contrôle de santé et retour arrière dans `deployment/`.

Les contributions déclarées par membre sont présentées dans [le document dédié](contributions.md).

## Données, configuration et limites

SQLite stocke les comptes, l’audit et les enregistrements applicatifs. Libvirt conserve les définitions de VM, réseaux et pools. Les fichiers de disques et de seeds sont dans les emplacements configurés. Le helper conserve son état dans `/var/lib/kvm-orbit-network/`.

Le point d’entrée Infrastructure ajoute les routes et injecte le module frontend dans la page HTML servie. Son pilote étend le pilote libvirt natif. Le chargement de la configuration `.env`, les dépendances système et les limites de réinstallation sont détaillés dans [le guide d’installation](installation-exploitation.md).

Les schémas sont descriptifs. La validation de la connectivité des bridges/VLAN et de l’application des IP invitées demeure distincte de la présence du code.
