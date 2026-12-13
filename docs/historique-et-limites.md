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

- Sources principales du frontend localisées sur Windows selon l’équipe, transfert encore à réaliser.
- Corrections de topologie présentes dans le code ; redémarrage du service et résultat final en fonctionnement non confirmés dans la conversation.
- Application des IP statiques via Guest Agent implémentée, validation de bout en bout sur un invité de production non réalisée dans les contrôles rapportés.
- Connectivité externe des bridges/VLAN dépendante de l’hyperviseur externe et non validée de bout en bout.
- Validation Ubuntu du provisioning incomplète dans l’historique, avec délai de connexion SSH dépassé.
- Retour arrière manuel du bridge testé historiquement ; expiration automatique du délai de 180 secondes non chronométrée dans le test rapporté.
- Dernières protections du clonage revues syntaxiquement ; nouvel essai de clonage réel non effectué après ces ajouts.
- Exemple de journal anonymisé, vidéo, coûts IA et répartition individuelle à compléter.

Les corrections de topologie traitent certaines erreurs par une réponse HTTP 503. Le frontend affiche alors une erreur de chargement. Les débits inconnus des liens sont représentés par une absence de valeur. Les réseaux synthétiques sont représentés de manière conservatrice avec un état inactif ; leur état physique réel demande une détection complémentaire.

## Mise à jour après assemblage des sources

Les sources frontend signalées sur Windows ont été reçues puis réunies dans le projet Ubuntu avec les configurations de construction et les tests. Les corrections de topologie ont été reportées dans les sources React. Les mentions antérieures de transfert attendu décrivent l’état précédant cet assemblage.

La version corrigée du script de déploiement est retenue par décision de l’équipe pour la préparation du dépôt. Les livrables se trouvent dans `deployment/`. Antigravity rapporte 14 tests simulés réussis sur Windows et Ubuntu. La revue statique Codex a relevé deux limites résiduelles, la reprise automatique d’un verrou expiré et la transition initiale des dossiers actifs vers les releases. Ces limites sont acceptées pour poursuivre la préparation et restent à traiter dans les validations opérationnelles.

Aucun déploiement réel n’a été exécuté pendant l’assemblage. La copie réunie n’a pas été reconstruite. Node.js/npm sont absents de l’environnement de contrôle et la racine dispose d’environ 134 Mo libres au contrôle du 13 décembre 2026.
