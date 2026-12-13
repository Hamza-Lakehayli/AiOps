# Worker V6 — Pourquoi le contrôleur reste en observation

Le [gel de développement](../artifacts/v6/worker-fit/report.json) sépare 360 charges d’apprentissage, 180 de calibration et 216 de sélection. La régression logistique de base remporte la sélection à la marge brute 0,5920154164747589 : 6 anticipations sur 130 épisodes, 11 notifications non utiles en 324 h. La règle ne se qualifie pas. Chaque exécution utilise une graine distincte. Les mesures s’arrêtent strictement avant la décision ; un blocage est confirmé indépendamment après 120 s sans acquittement avec travail en attente.

| Évaluation de la logistique | Charges | Heures observées / calculables | Épisodes / occasions | Utiles / émises | Non utiles par 24 h | Avance médiane |
|---|---:|---:|---:|---:|---:|---:|
| Principal | 288 | 432 / 360 | 167 / 144 | 10 / 18 | 0,444 | 258 s |
| Double pic | 120 | 180 / 150 | 72 / 60 | 9 / 17 | **1,067** | 157 s |
| Principal, télémétrie dégradée | 288 | 432 / 283,2 | 167 / 100 | 4 / 7 | 0,167 | 259 s |
| Double pic, télémétrie dégradée | 120 | 180 / 118 | 72 / 45 | 3 / 5 | 0,267 | 142 s |

La dégradation combine pertes, retards, doublons et interruption de trois minutes. Elle réduit aussi les occasions de détection. Aucune émission sur mesure périmée. Sur données propres, le score de Brier est meilleur que la fréquence constante (0,0559 contre 0,0605 puis 0,0556 contre 0,0607). Cela ne suffit pas : huit émissions non utiles en 180 h dépassent le plafond. Sur le test principal, le gain de rappel contre la règle diagnostique est négatif (IC 95 % : −12,82 à −1,32 points, 1 000 tirages par charge, aucun exclu). La règle anticipe 22/167, mais coûte 16,17 émissions non utiles par jour.

Le boosting enrichi anticipe 17/167 puis 8/72 avec 0,44 puis 0,93 émission non utile par jour. Le sélectionner après le test invaliderait la comparaison. Le [verdict scellé](../artifacts/v6/worker-test/eligibility.json) reste `observe_only`. Les courbes précision–rappel, les classes de calibration et les durées par lot y figurent. Sur le test principal, l’inférence des cinq méthodes par charge prend 19,71 ms en médiane, 139,22 ms au 95e centile, sous charge partagée.
