# V9.3 — Retrouver les faits connus à une date donnée

[Protocole](plans/v93-storage.md) · [Mesures scellées](evidence/v93-storage01.json) ·
[Transport et rejeu](v92-telemetry.md) · [Feuille de route](ROADMAP.md)

**Décision : conserver SQLite.** Les 200 lectures du banc d’essai ont
restitué les données attendues. PostgreSQL et Loki ont mis plus de temps que
les lecteurs locaux sur ce poste. La conservation et la restauration des
index de traces restent à qualifier. Les quatre migrations sont en `hold`.

## Consulter un dossier

À la racine, sous Windows CMD, démarrer la console V9.3 avec les dépendances
du `requirements.txt`. Un processus plus ancien doit être redémarré pour
enregistrer les nouvelles révisions. Un seul serveur par espace de travail.

```cmd
python -m ops86.server
```

Dans une seconde fenêtre, remplacer `dispatch` par la clé de l’application
[inscrite](live-monitoring.md) et exécuter :

```cmd
curl.exe -H "X-AiOps: live" http://127.0.0.1:8790/api/apps/dispatch/history
```

Relever `id` et `available` dans `cases`. Pour examiner l’état conservé à
cet instant, remplacer les deux valeurs d’exemple, en gardant les décimales :

```cmd
set DOSSIER=identifiant_local
set BORNE=1797349500.125
curl.exe -H "X-AiOps: live" "http://127.0.0.1:8790/api/apps/dispatch/history?uid=%DOSSIER%&until=%BORNE%"
```

`until` est une borne inclusive en secondes Unix. Par défaut elle vaut
l’heure de la consultation. Une date future, négative ou non finie entraîne
un refus. `available` indique l’heure d’enregistrement de la révision,
distincte de `opened` et des dates des mesures. À heure égale, la dernière
écriture l’emporte. Pour retrouver la confirmation d’un dossier déjà clos,
choisir une borne après l’enregistrement initial et avant la révision suivante.

* `historical: true`, `authority: false` : lecture seule. La revue est
  un état passé, jamais une permission actuelle. Aucun calcul d’incident,
  appel de modèle, apprentissage ou renouvellement de décision.
* `fields`, `measurements`, `trigger` et `citations` décrivent la détection
  initiale. Les identifiants de citation renvoient aux références du contrat
  correspondant dans `GET /api/apps/{clé}`. `contradicted`, `review`,
  `resolved` et `recovery_at` permettent de distinguer les étapes ultérieures.
  La cause proposée reste une hypothèse. Les textes des documents, les
  questions, les messages bruts et la prose du conseiller ne sont pas copiés.
* `missing: true` signifie qu’aucune révision ne correspond à la demande.
  Il n’y a pas de reconstruction rétroactive à partir du dernier état des
  anciens dossiers. L’absence d’historique ne prouve pas un état sain.
* Sans `uid`, le résultat contient au plus 100 dossiers, une révision par
  dossier. `truncated: true` signale une limite de réponse ou une perte
  possible de couverture sur l’application. Préciser le dossier pour
  restreindre la recherche.

La console enregistre les changements factuels dans `workspace.sqlite`,
dans la même transaction que le dossier, en direct comme en Kafka. Le journal
reste consultable après sortie de la fenêtre de 300 incidents. Il couvre les
applications inscrites et la sonde AiOps, pas le poste ni les dossiers V7.
La clé et l’empreinte du contrat, qui inclut les versions, limitent la lecture.
Il s’agit d’une console locale de confiance, pas d’un système de comptes clients.

Limites : 10 000 révisions par application ou 30 jours. Les lectures excluent
immédiatement les lignes trop anciennes. Le nettoyage a lieu au démarrage,
aux nouvelles révisions et environ chaque heure de collecte. Désinscrire
l’application supprime son journal dans la transaction de suppression.
Cela ne purge ni les sauvegardes externes ni les autres magasins V9.2.
Le [rejeu V9.2](v92-telemetry.md) recalcule séparément des événements
masqués ; ici, on consulte une décision effectivement enregistrée.

## Résultats de storage01

| Lecture | Exactes | P50 (ms) | P95 (ms) | Ressource mesurée |
|---|---:|---:|---:|---|
| Dossiers SQLite | 60/60 | 0,2134 | 0,2371 | fichier de 304 Kio |
| Dossiers PostgreSQL | 60/60 | 1,4164 | 2,7412 | 33,07 Mio |
| Journaux locaux | 20/20 | 2,2482 | 3,1738 | fichier de 112 Kio |
| Journaux Loki | 20/20 | 13,2830 | 16,3883 | 67,48 Mio |
| Traces Tempo | 20/20 | 7,4936 | 15,0330 | 40,02 Mio |
| Traces Jaeger | 20/20 | 3,9233 | 4,3716 | 13,20 + 20,74 Mio |

Les Mio indiquent la mémoire instantanée des conteneurs après les lectures,
hors coût du moteur Docker. Les Kio indiquent de l’espace disque, pas de la
mémoire. Latences de bout en bout côté lecteur, accès réseau local compris.
Un seul passage séquentiel sur Windows, Python 3.13.0, SQLite 3.45.3,
psycopg 3.3.5, Docker Linux. Les résultats ne mesurent ni la concurrence,
ni les coûts d’exploitation, ni la tenue en charge de longue durée.

**Dossiers.** Deux périmètres × 100 dossiers × trois états. Les 600 révisions
synthétiques ont été vérifiées après restauration. SQLite protège le
périmètre dans l’adaptateur ; PostgreSQL applique également une politique
par rôle côté serveur. Lecture et insertion étrangères refusées. Sur les
copies restaurées, la suppression du premier périmètre a préservé le second,
puis l’expiration a retiré le reste. L’inventaire source était intact pour
le retour. La sauvegarde SQLite en mémoire et la copie logique PostgreSQL
dans un schéma neuf éprouvent le transfert de ce journal, pas la reprise
d’un serveur complet après sinistre. Le gain minimal de 25 % sur le P95
n’a pas été atteint.

**Journaux et traces.** Les 100 enveloppes ont été lues à mi-lot et en fin
de lot. Les 40 spans ont conservé identifiants, services, liens parents et
horodatages malgré des IDs réutilisés. Loki et Tempo séparent les requêtes
par en-tête de périmètre. Jaeger utilise une instance en mémoire par
périmètre. Cette différence de configuration interdit de conclure à une
supériorité générale. Aucune preuve d’effacement sélectif, de rétention
effective à long terme ni de restauration pour ces trois index. Les données
de qualification sont entièrement synthétiques.

## Verification

Le contrôle du résultat d’origine exige le dossier local scellé
`artifacts/demo/v93/storage01`. Seuls les agrégats sont dans Git.

```cmd
python -m lab93.study verify --study storage01
python -m lab92.study verify --study transport01
```

Sur un poste sans ce dossier, `python -m lab93.study run --study storage01`
crée sa propre campagne locale avec les [images épinglées](../infra/compose.v93.yml).
Si le dossier existe, la commande vérifie puis relit les mesures sans les
remplacer. Les latences d’un nouveau poste et son empreinte seront différentes.
Réserver les ports locaux 49310, 49318–49321, 49332, 49386 et 49387.
Les deux campagnes nécessitent des espaces distincts du serveur réel.

Pour les contrôles d’intégration, utiliser un projet Kafka jetable neuf
(49092), le [Collector natif vérifié](v92-telemetry.md) et les ports 14318
et 18920 libres. Dans une fenêtre CMD dédiée :

```cmd
docker compose -p qualification-v93 -f infra\compose.v92.yml --profile stream up -d --wait kafka
set AIOPS_OTELCOL=C:\Outils\otelcol.exe
set AIOPS_REAL_KAFKA=1
set AIOPS_STORAGE93=1
python -m pytest -q tests/v93 tests/v92 tests/v91 tests/v9 tests/v88 tests/v87 tests/v86/test_live.py -rs
docker compose -p qualification-v93 -f infra\compose.v92.yml --profile stream down --volumes
```

Les services V9.3 sont créés et retirés automatiquement par le banc d’essai.
Le démarrage normal n’en dépend pas. Pour revenir au serveur V9.2, arrêter
la collecte, conserver une copie hors ligne de l’espace de travail et
relancer la version antérieure sur la copie de référence. Ne pas considérer
une période sans écriture V9.3 comme couverte. La prochaine étape est un
protocole V9.4 de suivi des évaluations hors ligne, sans promotion automatique.
