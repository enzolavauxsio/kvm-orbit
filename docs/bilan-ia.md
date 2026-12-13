# Bilan des IA utilisées

État au 13 décembre 2026. Les données déclarées par l’équipe sont identifiées ci-dessous. Les quantités inconnues sont indiquées « non disponible ».

## Outils, modèles et rôles

| Membre | Outil déclaré | Modèles et nombre | Rôle documenté |
| --- | --- | --- | --- |
| ENZO LAVAUX | Antigravity | 2 modèles distincts journalisés dans la conversation unique (`gemini-4-hydrogen-high`, `gemini-4-neon-high`) | Conception et développement du socle backend/frontend (Parcours A), consoles noVNC/SPICE, Cloud-Init, topologie SVG, QGA, scripts de déploiement sécurisé (`deployment/`), transfert des sources et publication GitHub |
| Suzy LANDOU DUSSAINT | Non disponible | Non disponible | À compléter |
| Ahmed Ben othmene | Codex | GPT-6.2 Astra explicitement appelé pour une vérification finale ; inventaire complet des modèles non disponible | Assistance au diagnostic, aux corrections, à l’intégration Infrastructure et à la documentation dans cette conversation |

Les noms Codex et Antigravity désignent les outils utilisés. Le nombre exact de modèles distincts doit être établi à partir des historiques disponibles.

## Agents et exécutions

| Membre | Agent ou sous-agent connu | Mission | Exécutions |
| --- | --- | --- | --- |
| Ahmed Ben othmene | Agent principal Codex | Travaux techniques et documentation de cette conversation | Nombre exact non disponible |
| Ahmed Ben othmene | Sous-agent `astra_finish`, GPT-6.2 Astra | Relecture finale ciblée et contrôles simples de santé et d’inventaire | Une délégation identifiée dans l’historique ; détail des exécutions non disponible |
| ENZO LAVAUX | Agent principal Antigravity (conversation unique `32a26ac2-dede-4bc4-add7-27a5ad97b460`) | Développement backend/frontend (Parcours A), diagnostics KVM/SSH, consoles noVNC/SPICE, Cloud-Init, topologie SVG, QGA, refonte du déploiement et publication GitHub | 38 requêtes utilisateur, 432 appels de modèle (373 `gemini-4-hydrogen-high`, 59 `gemini-4-neon-high`, 10 transitions `exit_plan_mode`) du 30/11 au 13/12/2026 |
| ENZO LAVAUX | Sous-agents Antigravity (`invoke_subagent`, `define_subagent`, `swarm`, `run_workflow`) | Aucun sous-agent invoqué dans cette conversation | 0 |
| Suzy LANDOU DUSSAINT | Non disponible | Non disponible | Non disponible |

L’équipe déclare des connexions SSH restrictives et des fonctionnalités dédiées pour les outils. Les règles exactes et leur configuration restent à documenter. L’historique contient aussi des opérations nécessitant une élévation de privilèges.

## Consommation et dépenses

L’équipe déclare utiliser des abonnements payants et un quota d’utilisation renouvelé toutes les cinq heures. Cette précision corrige la mention antérieure de « crédits de 5K ». La quantité du quota et sa consommation ne sont pas disponibles. Le quota inclus ne permet pas de déduire une dépense supplémentaire.

| Membre | Abonnement et période | Dépense réelle imputée au projet | Crédits/API/agents supplémentaires | Tokens |
| --- | --- | --- | --- | --- |
| ENZO LAVAUX | Abonnement payant `23 €/mois` (dates exactes de période et partage éventuel à préciser) | `23 €/mois` (abonnement mensuel réel déclaré ; aucune estimation proratisée) | Aucun achat supplémentaire déclaré (quota inclus 5h) | `8 606 504` input / `103 018 090` cache read / `692 434` output (conversation unique confirmée, mesurés jusqu'au tour de bilan) |
| Ahmed Ben othmene | Payant, détails non disponibles | Non disponible | Non disponible | Non disponible |
| Suzy LANDOU DUSSAINT | Non disponible | Non disponible | Non disponible | Non disponible |
| Total du groupe | À calculer après collecte complète (Suzy et Ahmed) | Non disponible (23 €/mois déclarés pour Enzo ; autres membres manquants) | Non disponible | Non disponible |

Les crédits inclus dans un abonnement ne doivent pas être comptés une seconde fois comme dépense supplémentaire. Un abonnement partagé doit être compté une seule fois dans le total du groupe. Toute estimation d’une fraction d’abonnement attribuée au projet doit indiquer sa méthode et rester distincte des sommes réellement payées.

## Informations à compléter

- Modèles distincts, missions d'agents/sous-agents, tokens et dépenses réelles pour **Ahmed Ben othmene** (détail complet hors conversation) et **Suzy LANDOU DUSSAINT**.
- Période exacte de facturation et caractère personnel ou partagé de l’abonnement Antigravity à `23 €/mois` d'**ENZO LAVAUX**, ainsi que le total consolidé du groupe.
- Quantité et pourcentage de consommation du quota renouvelé toutes les cinq heures (non accessibles dans les journaux locaux).
