# V8.6 — Transfert vers une application indépendante

[Protocole fixé avant collecte](plans/v86-transfer.md) · [Démarrage à froid](v84-zero-history.md) · [Apprentissage local](v85-learning.md) · [Feuille de route](ROADMAP.md)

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
