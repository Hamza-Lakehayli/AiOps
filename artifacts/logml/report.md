# Résultats — V1 Loghub BGL

- **Cible :** `bgl_future_alert_episode` — future BGL alert episode, not server crash.
- **Période du test :** 2005-11-22T17:20:00+00:00 – 2006-01-04T16:00:06+00:00.
- **Cohorte :** 5 % des emplacements, sélection déterministe.
- **Fenêtres :** observation 1800 s, pas 60 s, horizon 600 s.
- **Décisions test :** 379,243; épisodes observés : 1,592; épisodes couverts par la fenêtre d’observation : 155.

## Comparaison sur le test gelé

| Variante | PR-AUC fenêtre | Seuil gelé | Rappel épisodes couverts | Épisodes détectés | Fausses alertes / emplacement-jour | Avance médiane (s) |
|---|---:|---:|---:|---:|---:|---:|
| rule | 0.0092 | 2.0000 | 0.1484 | 23 | 0.2169 | 371.0000 |
| structured | 0.0048 | 0.8360 | 0.0645 | 10 | 1.2645 | 372.0000 |
| hybrid | 0.0034 | 0.2082 | 0.0323 | 5 | 0.4655 | 47.0000 |

Le seuil est choisi sur validation uniquement. Les avertissements à l’instant de l’épisode sont comptés comme tardifs, pas comme anticipations. Une alerte BGL n’est pas un crash serveur.

## Résultats détaillés

### rule

- Fenêtres positives : 512 (0.0014 de prévalence).
- PR-AUC : 0.0092.
- Politique : 1,370 notifications, 1,347 fausses ou répétées.
- Rappel sur tous les épisodes observés : 0.0144.
- Avance médiane/moyenne : 371.0000 / 357.6522 secondes.
- Fenêtres sans anticipation mais avec avertissement à l’instant de l’alerte : 0.

### structured

- Fenêtres positives : 512 (0.0014 de prévalence).
- PR-AUC : 0.0048.
- Politique : 7,861 notifications, 7,851 fausses ou répétées.
- Rappel sur tous les épisodes observés : 0.0063.
- Avance médiane/moyenne : 372.0000 / 395.7000 secondes.
- Fenêtres sans anticipation mais avec avertissement à l’instant de l’alerte : 0.

### hybrid

- Fenêtres positives : 512 (0.0014 de prévalence).
- PR-AUC : 0.0034.
- Politique : 2,895 notifications, 2,890 fausses ou répétées.
- Rappel sur tous les épisodes observés : 0.0031.
- Avance médiane/moyenne : 47.0000 / 181.8000 secondes.
- Fenêtres sans anticipation mais avec avertissement à l’instant de l’alerte : 0.

## Limites

- BGL porte des marqueurs d’alerte au niveau événementiel ; ce jeu n’étiquette pas les crashes de l’application future.
- Les identifiants regroupés sont des localisations BGL, non des identifiants génériques de serveurs.
- Ces résultats historiques ne démontrent ni prévention d’un crash réel ni effet d’une action.
- Le rappel est rapporté à la fois sur les épisodes ayant une fenêtre de précurseurs exploitable et sur tous les épisodes observés.
