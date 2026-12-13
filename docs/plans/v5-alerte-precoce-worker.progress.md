# Exécution V5 — Alerte précoce worker

Copie locale sans Git. T0 : 6 tests passés. SHA-256 :
- `report.json` : `956ae7c6c55f34bd70d92bf9fcfa36cbb31114e7570b5b71288d929c7ade5985`
- `early-warning/results.json` : `acb42b5f9f2b1f473241df1f962b90944646ca88369d6d7d5da4f181e6cd8d83`
- `v4-warning-quality/policy-selection.json` : `b99bb6d2ff0c220a20e54c0d9b4760c1e8c5bcf528bebbb633c2118cd753013d2`

| Tâche | État | Recette |
|---|---|---|
| T0 | DONE | Référence et empreintes relevées. |
| T1 | DONE | 4 tests : 119/120 s, file vide, censure et 11 observations communes aux deux scénarios. |
| T2 | DONE | 2 tests : conservation FIFO, récupération, reproductibilité et deux issues dans chaque famille sur une graine pilote. |
| T3 | DONE | 3 tests : retards et doublons, couverture 80 %, heartbeat, censure et parité. |
| T4 | DONE | 2 tests : règle, parité des entrées, candidats et garde de calibration. |
| T5 | DONE | 2 tests : dénominateurs 2/3, 1/2, 1/3, répétitions, délai, censure et bootstrap vide. |
| T6 | DONE | 960 runs ; 108 traces de test concordantes, blocage et récupération enregistrés. Publication atomique, réutilisation et génération indépendante vérifiées : 18 fichiers scellés identiques. Verdict `observe_only` : la meilleure fréquence du lot de sélection est 1,93 non utile / 24 h, au-dessus du budget de 1. |
| T7 | DONE | 6 tests dont parité tick par tick et parité de la comparaison sur les artefacts V1. |
| T8 | DONE | API SQLite et Delta testées avec chargements lourds interdits ; anciens contrats verts. Intégration Kafka en recette finale. |
| T9 | DONE | Chromium + vrai Kafka : Delta en surveillance à 360 px, restauration du mode et des 6 colonnes ; comparaison BGL à 1440 px, 12 colonnes ; navigation vers le rapport. SQLite en surveillance également achevé, 35 logs / 773 décisions, 150 ticks conservés identiques à l’oracle. Vérification de parité sur l’export lakehouse déjà généré : 35 logs, 773 décisions, zéro écart. |

## Adaptations

- T7 : le calcul de gravité est partagé dans `logml/windows.py` avec le benchmark V1 (`logml/models.py`). Les fenêtres et sorties communes restent dans les scorers ; le chargement complet demeure identique pour ses appelants.
- T6 : en l’absence de seuil admissible, les seuils les moins coûteux trouvés sur le lot de politique sont publiés comme diagnostics, jamais comme politiques actives. La comparaison bootstrap oppose la politique retenue (`observe_only`) à la règle de référence.
- T9 : la recette navigateur se sert d’une horloge accélérée sans pause entre logs, avec le vrai broker et le scénario BGL gelé.

## Bilan

10 tâches terminées, aucun blocage. Avec `LOGML_DEMO_REAL_KAFKA=1`, **112 tests ont passé** ; trois tests requérant les sessions Spark/MinIO dédiées étaient volontairement désactivés. `node --check` et les 24 tests ciblés après les dernières corrections ont passé, ainsi que les tests simulateur et publication sur la famille `burst` finale. Les trois empreintes BGL correspondent exactement à T0.

| Exigence | État | Preuve |
|---|---|---|
| R1 · Préserver BGL et le contrôle synthétique | MET | Même préfixe et même score de règle ; rapports gelés intacts. |
| R2 · Référence indépendante | MET | Tests de bornes et de récupération FIFO ; vérité séparée par lot. |
| R3 · Causalité | MET | Tests d’arrivée tardive, doublon et manque de données ; 108 runs de parité batch/rejeu. |
| R4 · Comparaison des politiques | MET | Quatre familles mixtes, seuils figés sur le lot de sélection et résultats séparés sur `double_burst`. |
| R5 · Interprétation et calibration | MET | Règle en secondes dans V5 ; calibrage séparé, Brier et comparateur constant publiés. |
| R6 · Surveillance BGL légère | MET | Sans chargeur de forêt, MiniLM ou Qwen dans les tests ; SQLite et Delta terminés via Kafka. |
| R7 · Reproduction | MET | [Rapport worker](../worker-warning-results.md) accessible dans l’interface ; `python -m logml.worker_benchmark run --out artifacts/worker-v5`. |

L’expérience ne sélectionne aucun seuil déployable. Elle ne mesure ni un crash réel ni l’efficacité d’une intervention. Les conteneurs Spark/MinIO n’ont pas été redéployés pour cette V5 ; la parité a été contrôlée sur l’export existant.
