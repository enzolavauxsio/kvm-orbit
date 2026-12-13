# Travaux réalisés et limites connues

Synthèse de l’historique de collaboration. Les opérations antérieures ne sont pas réexécutées lors de la rédaction du 13 décembre 2026.

## Travaux

| Domaine | Intervention et motivation |
| --- | --- |
| Stockage | Extension du RAID1 existant après agrandissement de ses deux disques, correction de l’UUID du montage et clarification des pools partageant la racine |
| Connexion aux invités | Réparation de comptes Debian et de l’initialisation Cloud-Init pour résoudre des échecs de connexion |
| Console | Ajout de VNC à la VM concernée pour permettre l’accès via NoVNC |
| Provisioning | Adaptation des seeds et groupes aux distributions, gestion du clavier et exigence d’un mot de passe ou d’une clé SSH |
| Infrastructure réseau | Modes NAT, isolé, routé, bridge et direct, DHCP, réservations, cartes multiples et profils d’adressage |
| Réseau hôte | Helper restreint, bridges/VLAN, checkpoint de retour arrière et restauration des redirections |
| Matériel | Ajout, agrandissement et détachement de disques, protection de certains supports système et seeds |
| Interface | Espace Infrastructure et déploiement avec plusieurs interfaces et disques |
| Déploiement concurrent | Point d’entrée et ressources dédiés pour intégrer Infrastructure pendant les modifications d’un autre déploiement |
| Topologie | Correction de l’attribution des interfaces directes, des débits par lien, des réseaux non résolus et du traitement des erreurs |

L’extension d’un disque virtuel peut nécessiter l’agrandissement de la partition et du système de fichiers dans l’invité. Le détachement d’un disque conserve ses données selon le comportement de l’extension.

## Limites et validations restantes

- Sources principales du frontend transférées et réunies dans le dépôt GitHub. Antigravity rapporte désormais une reconstruction et cinq tests frontend réussis sur Windows pour `81383b4` ; les sorties brutes et la suite backend assemblée restent à archiver.
- Corrections de topologie présentes dans le code ; redémarrage du service et résultat final en fonctionnement non confirmés dans la conversation.
- Application des IP statiques via Guest Agent implémentée, validation de bout en bout sur un invité de production non réalisée dans les contrôles rapportés.
- Connectivité externe des bridges/VLAN dépendante de l’hyperviseur externe et non validée de bout en bout.
- Validation Ubuntu du provisioning incomplète dans l’historique, avec délai de connexion SSH dépassé.
- Retour arrière manuel du bridge testé historiquement ; expiration automatique du délai de 180 secondes non chronométrée dans le test rapporté.
- Dernières protections du clonage revues syntaxiquement ; nouvel essai de clonage réel non effectué après ces ajouts.
- La vidéo est réalisée et référencée. Les quatre contributeurs sont mentionnés. Un extrait anonymisé du journal est joint dans `exemple-journal.md`. Les données IA non disponibles sont indiquées dans le bilan.

Les corrections de topologie traitent certaines erreurs par une réponse HTTP 503. Le frontend affiche alors une erreur de chargement. Les débits inconnus des liens sont représentés par une absence de valeur. Les réseaux synthétiques sont représentés de manière conservatrice avec un état inactif ; leur état physique réel demande une détection complémentaire.


## Script de déploiement retenu

Le script prévoit une release préparée avec environnement Python, une bascule atomique du lien `current`, des sauvegardes système et SQLite, puis un redémarrage avec contrôle de santé. Antigravity rapporte 14 tests simulés réussis. L’équipe a retenu cette version pour poursuivre la préparation du dépôt.

La revue statique conserve les réserves suivantes.

| Point | Conséquence | Validation attendue |
| --- | --- | --- |
| Verrou avec délai d’expiration | Un autre processus peut reprendre le verrou alors que le premier est encore actif | Validation de la concurrence au-delà du délai et mécanisme de durée de vie approprié |
| Première migration de dossiers historiques | Des chemins actifs sont déplacés avant la bascule finale | Migration avec interruption maîtrisée et restauration vérifiée |
| Chargement du `.env` | Le bootstrap distant crée un fichier à la racine, le backend calcule un emplacement dans `backend/` | Vérification de la configuration effectivement lue par systemd |
| Environnement `--system-site-packages` | Les dépendances système restent visibles dans chaque venv | Vérification de compatibilité et de la disponibilité de libvirt |
| Politique SSH `AutoAddPolicy` | Le script accepte une clé d’hôte inconnue | Vérification de l’identité de l’hôte et politique adaptée avant usage sensible |
| Rollback avec schéma SQLite conservé | Un ancien code peut être incompatible avec la base modifiée | Étude de compatibilité et restauration manuelle si nécessaire |

Les erreurs de copie ou d’activation gérées par Python peuvent déclencher une restauration. Une coupure brutale, une perte de connexion à un moment ambigu ou une panne système ne sont pas couvertes par une garantie générale de retour arrière.

## Contexte historique de stockage

Les derniers contrôles de l’assemblage indiquaient environ 134 à 143 Mo libres sur la racine le 13 décembre 2026. Cette valeur est une observation datée. L’espace actuel doit être contrôlé avant une installation des dépendances ou un déploiement.
