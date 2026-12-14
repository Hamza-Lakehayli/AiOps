# V8.4 — Démarrer avec la documentation, sans historique de journaux

[Feuille de route](ROADMAP.md) · [Plan V8.4](plans/v84-zero-history.md) · [Résultats](evidence/v84-cold01.json) · [Apprentissage et transfert](plans/v85-learning-and-v86-transfer.md)

**Décision : pilote local, en observation.** Une application peut être décrite avant sa première exécution. Le premier journal reconnu peut expliquer un symptôme. Les mesures actuelles peuvent étayer un mécanisme. La documentation seule ne prouve pas une panne. Aucun entraînement, export vers un fournisseur, téléchargement de modèle ou démarrage de réserve n’est effectué par ce parcours.

## Démonstration en une commande

Dans Windows CMD, à la racine du projet, avec Python 3.13 :

```cmd
python -m lab84.demo
```

La démonstration part d’un répertoire temporaire vide. Elle lit [dispatch.md](../knowledge/cold-start/dispatch.md) et génère le graphe ainsi que sept contrôles. Un sémaphore local de test réserve 24 places puis mesure l’attente réelle d’une demande supplémentaire pendant environ 1,25 s. Ce banc utilise une ressource privée en mémoire, pas une base SQL réelle. Deux événements sont émis après l’import, l’un par `routing`, l’autre par `portal`. Ils partagent la même trace. Le résultat attendu contient notamment :

```json
{
  "status": "suspected",
  "location": "routing",
  "possible_mechanism": "pool_pressure",
  "declared_path": ["portal", "routing"],
  "underlying_trigger": "unverified",
  "authority": false
}
```

La limite et le délai viennent du document. L’occupation et l’attente viennent de la mesure. Une fuite de connexions n’est pas démontrée. Les données historiques BGL, les modèles V7, le profil de la boutique, Kafka, NVIDIA et Ollama ne sont pas nécessaires. Pour vérifier l’absence de dépendance aux paquets installés sur ce parcours Markdown, essayer `python -S -m lab84.demo`.

## Utiliser ses propres documents

### 1. Extraire les connaissances (V8.4.1)

```cmd
python -m ops84 onboard knowledge\cold-start\dispatch.md --namespace parcel/lab/route/dispatch --out artifacts\v84\dispatch-v1.json
python -m ops84 inspect artifacts\v84\dispatch-v1.json
```

`--namespace` identifie organisation/environnement/parcours/application, avec quatre noms courts en minuscules. Les chemins fournis avant cette option sont les seuls documents à importer. Aucun manifeste d’application à écrire. Pour tester une autre application, utiliser le [service de rapports](../knowledge/cold-start/renderer.md) :

```cmd
python -m ops84 onboard knowledge\cold-start\renderer.md --namespace studio/lab/export/renderer --out artifacts\v84\renderer-v1.json
```

Le parseur local reconnaît des formulations déclaratives en anglais ou français. Exemple minimal de documentation UTF-8 :

```md
## Service facturation v2
Facturation appelle tarifs.
Latence P95 : 750 ms.
Taux d'erreurs : 2 %.
Erreur TARIF_TIMEOUT : le calcul du prix a dépassé son délai.
Vérifier : comparer les délais de réponse avec le service tarifs.

## Service tarifs v1
Taille du pool : 32 connexions.
Délai d'acquisition : 800 ms.
Utilisation CPU : 90 %.
```

Une déclaration de composant par ligne ouvre le contexte jusqu’à la prochaine déclaration ou au prochain titre. Répéter le contexte dans chaque fichier. Noms de composants : lettres latines, chiffres, tiret et soulignement, première lettre alphabétique. Les versions commencent par un chiffre ou `v` puis un chiffre. Les composants comprennent `Service`, `Worker`/`Consommateur`, `Database`/`Base de données`, `Queue`/`File`, `Cache`, `External`. Les liens reconnus incluent `calls`, `appelle`, `writes to`, `reads from`, `produces to`, `consumes from`, `stored in` et leurs équivalents français de l’exemple.

Markdown et texte sont lus directement. Avec les dépendances du `requirements.txt` racine, les extracteurs V8.1.1 lisent aussi PDF texte, DOCX et descriptions d’opérations OpenAPI 3. Un titre OpenAPI simple et une version peuvent fournir le nom et la version du service. Les déclarations Compose `services`, étiquettes numériques d’images et `depends_on` sont des indices facultatifs. Une dépendance de démarrage n’est pas une preuve d’appel. Les références distantes ne sont pas suivies. Les sources doivent être des fichiers locaux dédiés, sans secrets ; les déclarations reconnues figurent dans le contrat.

**Limite :** ce n’est pas une compréhension universelle de prose libre, de captures ou de schémas. Examiner les références et les lacunes. Certains énoncés non reconnus peuvent être ignorés. Utiliser des phrases courtes, des unités explicites et des versions non ambiguës. Un document sans déclaration de composant est refusé.

### 2. Inspecter les contrôles générés (V8.4.2)

Le contrat contient `nodes`, `edges`, `dependency_hints`, `endpoints`, `signatures`, `instructions`, `checks`, `required`, `gaps` et `references`. Chaque règle renvoie à une déclaration, au nom de fichier, à son empreinte et au repère d’origine. Les contradictions de version ou de seuil reconnues bloquent l’import. Les unités invalides et les informations manquantes produisent des lacunes. Une version absente empêche d’utiliser les événements du service. Un contrat sans contrôle exécutable peut être inspecté mais pas surveillé.

Le fichier est créé sans écrasement ; pour une nouvelle révision, utiliser un autre `--out`. Le lecteur vérifie l’empreinte du contenu et des références. Il s’agit d’un contrôle d’intégrité local, pas d’une signature d’auteur. Les procédures extraites sont seulement affichées.

| Attente documentée | Champ actuel | Règle du pilote |
|---|---|---|
| `P95 latency`, `Latence P95` | `duration_ms` | P95 par service sur 60 s, au moins 20 durées |
| `Error rate`, `Taux d'erreurs` | `status` | Proportion de réponses 5xx sur 60 s, au moins 20 réponses |
| `Request timeout` | `duration_ms` | Dernière lecture récente |
| `CPU usage` | `cpu_ratio` | Fraction de 0 à 1, seuil du document converti depuis un pourcentage |
| `Database pool size` et `Connection acquisition timeout` | `db_used`, `db_wait_ms` | Occupation à la limite et délai atteint, lectures espacées d’au plus 5 s |
| `Queue depth` et `Oldest age` | `queue_depth`, `oldest_age_s` | Profondeur et âge au-delà des limites déclarées |
| `Error CODE: …` ou `Erreur CODE : …` | `code` ou `message` | Code exact reconnu, symptôme et vérification documentaire |

Le minimum de vingt observations et les fenêtres de 60 et 30 secondes sont des paramètres du pilote, pas des normes déduites de la documentation. Un seuil strict `P95 < 500 ms` est franchi dès 500 ms ; `P95 : 500 ms` est franchi au-delà. Les délais d’expiration et tailles de pool sont atteints à égalité.

### 3. Connecter le flux actuel (V8.4.3)

```cmd
python -m lab84.demo --emit | python -m ops84 watch artifacts\v84\dispatch-v1.json
```

Pour un producteur externe, envoyer une ligne JSON UTF-8 par événement sur l’entrée standard ou suivre un fichier existant :

```cmd
python -m ops84 watch artifacts\v84\dispatch-v1.json --follow C:\Mesures\dispatch.jsonl
```

Le suivi commence à la fin du fichier, ignore les anciennes lignes et attend une ligne complète. Le lecteur gère la troncature constatée sur le même fichier. Relancer le suivi après remplacement du fichier. `Ctrl+C` termine la session. Pour tester uniquement un journal dans une autre fenêtre CMD, remplacer le chemin si nécessaire et lancer **après** le démarrage du suivi :

```cmd
python -c "import json,time;print(json.dumps(dict(namespace='parcel/lab/route/dispatch',service='routing',version='v3',id='live-1',at=time.time(),message='ERROR DB_ACQUIRE_TIMEOUT')))" >> C:\Mesures\dispatch.jsonl
```

Les champs obligatoires sont `namespace`, `id` unique par service, `service`, `version` et `at` en secondes Unix ou date ISO avec fuseau horaire. Ajouter `code`, `message` ou les mesures du tableau. `trace` est facultatif. Pour des journaux non structurés, le producteur doit fournir l’enveloppe JSON avec les métadonnées ; le système ne devine pas leur origine. Les noms de services doivent correspondre au contrat. Les champs imprévus, versions étrangères, événements futurs, doublons et événements de plus de 30 s sont refusés. Le périmètre déclaré est vérifié mais le producteur local n’est pas authentifié cryptographiquement.

La mémoire est bornée à 4 096 événements et les lignes à 16 Kio. La sortie ne répète ni texte brut du journal ni identifiants de requête. Le corps du message est écarté après reconnaissance du code. Les débits, percentiles et proportions sont agrégés par service ; les mesures liées à une requête ne sont pas empruntées à une autre trace pour confirmer une pression. Un chemin `declared_path` est une dépendance documentaire, et non la preuve d’un ordre causal. Seuls les services accessibles ayant une trace commune récente peuvent enrichir le constat d’entrée. `potential_impact` indique des consommateurs potentiels.

`symptom` localise un signal sans établir son mécanisme ; `suspected` propose une explication ; `conflicting` impose de départager les signaux ; `unknown` indique des observations insuffisantes. `within_observed_limits` ne garantit pas la santé globale. `rejected` refuse une entrée. `evidence`, `citations`, `hypotheses`, `missing` et `next_checks` permettent de vérifier les conclusions. Les résultats sont émis par événement, sans clôture automatique ni apprentissage en arrière-plan. Ce parcours CLI est indépendant du tableau de bord V8.3.

## Mesures et limites

```cmd
python -m pytest -q tests/v84
python -m lab84.evaluate
```

Chaque essai crée un répertoire vide, compile la documentation puis reçoit des événements contrôlés. Le générateur conserve les étiquettes. Sur 120 essais (50 pour le routage, 70 pour le rendu), le moteur a traité 1 360 événements et le vérificateur a contrôlé 4 340 occurrences de références. Le P95 de traitement en mémoire était de 0,418 ms par événement sur cette exécution, hors collecte, transport, attente de fenêtre et affichage.

| Situation | Résultat |
|---|---|
| Occupation et attente simultanées | 20/20 premières localisations et mécanismes attendus |
| Dépendance lente | 20/20 localisations et dépassements de P95, sans inventer de cause interne |
| File engorgée | 20/20 premières localisations et mécanismes attendus |
| Contrôles normaux, incomplets ou contradictoires | 60/60 abstentions sur le mécanisme, aucun signalement injustifié |

Ces observations synthétiques ne sont pas utilisées pour entraîner le moteur. Leurs familles de pannes correspondent aux règles choisies et les deux exemples sont internes. Ils vérifient le fonctionnement à froid, pas la précision en production. Le test du sémaphore et le test d’un troisième nom de service sans réseau sont distincts du tableau. L’apprentissage à partir de périodes saines et de retours vérifiés relève de V8.5 ; le transfert sur une application développée indépendamment relève de V8.6. [Bilan agrégé](evidence/v84-cold01.json).
