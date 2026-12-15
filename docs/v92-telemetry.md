# V9.2 — Télémétrie unifiée et transport facultatif

[Plan](plans/v92-platform.md) · [Protocole](plans/v92-transport-study.md) ·
[Résultats scellés](evidence/v92-transport01.json) · [CI](ci.md) ·
[Console](live-monitoring.md)

**Décision : `review_only`.** Les décisions concordent sur les entrées
fraîches testées. Kafka permet ici la reprise et la séparation des lecteurs,
avec un délai supérieur aux appels directs. Le mode direct reste recommandé
par défaut. Aucun mode n’exécute une correction opérationnelle.

## Démarrer en local

Dans Windows CMD, à la racine avec Python 3.13 et les dépendances du
`requirements.txt` installées :

```cmd
python -m ops86.server --transport direct
```

Ouvrir [la console](http://127.0.0.1:8790/). `--transport direct` peut être
omis. `--advisor nvidia`, `--advisor local` et `--shop` restent facultatifs.
Un seul processus de collecte doit posséder l’espace de travail. Un serveur
déjà lancé conserve son ancienne version jusqu’au redémarrage. Les sondes
HTTP et les flux applicatifs sont distincts ; la charge du poste est locale.

### Application sans historique et Collector

Dans **Applications → Ajouter une application**, importer
[catalog.md](../knowledge/transfer/catalog.md) avec la découverte des
formulations, la clé `catalog` et le périmètre `studio/lab/inventory/catalog`.
Les ressources OTLP doivent fournir `service.namespace`, `service.name` et
`service.version` exacts. Exemple : `storefront` / `v1` appelle `catalog`
/ `v14.1`. Garder les identifiants de trace et de span parent concordants
avec les durées imbriquées. Un même horaire ne démontre pas un appel.

Dans un second terminal, placer le binaire officiel OpenTelemetry Collector
Core Windows AMD64 de la distribution 0.140.0 dans un répertoire local,
vérifier son empreinte et démarrer :

```cmd
set AIOPS_OTELCOL=C:\Outils\otelcol.exe
certutil -hashfile "%AIOPS_OTELCOL%" SHA256
set AIOPS_APP_KEY=catalog
set AIOPS_CONSOLE_PORT=8790
"%AIOPS_OTELCOL%" --config=infra\otel.v92.yaml
```

SHA-256 du binaire Windows testé :
`67a739a2a032fcff80ad77f4b8f9b4d32dc9ccd79bd4bd76fe56f967d8bfda0c`.
Il annonce 0.140.1 avec composants 0.140.0. Le profil Compose `collector`
est réservé à un environnement où `network_mode: host` partage la boucle
locale ; le test Windows utilise le binaire natif. Ne pas élargir l’écoute.
Envoyer les lots à `http://127.0.0.1:14318/v1/traces`, `/v1/metrics` ou
`/v1/logs`. Le Collector transmet du JSON sans compression avec `X-AiOps: live`
vers `/api/apps/catalog/v1/{kind}`. Un profil ne dessert qu’une application.
Prise en charge limitée aux traces, corps texte et jauges documentées dans
[la normalisation](../ops87/otel.py). Pas d’histogrammes ou de sommes OTLP.
Le test relie deux services HTTP réels, deux appels en erreur 503, une
jauge et un journal masqué. Le lot d’un autre périmètre est refusé.

### Mesures Prometheus et sources autorisées

`curl.exe http://127.0.0.1:8790/metrics` fournit une exposition texte
Prometheus (`promtool check metrics` vérifié). Les séries `aiops_*` mesurent
la console : opérations par signal et transport, délai du dernier relevé,
profondeur en attente, pertes par expiration, temps de traitement et replis.
En Kafka, `queued` décrit l’écriture locale et `accepted` la projection ;
ne pas additionner les deux pour compter les événements uniques. Les
compteurs de processus repartent au redémarrage, sauf les pertes de la file
persistée. La durée moyenne se calcule à partir des variations de
`aiops_processing_seconds_total` et `aiops_processing_observations_total`.

L’import utilise un **export local** de vecteur instantané, pas un balayage
de cibles. Inscrire [dispatch](../knowledge/cold-start/dispatch.md) comme
dans le [guide](live-monitoring.md), démarrer le serveur avec
`--prometheus-app dispatch`, puis envoyer un export frais :

```cmd
curl.exe -H "X-AiOps: live" -H "Content-Type: application/json" --data-binary "@vector.json" http://127.0.0.1:8790/api/apps/dispatch/prometheus
```

Le JSON doit contenir `status: success`, `data.resultType: vector` et
`data.result` (1 à 128 objets). Chaque objet contient `metric` avec les
labels `__name__`, `namespace`, `service`, `version`, `unit` et `value`
sous forme `[horodatage Unix en secondes, "valeur"]`. Garder l’heure
réelle de l’échantillon. Exemple : `db_pool_wait_seconds`, `seconds`,
`routing`, `v3` ; `1.3` donne 1 300 ms. Une seule série par service et champ.
Les noms de plateforme sont exclus. La [liste des correspondances](../ops92/metrics.py) est fermée.

```cmd
python -m ops86.forward dispatch routing --discover --compose "C:\Projet\compose.yml"
python -m ops86.forward dispatch routing --follow "C:\Logs\routing.log"
```

La découverte lit les noms de processus et les noms et versions d’image du
manifeste fourni ; une correspondance ne crée ni connexion ni autorisation.
L’adaptateur Python `discover(..., exporters=...)` accepte aussi les métadonnées
de l’exporteur en lecture seule dans le bon périmètre. Le relais suit les
nouvelles lignes UTF-8 complètes, limite 4 096 octets, conserve la ligne
masquée en attente et son horodatage, puis reprend au dernier acquittement.
Il vérifie le fichier et une empreinte des 256 octets précédents. Une
rotation peut faire perdre le suffixe non lu d’un ancien fichier ; une
réécriture identique jusqu’à l’empreinte n’est pas distinguable. En cas de
refus, vérifier la ligne et l’heure avant reprise, sans rajeunir l’événement.

## Kafka local facultatif et retour au direct

Avec Docker Desktop en mode Linux, dans CMD :

```cmd
docker compose -p aiops-v92 -f infra\compose.v92.yml --profile stream up -d --wait kafka
python -m ops86.server --transport kafka
```

Le service vérifie l’identité du cluster local sur `127.0.0.1:49092`. Le
topic `aiops.telemetry.v1` a une partition et une clé périmètre + contrat.
Il est indépendant de V7 et de BGL. Les données numériques, versions,
services, codes documentés et alias restent locaux ; aucun texte libre ni
identifiant de requête brut dans les messages. Ni chiffrement ni identité
multi-utilisateur : laboratoire local seulement.

Le reçu `queued` signifie que le contenu masqué est validé et enregistré
dans SQLite, **pas** qu’un incident a été détecté. Le serveur associe le
curseur et le reçu ; une nouvelle remise avec le même contenu est un doublon
et une divergence est refusée. Les événements métier et changements sans
correspondance sont refusés par défaut. Pas de bascule silencieuse en direct.
Pour inspecter la file :

```cmd
python -c "import httpx;print(httpx.get('http://127.0.0.1:8790/api/live',headers={'X-AiOps':'live'},trust_env=False).json()['delivery'])"
```

`pending`, `oldest_s`, `states`, `expired`, `dropped` distinguent les lignes
en attente, livrées, traitées, mises en quarantaine et expirées. La limite
de 32 Mio porte sur les enveloppes conservées, y compris les reçus traités,
pas sur la taille physique des bases. À saturation, les nouvelles écritures
sont refusées ; une expiration après 24 h peut causer une perte comptée.
Le flux JSONL de l’inbox ne possède pas le curseur durable du relais texte :
préférer les envois avec acquittement pour les sources nécessitant une reprise.
La continuité de la fenêtre en mémoire n’est pas garantie à travers un arrêt ;
les dossiers et dispositions déjà validés restent enregistrés.

Le lecteur d’archive est indépendant. Pour un contrat donné,
`ops92.replay.replay(policy, archive, until=...)` utilise une base temporaire,
l’heure d’origine et une limite de disponibilité. L’archive conserve au
plus 50 000 lignes ou 24 h et compte les lacunes de rétention. Le rejeu
ne modifie pas les autorisations, la file active ou les références saines.

Pour revenir au direct, suspendre les émetteurs, attendre `pending: 0`,
arrêter le serveur par `Ctrl+C`, puis :

```cmd
docker compose -p aiops-v92 -f infra\compose.v92.yml --profile stream stop kafka
python -m ops86.server --transport direct
```

Si le broker est indisponible, garder la base et le volume. Relancer le mode
Kafka pour solder la file avant tout changement de mode. Les événements
dépassant la fraîcheur à la livraison sont isolés, pas antidatés.

## Résultats de transport01

| Offre | Direct : débit / P50 / P95 | Kafka : débit / P50 / P95 | File maximale observée | CPU / RSS du processus commun |
|---|---|---|---|---|
| 5/s, 50 événements | 5/s · 1,242 / 10,613 ms | 5/s · 254,882 / 4 007,403 ms | 21 · 4,008 s | 1,531 s / 47,57 Mio |
| 20/s, 200 événements | 20/s · 1,340 / 11,093 ms | 19,554/s · 232,368 / 444,147 ms | 8 · 0,357 s | 4,422 s / 49,12 Mio |

Chaque niveau dure dix secondes hors rattrapage. Le premier inclut
l’initialisation du topic et du groupe. Le temps de traitement direct
est mesuré autour de l’appel ; Kafka mesure du reçu à la disposition
locale. Les deux voies partagent le poste et le processus ; le coût Docker
n’est pas inclus. Deux puis dix-sept dossiers concordants. Les 250 entrées
fraîches ont le même statut et le même périmètre ; zéro perte, ajout,
décision dupliquée ou intervention. Doublon, conflit d’identité, version
incorrecte et événement périmé sont distingués. Une file pleine refuse
la nouvelle écriture. Un conseiller ralenti et une archive bloquée ont
fait l’objet de contrôles séparés.

Après **60,007 s** sans broker et un changement de processus, les 12 reçus
en attente ont tous été archivés, mis en quarantaine et rejoués séparément.
Le rattrapage a pris 0,672 s après le retour du broker à l’état prêt.
Les quatre événements frais suivants ont donné un incident. Un essai
court par niveau ne démontre pas une capacité soutenue ni une supériorité
de Kafka. La V9.3 peut commencer par un **plan de comparaison du stockage**
selon les [critères d’adoption](plans/v92-platform.md#subsequent-release-gates),
sans migration par défaut.

### Vérifier

```cmd
set AIOPS_REAL_KAFKA=1
python -m pytest -q tests/v92 tests/v91 tests/v9 tests/v88 tests/v87 tests/v86/test_live.py -rs
python -m lab92.study verify --study transport01
```

Les tests nécessitent `AIOPS_OTELCOL`, le port 18920 libre et un broker
V9.2 jetable. Pour l’étude, libérer d’abord 49092 : la commande
`python -m lab92.study run --study transport01` crée et retire son propre
projet. Si l’étude existe déjà, elle vérifie et relit le résultat local
au lieu de le remplacer. `verify` nécessite le dossier local scellé sous
`artifacts/demo/v92/transport01`. Une autre exécution réelle aura d’autres
horodatages et latences ; elle ne reproduira pas l’empreinte publiée.
