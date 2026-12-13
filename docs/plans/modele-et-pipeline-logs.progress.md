# Progress: modèle et pipeline logs

Workspace sans dépôt Git : checkpoints locaux selon T0 du plan. Baseline `LOGML_BASELINE_OK`.

| Tâche | Statut | Tentatives | Preuve |
| --- | --- | --- | --- |
| T0 | DONE | 1 | Imports Python de base réussis ; dépendances et chemins isolés. |
| T1 | DONE | 1 | 4 747 963 lignes, 348 460 alertes, 34 470 messages vides ; 3 tests. |
| T2 | IN PROGRESS | 1 | 3 tests passent ; génération des fenêtres sur l’archive complète lancée. |
| T3 | IN PROGRESS | 1 | Le vrai snapshot Hugging Face renvoie 384 dimensions ; agrégation en cours. |
| T4 | TODO | 0 | |
| T5 | TODO | 0 | |
| T6 | TODO | 0 | |

- T2 : décisions, épisodes et cibles enregistrés par partition pour éviter de lire les cibles de test avant gel.
