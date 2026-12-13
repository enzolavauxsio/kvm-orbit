# Exemple anonymisé du journal d’audit

Cet extrait est une transcription de deux événements réels visibles dans la capture de l’écran « Audit & RBAC » fournie pour la documentation du projet. Les identifiants de compte et de VM sont remplacés par des pseudonymes. Les horodatages, actions, rôles, statuts et messages sont conservés.

| Horodatage affiché | Utilisateur | Rôle | Action | Cible | Statut | Détails |
| --- | --- | --- | --- | --- | --- | --- |
| 13/12/2026 18:52:50 | utilisateur-demo | admin | VM_CONSOLE_VNC | vm:vm-demo | SUCCESS | Session console VNC ouverte |
| 13/12/2026 18:19:53 | utilisateur-demo | admin | LOGIN | auth:utilisateur-demo | SUCCESS | Connexion réussie |

Ces événements illustrent la traçabilité d’une ouverture de console et d’une authentification. La première ligne atteste l’ouverture de la session console par l’application. La seconde correspond à une connexion au site.

La source est la capture « Audit & RBAC » transmise par l’équipe le 13 décembre 2026. Cette transcription documente les événements affichés et ne constitue pas un export complet de la base. Les horodatages suivent l’affichage de l’interface, sans conversion de fuseau.

L’interface propose également un export CSV ou JSON. [Fonctionnement et validations](exigences-validation.md)
