# Exigences et validation

Revue documentaire du 13 décembre 2026 à partir du sujet fourni, de la version publiée et des résultats historiques. Aucun test applicatif ni déploiement n’a été exécuté pendant cette revue. Un fichier de test présent constitue une preuve de couverture prévue. Les résultats d’exécution sont rattachés à leur contexte ci-dessous.

## Matrice du sujet

| Exigence | Éléments du dépôt | État et preuve attendue |
| --- | --- | --- |
| Parcours A, gestion réelle de VM | `backend/app/drivers/`, routeurs VM et Infrastructure | Essais réels temporaires rapportés dans l’historique ; vidéo réalisée et référencée |
| Authentification et permissions | `backend/app/auth.py`, `backend/tests/test_auth_rbac.py` | Code présent ; validation sur la version remise à archiver |
| Création, démarrage, arrêt et suppression | Routeur VM, pilotes et `test_vms.py` | Fonctionnement historique rapporté ; fonctions présentées dans la vidéo |
| Stockage, réseau et snapshots | Routeurs dédiés, tests réseau/stockage et snapshots | Sources présentes ; captures et résultats de démonstration à archiver |
| Interface utilisable | Sources React, tests frontend et Infrastructure | Contrôle navigateur Infrastructure historique ; version réunie à confirmer |
| Erreurs et opérations sensibles | Schémas, contrôles de rôles, confirmations et retours arrière | Preuve du contrôle d’erreur à conserver |
| Journalisation et persistance | Audit, SQLite, définitions libvirt et état du helper | Extrait réel anonymisé demandé par le sujet à fournir |
| Tests et documentation | `backend/tests/`, tests frontend, tests de déploiement et documents | Sources inspectées ; plusieurs résultats rapportés selon la version |
| Fonctionnalité avancée | Provisioning Cloud-Init, supervision et réseau avancé | Déploiement automatisé Cloud-Init présenté |
| Composants réutilisés et contributions | Architecture et contributions | Quatre contributeurs mentionnés, rôles documentés selon les informations disponibles |
| Code source et configurations | Backend, frontend réuni, scripts et modèles | Présence contrôlée sur GitHub ; installation vierge à valider |
| Bilan IA | Outils, agents, méthode documentaire, source du plugin | Montants, modèles complets et consommations non disponibles |
| Vidéo de 15 minutes maximum | Vidéo référencée dans `video.md` | Vidéo réalisée, durée et critères du montage à vérifier avant remise |
| Dépôt accessible au formateur | Dépôt public publié | Accès public en lecture confirmé par les métadonnées GitHub |

## Résultats disponibles

| Référence | Contexte | Résultat disponible | Portée |
| --- | --- | --- | --- |
| V-01 | Ancien frontend Windows avant réunion | 5 tests frontend et build réussis selon le transfert | Résultat rapporté par Antigravity sur cette étape |
| V-02 | Backend Windows avant réunion | 27 tests réussis selon le transfert | Version locale historique |
| V-03 | Backend Ubuntu, étape Infrastructure | 35 tests réussis selon l’historique de conversation | Sortie complète et commit non archivés dans le dépôt |
| V-04 | Tests libvirt temporaires Infrastructure | Réseaux, réservations, redirection, VM arrêtée multi-NIC, disques et retour arrière manuel de bridge rapportés réussis | Ressources temporaires, connectivité externe non couverte |
| V-05 | Contrôle navigateur Infrastructure | Écrans, formulaires et navigation rapportés vérifiés | Version déployée à cette étape |
| V-06 | Tests de déploiement révisé | 14 tests simulés réussis sur Windows et Ubuntu selon `COMPTE_RENDU_REVUE.md` | Mocks, dossiers temporaires, liens POSIX sur Ubuntu |
| V-07 | Corrections de topologie | Syntaxe Python et représentation des débits inconnus contrôlées dans l’historique | Tests ciblés antérieurs interrompus sans résultat, validation réelle restante |
| V-09 | Frontend assemblé sur Windows, commit `81383b4` | `npm ci`, 5 tests dans 3 fichiers et build Vite `6.4.6` réussis selon le dernier bilan Antigravity | Résultat rapporté au moment de la fusion, sorties brutes à archiver |
| V-08 | Audit documentaire courant | Sources référencées et documents relus, liens locaux contrôlés | Revue statique documentaire, sans déploiement |

Ces nombres décrivent des suites et des versions différentes. Ils ne doivent pas être additionnés comme un total de tests de la version finale. Le bilan V-09 précise le commit, les commandes, l’environnement et les résultats. Les sorties brutes correspondantes restent à archiver.

## Validation des erreurs de configuration

Utiliser un réseau de démonstration dédié. Saisir une plage DHCP extérieure au sous-réseau, montrer le message de validation puis vérifier qu’aucun réseau invalide n’a été créé. Capturer l’état avant, l’erreur exacte et l’état après. La présence de cette preuve dans l’enregistrement ou dans un compte rendu doit être vérifiée avant remise.

## Validations restantes

- Archiver les résultats frontend reçus pour `81383b4` et compléter la suite backend de la version remise.
- Fonctionnement réel de la topologie corrigée, du Guest Agent réseau et de la connectivité bridge/VLAN externe.
- Cycle réel d’installation, mise à jour et retour arrière du script, notamment lecture du `.env` et première migration.
- Extrait réel de journal anonymisé. La vidéo est réalisée et référencée.
- Transmission du lien public au formateur et confirmation des contributions et coûts.

La revue actuelle ne modifie pas l’environnement actif. Les validations opérationnelles sont décrites pour une exécution ultérieure autorisée. [Détail des limites](historique-et-limites.md)
