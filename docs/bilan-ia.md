# Bilan des IA utilisées

État au 13 décembre 2026. Sources utilisées, code publié, comptes rendus techniques et historique du projet. Les données inaccessibles sont indiquées « non disponible », conformément au sujet.

## Outils, modèles et rôles

| Membre | Outil | Modèles et nombre | Rôle |
| --- | --- | --- | --- |
| Rèmi IROKO | Non disponible | Non disponible | Non détaillé |
| Ahmed Ben othmene | Codex avec Project Documentation OS | Une délégation GPT-6.2 Astra explicitement identifiée ; inventaire complet des modèles non disponible | Diagnostic, développement Infrastructure, intégration, revue et rédaction documentaire |
| ENZO LAVAUX | Antigravity | 2 modèles distincts journalisés dans la conversation unique (`gemini-4-hydrogen-high`, `gemini-4-neon-high`) | Conception et développement du socle backend/frontend (Parcours A), consoles noVNC/SPICE, Cloud-Init, topologie SVG, QGA, scripts de déploiement sécurisé (`deployment/`), transfert des sources et publication GitHub |
| Suzy LANDOU DUSSAINT | Claude | Modèle et nombre non disponibles | Préparation documentaire, idées, prompts et génération de premiers éléments |

Ahmed, Enzo et Suzy ont travaillé avec leurs outils IA avant la réunion des livrables. Les réalisations connues et les validations individuelles attendues sont décrites dans [les contributions](contributions.md).

## Méthode documentaire et source du plugin

Suzy a participé à la formulation des idées, à la préparation des prompts et à l’orientation documentaire avec Claude. La création, la structuration, l’écriture et la revue de la documentation assemblée sont effectuées dans Codex en appliquant Project Documentation OS, version installée 1.0.0.

Le plugin fournit des instructions méthodologiques, workflows, modèles et listes de contrôle. Les workflows de documentation technique et de contrôle qualité guident le traitement des preuves, les liens entre exigences et résultats, les schémas et la gestion des informations manquantes. La validation factuelle et l’approbation finale reviennent à l’équipe.

Project Documentation OS a été créé par Ahmed Ben othmene. Son dépôt source est référencé sous le compte GitHub `buzz-ctrl`. L’accès au dépôt source a renvoyé une erreur pendant cette revue et doit être confirmé avant la remise. [Source du plugin Project Documentation OS](https://github.com/buzz-ctrl/Project-Documentation)

## Agents et exécutions

| Membre | Agent ou sous-agent identifié | Mission | Exécutions |
| --- | --- | --- | --- |
| Rèmi IROKO | Non disponible | Non détaillée | Non disponible |
| Ahmed | Agent principal Codex | Travaux techniques de la conversation et documentation | Nombre exact non disponible |
| Ahmed | Sous-agent `astra_finish`, GPT-6.2 Astra | Relecture finale ciblée et contrôles simples de santé et d’inventaire | Une délégation identifiée ; nombre exact d’exécutions non disponible |
| ENZO LAVAUX | Agent principal Antigravity (conversation unique `32a26ac2-dede-4bc4-add7-27a5ad97b460`) | Développement backend/frontend (Parcours A), diagnostics KVM/SSH, consoles noVNC/SPICE, Cloud-Init, topologie SVG, QGA, refonte du déploiement et publication GitHub | 38 requêtes utilisateur, 432 appels de modèle (373 `gemini-4-hydrogen-high`, 59 `gemini-4-neon-high`, 10 transitions `exit_plan_mode`) du 30/11 au 13/12/2026 | 
| ENZO LAVAUX | Sous-agents Antigravity (`invoke_subagent`, `define_subagent`, `swarm`, `run_workflow`) | Aucun sous-agent invoqué dans cette conversation | 0 |
| Suzy | Utilisation de Claude | Idées, prompts et premiers contenus documentaires | Nombre exact non disponible |

Aucune délégation supplémentaire n’a été lancée pendant cet audit documentaire. Les métriques d’Enzo sont rapportées par Antigravity depuis sa conversation du 30 novembre au 13 décembre 2026. Les noms de modèles sont reproduits tels que journalisés. Les 373 et 59 appels totalisent 432 appels. Les 10 transitions de plan sont un compte distinct. Les tokens d’entrée, de cache et de sortie restent séparés. Codex n’a pas accès aux journaux Windows pour une confirmation indépendante.

Le nombre d’outils, le nombre de modèles distincts et le nombre d’exécutions sont des données différentes. Leur total complet pour le groupe reste non disponible.

Les outils utilisent des accès SSH encadrés par des autorisations. Les contrôles d’autorisation exacts restent à documenter. L’historique contient aussi des opérations administratives avec élévation de privilèges.

## Consommation et dépenses

Le projet utilise des abonnements payants avec un quota d’utilisation renouvelé toutes les cinq heures. La quantité du quota et la consommation effective sont non disponibles. Le quota inclus ne permet pas de déduire une dépense supplémentaire ni un nombre de tokens.

| Membre | Abonnement et période | Dépense réelle imputée au projet | Crédits/API/agents supplémentaires | Tokens |
| --- | --- | --- | --- | --- |
| Rèmi IROKO | Non disponible | Non disponible | Non disponible | Non disponible |
| Ahmed | Payant, détails non disponibles | Non disponible | Non disponible | Non disponible |
| ENZO LAVAUX | Abonnement payant `23 €/mois` (dates exactes de période et partage éventuel à préciser) | `23 €/mois` (abonnement mensuel, sans proratisation) | Aucun achat supplémentaire renseigné (quota inclus 5h) | `8 606 504` input / `103 018 090` cache read / `692 434` output (conversation unique confirmée, mesurés jusqu'au tour de bilan) |
| Suzy | Non disponible | Non disponible | Non disponible | Non disponible |
| Total du groupe | À établir après collecte | Non disponible | Non disponible | Non disponible |

Compter chaque paiement une seule fois dans le total du groupe. Les crédits inclus dans un abonnement ne sont pas un second paiement. Un abonnement partagé doit être rattaché à un paiement unique. Toute estimation d’une fraction d’abonnement attribuée au projet doit indiquer sa méthode et être distinguée des dépenses réelles.

## Données disponibles et limites du bilan

Enzo a fourni deux identifiants de modèles, les appels et les tokens de sa conversation Antigravity. Les journaux détaillés correspondants peuvent être conservés comme preuve après anonymisation. L’abonnement est de 23 €/mois ; le montant total payé pour la période du projet et le caractère personnel ou partagé restent à confirmer.

Les inventaires complets des modèles, agents, exécutions et dépenses d’Ahmed, de Suzy et de Rèmi sont non disponibles. Les dépenses nécessitent montant, devise, période et éventuel partage. Le [message de collecte](collecte-contributions.md) permet de recueillir le bilan Antigravity et les précisions individuelles. L’accessibilité publique du lien du plugin reste à confirmer.
