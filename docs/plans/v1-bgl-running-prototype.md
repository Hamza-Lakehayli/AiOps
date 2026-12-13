# V1 — Prototype local de prévision d’alertes BGL

Type: NEW PROJECT  
Executor: `run-plan`, uniquement sur demande explicite d’exécution. Progression locale : `docs/plans/v1-bgl-running-prototype.progress.md`.

## Objectif

Démontrer la chaîne complète **BGL.zip → logs normalisés → fenêtres → embeddings Hugging Face → Random Forest → prédictions et résultats lisibles**. La cible est un **futur épisode d’alerte BGL**, pas un crash serveur. Ce jalon ne choisit pas l’application finale et ne déclenche aucune action ou notification externe.

## Exigences

| ID | Exigence | Vérification lors de l’exécution |
| --- | --- | --- |
| R1 | Réutiliser le vrai corpus local et le prétraitement existant. | `profile.json` confirme 4 747 963 lignes ; les labels et les features restent séparés ; le split temporel est consigné. |
| R2 | Utiliser le modèle Hugging Face convenu, sans simulation présentée comme un résultat réel. | `python -m logml encode-smoke` montre MiniLM et 384 dimensions ; le manifeste identifie le snapshot et le cache utilisé. |
| R3 | Comparer un seuil simple, une forêt structurée et une forêt hybride. | Rapport du même test gelé avec métriques des trois variantes ou indisponibilité explicitement justifiée. |
| R4 | Montrer des sorties compréhensibles pour la soutenance. | Rapport agrégé et export des décisions datées avec scores, seuils, résultat observé et avance éventuelle. |
| R5 | Pouvoir rejouer le prototype localement avec une procédure simple. | Une commande enchaîne les étapes, affiche leur progression et écrit les artefacts, avec une option de reprise documentée. |

## État de départ et décisions

- Le [plan de référence](modele-et-pipeline-logs.md) fixe les règles de parsing, les bornes temporelles, les features, les labels et l’évaluation. Ne pas le modifier pour adapter les métriques à un résultat.
- `BGL.zip` est présent. `logml/bgl.py` et `logml/windows.py` ont produit le profil complet et les fenêtres d’une cohorte de 5 % : 2 752 247 fenêtres d’entraînement, 177 524 de validation et 379 243 de test. Le module `logml/embeddings.py` est présent ; seule une fumée préalable sur le vrai modèle a confirmé la sortie 384D. Aucun résultat de la forêt hybride ou de son évaluation n’existe encore.
- HF : `sentence-transformers/all-MiniLM-L6-v2` gelé, révision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, CPU. Forêts scikit-learn, mêmes colonnes structurées et mêmes exemples pour les deux variantes ; seule la présence de l’embedding change. Pas de LLM génératif.
- Observation de 30 minutes, cadence d’une minute, horizon de 10 minutes, séparations chronologiques gelées. Un avertissement opérationnel doit précéder strictement le début de l’épisode. Le test est intégral dans la cohorte prédéfinie ; aucune sélection à partir de ses scores.
- **Budget calcul V1** : encoder les vecteurs uniques par lots, écrire les agrégats dans des fichiers par partition via `memmap` (environ 5,1 Go pour les trois matrices seules). Prévoir au moins 8 Go libres en sortie pour une exécution complète. Pour l’entraînement des deux forêts, prendre tous les positifs de train et au plus cinq négatifs par positif, sélection déterministe de seed 42, sans remplacement. Enregistrer les mêmes clés d’entraînement pour les deux variantes. Ne pas échantillonner validation ni test ; seuils ajustés uniquement sur validation. Ce plafonnement concerne l’ajustement, pas la couverture du test.
- Ne pas initialiser Git ni réécrire les cahiers des charges Word lors de ce jalon. Ne jamais envoyer les logs BGL au Hub : télécharger les poids, puis encoder localement.

## Tâches à lancer ultérieurement

### T0 — Vérifier le point de reprise
- Implements: R1, R5. Depends on: none. Risk: low.
- Files: `docs/plans/v1-bgl-running-prototype.progress.md`.
- Do: vérifier le checksum de l’archive, le profil, le manifeste de splits et l’existence des trois paires décisions/cibles ; noter l’espace disque et les imports Python. Si une sortie est absente ou incompatible, régénérer `profile` et `windows` dans un dossier de sortie distinct, sans écraser l’archive.
- Check: `python -m pytest tests/logml/test_bgl.py tests/logml/test_windows.py -q` → tests verts et point de reprise identifié.
- Commit: `chore: verify v1 starting state` si un dépôt Git existe déjà.

### T1 — Produire les embeddings réels
- Implements: R2. Depends on: T0. Risk: high.
- Files: `logml/embeddings.py`, `tests/logml/test_embeddings.py`.
- Do: vérifier la fumée du snapshot, puis encoder les trois partitions et vérifier l’alignement par checksum de chaque fichier de décisions. Conserver le temps CPU et les compteurs de messages uniques.
- Check: `python -m logml encode-smoke` → 384 dimensions ; `python -m logml embed --out artifacts/logml` → `embedding_manifest.json` et trois matrices alignées.
- Fallback A: utiliser le snapshot exact déjà mis en cache si la connexion HF est indisponible.
- Fallback B: si l’espace disque est insuffisant, encoder chaque partition dans un répertoire de sortie disposant d’au moins 8 Go ; si seule la mémoire vive manque, lots de 8 et `memmap`. Si le vrai modèle reste inaccessible, poursuivre A/B et noter que la V1 hybride n’est pas validée.
- Commit: `feat: materialize the pinned Hugging Face BGL embeddings` si Git est disponible.

### T2 — Ajuster puis geler les trois variantes
- Implements: R3. Depends on: T0 pour la règle et la forêt structurée ; T1 pour la forêt hybride. Risk: high.
- Files: `logml/models.py`, `logml/__main__.py`, `tests/logml/test_models.py`.
- Do: entraîner les deux forêts avec les mêmes clés plafonnées de train. Choisir les seuils sur la validation complète, selon le budget et le cooldown du plan de référence. Vérifier qu’aucune cible test n’est lue à l’ajustement. Persister les versions, features, clés et paramètres gelés.
- Check: `python -m pytest tests/logml/test_models.py -q` et `python -m logml train --out artifacts/logml` → `frozen_model_manifest.json`, trois seuils et deux forêts si T1 est validé.
- Fallback: si le temps de calcul dépasse le budget, réduire à 60 arbres pour **les deux** forêts avant toute évaluation test ; noter cette variante dans le manifeste, sans réduire ni réutiliser le test pour régler le modèle.
- Commit: `feat: train and freeze the three BGL pilot variants` si Git est disponible.

### T3 — Évaluer sur la période de test et exporter une trace
- Implements: R3, R4. Depends on: T2. Risk: high.
- Files: `logml/evaluate.py`, `logml/__main__.py`, `tests/logml/test_evaluate.py`.
- Do: scorer le test complet. Produire `report.md`, `report.json` et `predictions.csv` : date UTC, emplacement, variante, score, seuil, décision, début d’épisode associé et avance en secondes. Présenter PR-AUC, rappel par épisode, fausses alertes par emplacement-jour surveillé et délai médian, avec effectifs. Pour la soutenance, montrer un exemple anticipé et un cas manqué ou un faux avertissement si ces cas existent ; ne pas modifier les mesures globales pour choisir un exemple.
- Check: `python -m pytest tests/logml/test_evaluate.py -q` et `python -m logml evaluate --out artifacts/logml --split test` → rapports et CSV, sans envoi ni action externe.
- Fallback: si une métrique est indéfinie (pas de positifs, pas d’épisode anticipé), afficher `n/a` et les effectifs ; ne pas produire de valeur inventée. Si C n’a pas tourné, indiquer que la comparaison avec le texte est incomplète.
- Commit: `feat: report frozen BGL results and replayable prediction traces` si Git est disponible.

### T4 — Rendre la démo lançable en une commande
- Implements: R4, R5. Depends on: T3. Risk: low.
- Files: `logml/__main__.py`, `docs/logml-pilot.md`, `tests/logml/test_cli.py`.
- Do: ajouter `run` qui enchaîne profil, fenêtres, embeddings, entraînement et évaluation dans l’ordre. `--resume` ne réutilise que des artefacts complets correspondant à l’archive et aux manifestes courants ; rejouer l’étape incomplète et ses dépendants. Afficher les chemins des résultats et les limites de portée. Dans le guide, distinguer le recalcul complet de la lecture rapide du rapport déjà généré.
- Check: `python -m logml run --help` → `--archive`, `--out`, `--resume` ; `python -m logml run --archive BGL.zip --out artifacts/logml --resume` → termine avec liens vers rapport et CSV ou avec une étape clairement identifiée en échec.
- Commit: `docs: ship the reproducible BGL v1 demo entry point` si Git est disponible.

## Recette finale

1. `python -m pytest tests/logml -q` passe.
2. La commande `run` produit ou récupère des artefacts cohérents ; vérifier manuellement que les lignes rapportées dans le CSV correspondent au rapport agrégé.
3. Le rapport affiche les résultats de la règle, de la forêt structurée et de la forêt hybride, ou explique clairement toute variante manquante. La V1 hybride n’est achevée que si le vrai modèle HF a contribué au score évalué.
4. La soutenance peut montrer en moins de deux minutes : l’entrée BGL, une fenêtre de décision, les scores d’exemple et la comparaison globale. Afficher la distinction **alerte enregistrée vs crash confirmé**.

| Exigence | Tâches | Preuve finale |
| --- | --- | --- |
| R1 | T0 | Profil, manifestes et tests de parsing/fenêtres |
| R2 | T1 | Fumée HF et manifeste d’embeddings |
| R3 | T2, T3 | Manifeste gelé et rapport de test |
| R4 | T3, T4 | Rapport et trace datée |
| R5 | T0, T4 | Tests et procédure reproductible |

**Hors périmètre :** choix de l’application de démo, Kafka/Spark/Delta pour cette V1 locale, LLM génératif, dashboard supplémentaire, remédiation, affirmation de prédiction de panne.
