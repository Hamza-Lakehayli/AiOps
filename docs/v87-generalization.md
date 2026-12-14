# V8.7 — Découverte, télémétrie standard et diagnostic de contention

[Plan figé](plans/v87-generalization.md) · [Console](live-monitoring.md) · [Résultats principaux](evidence/v87-generalize02.json) · [Première collecte](evidence/v87-generalize01-replay.json) · [Feuille de route](ROADMAP.md)

**Décision : observation seule.** Le pilote distingue une requête lente avec attente de verrou mesurée d’une requête aussi lente sans cette observation. La persistance des écarts réduit les signalements isolés, mais retarde les avertissements et ne distingue pas encore une dérive durable légitime d’une panne. Aucune remédiation n’est déclenchée.

## Essai rapide dans Windows CMD

Depuis la racine du dépôt avec Python 3.13 et les dépendances du fichier `requirements.txt` :

```cmd
call .venv\Scripts\activate.bat
python -m ops86.server --shop
```

Ouvrir [la console sur 8790](http://127.0.0.1:8790/). La commande reste `ops86.server` pour conserver les inscriptions et les journaux. Omettre `--shop` si le profil V7 n’est pas configuré. Si la console tourne déjà, actualiser la page.

Pour voir le parcours complet sans écrire dans l’espace opérationnel, dans un autre terminal :

```cmd
call .venv\Scripts\activate.bat
python -m lab87.demo
```

Ouvrir [la carte du catalogue](http://127.0.0.1:8791/#map/catalog), puis [les incidents](http://127.0.0.1:8791/#incidents/catalog). La démo injecte deux **traces synthétiques** à son lancement, dans un profil temporaire. Les segments expirent après cinq minutes ; relancer la démonstration pour renouveler les observations. Les incidents restent consultables jusqu’à la fermeture du serveur. Le poste et la sonde de la console restent des mesures réelles. Pour `catalog`, vérifier la limite documentée de 150 ms et la mesure synthétique de 245 ms. Essayer « Quelle attente SQL a été mesurée ? ».

![Carte sur traces synthétiques avec un appel corroboré et un appel non déclaré](evidence/v87-topology.png)

## Connecter une application

1. **Ajouter une application** → **Documentation + JSON / OpenTelemetry**. Choisir un identifiant et le périmètre `organisation/environnement/parcours/application`. Le champ propose une valeur locale modifiable.
2. Laisser **Déduire les règles du texte et de la configuration** coché. Charger les documents. Exemple : [catalog.md](../knowledge/transfer/catalog.md) avec l’identifiant `catalog` et le périmètre `studio/lab/inventory/catalog`. Décocher pour retrouver l’analyse stricte de V8.4.
3. **Vérifier les règles** : relire les formulations normalisées et les phrases d’origine, les versions, les seuils, les liens et les passages à vérifier. La rubrique **Mesures à fournir** indique les champs par service et la base HTTP avant l’inscription. Une version ou un seuil contradictoire bloque la génération. Une limite SQL est une condition de diagnostic complémentaire, pas un incident indépendant.
4. **Démarrer la surveillance** puis consulter la fiche de l’application. Les trois chemins locaux sont `POST /api/apps/IDENTIFIANT/v1/traces`, `/v1/logs` et `/v1/metrics` sous la même base. Les entrées JSON V8.4, le suivi de fichier et les sondes HTTP existantes restent disponibles. Une inscription limitée à une sonde HTTP ne reçoit pas de lot OTLP.

Le traitement documentaire est local et déterministe. Les phrases « The catalog API runs version v14.1 », « It forwards requests to catalog », « The request timeout is 300 milliseconds » et « Le délai de requête est fixé à 300 ms » illustrent les formes reconnues. `depends_on` dans Compose reste un indice de démarrage. Les opérations OpenAPI peuvent être inspectées. Le lecteur n’interprète pas librement tous les manuels, diagrammes ou tableaux. Si une version ou une hypothèse manque, compléter le document ; ne pas inventer de limite.

### Contrat OpenTelemetry accepté

Le connecteur prend en charge un **sous-ensemble de [OTLP/HTTP JSON](https://opentelemetry.io/docs/specs/otlp/)**, pas gRPC, Protobuf binaire ou les requêtes compressées. Utiliser une requête locale sans compression, `Content-Type: application/json`, `X-AiOps: live`, au plus 128 observations et 512 Kio. L’en-tête est une protection d’origine du laboratoire et non une authentification d’entreprise. Le profil est destiné à une machine locale de confiance.

Chaque ressource doit fournir `service.namespace` (périmètre complet), `service.name` (nom déclaré) et `service.version` (version exacte). Le périmètre complet est une convention de ce pilote. Les temps de fin ou d’observation sont des nanosecondes Unix et doivent dater d’au plus 30 secondes. Configurer l’exporteur avec un délai de lot inférieur à cette limite. Les identifiants de trace et de segment sont des chaînes hexadécimales non nulles de 32 et 16 caractères.

| Signal | Données utilisées |
|---|---|
| Traces | `resourceSpans` → `scopeSpans` → `spans`. Durée via `startTimeUnixNano` et `endTimeUnixNano`, `traceId`, `spanId`, `parentSpanId`, attribut facultatif `http.response.status_code` ou `http.status_code`. |
| Attente SQL | Attribut de segment personnalisé `aiops.db.lock_wait_ms` numérique, de 0 à la durée de la requête. Nécessite une limite explicite, par exemple `Database lock wait is limited to 150 ms.` Il faut instrumenter la requête ou disposer d’un observateur corrélé. |
| Journaux | `resourceLogs` → `scopeLogs` → `logRecords`. `timeUnixNano`, `body.stringValue` et `traceId` facultatif. La console conserve le code connu ou le motif masqué. |
| Jauges | `resourceMetrics` → `scopeMetrics` → `metrics` → `gauge.dataPoints`. Une valeur `asInt` ou `asDouble` et `timeUnixNano`. Pas de somme ou d’histogramme. |

Jauges reconnues : `process.cpu.utilization` ou `system.cpu.utilization` (unité `1`, ratio), `db.client.connections.usage` (`{connection}`, transmettre uniquement le nombre de connexions en usage), `aiops.db.wait` (`ms`, attente d’acquisition), `aiops.queue.depth` (`{job}`) et `aiops.queue.oldest` (`s`). Filtrer les dimensions côté source avant export : le pilote attend une valeur par mesure, instant et service. La jauge d’acquisition ne remplace pas une attente de verrou mesurée sur la requête.

**Exemple Python** après inscription du catalogue. Ce message de test est un journal synthétique. Utiliser un espace de test, pas une base d’apprentissage opérationnelle.

```python
import time
import httpx

attrs = {"service.namespace": "studio/lab/inventory/catalog",
         "service.name": "catalog", "service.version": "v14.1"}
resource = {"attributes": [{"key": k, "value": {"stringValue": v}} for k, v in attrs.items()]}
record = {"timeUnixNano": str(time.time_ns()), "body": {"stringValue": "INFO request completed"}}
batch = {"resourceLogs": [{"resource": resource, "scopeLogs": [{"logRecords": [record]}]}]}
with httpx.Client(trust_env=False, timeout=4) as client:
    response = client.post("http://127.0.0.1:8790/api/apps/catalog/v1/logs",
                           headers={"X-AiOps": "live"}, json=batch)
    print(response.status_code, response.json())
```

Une réponse `{}` confirme l’acceptation. Consulter `partialSuccess` pour les doublons ou refus individuels. Une structure, une version ou une mesure invalide entraîne un refus du lot. Les identifiants bruts, noms d’opérations libres et attributs inutiles ne sont pas envoyés au fournisseur IA. Le connecteur limite chaque carte à 4 096 segments récents et affiche au plus 100 liens observés. Il rapproche les identifiants parents et enfants dans une même trace et une même application, même si l’enfant arrive d’abord. Une trace ne crédite qu’une fois un même arc. Une simple coïncidence temporelle ne crée pas de dépendance.

**Carte des services** distingue `Corroboré`, `Déclaré uniquement` et `Observé, non déclaré`. Un appel inattendu est une piste, pas une modification automatique du contrat. Le détail d’un incident conserve les liens récents du service disponibles lors de la confirmation ; ces liens de contexte ne prouvent pas la cause de l’incident.

Un journal sans code reconnu associé à une requête lente ne compte pas comme une seconde mesure de latence. Il reste disponible dans **Logs en direct**. Le même principe s’applique à une jauge sans rapport avec le dépassement.

## Essai PostgREST et PostgreSQL

Le laboratoire utilise [PostgREST](https://postgrest.org/) v14.1 non modifié, PostgreSQL 17.12, une vue de catalogue en lecture seule et des identifiants uniquement valables sur son réseau Docker interne. Ni port publié ni accès du conteneur au moteur Docker. Le premier téléchargement et la construction des images nécessitent un accès au registre. Le moteur d’analyse local ne requiert pas de fournisseur. Les seuils sont des hypothèses de laboratoire, pas des engagements du logiciel amont.

Le contrôleur répartit 24 épisodes de cinq requêtes dans un ordre pseudo-aléatoire figé. Les trois premières requêtes d’un épisode long subissent soit un verrou exclusif de 450 ms, soit un délai de requête de 450 ms sans verrou. Un contrôle bref n’affecte que la première requête, pendant 100 ms. Un observateur SQL distinct lit `pg_locks` et vérifie les bloqueurs du lecteur à un instant fixe, environ 250 ms après le départ de la requête. Le temps d’attente est **l’âge du verrou en attente à cet instant**, pas la durée totale du blocage. Les mesures hors requête sont inconnues, pas nulles au sens de zéro.

Les deux parcours utilisent les mêmes durées et réponses, une fois sans attente mesurée et une fois avec. L’adaptateur convertit les mesures côté client vers le format des segments ; il ne prétend pas disposer de segments internes PostgREST. L’analyse reçoit les observations dans l’ordre enregistré ; les étiquettes du contrôleur ne sont consultées que pour le score. La confirmation demande deux requêtes consécutives au-delà de 300 ms. L’attribution supplémentaire exige au moins 150 ms d’attente SQL sur la requête lente.

| `generalize02` · six épisodes par groupe | Lenteur confirmée | Verrou attribué avec la seule latence | Verrou attribué avec la mesure SQL |
|---|---:|---:|---:|
| Verrou durable | 6/6 | 0/6 | 6/6 |
| Requête lente sans verrou | 6/6 | 0/6 | 0/6 |
| Verrou bref | 0/6 | 0/6 | 0/6 |
| Requête normale | 0/6 | 0/6 | 0/6 |

Les 120 lectures ont toutes retrouvé la réponse attendue. Le délai reconstitué de confirmation est de 915 à 936 ms sur les douze épisodes longs. La mesure SQL a distingué les deux mécanismes sans changer la détection de lenteur. Elle ne prouve ni fuite de connexion ni défaut du code applicatif. La spécialisation de la sonde SQL, la sérialisation des requêtes et l’absence de traces internes limitent le transfert.

La [première collecte](evidence/v87-generalize01-replay.json) a également fourni 120 lectures. Sa vérification complète a échoué sur un import Python manquant dans l’expérience d’apprentissage. Son empreinte initiale a été contrôlée et les mesures SQL rejouées séparément. Après ajout du seul import, le protocole a été scellé de nouveau sous `generalize02` et la collecte répétée. Les résultats par groupe sont concordants ; les deux séries ne sont pas additionnées. Sceau du second bilan : `5546e2a9115f1351c4725a63620c65596ab6acef1896278d1c2589ae8d83ec6c`.

## Filtrage des écarts comportementaux

Dans **Apprentissage**, ouvrir une minute pour distinguer un nouveau motif d’un écart persistant. La décision V8.4 reste prioritaire. La couche expérimentale exige deux minutes complètes et contiguës sur le même champ, le même service et le même régime, avec des références suffisantes et sans exclusion. Les nouveautés seules restent visibles. Aucun indice appris ne crée d’incident opérationnel.

Comparaison sur 40 séquences synthétiques nouvelles, 20 par contrat V8.5, huit minutes saines validées avant chaque séquence. Les nombres sont des **épisodes** ayant au moins un signal sur trois minutes, pas des notifications humaines.

| Groupe | V8.5 brut + règles | Avec persistance + règles |
|---|---:|---:|
| Ralentissement durable sous le seuil | 40/40 | 40/40 |
| Pic isolé | 40/40 | 0/40 |
| Nouveau motif bénin | 40/40 | 0/40 |
| Dérive légitime durable | 40/40 | 40/40 |
| Deux écarts séparés par une lacune | 40/40 | 0/40 |
| Dépassement documentaire | 40/40 | 40/40 |

Sur les ralentissements sous le seuil, le premier indice passe de 60 à 120 s. La couverture baisse de 120/120 à 80/120 minutes, malgré la détection des 40 épisodes. Sur les dérives légitimes, les faux signaux passent de 108/120 à 68/120 minutes, mais touchent toujours les 40 épisodes. Les 40 minutes de lacune sont exclues du décompte ; cette interruption peut masquer un incident. Le délai des dépassements documentaires reste de 57 s dans ce scénario. Ces données de test ne sont pas injectées dans la mémoire de l’opérateur.

## Reproduire

```cmd
python -m pytest -q tests/v87 tests/v86/test_live.py
python -S -m lab87.study smoke
python -S -m lab87.study freeze --study generalize02
python -S -m lab87.study collect --study generalize02
python -S -m lab87.study verify --study generalize02
```

La collecte requiert Docker Desktop en mode Linux. Les commandes utilisent les versions figées dans `infra/compose.v87.yml` et la sonde construite depuis `requirements.txt`. Les sorties de travail sous `artifacts/v87/` ne sont pas publiées. Les étapes réutilisent les dossiers scellés. Choisir un nouvel identifiant pour une nouvelle mesure.
