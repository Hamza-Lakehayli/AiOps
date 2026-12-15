# V9.4 — Évaluation hors ligne et suivi local

Base `production-vision` de49613. [Critères](v92-platform.md#subsequent-release-gates).
Le test d’intégration de cinq utilisateurs reste ouvert et indépendant.

## Protocole scorecards01

1. Figer les empreintes des agrégats publiés de `reliability01`,
   `learning01`, `diagnosis01` et `reserve01`. Valider les entrées avant
   calcul. Refuser une source modifiée, manquante, non finie ou incohérente.
   Ne pas rejouer les charges réservées ni entraîner un modèle sur le test.
2. Recalculer les indicateurs à partir des effectifs. Distinguer détection
   par minute (2 applications × 2 variantes), anticipation (4 régimes ×
   2 modèles), diagnostic synthétique (3 variantes) et prévention simulée
   (4 régimes × 3 bras : passif, référence simple et candidat).
   Conserver les dénominateurs, abstentions, provenance, coût connu ou
   manquant et décision initiale. Sceller les 27 fiches via `lab7.evidence`.
3. Réutiliser `logml.tracking.publish` avec un magasin MLflow local dédié.
   Vérifier deux publications identiques et une reprise après interruption.
   Aucun journal brut, identifiant client, modèle, document, secret ou
   destination réseau configurable. Aucun droit de promotion ou d’action.
4. Planifier les traitements en dehors du serveur. Journaliser le dernier
   créneau réussi, reprendre les créneaux manqués et sérialiser les écritures.
   Éprouver Prefect sur panne transitoire puis reprise, et Pandera sur un lot
   valide et un lot altéré. Vérifier qu’un échec n’interrompt pas la détection.
5. Publier le bilan, les commandes CMD et les limites. Tester `tests/v94`,
   la matrice console et les intégrations réelles séparément. Exiger les
   contrôles Windows et Linux sur le dernier commit avant fusion.

Décision : toute divergence, perte, promotion ou double publication terminée
interdit la qualification. Un succès autorise uniquement le suivi hors ligne.
Les comparaisons portent sur des agrégats historiques, pas sur la précision
actuelle de V9.3.3 en entreprise.
