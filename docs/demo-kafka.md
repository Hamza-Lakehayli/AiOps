# Démonstration locale BGL + Kafka

## V6 — Installation rapide dans le terminal CMD de VS Code

Extraire `PFA-V6-demo.zip`, ouvrir le dossier dans VS Code, choisir **Terminal → Nouveau terminal → Command Prompt** à la racine contenant `requirements.txt`. Installer Python 3.13 64 bits et démarrer Docker Desktop en mode Linux pour BGL. Le laboratoire seul fonctionne sans Docker, Kafka ni Ollama : omettre les deux lignes de démarrage et de sonde Kafka.

```cmd
py -3.13 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python -m pip check
docker compose -p bgl-demo -f infra/compose.kafka-demo.yml up -d --wait kafka
python -m logml_demo.broker probe --bootstrap 127.0.0.1:29092
set LOGML_DEMO_QWEN=0
set LOGML_DEMO_DELTA_EXPORT=artifacts/logml/lakehouse/bgl-verification
python -m uvicorn logml_demo.api:app --host 127.0.0.1 --port 8765
```

Ouvrir <http://127.0.0.1:8765/> ou [le laboratoire](http://127.0.0.1:8765/#prevention). Réactiver l’environnement avec `call .venv\Scripts\activate.bat` à chaque nouveau terminal. Pour le mode complet, installer Ollama, exécuter `ollama pull qwen3.5:4b`, supprimer la variable avec `set LOGML_DEMO_QWEN=` puis relancer l’API. Pour le GPU, voir la rubrique MiniLM : en CMD remplacer `& $python` par `python`. Le choix automatique inclut un repli CPU ; vérifier séparément `ollama ps`.

### Soutenance en trois minutes

Préparer un rejeu terminé avant l’exposé, car il peut dépasser trois minutes.

1. **0:00–0:40** — Montrer les 35 lignes, les 773 décisions, la gravité observée et les vérifications simulées. Recharger et ouvrir les résultats de la règle.
2. **0:40–1:10** — Comparer V3 (23/78 couverts, 23/1 592 au total) et la [réplication](bgl-v6-results.md). Expliquer le classement puis la décision de Qwen. Distinguer une sortie valide, une alerte utile et une réponse tardive.
3. **1:10–2:00** — Ouvrir **Laboratoire de prévention**, choisir **Blocage observé** puis **Simuler la paire**. Après lecture, placer le curseur à 28 min : la marge 0,5964 franchit 0,5920, mais le plafond d’une notification non utile par jour a été dépassé en généralisation. À 90 min, constater le blocage dans les deux files.
4. **2:00–2:40** — Comparer les tests enregistrés avec et sans réserve disponible. L’alerte imposée et les 300 s engagées sont identiques. En cas d’échec, le coût subsiste. Ces tests sont hors étude.
5. **2:40–3:00** — Relancer puis **Arrêter la paire** et revenir à BGL. Conclure : 480 charges, aucune action autorisée, efficacité inconnue. **Arrêter** sur BGL annule aussi la file Qwen après Kafka. `Ctrl+C` arrête le serveur. Pour arrêter le broker : `docker compose -p bgl-demo -f infra/compose.kafka-demo.yml stop kafka`.

Dans un second terminal CMD, pour répéter l’essai sans navigateur :

```cmd
curl -s http://127.0.0.1:8765/api/prevention/summary
curl -s -H "Content-Type: application/json" -d "{\"example\":\"adverse\"}" http://127.0.0.1:8765/api/prevention/runs
curl -s http://127.0.0.1:8765/api/prevention/runs/current
set /p RUN_ID=Identifiant run_id de la paire :
curl -s -H "Content-Type: application/json" -d "{}" http://127.0.0.1:8765/api/prevention/runs/%RUN_ID%/stop
```

### Contenu du ZIP et reconstruction

- `requirements.txt` est l’unique fichier d’installation. Le paquet conserve `logml/`, `logml_demo/`, `lakehouse/`, `infra/`, `tests/`, `docs/`, les rapports V6 et `artifacts/demo/`. Dans `artifacts/logml/` : SQLite, épisodes de test, forêts et manifeste, rapport V1, `splits.json`, `predictions.csv` pour les tests, `early-warning/`, `v4-warning-quality/` et `lakehouse/bgl-verification/`. Le serveur ne lit pas le CSV pour produire ses scores.
- Garder ensemble dans `artifacts/v6/` les répertoires scellés `worker-fit`, `worker-test`, `prevention`, `prevention-protocol` et `mechanics`, sans y ajouter de fichiers. Les captures et rapports sont des preuves enregistrées.
- La copie de recherche complète est nécessaire pour l’audit V5, l’apprentissage BGL et la comparaison des rôles Qwen : ajouter `artifacts/worker-v5/`, les trois fichiers `decisions.*.jsonl` et les épisodes des trois partitions. Pour repartir des logs bruts, conserver également `BGL.zip` et les données du pipeline V1. Environnements virtuels, poids Ollama, caches MiniLM, volumes Docker et secrets ne sont pas transférés.

Dans CMD, environnement activé, utiliser une destination neuve pour chaque nouvelle étude. Les trois dernières commandes fonctionnent sans BGL.

```cmd
python -m logml.detection_audit audit --out artifacts/v6/local/audit
python -m logml.bgl_signal profile --out artifacts/v6/local/bgl-profile
python -m logml.bgl_challenger fit --out artifacts/v6/local/bgl-fit
python -m logml.bgl_replication evaluate --fit artifacts/v6/local/bgl-fit --out artifacts/v6/local/bgl-test
python -m logml.prevention_selection freeze --out artifacts/v6/local/worker-fit
python -m logml.prevention_validation evaluate --fit artifacts/v6/local/worker-fit --out artifacts/v6/local/worker-test
python -m logml.prevention_benchmark run --fit artifacts/v6/local/worker-fit --eligibility artifacts/v6/local/worker-test/eligibility.json --out artifacts/v6/local/prevention
```

Mesures optionnelles, l’une après l’autre, Ollama démarré et Kafka disponible pour la première :

```cmd
set LOGML_DEMO_QWEN=
python -m logml_demo.rehearse --mode full --out artifacts/v6/local/rehearsal --timeout-minutes 120
python -m logml.qwen_role_audit compare --out artifacts/v6/local/qwen --max-minutes 120
python -m logml.prevention_advisor compare --fit artifacts/v6/worker-fit --out artifacts/v6/local/advisor --max-minutes 30
```

Voir l’[état de la détection](detection-readiness.md), le [verdict du détecteur](worker-v6-results.md) et les [résultats appariés](prevention-results.md). Les sections suivantes emploient **PowerShell**.

## Première installation (Windows)

1. Installer **Python 3.13** et **Docker Desktop**, puis démarrer Docker Desktop avec les conteneurs Linux. L’ordinateur doit pouvoir accéder à PyPI, au registre Docker et à Hugging Face pour le premier lancement. Sur un ordinateur de l’école, vérifier que Docker Desktop est autorisé et peut être lancé.
2. Extraire le ZIP puis ouvrir PowerShell dans le dossier contenant `requirements.txt`. Pour le rejeu BGL standard, conserver `artifacts/demo/scenario.json` et les fichiers suivants dans `artifacts/logml/` : `bgl.sqlite`, `episodes.test.jsonl`, `forest-structured.pkl`, `forest-hybrid.pkl`, `frozen_model_manifest.json` et `report.json`. Le fichier `early-warning/manifest.json` permet d’afficher le modèle V3.
3. Installer les dépendances Python dans un environnement neuf, puis démarrer Kafka avec Compose. L’API ne démarre aucun conteneur. La commande `up -d --wait kafka` télécharge l’image si elle manque, crée le conteneur, le démarre et attend son contrôle de santé. Elle ne nécessite pas d’installer Kafka séparément.

```powershell
py -3.13 -m venv .venv-logml
$python = '.\.venv-logml\Scripts\python.exe'
& $python -m pip install -r requirements.txt
docker info
docker compose -p bgl-demo -f infra/compose.kafka-demo.yml up -d --wait kafka
& $python -m logml_demo.broker probe --bootstrap 127.0.0.1:29092
```

Le fichier `requirements.txt` installe toutes les dépendances Python côté hôte, y compris celles du mode Qwen et de MLflow. Il ne démarre pas Ollama ni les services Docker. Attendre `KAFKA_ROUNDTRIP_OK` avant de lancer l’API. Le scénario fourni suffit : ne le régénérer avec `& $python -m logml_demo.scenario prepare` que s’il manque et que les données BGL sont présentes.

```powershell
$env:LOGML_DEMO_QWEN = '0'
& $python -m uvicorn logml_demo.api:app --host 127.0.0.1 --port 8765
```

Avec la source BGL et le scénario fourni, **Surveiller BGL** lance la règle seule : il utilise son seuil gelé sans charger les forêts, MiniLM ni Ollama. Ce mode fonctionne aussi avec l’export Delta correspondant au même scénario. **Tester les modèles** compare les scores ; son premier lancement charge les forêts et télécharge MiniLM s’il n’est pas déjà en cache. Dans les deux cas, le clip BGL doit terminer à **35 / 35 logs et 773 décisions**. Spark, MinIO, Ollama et MLflow ne sont pas nécessaires pour ces modes depuis SQLite. Les volumes Docker et les caches de modèles ne sont pas transférés dans le ZIP.

Ouvrir <http://127.0.0.1:8765/>. **Tester les modèles** lance le rejeu sans Ollama. **Tester les modèles + agents Qwen** devient disponible après la configuration ci-dessous. Le scénario par défaut rejoue 35 lignes réelles d’un même emplacement, du 24 novembre au 1er décembre 2005. Il conserve la séquence initiale `INFO` → avertissement du modèle → `FATAL`, puis poursuit avec les événements suivants. Le rejeu accélère les périodes sans logs pour tenir en environ 4 min 30 s après chargement et préchauffage, tout en conservant l’ordre et les horodatages du jeu de données. **Arrêter** est disponible pendant le rejeu. Les variantes restent disponibles avec `--clip progression` (cinq lignes), `--clip activity` (rafale de 112 lignes `FATAL`) ou `--clip early-warning` (exemple court).

Les commandes suivantes réutilisent `$python` depuis ce terminal. Dans un autre terminal PowerShell ouvert à la racine, redéfinir `$python = '.\.venv-logml\Scripts\python.exe'`.

### MiniLM : priorité au GPU, repli sur CPU

Le tableau de bord choisit CUDA par défaut si PyTorch peut l’utiliser. Sinon, il exécute MiniLM sur CPU. Sous Windows 64 bits avec Python 3.13 et un GPU NVIDIA compatible, mettre à jour le pilote puis vérifier que `nvidia-smi` affiche la carte et une version CUDA d’au moins 13.2. Pour conserver la version du projet, installer la distribution CUDA de PyTorch depuis l’index officiel, dans le même environnement Python :

```powershell
nvidia-smi
& $python -m pip install "torch==2.15.0+cu132" --index-url https://download.pytorch.org/whl/cu132
& $python -m pip check
& $python -c "import torch; assert torch.cuda.is_available(), 'CUDA indisponible'; print(torch.__version__, torch.cuda.get_device_name(0))"
& $python -c "from logml.embeddings import load_encoder; m = load_encoder(device='cuda'); print(m.device, m.encode(['Test MiniLM']).shape)"
```

Le dernier contrôle doit afficher un périphérique `cuda` et une forme `(1, 384)`. Ce contrôle force CUDA pour diagnostiquer l’installation. Si cette distribution ne convient pas à la carte ou au pilote, garder le mode automatique ou consulter le [sélecteur PyTorch](https://pytorch.org/get-started/locally/). Pour démarrer l’API avec la sélection par défaut :

```powershell
Remove-Item Env:LOGML_DEMO_EMBEDDING_DEVICE -ErrorAction SilentlyContinue
& $python -m uvicorn logml_demo.api:app --host 127.0.0.1 --port 8765
```

En mode automatique, une erreur de chargement ou d’encodage sur CUDA entraîne un repli sur CPU. Pour imposer le CPU, définir `$env:LOGML_DEMO_EMBEDDING_DEVICE = 'cpu'` avant de relancer l’API. Pour diagnostiquer CUDA sans repli, définir la valeur `'cuda'`. Seul MiniLM change de périphérique dans les modes de comparaison : les forêts V1 et la régression V3 restent sur CPU, et **Surveiller BGL** ne charge pas MiniLM. La vérification d’Ollama reste indépendante (`ollama ps`). Comparer les durées sur le même clip : le rejeu calcule une fenêtre à la fois et réutilise les vecteurs de texte déjà calculés.

### Option : mode complet avec Ollama

Installer et démarrer **Ollama** localement sur `127.0.0.1:11434`. Si les dépendances ont été installées avec `requirements.txt`, aucune installation Python supplémentaire n’est nécessaire. Arrêter l’API avec Ctrl+C, puis utiliser le même environnement Python :

```powershell
ollama pull qwen3.5:4b
Remove-Item Env:LOGML_DEMO_QWEN -ErrorAction SilentlyContinue
& $python -m uvicorn logml_demo.api:app --host 127.0.0.1 --port 8765
```

Le panneau **Analyse Qwen** suit les 35 lignes du clip par ordre de rejeu : une analyse par première décision minute après réception, soit 33 analyses pour le clip par défaut. Les lignes qui partagent un tick partagent la même analyse. Kafka et les modèles classiques terminent en parallèle ; la file Qwen continue après la fin du rejeu et **Arrêter** permet de l’annuler. Les réponses tardives restent consultables, sans compter comme avertissements en direct. `LOGML_DEMO_QWEN=0` désactive le bouton complet côté serveur.

Pour reproduire la comparaison expérimentale des contraintes de citation :

```powershell
& $python -m logml.qwen_benchmark compare-citations --max-hours 0.75
```

La commande compare deux variantes sur les mêmes quatre fenêtres de validation, avec un budget maximal de 45 minutes. Elle écrit `citation-validation/citation-comparison.json` sous `artifacts/logml/v4-warning-quality/` ; la variante candidate reste hors du mode live et le rapport rétrospectif gelé reste disponible.

Arrêter uniquement le broker créé pour cette démo :

```powershell
docker compose -p bgl-demo -f infra/compose.kafka-demo.yml stop kafka
```

Ne pas utiliser `down -v` pour cette recette : le volume de données Kafka reste conservé. `mon-bigdata` n’existe pas dans l’environnement vérifié ; `spark-jupyter` n’est pas utilisé et reste inchangé.

## Parcours de soutenance

Le sélecteur **Source** propose BGL, l’application simulée et, s’il a été configuré, l’export Delta. Le mode rapide et le mode complet fonctionnent avec ces sources. Les incidents du scénario simulé sont marqués comme tels ; les modèles BGL n’ont pas été validés sur cette source.

L’[expérience worker V5](worker-warning-results.md), accessible aussi depuis le tableau de bord, est indépendante : elle vise un blocage de file simulé dans les 10 minutes avec au moins 2 minutes d’avance utile. Le verdict est **observation seule**. Pour reproduire l’évaluation sans broker, lancer `& $python -m logml.worker_benchmark run --out artifacts/worker-v5`.

1. **Contexte (20 s)** — « Cette page rejoue un court extrait du test BGL. BGL porte des marqueurs d’alerte, pas des labels de crash serveur. Le clip est un exemple illustratif, pas un échantillon aléatoire. »
2. **Action** — Choisir l’un des deux tests et suivre les lignes dans **Flux de logs**, dans leur ordre de consommation. Le compteur au-dessus du flux indique les lignes traitées sur le total de l’extrait.
3. **Prédiction et bilan** — Distinguer le seuil expérimental du modèle, le seuil de la règle de référence et la **Gravité observée** des logs. Un score sous le seuil n’exclut pas un épisode. Une fenêtre vide ne fournit aucun score.
4. **Sortie des modèles** — Ouvrir **Résultats des modèles** : chaque ligne montre le **Score** et le **Seuil** de chaque variante à la première décision minute suivant le log. Plusieurs lignes peuvent partager la même décision : les modèles évaluent une fenêtre, avec le modèle expérimental V3 en plus s’il est disponible. Le tableau conserve les 200 dernières lignes et indique celles qui attendent un calcul, servent au préchauffage ou n’ont pas été scorées. Ouvrir **Évolution des scores** pour l’historique récent des trois variantes V1 ; la ligne à **1.0** marque leur seuil d’alerte. Survoler le graphique pour lire le coefficient (score ÷ seuil) de chaque variante à la minute la plus proche. Par exemple, le modèle hybride V1 émet un avertissement à 00:13 UTC, avant la ligne `FATAL` de 00:18:30 UTC.
5. **Résultat honnête (30 s)** — Ouvrir **Résultats du test complet V1** : la règle simple a anticipé 23 des 155 épisodes couverts, la forêt numérique 10 et le modèle hybride 5. Les embeddings n’ont pas battu la règle sur le test complet. Cette démo porte sur les alertes BGL.

## Limites et mode de secours

Dans **Résultats des modèles → Quand l’avertissement est-il arrivé ?**, trois catégories comptent :
anticipée (60 à 599 secondes avant le début observé), imminente (1 à 59 secondes), et tardive
(au début ou après). La fenêtre annoncée de dix minutes est celle de la décision, pas une heure exacte de panne.
Le délai affiché est `début observé − heure de publication` sur l’horloge du rejeu ; pour Qwen, seuls les
`warn` validés comptent, et c’est la disponibilité du résultat, pas l’heure des logs analysés, qui fait foi.
On associe l’émission au début exact au tick, ou au premier début futur dans l’horizon initial.
Une réaction au précédent épisode (dans les dix minutes) n’est retenue que si l’horizon a été observé
et qu’aucun nouveau début n’y est apparu. Les compteurs par modèle incluent les répétitions ; le total
d’épisodes signalés déduplique les variantes. Les épisodes sans signal restent non résolus tant que la
période permettant de confirmer une réaction n’est pas entièrement observée ou que Qwen traite la file.
Ce bilan opérationnel est distinct des benchmarks V1/V3 gelés.

- Les résultats complets et l’extrait live sont séparés dans l’interface. Le test complet couvre 379 243 décisions et 1 592 épisodes, dont 155 avec couverture de 30 minutes.
- **Demandes de vérification simulées · aucune action** : la règle enregistre au plus une demande toutes les cinq minutes en temps BGL. Lorsqu’un épisode est ensuite révélé, il compte comme précédé d’une demande si elle avait au moins 60 secondes d’avance dans l’horizon de dix minutes. Le rejeu historique ne mesure aucune panne évitée.
- **Vérifications simulées · regroupées par logs** rassemble les réémissions qui citent exactement les mêmes lignes. Le compteur de demandes conserve toutes les émissions ; le compteur d’alarmes compte les épisodes annotés BGL.
- Le modèle expérimental V3 est affiché pour comparaison et ne pilote pas la recommandation : la règle a anticipé 23 épisodes couverts contre 3 pour le modèle V3. Voir [les résultats V3](bgl-early-warning-results.md).
- Si Kafka est indisponible le jour de la présentation, ne pas simuler un flux ni appeler une capture enregistrée « live ». Montrer le message d’indisponibilité, puis présenter le rapport V1 (`artifacts/logml/report.md`) et le tableau de résultats complets. Une capture située dans `artifacts/demo/` est une preuve d’un run réellement achevé, mais reste une capture enregistrée.

## Tests

Les tests unitaires et API sans Docker :

```powershell
& $python -m pytest tests/logml tests/logml_demo -q
```

Le test d’intégration Kafka est explicitement opt-in et sera ignoré sans variable d’environnement. Pour exiger le vrai broker et le vrai parcours de bout en bout, broker démarré :

```powershell
$env:LOGML_DEMO_REAL_KAFKA = '1'
& $python -m pytest tests/logml_demo/test_kafka_integration.py tests/logml_demo/test_demo_e2e.py -q
```

Avec `LOGML_DEMO_REAL_KAFKA=1`, l’absence de broker est un échec. Le test vérifie notamment l’égalité des logs acquittés et consommés, la répartition par gravité, la parité avec la trace V1, l’arrêt et la relance. Le scénario par défaut est accéléré à 16× dans le test de bout en bout.

## Preuve d’exécution réelle

Le scénario `early-warning` historique a montré un épisode de référence à 03:31:31 UTC précédé d’un avertissement hybride. Sur le test complet, la règle simple demeure meilleure.

## Après BGL

L’émetteur propose quatre scénarios reproductibles : activité saine, pic bénin et dégradation avec ou sans incident. Les références synthétiques sont conservées en dehors du flux remis aux modèles. Cette source évalue l’intégration de la chaîne, sans prétendre prédire ou prévenir une panne réelle.

## Chaîne analytique optionnelle (Spark, Delta Lake et MinIO)

Lancer les commandes suivantes en PowerShell depuis la racine. Renseigner `MINIO_ROOT_USER` et `MINIO_ROOT_PASSWORD` dans le terminal avant le démarrage. Garder les mêmes valeurs durant les vérifications ; ne pas les mettre dans les journaux ni dans le rapport.

```powershell
New-Item -ItemType Directory -Force artifacts/logml/lakehouse | Out-Null
$compose = @('compose','-p','bgl-demo','-f','infra/compose.kafka-demo.yml','-f','infra/compose.lakehouse.yml')
docker @compose --profile lakehouse build spark minio
docker @compose up -d kafka minio
& $python -m logml_demo.broker probe --bootstrap 127.0.0.1:29092

$runFolder = 'artifacts/logml/lakehouse/bgl-verification'
& $python -m lakehouse.parity publish --output $runFolder
$run = Get-Content "$runFolder/publication.json" -Raw | ConvertFrom-Json
$lake = "s3a://bgl-lakehouse/runs/$($run.run_id)"
$spark = $compose + @('run','--rm','-T','spark')
docker @spark -m lakehouse.bronze --topic $run.topic --output "$lake/bronze" --checkpoint "/checkpoints/$($run.run_id)" --available-now
docker @spark -m lakehouse.silver --run-id $run.run_id --scenario /exchange/bgl-verification/scenario.json --bronze "$lake/bronze" --silver "$lake/silver" --quarantine "$lake/quarantine"
docker @spark -m lakehouse.gold build --run-id $run.run_id --scenario /exchange/bgl-verification/scenario.json --silver "$lake/silver" --gold "$lake/gold" --export /exchange/bgl-verification
& $python -m lakehouse.parity check --output $runFolder
docker @spark -m lakehouse.gold scores --input /exchange/bgl-verification/scores.jsonl --gold "$lake/gold"
```

Bronze peut rester en écoute sans `--available-now`. Silver et Gold traitent un run délimité après ingestion. Les variables Gold sont calculées par Spark ; les modèles gelés calculent les scores sur le Python hôte et ces scores sont réimportés dans Gold. Aucune lecture d’anciens scores n’est utilisée pour cette vérification. Parité observée : 35 lignes, 773 décisions, zéro écart.

Pour rendre l’export disponible dans le sélecteur :

```powershell
$env:LOGML_DEMO_DELTA_EXPORT = 'artifacts/logml/lakehouse/bgl-verification'
& $python -m uvicorn logml_demo.api:app --host 127.0.0.1 --port 8765
```

**Export Delta — BGL** rejoue un export vérifié de Silver ; le producteur n’interroge pas MinIO directement. Le bouton BGL de référence continue à lire SQLite. Les annotations BGL sont consultées séparément dans les deux modes.

Vérifications de reprise et charge :

```powershell
$env:BGL_REAL_LAKEHOUSE = '1'
& $python -m pytest tests/lakehouse/test_bronze.py -q
Remove-Item Env:BGL_REAL_LAKEHOUSE
docker @compose run --rm -T -e BGL_SPARK_TESTS=1 spark -m pytest -p no:cacheprovider tests/lakehouse/test_parity.py tests/lakehouse/test_silver.py -q
& $python -m lakehouse.parity publish --load-count 100000 --output artifacts/logml/lakehouse/load-verification
docker @spark -m lakehouse.load_check --input /exchange/load-verification --report /exchange/load.json
```

Relancer la publication avant chaque nouvelle mesure : réutiliser un checkpoint terminé mesurerait surtout un démarrage à vide. Le [rapport de charge](../artifacts/logml/lakehouse/load.json) réconcilie 100 000 logs, sans retard en offsets ni quarantaine. Il distingue le temps de publication, les temps de traitement et le délai entre l’horodatage Kafka et l’horodatage d’ingestion Spark. Ce dernier ne mesure pas le délai jusqu’au commit Delta. Les volumes côté MinIO correspondent aux tailles des objets stockés. Le rapport ne donne ni le débit de Gold ni un débit soutenu de production. Voir également le [guide MLflow](mlflow-tracking.md), facultatif, pour importer les résultats existants.
