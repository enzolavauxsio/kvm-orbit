# Exigences et validation

État au 13 décembre 2026. Les références aux tests identifient les fichiers existants. Leur présence ne signifie pas que tous les tests ont été exécutés sur la version actuelle.

| Exigence du TP | Réalisation ou preuve disponible | État documentaire |
| --- | --- | --- |
| Interface utilisable | Frontend principal et `frontend/src/infrastructure/` | Contrôle navigateur Infrastructure rapporté dans l’historique |
| Actions réelles sur la virtualisation | Pilote libvirt et services Infrastructure | Essais réels temporaires rapportés |
| Authentification et permissions | `backend/app/auth.py`, tests `test_auth_rbac.py` | Code présent, validation actuelle non relancée |
| Opérations sensibles et erreurs | Validations, confirmations, verrou et mécanismes de retour arrière | Scénario filmé à préparer |
| Journalisation | Audit et journaux applicatifs | Extrait réel anonymisé à collecter |
| Conservation des configurations | SQLite, libvirt et état du helper | Architecture décrite |
| Stockage, réseau et snapshots | Routeurs et tests dédiés | Preuves de démonstration à sélectionner |
| Tests et documentation | `backend/tests/` et présents documents | Rédaction initiale, compléments identifiés |
| Fonction avancée | Provisioning Cloud-Init et supervision | Fonction à mettre en avant proposée |
| Composants réutilisés et contribution | Architecture et contributions | Répartition individuelle attendue |
| Code source complet | Backend présent, frontend principal déclaré sur Windows | Transfert et réconciliation nécessaires |
| Bilan IA et dépenses | `bilan-ia.md` | Données financières incomplètes |
| Vidéo et accès GitHub | Plan de vidéo et structure de dépôt | Livrables à produire |

## Résultats rapportés dans l’historique

Une exécution antérieure de la suite backend a été rapportée avec 35 tests réussis. Des essais réels ont porté sur des réseaux temporaires, réservations, redirections, une VM arrêtée à plusieurs NIC et disques, un agrandissement de disque et un retour arrière manuel de bridge. Un contrôle navigateur a couvert les écrans Infrastructure. Les résultats sont rapportés depuis la conversation ; les sorties complètes ne sont pas archivées dans ce dossier.

La dernière revue ciblée de topologie a interrompu deux tests qui ne terminaient pas. Après correction, des contrôles de syntaxe Python et de représentation des débits inconnus ont réussi. La suite actuelle complète et la topologie déployée restent à vérifier.

## Scénario d’erreur volontaire proposé

Dans un réseau de démonstration dédié, saisir une plage DHCP extérieure au sous-réseau. Montrer la validation reçue et vérifier qu’aucun réseau invalide n’a été créé. Capturer l’état avant, le message exact et l’état après. Ce scénario est proposé pour la vidéo et reste à exécuter sur la version présentée.

## Pièces à collecter

- Sortie datée des tests choisis avec version du code et environnement.
- Captures ou séquences de démonstration sur des ressources temporaires.
- Extrait réel de journal d’une opération, anonymisé et conservé dans un fichier Markdown.
- Résultat du scénario d’erreur volontaire.

L’extrait devra préserver les champs utiles au diagnostic et retirer les identifiants sensibles, secrets et données personnelles inutiles. Aucun exemple fictif n’est présenté comme preuve.

## Mise à jour après assemblage des sources

Les sources frontend signalées sur Windows ont été reçues puis réunies dans le projet Ubuntu avec les configurations de construction et les tests. Les corrections de topologie ont été reportées dans les sources React. Les mentions antérieures de transfert attendu décrivent l’état précédant cet assemblage.

La version corrigée du script de déploiement est retenue par décision de l’équipe pour la préparation du dépôt. Les livrables se trouvent dans `deployment/`. Antigravity rapporte 14 tests simulés réussis sur Windows et Ubuntu. La revue statique Codex a relevé deux limites résiduelles, la reprise automatique d’un verrou expiré et la transition initiale des dossiers actifs vers les releases. Ces limites sont acceptées pour poursuivre la préparation et restent à traiter dans les validations opérationnelles.

Aucun déploiement réel n’a été exécuté pendant l’assemblage. La copie réunie n’a pas été reconstruite. Node.js/npm sont absents de l’environnement de contrôle et la racine dispose d’environ 134 Mo libres au contrôle du 13 décembre 2026.
