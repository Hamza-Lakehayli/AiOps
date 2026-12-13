# V1 — Pilote local de prévision d’alertes BGL

## Objectif et portée

Ce prototype met en place une chaîne exécutable sur un dataset public : **BGL → parser → fenêtres temporelles → embeddings Hugging Face → classification → rapport et trace des décisions**. Le label représente un épisode d’alerte déclaré dans BGL ; ce n’est pas un label de crash serveur. Le prototype ne contrôle aucun système et ne démontre pas la prévention d’une panne.

## Modèle

- Embeddings : `sentence-transformers/all-MiniLM-L6-v2`, révision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, 384 dimensions, exécuté localement sur CPU.
- Classifieurs : Random Forest entraînées localement ; une forêt reçoit les features numériques, l’autre ces features et l’embedding moyen des logs de la fenêtre.
- Références : règle de volume des sévérités d’alerte, puis forêt numérique. Les trois variantes ont le même split, les mêmes décisions et le même budget de fausses alertes à l’ajustement.
- Fenêtre de logs : 30 minutes, mise à jour minute par minute ; cible : un nouvel épisode d’alerte dans les 10 minutes futures. Les seuils sont choisis sur validation et gelés avant le test.
- Train/validation/test chronologiques : 70/10/20 % sur une cohorte déterministe de 5 % des identifiants de localisation. Entraînement : tous les positifs et au plus cinq fenêtres négatives par positive, seed 42. Validation et test ne sont pas sous-échantillonnés.

## Exécuter

Depuis la racine du projet, avec les dépendances de `requirements-logml.txt` installées et `BGL.zip` à la racine :

```powershell
python -m pytest tests/logml -q
python -m logml run --archive BGL.zip --out artifacts/logml --resume
```

La première exécution calcule les étapes manquantes ; les poids du modèle Hugging Face sont téléchargés si nécessaire. Il faut environ 8 Go d’espace libre pour les matrices et artefacts. `--resume` vérifie les manifestes, les checksums et les dimensions avant de réutiliser les étapes terminées. Sans `--resume`, la chaîne est recalculée. Aucun token HF n’est requis pour le modèle public ; aucun log n’est téléversé.

Pour consulter seulement les résultats déjà produits :

```powershell
Get-Content artifacts/logml/report.md
Import-Csv artifacts/logml/predictions.csv | Select-Object -First 10
```

## Résultats du test gelé

Période test : 22 novembre 2005 – 4 janvier 2006 UTC. La prédiction porte sur 379 243 décisions. Le profil contient 1 592 épisodes d’alerte, dont 155 (9,7 %) ont une couverture jugée exploitable par le protocole de fenêtre. Les seuils ont été sélectionnés sur validation à un budget de référence d’une fausse notification par emplacement-jour.

| Variante | PR-AUC fenêtre | Rappel des épisodes couverts | Rappel de tous les épisodes | Fausses notifications / emplacement-jour | Avance médiane |
| --- | ---: | ---: | ---: | ---: | ---: |
| Règle de sévérité | 0,00917 | 23/155 (14,84 %) | 23/1 592 (1,44 %) | 0,217 | 371 s |
| Forêt numérique | 0,00484 | 10/155 (6,45 %) | 10/1 592 (0,63 %) | 1,264 | 372 s |
| Forêt + embeddings | 0,00339 | 5/155 (3,23 %) | 5/1 592 (0,31 %) | 0,465 | 47 s |

**Conclusion du pilote : les embeddings n’améliorent pas la généralisation sur le test BGL** ; leur PR-AUC et leur rappel par épisode y sont inférieurs à la règle simple. La forêt numérique dépasse également le budget de fausses alertes observé sur le test, malgré son seuil choisi en validation. C’est un résultat expérimental négatif, à conserver tel quel — pas une raison pour retoucher le test.

Une des limites majeures est la faible couverture de précurseurs selon la définition fixée. Les résultats ne prouvent donc pas une prédiction fiable des pannes en général et ne préjugent pas de ce que donnera un classifieur réentraîné sur des logs d’une application et des crashs indépendamment confirmés.

## Artefacts

- `profile.json`, `manifest.json`, `bgl.sqlite` : profil, provenance et événements/labels séparés.
- `splits.json`, `windows_manifest.json` : fenêtres, splits et intégrité des fichiers.
- `embedding_manifest.json`, `embeddings.{train,validation,test}.f32.npy` : snapshot, dimensions, alignement et matrices par partition.
- `frozen_model_manifest.json`, `forest-structured.pkl`, `forest-hybrid.pkl`, `scores.validation.jsonl`, `training-sample.jsonl` : entraînement et seuils gelés.
- `report.md`, `report.json`, `predictions.csv`, `evaluation_manifest.json` : mesure finale de test et trace par décision/variante.

Tous les artefacts calculés sous `artifacts/logml/` sont locaux et ignorés par Git. Garder l’archive BGL originale ; ne pas publier le contenu complet du dataset en la joignant au dépôt.
