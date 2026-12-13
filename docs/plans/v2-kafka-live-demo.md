# V2 — Démonstration BGL en direct avec Kafka

Type: FEATURE  
Executor: Luna, avec `run-atomic-plan`, uniquement après demande d’exécution. Progression : `docs/plans/v2-kafka-live-demo.progress.md`, hors Git.

## Objectif et exigences

Au prochain rendez-vous, ouvrir une page locale, cliquer **Simulate**, voir des logs BGL passer par **un vrai broker Kafka**, puis voir les scores calculés à la volée et l’alerte de référence lorsqu’elle se produit dans le rejeu. Le mode démo ne réentraîne rien et n’agit sur aucun serveur.

| ID | Exigence | Preuve |
| --- | --- | --- |
| R1 | Réutiliser `mon-bigdata` si c’est déjà un broker Kafka utilisable ; sinon démarrer un Kafka dédié. | Probe Kafka avec métadonnées et aller-retour dans un topic réservé, endpoint affiché et `mon-bigdata` inchangé. |
| R2 | Rejouer un extrait temporellement valide du test BGL à la demande. | Préparation reproductible, 30 minutes de préchauffage, horloge historique, fin bornée et arrêt utilisateur. |
| R3 | Calculer réellement la règle et les deux scores gelés à partir des enregistrements consommés. | Parité avec les scores offline de la même fenêtre ; aucun score quand Kafka ne fournit pas les données ; aucune lecture de `predictions.csv` par le service en fonctionnement. |
| R4 | Montrer logs, débit, scores et alertes de référence dans une interface présentable. | Vérification réelle de **Simulate**, mises à jour, **Stop**, relance et erreur broker. L’alerte est visible seulement quand l’horloge rejouée atteint sa date. |
| R5 | Conserver la comparaison honnête du test et permettre une répétition hors ligne. | Guide, résultats complets séparés de l’extrait, capture/trace de secours clairement marquée « hors ligne ». |
| R6 | Faciliter l’étape suivante sans choisir l’application de démo finale. | Guide expliquant le remplacement du rejeu BGL par un flux applicatif, la collecte indépendante des pannes et l’évaluation d’une intervention. |

R1/R2/R4 : demande utilisateur. R3/R5/R6 : dérivés de la démo live, de l’intégrité expérimentale et du passage ultérieur à la prévention.

## Contexte vérifié

- V1 fonctionne localement ; `BGL.zip`, `artifacts/logml/bgl.sqlite`, `splits.json`, `embedding_manifest.json`, `frozen_model_manifest.json`, deux forêts, `report.json` et `predictions.csv` existent. La dernière recette V1 a passé 19 tests. Le test complet contient 379 243 fenêtres ; la règle a anticipé 23 épisodes couverts contre 10 pour la forêt numérique et 5 pour l’hybride.
- Réutiliser `logml/bgl.py::parse_bgl_line` et les tables séparées `events`/`labels`, `logml/windows.py::iter_decisions` et `FEATURE_NAMES`, `logml/embeddings.py::{load_encoder,normalize_message,encode_messages,attach_window_embeddings}`, `logml/evaluate.py::_load_verified_model`. Les CLI V1 dans `logml/__main__.py` doivent rester utilisables. Ne pas toucher aux Word, à BGL brut ou aux artefacts gelés.
- Windows, Python 3.13, Docker Compose 5.7.0, FastAPI 0.141.1 et Uvicorn 0.52.1 constatés ; `confluent-kafka` absent lors de la rédaction. Après démarrage de Docker Desktop, le contexte `desktop-linux` répond : aucun conteneur `mon-bigdata`, aucun broker Kafka visible ; `spark-jupyter` (image PySpark) est arrêté. Ne pas démarrer ni modifier `spark-jupyter`. Le **broker dédié** est donc le choix attendu, sauf si le contrôle de T1 trouve ultérieurement un `mon-bigdata` déjà actif et compatible.
- Le workspace n’est pas un dépôt Git. Ne pas initialiser Git sans accord ; si un dépôt existe au moment de l’exécution, branche `plan/v2-kafka-live-demo` et commits par tâche ; sinon checkpoints dans le fichier de progression. Ne jamais nettoyer les fichiers utilisateur pour obtenir un arbre « propre ».

## Architecture et contrats figés

```text
bgl.sqlite.events → producteur de rejeu → Kafka → consommateur → fenêtre → règle / forêts → API → dashboard
bgl.sqlite.labels (via épisodes de test) → observateur de référence → API, au fil de l'horloge confirmée
report.json V1 → section séparée « Résultats du test complet »
```

- Démo locale : FastAPI/Uvicorn sur `127.0.0.1:8765`, un seul processus, ni `--reload` ni accès réseau local externe. HTML/CSS/JS statiques servis par FastAPI ; pas de build Node, pas de CDN. Client `confluent-kafka==2.12.2` dans `requirements-demo.txt`, avec les versions FastAPI/Uvicorn ci-dessus. Kafka host-side ; Spark n’est pas nécessaire au chemin live et ne doit pas être installé dans `mon-bigdata`.
- **Configuration** : `DEMO_KAFKA_BOOTSTRAP`, par défaut `127.0.0.1:29092` ; `DEMO_ARTIFACTS`, par défaut `artifacts/logml` ; `DEMO_SCENARIO`, par défaut `artifacts/demo/scenario.json`. Aucune URL Kafka fournie par le navigateur. Écritures de la démo sous `artifacts/demo/` uniquement.
- **Clip illustratif** : emplacement `R62-M0-NC-I:J18-U11`, le 23 novembre 2005 UTC ; début visible `03:19:00`, fin `03:34:00`, historique à partir de `02:49:00`. Score de comparaison à `03:24:00` ; l’alerte de référence attendue débute à `03:31:31`. Cet exemple a été identifié dans la trace V1 de l’hybride ; le dire à l’écran. Ne pas présenter cet extrait comme un échantillon aléatoire. Si l’entrée ne correspond pas aux artefacts actuels, sélectionner hors live le premier exemple hybride `early_warning` trié par `(timestamp_utc, location)` ; fixer début = décision − 5 min et fin = minute au plafond de l’épisode + 2 min ; journaliser la substitution. Le navigateur ne choisit pas un fichier ou un emplacement arbitraire.
- **Kafka** : créer un topic unique `bgl-demo-v1-<uuidhex>` par run, 1 partition, réplication 1, `retention.ms=3600000`, `segment.ms=300000`. Topic de probe séparé avec préfixe `bgl-demo-probe-`. Sur broker partagé, ne rien supprimer ni reconfigurer. Un message `{v:1, run_id, seq, kind, ts, event?}` ; `kind=log|tick|end`, `event={event_id,location,level,component,message}` uniquement pour `log`. `seq` part de 0, strictement croissant ; minute `tick(t)` avant toute ligne de timestamp `t` ; consumer rejette les gaps, les mauvais runs et les schémas inattendus. `ts` est le temps du dataset. Outre `run_id` et `seq`, aucun label, catégorie BGL, score ni horodatage de référence n’est autorisé dans le flux. Compter séparément les **logs acquittés** et les **logs consommés**, sans compter les ticks et la fin.
- **Cadence** : messages issus de SQLite triés par `(ts,event_id)` ; préchauffage sans délai wall-clock, puis cadence `60×` en temps historique, sorties bornées à 3 min de temps réel après chargement du modèle, avec arrêt interruptible. Émettre des ticks à chaque minute, et `end` **après** les ticks/logs de fin. À chaque tick, garder uniquement `[t−1800,t)`. Pendant le préchauffage, alimenter et purger le buffer sans score publié ni décision de notification ; à partir du début visible, ne rien scorer et afficher « Pas assez de logs » si la fenêtre est vide. Montrer les références du clip visible dont `ts ≤ cursor` uniquement après progression du consommateur ; le curseur avance aussi lors des ticks sans logs, et est figé en cas d’arrêt. Un événement sous-seconde d’avance n’est pas nécessaire : les données et la V1 utilisent l’epoch en secondes.
- **Scoring** : forêt numérique + forêt hybride + règle, seuils tous gelés à partir du manifeste ; charger MiniLM une fois sur CPU (cache HF, puis connexion Hub seulement si nécessaire), et les forêts locales vérifiées. Cache mémoire partagé des messages normalisés (borne 10 000), moyenne sur les occurrences, vecteur nul sans texte. Jamais de matrice offline, de `predictions.csv` ou de modèle entraîné pendant le scoring. Cooldown de 300 s **par variante** ; le cooldown démarre avec la simulation, donc la parité demandée porte sur les **scores**, pas sur l’historique des notifications du test complet. Les alertes affichées sont des décisions simulées, pas des notifications réelles.
- **UI/API** : `GET /api/health` (`broker`, `model`, `scenario`), `POST /api/runs` (202 + `run_id`, 409 si actif, 503 si Kafka indisponible), `GET /api/runs/current`, `GET /api/runs/{id}` (état et compteurs), `GET /api/runs/{id}/events?after=N` (jusqu’à 200 événements avec séquences ; signal explicite de resynchronisation si trop ancien), `POST /api/runs/{id}/stop`, `GET /api/benchmark`. Poll navigateur à 750 ms, sans chevauchement ; bouton natif. États `starting`, `warming_up`, `running`, `draining`, `completed`, `stopped`, `failed`. Un run actif maximum, expiration et fermeture bornées, mémoire limitée : 1 000 événements UI, 200 logs DOM, 150 points de timeline. Afficher le dernier run ; un rechargement ne relance rien.
- **Résultats** : timeline séparant score, seuil, warning simulé et alerte de référence ; une alerte est « anticipée » si l’avertissement même emplacement précède strictement le début de moins de 600 s, « à l’instant ou après » si aucun avertissement antérieur valable et une décision est émise à l’instant ou dans les 600 s suivants, sinon « manquée » seulement après expiration de ces 600 s. Un clip coupé ou arrêté avant cette échéance affiche « résultat non déterminé » pour un épisode encore sans anticipation. Aucun compteur global ne mélange résultats live du clip et résultats V1.

## Tâches atomiques

### T0 — Figer le point de départ
- Implements: R1, R3 (enabler). Depends on: none. Risk: low.
- Files: `.gitignore`, `docs/plans/v2-kafka-live-demo.progress.md`.
- Do: ignorer seulement `artifacts/demo/` et le fichier de progression. Constater le statut Git, vérifier les artefacts V1 et Docker sans démarrer ni modifier `mon-bigdata`. Si Docker Desktop est fermé, vérifier si `C:\Program Files\Docker\Docker\Docker Desktop.exe` existe ; lors de l’exécution tenter un seul démarrage local et attendre au maximum 90 s ; poursuivre les tâches sans broker si le moteur ne répond pas. Ne pas installer Docker Desktop, modifier WSL, élever les privilèges ou redémarrer la machine.
- Check: `python -m pytest tests/logml -q` → 19 réussites sur baseline ; `docker compose version` → version ou blocage consigné.
- Commit: `chore: checkpoint BGL live demo baseline`.

### T1 — Préparer le broker dédié et le contrôle read-only de mon-bigdata
- Implements: R1. Depends on: T0. Risk: high.
- Files: `infra/compose.kafka-demo.yml`, `requirements-demo.txt`, `logml_demo/broker.py`.
- Do: fournir un Compose projet `bgl-demo`, image `apache/kafka:4.1.1`, nœud KRaft combiné `node.id=1`, listener `HOST://:29092` annoncé `HOST://127.0.0.1:29092`, controller `CONTROLLER://:29093`, quorum statique `1@kafka:29093`, mapping PLAINTEXT, `HOST` inter-broker, réplication des offsets/transaction à 1, min ISR transaction à 1, auto-create désactivé, volume nommé et port publié uniquement sur `127.0.0.1`. Ne pas utiliser de `container_name` global. Installer `python -m pip install -r requirements-demo.txt` uniquement si imports/versions manquent, dans l’environnement projet actif ; pas de mise à jour globale forcée. `broker.py` fournit `probe` : métadonnées, topic probe unique, production acquittée d’un nonce, lecture et comparaison, avec timeouts explicites. Faire `docker ps -a --filter 'name=^/mon-bigdata$'` puis `docker inspect --format '{{json .NetworkSettings.Ports}}' mon-bigdata` si présent. Tester seulement un port Kafka publié et compatible depuis Windows ; Spark seul, un port TCP seul et des métadonnées non routables ne suffisent pas. Ne pas démarrer/reconfigurer le conteneur existant pour le convertir en broker ; si le probe ne passe pas, choisir le Kafka dédié. Confirmer ensuite le probe avec l’endpoint explicitement sélectionné.
- Check: `docker compose -p bgl-demo -f infra/compose.kafka-demo.yml config --quiet` puis `python -m logml_demo.broker probe --bootstrap 127.0.0.1:29092` → `KAFKA_ROUNDTRIP_OK` après démarrage dédié ; ou même probe avec le port publié et vérifié de `mon-bigdata`.
- Fallback A: si `29092` est utilisé par un autre service, rendre le port host **et le listener annoncé** configurables via `DEMO_KAFKA_PORT` et utiliser `29192` avec `DEMO_KAFKA_BOOTSTRAP=127.0.0.1:29192`.
- Fallback B: si le Docker engine ne revient pas, garder Compose/probe prêts et continuer API/UI avec tests de fixture ; marquer **Kafka live non validé** en recette. Ne jamais déclarer un test simulé comme un test Kafka.
- Commit: `infra: probe an existing Kafka broker or start an isolated demo broker`.

### T2 — Préparer un scénario en lecture seule
- Implements: R2, R5. Depends on: T0. Risk: low.
- Files: `logml_demo/scenario.py`, `tests/logml_demo/test_scenario.py`.
- Do: CLI `python -m logml_demo.scenario prepare`, vérifie le split, la présence de logs d’historique, les bornes, l’entrée de comparaison ; écrit `artifacts/demo/scenario.json` avec emplacement et timestamps, **sans scores**. La préparation peut ouvrir `predictions.csv` pour valider l’exemple ; le module de service ne l’ouvre jamais. `iter_logs` lit `events` depuis une connexion read-only, `iter_references` lit séparément `episodes.test.jsonl`. Garder le même déplacement temporel pour la correspondance V1.
- Check: `python -m pytest tests/logml_demo/test_scenario.py -q` et `python -m logml_demo.scenario prepare` → `SCENARIO_READY`, clip dans le test, préchauffage 1 800 s, pas de cible dans les messages `log`.
- Commit: `feat: prepare an illustrative held-out BGL replay clip`.

### T3 — Mettre le rejeu ordonné sur Kafka
- Implements: R1, R2, R3. Depends on: T0, T2. Risk: high.
- Files: `logml_demo/replay.py`, `tests/logml_demo/test_replay.py`, `tests/logml_demo/test_kafka_integration.py`.
- Do: `iter_envelopes`, `publish_run`, `consume_run` selon les contrats ; concurrence producteur/consommateur dans deux threads dédiés. Topics créés par AdminClient et métadonnées vérifiées. Producteur idempotent, callback d’acquittement et `flush` final borné ; consommateur assigné à partition 0 depuis le début, sans auto-commit. `end` valide, séquences contiguës et compteurs égaux avant `completed`. Utiliser des clients injectables pour les tests sans Docker et des imports Kafka différés. Fixture réelle Kafka facultative uniquement lorsque l’env `LOGML_DEMO_REAL_KAFKA=1` est définie.
- Check: `python -m pytest tests/logml_demo/test_replay.py -q` → tick avant frontière, stop et erreurs ; `$env:LOGML_DEMO_REAL_KAFKA='1'; python -m pytest tests/logml_demo/test_kafka_integration.py -q` → test réellement exécuté, non skipped, même suite d’enveloppes produite/consommée.
- Fallback: si le client Python ne peut pas utiliser l’endpoint existant, utiliser le broker dédié de T1 et le même client ; si Docker manque, terminer le test unitaire et conserver le test réel explicitement bloqué.
- Commit: `feat: stream ordered BGL replay envelopes through Kafka`.

### T4 — Scorer en mémoire et vérifier la parité V1
- Implements: R3. Depends on: T0, T2. Risk: high.
- Files: `logml_demo/scoring.py`, `tests/logml_demo/test_scoring.py`.
- Do: `LiveScorer.load(artifacts)`, `push_log(event)`, `score_tick(ts)`. Utiliser `iter_decisions` sur le buffer temporel ou une petite extraction équivalente prouvée par fixture ; utiliser les fonctions d’embedding V1, l’ordre de features, la colonne de classe 1, les scores float32 et seuils du manifeste. N’accepter que `log` et `tick`, jamais des références. Test de parité lit la seule ligne V1 d’exemple **dans le test** et compare les 3 nouveaux scores (`abs_tol=1e-5`) ; tester aussi fenêtre vide, message vide, frontière exacte et absence d’accès au CSV pendant le runtime. Si l’encodeur ne charge pas, état `model_unavailable` et indication que l’hybride ne tourne pas ; ne pas remplacer par des valeurs numériques déguisées.
- Check: `python -m pytest tests/logml_demo/test_scoring.py -q` → tests verts, MiniLM local réel et parité sur la décision connue. Ne pas ouvrir un modèle externe sérialisé.
- Fallback: si la parité échoue, comparer d’abord vecteur numérique, puis moyenne issue de `attach_window_embeddings` sur la fenêtre exacte ; réutiliser ce calcul batch V1 sur le buffer d’une fenêtre, sans importer le scaler ou les matrices du test. Ne pas ajuster les seuils.
- Commit: `feat: score streamed BGL windows with frozen V1 models`.

### T5 — Relier le cycle de simulation, l’observateur et l’API
- Implements: R2, R3, R4. Depends on: T2, T3, T4. Risk: high.
- Files: `logml_demo/service.py`, `logml_demo/api.py`, `tests/logml_demo/test_api.py`.
- Do: `RunService` détient compteur, tampon, lock, signal Stop et état ; démarrage depuis POST et fermeture confirmée des clients. Distinction étape broker et modèle, API contrats ci-dessus, erreurs lisibles sans stack trace. Observateur reçoit uniquement l’horloge confirmée et les décisions déjà faites ; il ne renvoie rien au prédicteur. Exposer seulement les routes définies, pas le dossier des artefacts ni un endpoint de commande libre. `/api/benchmark` lit l’agrégat V1. Rejeter mutations cross-origin/navigateur (même origine locale, JSON) ; pas de CORS permissif.
- Check: `python -m pytest tests/logml_demo/test_api.py -q` → états, erreur 503, conflit 409, arrêt/reprise, no reference before cursor, absence de score tant que la fixture de consommation n’a pas livré un tick.
- Fallback: si le lifecycle HTTP complique les tests, déplacer toute orchestration dans le service injecté et garder les handlers FastAPI synchrones et minces ; conserver le même contrat.
- Commit: `feat: expose a bounded replay lifecycle and isolated reference timeline`.

### T6 — Créer le tableau de bord
- Implements: R4, R5. Depends on: T5. Risk: low.
- Files: `logml_demo/static/index.html`, `logml_demo/static/demo.css`, `logml_demo/static/demo.js`.
- Do: interface en français avec libellé de bouton **Simulate** ; en-tête « Rejeu BGL », statut broker, horloge, logs envoyés/reçus, arrêt, timeline score/référence et table sémantique de scores. Ton technique sobre, colonnes non uniformes, chiffres tabulaires, légendes et états en texte, pas de couleur seule. Chronologie consultable au clavier, focus visible, région live seulement pour transitions/erreurs (pas chaque log), responsive 360 px, `prefers-reduced-motion`, équivalent textuel du graphe. Render les logs avec `textContent`, jamais `innerHTML`. Bloc « Test complet V1 » indique 23, 10, 5 épisodes couverts anticipés, et que c’est une cible d’alertes, pas un crash. L’état broker indisponible désactive le lancement et donne une action de récupération, pas un faux flux.
- Check: lancer `python -m uvicorn logml_demo.api:app --host 127.0.0.1 --port 8765` ; dans un vrai navigateur, vérifier état d’attente, premier clic, progression, arrêt, relance, vue étroite et erreur broker. Pour l’erreur, relancer l’API seule avec un port bootstrap local inutilisé ; ne pas arrêter un broker partagé. Utiliser la skill `browser-testing-with-devtools` lors de l’implémentation ; noter console et capture réelle.
- Commit: `feat: present live Kafka replay and honest BGL results in the browser`.

### T7 — Valider la recette et préparer la soutenance
- Implements: R1–R6. Depends on: T0–T6. Risk: high.
- Files: `docs/demo-kafka.md`, `tests/logml_demo/test_demo_e2e.py`.
- Do: E2E réel, non-skipped quand le broker répond : lancer un run, vérifier logs acquittés = consommés, nouvelles décisions, scores de référence à tolérance, une référence jamais future, état terminal ; répéter Stop et relance. Écrire un parcours de 2 min, le mode secours et la suite après BGL. Sauvegarder une capture/trace seulement d’un run exécuté avec succès, dans `artifacts/demo/`. Si Kafka est bloqué, la seule preuve de secours est le rapport V1 et un écran d’indisponibilité ; ne pas produire de capture « live » trompeuse. Documenter comment arrêter **uniquement le Kafka dédié** via `docker compose -p bgl-demo -f infra/compose.kafka-demo.yml stop kafka`, sans supprimer volume ni modifier `mon-bigdata`.
- Check: appliquer la recette ci-dessous et consigner les preuves, notamment le broker choisi et si le test live a réellement tourné.
- Fallback: si Chrome DevTools MCP ne répond pas, utiliser le Playwright local/configuré pour le parcours navigateur ; en dernier recours rapporter la recette API validée et la vérification navigateur manquante. Ne pas déclarer la soutenance prête tant que la validation live n’est pas obtenue.
- Commit: `test: verify the real broker demo and document presentation handoff`.

## Recette finale et sortie

1. `python -m pytest tests/logml tests/logml_demo -q` → tous les tests non-Kafka passent et les tests Kafka signalent clairement leur opt-in. Si broker dédié : `docker compose -p bgl-demo -f infra/compose.kafka-demo.yml up -d kafka`. Sinon renseigner l’endpoint validé dans `DEMO_KAFKA_BOOTSTRAP`. Vérifier le probe, puis `$env:LOGML_DEMO_REAL_KAFKA='1'; python -m pytest tests/logml_demo/test_kafka_integration.py tests/logml_demo/test_demo_e2e.py -q` → Kafka réellement utilisé, aucun skip.
2. `python -m logml_demo.scenario prepare`, puis `python -m uvicorn logml_demo.api:app --host 127.0.0.1 --port 8765`. Ouvrir `http://127.0.0.1:8765/`.
3. Un clic **Simulate** : progression Kafka observable, scores nouveaux, référence révélée seulement à sa date, fin en moins de 3 min après chargement. Vérifier que retirer l’accès au CSV ne casse pas le live **sans renommer le CSV de l’utilisateur** : tester avec un répertoire de fixtures/copier seulement les artefacts autorisés, ou intercepter l’ouverture du CSV dans le test.
4. Montrer les résultats du test complet et dire : « Cet extrait illustre le fonctionnement ; le modèle hybride ne bat pas la règle sur le test complet. Nous évaluons des alertes BGL, pas des pannes réelles. »
5. Étape post-présentation, **hors implémentation du présent plan** : choisir l’application, reproduire une panne vérifiée et comparer des runs appariés avec/sans intervention, puis étiqueter depuis une sonde/runtime indépendant, réentraîner sur les logs applicatifs et réutiliser le transport et l’interface. Pas de transfert de la forêt BGL vers une autre cible.

| Exigence | Tâches | Preuve |
| --- | --- | --- |
| R1 | T0, T1, T3, T7 | Probe Kafka + test réel, conteneur utilisateur inchangé |
| R2 | T2, T3, T5, T7 | Fenêtre, horloge, fin et arrêt |
| R3 | T3, T4, T5, T7 | Parité, aucun score sans consommation, aucune lecture CSV live |
| R4 | T5, T6, T7 | Boutons, états, timeline et recette navigateur |
| R5 | T2, T6, T7 | Méthode et limites visibles, guide de présentation et secours honnête |
| R6 | T7 | Suite du projet documentée |

Références d’implémentation : [Docker Kafka officiel](https://kafka.apache.org/quickstart/), [listeners Kafka](https://kafka.apache.org/documentation/#listener_configuration), [client Python Kafka](https://docs.confluent.io/platform/current/clients/confluent-kafka-python/html/index.html). Hors périmètre : Spark/Delta live, nouveau dataset, choix de l’application, entraînement, services externes, remédiation, accès Docker via l’API.
