# Spécification — Plateforme de surveillance et d’alerte précoce à partir des logs

Référence active · Décembre 2026 · Remplace le périmètre de `SPEC-v3.md`.

## 1. Objectif et périmètre

Construire une plateforme qui collecte les logs, en affiche la gravité et évalue la possibilité d’anticiper des alertes. La démonstration actuelle utilise BGL. Une application minimale, dédiée à l’émission de logs structurés, remplacera l’ancien cas d’étude documentaire. L’application métier, l’extraction de factures, l’OCR, la prédiction d’OOM et les actions automatiques de prévention sortent du périmètre.

L’application de test doit produire des scénarios reproductibles : fonctionnement normal, pic d’activité bénin, avertissements répétés, dégradation progressive suivie ou non d’un incident simulé. Le générateur et le rythme sont configurables. On conserve un journal de référence distinct des messages transmis au prédicteur pour distinguer ce qui est observé, ce qui est prévu et ce qui est simulé.

## 2. Architecture actuelle et cible

- Actuel : BGL → parsing → SQLite (événements et annotations séparés) → rejeu → Kafka → consommateur Python → calcul des scores → FastAPI et tableau de bord. Un observateur révèle les épisodes de référence au fil du rejeu.
- Cible : rejeu BGL ou application de test → Kafka → Spark Structured Streaming et Spark SQL → Delta Lake sur MinIO. Bronze conserve les événements reçus et leur provenance ; Silver normalise, déduplique et isole les entrées invalides ; Gold stocke les agrégats, fenêtres et résultats utiles à l’analyse.
- SQLite sert de référence de migration. Avant de basculer, comparer les sorties Spark/Delta au rejeu actuel sur le même extrait. Vérifier ensuite la reprise et le comportement sur un flux plus volumineux. Le consommateur de démonstration et la file Qwen restent indépendants des traitements Spark tant qu’une bascule du chemin de scoring n’a pas été validée.

## 3. Exigences fonctionnelles

| ID | Exigence | Recette |
| --- | --- | --- |
| PF-01 | Rejouer le clip BGL en conservant ordre, horodatage et identité du run. | Consommer 35/35 logs sur le broker et comparer leurs identifiants et dates à la source. |
| PF-02 | Produire des logs JSON depuis une application de test légère et configurable. Chaque événement porte au minimum un identifiant, un identifiant de run, une source, un horodatage UTC, un niveau et un message. | Rejouer deux fois un même scénario avec la même graine ; vérifier séquence, niveaux et contenu normalisé. |
| PF-03 | Conserver les annotations BGL et les incidents du scénario hors des entrées du scoring. | Vérifier les messages Kafka et les données remises aux modèles ; un changement de vérité terrain ne doit pas modifier le score d’un même instant. |
| PF-04 | Calculer les scores classiques à partir des données disponibles avant le tick ; afficher un état neutre en l’absence de fenêtre exploitable. | Vérifier les bornes temporelles, l’absence de score à vide et la parité entre les deux boutons. |
| PF-05 | Présenter les logs, KPI, états Normal/Alarmant/Critique, vérifications simulées, scores et seuils par log, graphique et benchmark dans des vues distinctes. | Vérifier le rejeu, l’actualisation, l’arrêt et la relance sur bureau et mobile. |
| PF-06 | Proposer un mode modèles seuls et un mode avec agents Qwen. Le second classe les indices, rend une décision et valide ses citations. | Pour les 35 lignes BGL, vérifier les 33 fenêtres et la vidange après Kafka, sauf arrêt demandé. Distinguer résultats valides, rejets et réponses tardives. |
| PF-07 | Ingérer Kafka dans Spark, alimenter les tables Delta Bronze/Silver/Gold et tracer les entrées invalides dans une quarantaine. | Comparer les volumes, identifiants, horodatages, fenêtres et scores au chemin de référence ; documenter les écarts avant bascule. |
| PF-08 | Comparer la règle, les modèles et Qwen en distinguant erreurs déjà observées, prévisions et incidents de référence. | Publier la couverture, le rappel par épisode, l’avance et les fausses notifications ; pour Qwen, publier aussi la part de réponses valides, les abstentions et la latence. |

## 4. Exigences non fonctionnelles

| ID | Exigence | Recette |
| --- | --- | --- |
| PNF-01 | Reproductibilité : versionner scénarios, jeux, variables, modèles et seuils. | Reproduire les résultats à partir des manifestes et consigner les versions utilisées. |
| PNF-02 | Disponibilité : le mode rapide fonctionne sans Ollama ; la file Qwen ne bloque pas Kafka. | Tester Qwen indisponible et annuler une file après la fin du rejeu. |
| PNF-03 | Intégrité : tracer offsets et checkpoints Spark, sans perte ni doublon dans le scénario de reprise testé. | Interrompre puis reprendre un traitement et réconcilier les sorties avec la source. |
| PNF-04 | Performance : mesurer débit, retard, latence P50/P95, RAM et disque. | Utiliser un lot représentatif au-delà des 35 lignes ; fixer les cibles à partir des mesures, non du clip. |
| PNF-05 | Sécurité : données publiques ou synthétiques, inférence locale, aucun outil ni action accessible aux agents. | Contrôler les champs transmis et vérifier qu’aucune décision Qwen ne déclenche une action. |
| PNF-06 | Lisibilité : ne pas dépendre uniquement de la couleur et distinguer les horloges de traitement. | Afficher des libellés lisibles à 360 et 1 280 px ; distinguer retard en temps simulé et délai technique. |

## 5. Jalons et validation

1. **Réalisé :** prototype BGL, comparaison V1/V3, tableau de bord et intégration expérimentale Qwen.
2. **À réaliser :** générateur et source applicative de logs ; scenarios sains et incident simulé avec vérité terrain séparée.
3. **À réaliser :** ingestion Spark et tables Delta en parallèle ; parité BGL puis essais de reprise et de charge avant bascule.
4. **À réaliser :** intégration de la source de test et soutenance. Présenter les résultats mesurés, les résultats négatifs et les limites du protocole. Un incident simulé ne démontre pas une panne réelle ni une prévention effective.
