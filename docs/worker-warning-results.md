# V5 — Alerte précoce de blocage d’un worker simulé

**Verdict : observation seule (`observe_only`).** Aucun seuil n’a respecté le budget de
1 notification non utile pour 24 heures-worker sur le lot de sélection. Aucune politique
n’a été promue. La cible V5 reste indépendante des épisodes annotés et des scores BGL.

## Protocole

960 runs FIFO de 90 minutes, issus de 4 familles de charge × 3 intensités × 4 profils de
capacité × 20 répétitions. Chaque famille contient 120 runs avec et 120 sans blocage.
Les répétitions sont regroupées par graine : 360 runs pour l’entraînement, 144 pour la
calibration, 108 pour la sélection, 108 pour le test principal et 240 `double_burst`
pour la généralisation, avec des graines inédites.

Les références viennent de la file et des acquittements. Le blocage commence lorsque
la file reste non vide sans complétion pendant 120 s. Il est confirmé 120 s après
ce début ; les délais ci-dessous sont calculés depuis le début. La cible est un début
dans les **10 minutes suivantes**, et une avance de **120 s** est requise pour créditer
un avertissement utile. Le rejeu peut calculer un score pendant un épisode ; ces ticks
sont exclus de l’évaluation de classification. Le délai avant réémission est de 5 minutes
pour chaque méthode. Une phase non observée jusqu’au délai de confirmation est censurée
en l’absence d’un début déjà confirmé.

## Résultats mesurés

Le test principal couvre **64/64 épisodes**, sur 162 h observées dont 135 h scorées.
La généralisation couvre **139/139 épisodes**, sur 360 h observées dont 300 h scorées.
Les scores sont disponibles à temps pour ces épisodes dans ce simulateur ; la difficulté
est de déclencher assez rarement, avec assez d’avance.

Le tableau présente, pour chaque méthode, le seuil **diagnostique figé sur le lot de
sélection** qui y a produit le moins de notifications non utiles. Aucun de ces seuils
n’est admissible. Les numérateurs de rappel couvrent une seule alerte utile par épisode.

| Méthode | Non utiles / 24 h, sélection | Test : anticipés / couverts (et totaux) | Test : non utiles / 24 h | Test : avance médiane | Généralisation : anticipés / 139 | Généralisation : non utiles / 24 h |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Règle, âge > 90 s et tendance sur deux ticks | 15,85 | 17/64 | 17,04 | 151 s | 24/139 | 16,80 |
| Logistique, 99e centile du score | 1,93 | 17/64 | 2,96 | 176 s | 0/139 | 1,40 |
| Boosting, 99e centile du score | 7,11 | 5/64 | 6,96 | 120 s | 0/139 | 6,67 |

L’observation seule n’émet aucune notification. Face à la règle de référence, son écart
de rappel utile est de −26,56 points sur le test principal (IC95 % : −38,89 à −15,62)
et de −17,27 points sur la généralisation (−23,88 à −11,40). Le bootstrap apparié
utilise 1 000 tirages de runs, graine 42, sans tirage exclu. La règle dépasse elle aussi
le budget ; cet écart ne justifie pas son activation.

La précision moyenne du score sur le test est de 0,114 (règle), 0,443 (logistique) et
0,479 (boosting). Les deux candidats battent la prévision constante du taux
d’entraînement (8,03 %) au score de Brier : 0,05377 et 0,05229 contre 0,07392 sur le test.
La calibration sigmoïde repose sur 72 runs avec blocage et 8 935 ticks étiquetés.
Les probabilités concernent uniquement le **risque de blocage simulé dans les 10 min,
pour ce corpus** ; elles ne sont pas utilisées sur le tableau de bord BGL. La meilleure
précision moyenne ne s’est pas traduite par des avertissements utiles sur `double_burst`
au seuil diagnostique.

## Reproduction et pièces

Depuis la racine, après `python -m pip install -r requirements.txt` :

```powershell
python -m logml.worker_benchmark run --out artifacts/worker-v5
```

Cette commande ne dépend ni de Kafka ni d’Ollama. `report.json` contient les métriques
par lot, la censure, les courbes précision-rappel et les tranches de calibration.
`policy.json` donne les seuils essayés ; son empreinte est dans `report.json`.
`decisions.jsonl` contient la trace minute par minute, sans label ; les références
restent dans `corpus/*/truth.jsonl`. `replay.json` présente les exemples de récupération
bénigne et de blocage avec les références dans `replay-reference.json`. Les traces batch
et rejeu sont comparées sur les 108 runs du test principal. La relance sur le même
répertoire vérifie le sceau SHA-256 avant de réutiliser le résultat.

Par exemple, `constant-0.045-brief-41017` revient à une file vide après le ralentissement
sans blocage confirmé. Dans `constant-0.045-prolonged-41017`, un blocage débute à
2 103 s, est confirmé à 2 223 s et se termine à la prochaine complétion, à 2 231 s.
Ces deux traces illustrent le protocole ; les dénominateurs ci-dessus couvrent tout le corpus de test.

Ce corpus est simulé. Les taux d’incident et les latences du simulateur ne sont pas
des mesures de production ; aucune efficacité d’une intervention n’a été évaluée.
