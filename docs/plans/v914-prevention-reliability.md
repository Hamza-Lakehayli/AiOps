# V9.1.4 · fiabilité des avertissements et de la réserve

Base `d9776d6`, branche `plan/operator-readiness`. [Campagne initiale](../operator-readiness-results.md)
conservée sans réécriture : SHA-256 de `summary.json`
`902bae0d4b53513c4cc2ad3df9e97ff70e3129874fd50ce5778dad564a46e87a`.

## Objectifs et limites

1. Réconcilier les quatre paires litigieuses par clé. Vérifier séparément
   HTTP, acceptation, rapport et reçu. Publier le rapport du laboratoire
   dans la même transaction que la fin de tâche, avec propriétaire, époque
   et bail valides. Reprendre uniquement les contentions transitoires et
   les soumissions idempotentes à résultat incertain, sans masquer l’échec
   initial, fabriquer de reçu ou relancer un travailleur. Conserver les
   catégories d’erreur, pas les journaux privés.
2. Deux dépassements frais de la **même** limite de file confirment un
   symptôme, même si l’autre jauge est normale. Garder les deux limites
   pour le diagnostic conjoint. Ne pas mélanger profondeur et âge pour
   confirmer. Ne pas déclarer la récupération avec une jauge absente.
3. Distinguer vidage, stabilisation et réduction insuffisante. Après trois
   fenêtres concordantes, estimer aussi le délai de service sous charge
   après 30 s de préparation. Accepter une stabilisation si le débit
   additionnel évite une attente projetée au-delà de l’échéance sur le bail,
   même sans vidage immédiat. Interdire l’action sans progrès, sur perte
   de signal, en cas d’incident actif ou de bénéfice insuffisant. Revalider
   à l’activation. Un seul renfort dans la copie autorisée du laboratoire,
   au plus 180 s, retrait vérifié. `8790` reste sans exécution.
4. Filtrer les réémissions rapprochées de la même règle après inversion
   ou plateau. Préserver l’historique et la première alerte ; ne pas
   maintenir une proposition périmée. Lever le filtre sur aggravation,
   nouvelle séquence après lacune ou franchissement réel.
5. Conserver le comparateur, les résultats et les commandes des expériences
   précédentes. Mesurer la nouvelle version séparément, y compris les pertes.

## Évaluation préenregistrée

- Tests de rollback, expiration et rejeu idempotent ; jauges asynchrones,
  brèves, manquantes, inversées et périmées ; réserve sous charge et
  expiration ; égalité, dérive, reprise et précision temporelle des alertes.
- Comparer sur les mêmes entrées synthétiques nouvelles (graines 7100–7119,
  huit profils de `lab_readiness.evaluate`) la règle de `d9776d6` et la
  nouvelle. Moins de réémissions en montée et de fausses alertes sur les
  plateaux sans perdre le premier préavis de la rampe propre. Mesurer le
  rappel, les propositions et les intervalles non évaluables séparément.
- Validation directe sur boutiques neuves : 7140–7142 file, 7143–7144
  stockage, 7145 sain. Même calendrier et quotas que THESIS-1. Alterner
  les copies protégées. Une tentative par graine, aucun remplacement.
  Chaque paire de file doit avoir tous ses reçus valides, moins de tâches
  tardives sous protection, une activation et un retrait attestés. Les deux
  essais de stockage exigent le verdict indépendant `prevented`, le témoin
  sain zéro action et toutes les commandes terminées. Toute exposition
  incomplète ou résultat invalide implique `hold`. Un succès de cette
  vérification restreinte ne qualifie ni l’ancienne campagne ni la production.
- Rejouer les tests du dépôt et vérifier les empreintes des résultats
  antérieurs. Documenter les commandes Windows et les limites dans le bilan.
