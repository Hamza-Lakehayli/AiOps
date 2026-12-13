# Intégrer MLflow au suivi des expériences BGL

Type : FEATURE · expérimentation et traçabilité  
Exécution : `run-atomic-plan` après demande explicite. Suivi : `docs/plans/mlflow-experiment-tracking.progress.md`.

## Objectif

Comparer dans une même interface les résultats de la règle de sévérité, des forêts V1, de la régression V3 et de Qwen, en retrouvant pour chaque résultat son protocole, ses effectifs et son rapport source. L’intégration commence hors ligne : elle publie les artefacts déjà produits localement, sans réentraînement ni nouvel appel Qwen. Après une nouvelle évaluation, la même commande publie les nouveaux résultats. Le rejeu Kafka reste indépendant de MLflow.

| ID | Exigence | Recette | Source |
| --- | --- | --- | --- |
| R1 | Ouvrir une interface locale de suivi des expériences. | Serveur accessible sur `127.0.0.1:5000` ; les résultats restent visibles après redémarrage. | Demande |
| R2 | Comparer les variantes sans confondre leurs protocoles. | Les rapports existants V1, V3 et Qwen sont consultables ; la taille du test et le dénominateur des métriques sont visibles. | Dérivée : rendre la comparaison interprétable |
| R3 | Republier sans réexécuter une expérience ni multiplier les runs. | Deux publications du même rapport ne créent pas de doublons ; un changement de contenu crée une exécution distincte. | Dérivée : réutiliser les résultats gelés |
| R4 | Préserver le fonctionnement actuel. | Kafka, le mode rapide, l’inférence Qwen et l’évaluation locale restent utilisables sans installation ou serveur MLflow. | Dérivée : ne pas ajouter de dépendance à la démonstration |

## Décisions

- **Un service local séparé.** MLflow sert au suivi des expériences, pas au stockage des logs. Utiliser une base SQLite **dédiée à MLflow** pour les métadonnées et un dossier local pour les artefacts. Cela ne change pas la migration prévue de la chaîne analytique BGL vers Spark/Delta. Les résultats produits ultérieurement sur Spark pourront utiliser le même contrat de publication, en identifiant le moteur et la version des données.
- **Trois expériences, des runs indépendants :** `bgl-v1` (une entrée par variante), `bgl-v3` (une entrée par variante), `bgl-qwen` (une entrée par split et type de panneau pour Qwen). Ne jamais présenter `23/155` et `23/78` comme des mesures sur le même dénominateur ; ne pas assimiler le panneau cas/témoins Qwen à un test complet. La première version ne publie pas la télémétrie Kafka en continu, ne trace pas les prompts et ne charge aucun modèle depuis MLflow.
- **Provenance et données.** Ajouter des tags `protocol`, `split`, `variant` ou `panel`, `data_engine` lorsque prouvé, `source_sha256`, et un identifiant stable d’import. Enregistrer les effectifs et seuils associés. Importer les rapports agrégés et les manifestes autorisés ; ne pas publier les bases, les poids, les traces individuelles, les messages bruts ou les réponses Qwen contenant des citations. Inspecter les clés du manifeste avant publication ; copier une version filtrée si nécessaire.

## Points d’intégration vérifiés

- V1 : `logml/evaluate.py::evaluate_test` écrit `artifacts/logml/report.json` et lit `frozen_model_manifest.json`.
- V3 : `logml/early_warning.py::evaluate` écrit `artifacts/logml/early-warning/results.json` ; `train` produit `manifest.json` dans ce même dossier.
- Qwen : `logml/qwen_benchmark.py::save_report` écrit `artifacts/logml/v4-warning-quality/qwen-comparison.json`. Le journal `qwen-decisions.jsonl` n’est pas nécessaire à l’import.
- Python local : 3.13 ; MLflow n’est pas installé. La version 3.18.0 est disponible dans l’index. Tester le serveur dans un environnement séparé avant de figer la dépendance.
- Références : [serveur de suivi MLflow](https://mlflow.org/docs/latest/self-hosting/architecture/tracking-server/), [stockage des métadonnées](https://mlflow.org/docs/latest/self-hosting/architecture/backend-store/), [client de suivi](https://mlflow.org/docs/latest/api_reference/python_api/mlflow.client.html).

## Tâches

### T0 — Consigner le point de départ
- Couvre : R4. Dépend de : aucune. Risque : faible.
- Fichiers : suivi d’exécution.
- Vérifier la présence des trois rapports, consigner leurs empreintes et exécuter `python -m pytest tests/logml tests/logml_demo -q`. Ne pas initialiser Git si le dossier n’est pas versionné ; dans un dépôt existant, conserver le travail local et utiliser `plan/mlflow-experiment-tracking`.
- Recette : tests existants verts et fichiers sources inchangés.
- Commit si applicable : `chore: record MLflow integration baseline`.

### T1 — Démarrer un serveur de suivi local isolé
- Couvre : R1, R4. Dépend de : T0. Risque : élevé.
- Fichiers : `requirements-mlflow.txt`, `docs/mlflow-tracking.md`.
- Épingler `mlflow==3.18.0` après installation réussie dans un environnement dédié. Démarrer depuis la racine avec `python -m mlflow server --host 127.0.0.1 --port 5000 --backend-store-uri sqlite:///artifacts/logml/mlflow/tracking.db --artifacts-destination artifacts/logml/mlflow/artifacts` après création du dossier parent. Vérifier que la base et les artefacts ne sont pas suivis par Git (le dossier parent est déjà ignoré). Documenter ce démarrage et l’arrêt du seul serveur de suivi.
- Recette : `Invoke-WebRequest http://127.0.0.1:5000/ -UseBasicParsing` retourne 200. Créer une expérience de vérification et la retrouver après un redémarrage avec les mêmes chemins.
- Repli : si le serveur ne peut pas démarrer sous le Python local, essayer dans un environnement Python 3.12 séparé ; si seul le lancement natif Windows bloque, utiliser un service local conteneurisé avec stockage persistant et port lié à `127.0.0.1`. Le chemin d’exécution de la démo ne change pas.
- Commit si applicable : `feat: add isolated local MLflow server setup`.

### T2 — Normaliser les rapports versionnés
- Couvre : R2. Dépend de : T0. Risque : faible.
- Fichiers : `logml/tracking_records.py`, `tests/logml/test_tracking_records.py`.
- Transformer les rapports en enregistrements composés du nom d’expérience, du run, de tags, de paramètres, de métriques finies et d’une liste explicite d’artefacts. V1 : AP, épisodes anticipés et couverts, faux avertissements et avance. V3 : mêmes grandeurs disponibles, en distinguant les épisodes anticipés avec ≥ 60 s d’avance. Qwen : tentatives, réponses valides, rejets, abstentions et latences médiane/P95 par split et panneau. Ne pas transformer une métrique indisponible en zéro ; conserver l’effectif qui explique son absence.
- Recette : `python -m pytest tests/logml/test_tracking_records.py -q`. Vérifier sur les rapports locaux 23/155 en V1, 23/78 pour la règle en V3, 14/56 réponses valides en additionnant les panneaux Qwen et l’absence de rappel lorsque le dénominateur est nul.
- Commit si applicable : `feat: normalize BGL benchmark records for tracking`.

### T3 — Publier les résultats existants et les nouvelles évaluations
- Couvre : R2–R4. Dépend de : T1, T2. Risque : élevé.
- Fichiers : `logml/tracking.py`, `tests/logml/test_tracking.py`.
- Ajouter `python -m logml.tracking publish --tracking-uri http://127.0.0.1:5000 --artifacts artifacts/logml`. Utiliser un `MlflowClient` explicite et l’importer seulement dans la commande. Une empreinte de l’enregistrement normalisé et de ses artefacts identifie chaque run ; chercher un run terminé portant cette empreinte avant d’en créer un. En cas d’échec, signaler l’erreur et marquer l’import commencé en échec, pour qu’une reprise puisse publier sa version complète. Documenter la publication séquentielle ; les imports simultanés ne font pas partie de la première version. Le serveur indisponible doit provoquer un message clair et un code non nul uniquement pour l’exporteur, sans altérer les rapports ni les artefacts d’entraînement.
- Recette : `python -m pytest tests/logml/test_tracking.py -q`. Publier deux fois sur le vrai serveur, vérifier les mêmes identifiants et effectifs la seconde fois ; changer une copie de rapport et vérifier qu’elle crée un run distinct. Confirmer qu’aucun fichier non autorisé n’est présent.
- Repli : si le transfert d’artefacts via le serveur ne fonctionne pas dans l’environnement local, utiliser le stockage d’artefacts local documenté par MLflow, côté client et serveur sur la même machine, puis refaire le test de lecture depuis l’interface.
- Commit si applicable : `feat: publish reproducible BGL experiments to MLflow`.

### T4 — Vérifier la démonstration et documenter l’usage
- Couvre : R1–R4. Dépend de : T3. Risque : faible.
- Fichiers : `docs/mlflow-tracking.md`, `docs/demo-kafka.md`, suivi d’exécution.
- Expliquer quand publier après les commandes d’évaluation existantes, comparer plusieurs runs dans une même expérience et interpréter les dénominateurs. Depuis le guide Kafka, lier le mode d’emploi MLflow. Ne pas ajouter de bouton au tableau de bord dans cette phase.
- Recette : avec MLflow ouvert, retrouver provenance et rapports dans les trois expériences. Avec MLflow arrêté, rejouer le clip rapide et retrouver 35 lignes. Relancer `python -m pytest tests/logml tests/logml_demo -q` et consigner les résultats et limites dans le suivi.
- Commit si applicable : `docs: verify and document MLflow experiment tracking`.

## Traçabilité

| Exigence | Vérification |
| --- | --- |
| R1 | T1 : persistance et accès ; T4 : consultation. |
| R2 | T2 : valeurs et dénominateurs ; T3–T4 : rapports et interface. |
| R3 | T3 : publication répétée et nouvelle empreinte. |
| R4 | T0 : baseline ; T3 : panne isolée ; T4 : rejeu sans MLflow. |

**Phase ultérieure, hors de ce plan :** journalisation automatique en fin de run, registre de modèles, suivi des appels Qwen en temps réel, serveur partagé et migration Spark/Delta. Chacun doit répondre à un besoin mesuré avant d’être ajouté au chemin de démonstration.
