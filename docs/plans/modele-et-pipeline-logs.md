# Modèle Hugging Face et traitement des logs
Type: NEW PROJECT  
Executor: `run-plan`. Progression locale : `docs/plans/modele-et-pipeline-logs.progress.md`, hors Git.

## Exigences

| ID | Exigence | Vérification | Source |
| --- | --- | --- | --- |
| R1 | Fixer le modèle et la méthode de travail sans choisir l’application de démo. | Le modèle et les règles ci-dessous sont explicites ; aucun code spécifique à une application n’est introduit. | Utilisateur |
| R2 | Employer un modèle Hugging Face pour traiter le texte. | `python -m logml encode-smoke` encode des textes courts et vérifie le modèle, la révision et les 384 dimensions. | Utilisateur |
| R3 | Commencer avec BGL et distinguer ses alertes d’un crash serveur. | `python -m logml profile --archive BGL.zip --out artifacts/logml` produit un profil, un manifeste et une couverture ; la cible est `bgl_future_alert_episode`. | Projet, confirmé dans les cahiers des charges |
| R4 | Comparer la valeur ajoutée du texte à des références solides. | `python -m logml evaluate --out artifacts/logml --split test` produit des métriques comparables pour une règle, une forêt structurée et une forêt hybride, ou documente pourquoi un résultat est indéterminé. | Dérivé : montrer l’intérêt du modèle et éviter d’attribuer un gain aux embeddings sans comparaison |
| R5 | Rejouer la prédiction sans fuite ni action réelle. | `python -m pytest tests/logml -q` vérifie les frontières temporelles, la disponibilité exacte des événements et la séparation données/labels ; le rejeu est en observation seule. | Dérivé : une alerte future ne peut être utilisée pour construire ses propres entrées |
| R6 | Pouvoir adapter la méthode à des logs applicatifs plus tard, sans transférer le modèle BGL. | Le manifeste et les artefacts portent source, type d’entité, cible, fenêtres et versions. Le protocole décrit le remplacement du parser et des labels. | Utilisateur : application à décider plus tard |

## Décision retenue et résultat attendu

**Pipeline retenu : logs structurés → messages normalisés → embeddings Hugging Face → agrégation temporelle + features numériques → classificateur binaire Random Forest.** Modèle Hugging Face : [`sentence-transformers/all-MiniLM-L6-v2`](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2), révision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, gelé, local sur CPU. Modèle de texte prévu pour le pilote BGL en anglais, sortie de 384 dimensions. Ce n’est pas un détecteur de panne préentraîné : **le classificateur est entraîné par nous sur des fenêtres étiquetées**. Pas de fine-tuning du modèle d’embeddings, de régression logistique ni de LLM génératif pour ce jalon.

**Comparaison sur les mêmes fenêtres** : (A) règle basée sur le nombre de `WARNING`, `SEVERE`, `ERROR`, `FATAL`, `FAILURE` ; (B) Random Forest sur signaux numériques uniquement ; (C) la même famille de classificateur sur signaux numériques + embedding de fenêtre. B vs C mesure l’apport du texte. Si C n’apporte pas d’amélioration opérationnelle mesurable, conserver cette conclusion et recommander B ou A pour l’usage en direct ; ne pas supprimer C de l’évaluation.

**Outils du pilote** : Python 3.13, Sentence Transformers 6.2.0, PyTorch 2.15.0, NumPy 2.4.4, scikit-learn 1.9.1, pytest 9.1.1 ; vérifiés comme installés dans l’environnement courant (import complet et chargement du modèle à tester). SQLite/JSONL et ZIP dans la bibliothèque standard. Kafka/Spark/Delta restent l’architecture du module Big Data, **mais on ne les démarre pas pour figer et évaluer ce prototype local**. Si Spark MLlib est obligatoire, comparer ensuite une forêt MLlib avec les mêmes features et splits dans un environnement Spark ; ne pas prétendre que les résultats du prototype scikit-learn valent pour MLlib.

## Contexte et contrat

- `BGL.zip` existe à la racine, membre `BGL.log`, SHA-256 attendu `d67fd82a711aea0157a9b83175892c6ee60e384a2ddf5bc51f39118453816da8`. Source : [Loghub BGL](https://github.com/logpai/loghub/tree/master/BGL), [archive Zenodo](https://zenodo.org/records/8196385). Scan précédent : 4 747 963 lignes, 348 460 marquées alerte et 34 470 sans message, conservées. Le projet contient des specs, pas encore de code ni de dépôt Git sur ce workspace.
- **Parser** : neuf champs d’en-tête, dernier texte facultatif. Temps canonique : epoch entier UTC, emplacement BGL pris tel quel pour grouper, pas une identité de serveur généraliste. Contrats séparés : `events(event_id, ts, location, level, component, message)` ; `labels(event_id, ts, location, category)` ; seul le second reçoit le premier token BGL différent de `-`. `event_id` = `bgl:` + numéro de ligne source pour ce dataset. Pas de label dans l’API de features.
- **Nettoyage du texte** : remplacer les IPv4 et identifiants hexadécimaux explicites par des jetons, puis les nombres isolés par `<NUM>`, replier les espaces, préserver les mots et les négations, ne pas inclure emplacement brut, identifiants, timestamps ni marqueur BGL. Utiliser le message et le composant normalisés pour l’embedding ; si texte vide, ne pas encoder et compter l’absence de texte. Les données chiffrées utiles restent des signaux structurés séparés.
- **Exemple de décision** : pour `t=10:00`, calculer les features sur `[t−W,t)` et prendre le label uniquement dans `[t,t+H)`. Départ du pilote : `W=30 min`, pas de `1 min`, `H=10 min`. Évaluer la couverture à `W=5 min` et `W=30 min` sur le développement ; ne pas choisir une nouvelle variante à partir du test. Une alerte est le **début** d’un épisode à un emplacement : regrouper les lignes d’alerte consécutives séparées de cinq minutes ou moins. Un même épisode peut marquer plusieurs décisions positives mais ne compte qu’une fois dans le rappel opérationnel.
- **Cadence du pilote** : une décision par `(location,t)` à chaque tick minute où au moins un log est présent dans la fenêtre `[t−W,t)`. Ne générer que l’union des intervalles de ticks activés par les logs (`ts < t ≤ ts+W`), pas la grille « tous les emplacements × toutes les minutes ». Un épisode est couvert s’il existe au moins un tick admissible avec un délai strictement positif inférieur à `H` avant son début. Rapporter le rappel sur tous les épisodes observés et sur les seuls épisodes couverts ; la couverture W5/W30 se mesure en sondant les ticks précédant les épisodes, sans matérialiser toutes les fenêtres des deux variantes. L’évaluation principale inclut les décisions telles qu’elles existent en direct ; ne pas filtrer les entrées à partir des labels. Rapporter séparément les avertissements pendant un épisode.
- **Features numériques** : `n_logs`, `n_warning`, `n_severe`, `n_error`, `n_fatal`, `n_failure`, `n_components`, `message_missing_fraction`, `seconds_since_last_log`. Pour C, ajouter la moyenne des vecteurs normalisés des messages non vides de la fenêtre, une seule contribution par occurrence ; vecteur nul si aucun message. Encodage par lots de messages courts uniques, cache indexé sur version du normaliseur, révision du modèle et texte normalisé. Ne pas concaténer toute la fenêtre : le modèle tronque les entrées longues.
- **Splits** : frontières UTC à 70 % et 80 % de la durée observée arrondies à la minute ; purge de toute fenêtre dont l’observation ou l’horizon dépasse sa partition et des épisodes qui traversent une frontière. Geler les frontières et la taille de la cohorte avant entraînement. Le profil de corpus peut auditer la couverture chronologique, mais aucune décision de sélection ou d’ajustement ne s’appuie sur les métriques du test.
- **Charge contrôlée** : premier benchmark ML sur 5 % d’emplacements sélectionnés par `int(SHA256(location)[:8],16) % 100 < 5` (même filtre partout ; profil de corpus complet). Si développement/validation ont moins de 30 épisodes éligibles ou manquent d’une classe, étendre une seule fois à 20 % avant l’évaluation. Si cela reste insuffisant, publier « données insuffisantes » avec les compteurs, ne pas fabriquer de score. Un essai cible les ressources disponibles et ne remplace pas une affirmation à l’échelle du corpus entier.

## Tâches

### T0 — Vérifier l’environnement et isoler les sorties
- Implements: R1, R5 (enabler). Depends on: none. Risk: low.
- Files: `.gitignore`, `requirements-logml.txt`.
- Do: enregistrer baseline Python et Git ; si déjà dans un dépôt propre, créer la branche `plan/modele-et-pipeline-logs`. Sinon ne pas initialiser de dépôt sans accord : noter `no git` et poursuivre avec checkpoints de progression. Ignorer `BGL.zip`, `artifacts/logml/`, `.venv-logml/` et le fichier de progression. Épingler les versions ci-dessus dans le fichier de dépendances. En cas d’import indisponible, utiliser un environnement virtuel dédié et installer depuis le fichier, sans modifier le Python global.
- Check: `python -c "import sqlite3,zipfile,numpy,pytest,sklearn; print('LOGML_BASELINE_OK')"` → `LOGML_BASELINE_OK`. Le chargement Hugging Face n’est pas requis à cette étape.
- Commit: `chore: prepare isolated log-model pilot` si Git disponible.

### T1 — Parser BGL et produire le profil
- Implements: R3, R5, R6. Depends on: T0. Risk: high.
- Files: `logml/__main__.py`, `logml/bgl.py`, `tests/logml/test_bgl.py`.
- Do: `parse_bgl_line(raw, line_no)` retourne `(event,label_or_none)` ou une raison de rejet ; `profile_archive(archive,out)` lit le ZIP en flux, vérifie le SHA-256 et produit `profile.json`, `manifest.json` et `bgl.sqlite`. Insérer par lots dans deux tables distinctes, indexer `(location,ts,event_id)` après insertion ; garder seulement les compteurs de rejets dans le profil, pas le brut rejeté. Confirmer le nombre de lignes, horizons UTC, labels, messages vides et l’ordre epoch. Une archive d’empreinte différente doit échouer avec diagnostic, pas être substituée.
- Check: `python -m pytest tests/logml/test_bgl.py -q` → texte absent conservé, ligne invalide rejetée, changement du seul marqueur ne modifie pas `event`. `python -m logml profile --archive BGL.zip --out artifacts/logml` → 4 747 963 lignes et 348 460 labels pour l’archive attendue.
- Fallback: si lecture directe du ZIP échoue pour une raison de débit/lecteur (pas d’empreinte), extraire uniquement `BGL.log` dans `artifacts/logml/` puis utiliser le même parseur sur l’itérateur fichier, avec le même manifeste.
- Commit: `feat: profile BGL with isolated event and label storage`.

### T2 — Construire épisodes, décisions et splits
- Implements: R3, R5, R6. Depends on: T1. Risk: high.
- Files: `logml/windows.py`, `logml/__main__.py`, `tests/logml/test_windows.py`.
- Do: `build_episodes`, `assign_split`, `iter_decisions` et `join_future_target`. Utiliser les bornes et le hash de cohorte ci-dessus. Écrire `decisions.jsonl` (décisions/features numériques, sans cible), `targets.jsonl` (clé décision, cible, premier épisode futur), `episodes.jsonl` et `splits.json`. Enregistrer la couverture W5/W30 par split, et les épisodes exclus pour frontière. Traiter les secondes égales avec borne supérieure exclusive ; ne pas assimiler un label directement présent dans les features à une prédiction.
- Check: `python -m pytest tests/logml/test_windows.py -q` → `t` est exclu de l’observation, `t+H` du label, une rafale donne un épisode, une fenêtre franchissant une frontière est exclue, un emplacement silencieux n’est pas dit normal. `python -m logml windows --out artifacts/logml` → couverture et cohorte figées dans `splits.json`.
- Fallback: si le balayage SQL de toutes les fenêtres est trop lent, lire les événements triés par emplacement depuis SQLite et avancer deux index pour ajouter/enlever les observations ; garder les mêmes clés et bornes, vérifier l’égalité des sorties sur fixture.
- Commit: `feat: build leakage-safe BGL episode evaluation windows`.

### T3 — Encoder le texte normalisé
- Implements: R2, R5, R6. Depends on: T2. Risk: high.
- Files: `logml/embeddings.py`, `logml/__main__.py`, `tests/logml/test_embeddings.py`.
- Do: `normalize_message`, `encode_messages`, `attach_window_embeddings`. Charger uniquement la révision fixée, exécuter sur CPU en processus séparé du futur worker ; `batch_size=32` au départ. Écrire `embeddings.f32.npy` et un fichier d’index/version aligné sur les clés des décisions ; les messages et labels ne sont pas ajoutés à la matrice. Séparer test unitaire avec encodeur factice injecté et test fumée avec le vrai modèle. Encoder séparément par split ; cache sans labels autorisé.
- Check: `python -m pytest tests/logml/test_embeddings.py -q` → 384 dimensions, zéro en l’absence de texte, alignement des clés, absence de normalisation basée sur le test. `python -m logml encode-smoke` → modèle, révision et dimensions attendues. `python -m logml embed --out artifacts/logml` → une ligne de vecteurs par décision.
- Fallback A: précharger le snapshot exact du Hub une fois dans le cache local, puis charger sans accès réseau ; ne pas changer de modèle silencieusement.
- Fallback B: si RAM insuffisante, lots de 8 et sortie par `memmap`, mêmes dimensions et même ordre. Si le snapshot reste inaccessible, ne pas présenter une variante factice comme Hugging Face ; T4/T5 peuvent produire les références sans C et signaler le blocage.
- Commit: `feat: encode BGL log messages with pinned Hugging Face model`.

### T4 — Entraîner la règle et les deux variantes de classificateur
- Implements: R4, R5. Depends on: T2 pour A/B ; T3 pour C. Risk: low.
- Files: `logml/models.py`, `logml/__main__.py`, `tests/logml/test_models.py`.
- Do: règle = somme des comptes WARNING à FAILURE ; forêts `n_estimators=120`, `max_depth=10`, `min_samples_leaf=5`, `max_features=0.5`, `class_weight="balanced_subsample"`, `random_state=42`, `n_jobs=2`. A/B/C utilisent les mêmes clés ; joindre par clé, pas par ordre implicite. Entraîner uniquement sur train. Ajuster un seuil distinct par modèle sur validation : maximiser le rappel par épisode à budget initial de `1` fausse notification par emplacement-jour surveillé, cooldown fixe de cinq minutes par emplacement, départages par moins de fausses alertes puis seuil le plus haut. Inclure un seuil « jamais alerter » ; indiquer s’il est le seul respectant le budget. Figer avant test dans `frozen_model_manifest.json`, avec compteurs, données, features, révision et scores non calibrés. Enregistrer seulement des artefacts produits localement ; ne pas charger de modèles sérialisés inconnus.
- Check: `python -m pytest tests/logml/test_models.py -q` → test non lu à l’ajustement, score positif associé à la classe `1`, aucune jointure incorrecte. `python -m logml train --out artifacts/logml` → versions et seuils gelés, ou statut insuffisant explicite.
- Commit: `feat: fit structured and embedding-enhanced forest baselines`.

### T5 — Évaluer en rejeu sur le test gelé
- Implements: R4, R5, R6. Depends on: T4. Risk: high.
- Files: `logml/evaluate.py`, `logml/__main__.py`, `tests/logml/test_evaluate.py`.
- Do: `match_alerts` parcourt les notifications après cooldown, dans l’ordre ; associe au premier épisode futur du même emplacement avec délai strictement positif et inférieur à `H`, une seule notification créditée par épisode, et distingue les répétitions et notifications tardives (délai nul compris). `evaluate_split` produit PR-AUC par average precision, rappel tous épisodes/éligibles, délai médian et effectif des épisodes captés, portée des données et faux avertissements. Dénominateur : nombre de couples emplacement/jour UTC ayant au moins une décision éligible. Reporter variation B vs C, même budget fixé sur validation, résultats effectivement atteints en test et latence CPU du chemin embeddings. Le délai BGL est en temps d’événement, pas le délai d’une intervention réelle ; aucune notification ni commande externe.
- Check: `python -m pytest tests/logml/test_evaluate.py -q` → pas de double crédit, pas de crédit après début, pas de confusion absence de données/état normal. `python -m logml evaluate --out artifacts/logml --split test` → `report.json` et `report.md` avec résultats ou cause d’inconclusivité par variante.
- Fallback: si la cohorte test n’a pas les deux classes, afficher les compteurs et les métriques définies seulement ; pas de redécoupage opportuniste. Si C n’est pas disponible, produire uniquement A/B et noter l’impossibilité de quantifier l’apport du texte.
- Commit: `feat: evaluate held-out SRE alert replay and lead time`.

### T6 — Documenter la sortie et l’adaptation future
- Implements: R1, R6. Depends on: T5. Risk: low.
- Files: `docs/logml-pilot.md`.
- Do: présenter la chaîne, commandes, artefacts, limites BGL et protocole de transfert. Lorsqu’une application est choisie, ajouter un adaptateur de logs sous le même contrat, définir une identité de service/instance, remplacer la vérité terrain BGL par des crashs établis hors des logs d’entrée, fixer l’horizon selon le temps utile pour agir et recouper par exécutions entières. Réentraîner le classificateur, mesurer B/C et tester la politique en observation avant toute action. Réutiliser le modèle d’embeddings seulement après vérification de la langue, du coût et du gain ; aucun modèle BGL déployé sur l’application. Indiquer que les cahiers des charges OCR restent historiques jusqu’à remplacement validé.
- Check: `python -m pytest tests/logml -q` → succès ; `docs/logml-pilot.md` nomme `bgl_future_alert_episode`, les trois variantes, la condition de passage au modèle de crash et la limite du benchmark.
- Commit: `docs: record log model method and transfer boundaries`.

## Pièges et vérification finale

1. `python -m pytest tests/logml -q` → tests verts. `python -m logml encode-smoke` → 384 dimensions ou blocage enregistré, jamais simulé.
2. `python -m logml profile --archive BGL.zip --out artifacts/logml`, puis `windows`, `embed`, `train`, `evaluate --split test` avec le même `--out` → un manifeste stable, trois résultats comparables ou un motif explicite pour chaque variante indisponible.
3. Contrôler que le label BGL n’entre ni dans le texte encodé ni dans le vecteur structuré, que les observations exactement à `t` ne fuient pas dans la fenêtre, et que les corrélations d’épisodes ne gonflent pas le rappel. Une absence d’événement dans la fenêtre ne prouve pas un état sain.

| ID | Tâches | Vérification |
| --- | --- | --- |
| R1 | T0, T6 | Périmètre et dossier d’artefacts |
| R2 | T3 | Fumée réelle avec révision et dimensions |
| R3 | T1, T2 | Profil BGL et couverture mesurée |
| R4 | T4, T5 | Seuils gelés puis rapport de test |
| R5 | T0–T5 | Tests et rejeu sans action |
| R6 | T1–T3, T5, T6 | Manifestes versionnés et protocole de transfert |

**Hors périmètre :** choix ou construction de l’application de démo, modification des Word, infra Kafka/Spark durant le pilote, action automatique, réutilisation du classificateur BGL pour des crashes, fine-tuning et LLM génératif.
