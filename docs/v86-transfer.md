# V8.6 — Transfert vers une application indépendante

[Protocole fixé avant collecte](plans/v86-transfer.md) · [Démarrage à froid](v84-zero-history.md) · [Apprentissage local](v85-learning.md) · [Feuille de route](ROADMAP.md)

**Décision `transfer01` : `hold`.** Sans historique de l’application, V8.4 a signalé la bonne interface en premier lors des trois perturbations longues de l’application et du test de cache auxiliaire. L’ajout de V8.5 n’a amélioré ni le premier rang ni le délai. Il a signalé trois des quatre contrôles brefs. Conserver l’apprentissage en observation seule. [Bilan agrégé vérifié](evidence/v86-transfer01.json).

## Résultats mesurés

**Première minute, zéro historique.** Avant tout apprentissage, la lecture PostgreSQL a dépassé le délai documentaire de 350 ms. Le premier signal concernait `db` à 0,7065 s du début de la perturbation. La lecture lente constitue un symptôme ; le verrou exclusif n’est connu que du contrôleur. Ce premier essai est distinct des huit minutes de comparaison suivantes.

**Apprentissage.** Chacune des six interfaces a fourni neuf fenêtres saines admissibles, soit 54 validations temporaires. Les huit fenêtres suivantes sont restées hors apprentissage. Les décisions documentaires de V8.4 ont été comparées événement par événement à celles restituées par V8.5. Les deux parcours sont identiques avant ajout des indications comportementales.

| Perturbation longue | Premier signal dans les deux bras | Délai reconstitué | Contrôle bref : signaux V8.4 → avec V8.5 |
|---|---|---:|---|
| Verrou PostgreSQL | `db` | 0,7042 s | aucun → `db` |
| Afflux de 110 votes supplémentaires | `worker` | 2,5081 s | aucun → aucun |
| Pause du courtier Redis | `redis` puis `vote` | 0,7278 s | aucun → `redis`, `vote` |
| Pause du cache auxiliaire | `cache` | 0,7770 s | aucun → `cache` |

Sur les trois perturbations de l’application, la cible figure au premier rang et donc dans les trois premiers dans **3/3** cas pour chaque bras, sans abstention. Le cache auxiliaire ajoute séparément **1/1**. Le premier signal Redis précède le signal HTTP d’environ 1,5 ms seulement : ce classement temporel est sensible à l’ordonnancement. Il ne permet pas à lui seul de prouver la propagation d’une panne.

Le seul mécanisme proposé par le moteur est l’accumulation de tâches (`backlog`). Au premier dépassement conjoint, la file comptait 88 votes et la tête attendait depuis 2,48 s. Le contrôleur avait injecté un afflux de demandes ; l’alerte ne démontre pas que le processus .NET était défaillant. Les trois autres signaux sont des dépassements de durée. Le banc n’a pas fourni de traces distribuées de bout en bout, de journaux applicatifs ni d’attentes SQL au moteur.

**Coût des faux signaux.** Sur les contrôles propres à l’application, le système combiné a signalé 2/3 minutes contre 0/3 pour la référence ; sur le cache, 1/1 contre 0/1. Le total représente quatre couples service-minute signalés sur 24 sous contrôle, contre zéro à froid. Ces pauses brèves ont bien ralenti les sondes ; le protocole les classe comme contrôles qui ne justifient pas une alerte. Une seule répétition par couple ne mesure pas un taux de fausses alertes en entreprise.

**Intégrité et coût.** Les 432 votes réguliers et 115 votes supplémentaires ont tous été retrouvés avec le bon choix, soit **547/547**. Les 18 minutes ont fourni 2 592 observations, 3 138 références documentaires vérifiées et 288 lectures en cache sur 432. La collecte complète avec préparation et arrêt a pris 1 136,45 s ; le rejeu initial a pris 3,06 s. La sonde a utilisé 3,187 s de CPU et atteint 47 168 Kio de mémoire résidente. PostgreSQL 17.12 et les deux Redis 7.4.12 étaient isolés du réseau externe pendant l’essai. Aucune action de remédiation n’a été exécutée.

Le second rejeu et l’inspection indépendante des alertes ont confirmé l’ordre des services et les délais, sans dépassement antérieur aux injections. Sceau du bilan : `23d9e966d7282084b8c22b28ac356c33227df4ef8b0bf911d9b0dbee6408a77a`. SHA-256 du [fichier publié](evidence/v86-transfer01.json) : `e0551722b43b658e2c2f5e5252fd99f8ae73fcd9e46133c6b2809d107daab2b7`.

## Question de l’essai

Les moteurs V8.4 et V8.5 peuvent-ils signaler une perturbation sur une application développée ailleurs, sans historique préalable et sans modifier leurs règles ? Le test porte sur la **localisation d’un symptôme**. Il ne qualifie ni l’origine exacte d’une panne ni l’efficacité d’une intervention.

### Application et données de départ

Le banc exécute les images non modifiées de [Docker Samples — Example Voting App](https://github.com/dockersamples/example-voting-app/tree/1df1971b6b289f9686d14df900d28b141b495ba6). Le service Python `vote` accepte une réponse et la dépose dans une liste Redis. Le consommateur .NET `worker` retire le message, puis écrit dans PostgreSQL. Le service Node.js `result` lit les résultats. Un second Redis sert de cache de lecture au **banc de mesure** ; il ne fait pas partie du produit amont.

```text
POST / → vote → Redis (liste votes) → worker → PostgreSQL ← result
                                                   ↑
                                 sonde de comptage avec cache séparé
```

L’entrée documentaire est la [description du déploiement](../knowledge/transfer/voting.md). Les noms et relations reprennent l’architecture amont. Les objectifs et alias de version sont des conventions du laboratoire, pas des engagements de Docker. Le moteur n’a reçu aucun ancien vote, exemple de log, modèle entraîné ou étiquette d’injection. L’installation a nécessité une traduction de la documentation et une sonde de mesure spécifique. Le transfert sans travail d’intégration reste à démontrer.

### Mesures et limites

| Interface | Observation normalisée | Ce qu’elle ne permet pas de déduire |
|---|---|---|
| `vote` | Statut et durée d’une soumission HTTP régulière | L’acceptation ne garantit pas encore l’écriture durable. |
| `redis` | Temps d’un aller-retour `PING` sur le courtier | Ce n’est pas une durée de traitement de bout en bout. |
| `worker` | Longueur de la liste et âge depuis la soumission du plus ancien bulletin en attente | Une accumulation peut provenir de la demande, du consommateur ou du stockage. |
| `db` | Durée d’une lecture du nombre de bulletins | Une lecture lente ne prouve pas à elle seule une attente de verrou. |
| `result` | Temps de réponse HTTP de la page | Une page servie ne garantit pas la fraîcheur des résultats diffusés. |
| `cache` | Temps de lecture du compteur, avec remplissage depuis PostgreSQL si nécessaire | Ce chemin auxiliaire doit être distingué du parcours amont. |

Le contrôleur génère un identifiant synthétique distinct par soumission et conserve le choix attendu en mémoire. À la fin de chaque minute, il vérifie que la liste est vide et que les identifiants et les choix enregistrés dans PostgreSQL correspondent exactement aux reçus. Les impulsions supplémentaires comptent dans les reçus mais ne modifient pas le nombre de sondes régulières. Aucun identifiant de bulletin n’est transmis au moteur de détection.

## Reproduction depuis Windows CMD

Docker Desktop en mode conteneurs Linux, Python 3.13 et dépôt ouvert à la racine. Le premier téléchargement des images et la construction de la sonde nécessitent Internet. Les pilotes de la sonde sont épinglés dans le fichier `requirements.txt` racine et installés dans l’image. Le banc ne nécessite ni clé d’inférence ni serveur de modèles.

```cmd
call .venv\Scripts\activate.bat
python -m lab86.stack
python -m lab86.study freeze --study transfer01
python -m lab86.study collect --study transfer01
python -m lab86.study verify --study transfer01
python -m lab86.inspect_trial --study transfer01 --minute 1
```

`lab86.stack` vérifie une soumission sur un projet jetable distinct. `freeze` enregistre les empreintes et les critères. `collect` crée un autre projet au nom unique et attend la prochaine minute UTC. Prévoir 18 minutes de mesure, le démarrage et l’arrêt. Garder l’ordinateur actif. Le banc refuse une exécution qui chevauche une frontière de régime UTC (00 h, 06 h, 12 h ou 18 h). `verify` rejoue les mesures et rapproche les résultats. `inspect_trial` affiche les valeurs maximales, les seuils franchis, la source documentaire et les vérifications conseillées. Omettre `--minute` pour consulter tous les épisodes évalués.

La collecte est isolée sur un réseau interne, sans publication de ports, sans montage de la base de l’opérateur ni accès au moteur Docker depuis les conteneurs. Le contrôleur vérifie l’absence de route IPv4 par défaut dans sa propre instance. Les mesures concernent cette configuration ; ce n’est pas une mesure du trafic sortant de tout le poste. Le projet isolé et ses volumes sont retirés après l’essai. Les deux espaces Kafka existants ne participent pas à cette expérience.

Les sorties locales se trouvent dans `artifacts/v86/transfer01/`. `protocol/` contient le contrat et le calendrier. `collection/` contient les mesures et les comptes rapprochés. `release/` contient les agrégats. Une commande sur un dossier scellé vérifie la réutilisation ; choisir un nouveau nom d’étude pour recommencer. Les identifiants et les choix individuels ne sont pas enregistrés dans les mesures. Les coûts de sonde excluent le reste des conteneurs.

## Lecture des résultats

1. **Minute 1** : concurrence PostgreSQL avant toute période d’apprentissage.
2. **Minutes 2 à 10** : apprentissage réservé aux fenêtres complètes et rapprochées sans signal documentaire. Il faut au moins huit fenêtres saines par interface. La validation de ces minutes est assurée par le contrôleur du laboratoire, pas par un opérateur en production.
3. **Minutes 11 à 18** : quatre couples perturbation/contrôle court. Pour PostgreSQL, une transaction retient brièvement un verrou exclusif sur la table des votes. Pour la messagerie et le cache, le serveur concerné suspend temporairement le traitement des commandes. Les durées nominales sont de 700 ms et 45 ms aux sondes 3, 5, 7 et 9. Pour la file, le banc soumet 110 ou 5 votes supplémentaires lors de la troisième sonde.

Les mesures sont prises sur l’horloge réelle, puis rejouées dans l’ordre de disponibilité. Les deux bras reçoivent les mêmes événements, avec des fenêtres d’observation neuves par épisode et un historique sain conservé uniquement pour V8.5. Le calendrier et les compteurs du témoin ne deviennent jamais des caractéristiques de décision. Une alerte documentaire est datée de la mesure ; une indication apprise est ajoutée à la clôture de la minute. Le délai indiqué est donc un délai de signal **reconstitué**, pas une latence utilisateur de notification en ligne.

Le premier rang correspond au premier service distinct signalé. Les trois premiers rangs sont les trois premières interfaces signalées par ordre chronologique, les égalités étant départagées par nom. `learned_only` liste les interfaces ayant produit un indice comportemental, même si V8.4 les avait déjà signalées. Dans `application_windows`, seuls les scénarios dont la cible n’est pas le cache sont retenus ; les six sondes restent actives pour détecter les faux signaux sur d’autres interfaces. Un dépassement durant un contrôle court compte comme faux signal selon le protocole. Ces quelques minutes ne permettent pas d’extrapoler un taux journalier.
