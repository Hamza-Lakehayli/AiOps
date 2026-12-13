# V7.1 — Exécuter la boutique et observer les deux applications

Ce premier lot utilise des requêtes HTTP réelles sur l’ordinateur local, des paiements fictifs et une file persistante. Il est indépendant de la démonstration académique V6. Les données restent dans `artifacts/v7/state/`. Utiliser un seul superviseur à la fois.

## Installation et essai automatique (Windows CMD)

Ouvrir le dossier `AiOps` dans VS Code et sélectionner **Command Prompt**. Démarrer Docker Desktop en mode Linux. Depuis la racine du dépôt :

```cmd
py -3.13 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python -m pip check
python -m ops7.profile init
python -m ops7.profile check
docker compose -p ops7-lab -f infra/compose.ops7.yml up -d --wait kafka
python -m ops7.stream verify
python -m pytest -q tests/v7
python -m lab7.stack smoke
```

`init` crée les identités une seule fois. Le répertoire privé se trouve sous `%LOCALAPPDATA%\AiOps-V7` et est lié au chemin absolu du profil. Conserver les fichiers de ce répertoire sur la machine de l’opérateur ; ne pas les envoyer à GitHub. L’empreinte `registry_id` permet de reconnaître l’installation sans révéler de clé.

`verify` vérifie le cluster local dédié, publie six événements pour trois identifiants sur les trois partitions puis vérifie la déduplication. `smoke` démarre les services, soumet 100 commandes distinctes, rejoue dix clés et provoque un refus métier. Il attend les acquittements de traitement et compare le journal du client aux reçus signés. Le résultat attendu est `attempts=111`, `accepted=100`, `completed=100`, `declined=1` et `unaccounted_at_cutoff=0`. Le champ `stages` confirme que les 100 acceptations et les 100 fins de traitement ont aussi été observées dans la télémétrie. L’essai arrête ensuite ses propres processus. La plateforme et le générateur de rapports continuent à produire des mesures pendant le drainage ; la vérification des événements porte sur un instant de clôture fixé avant ce drainage.

## Utilisation continue

Après l’essai, lancer `python -m lab7.stack up` au premier plan. Dans un deuxième terminal, réactiver l’environnement puis utiliser :

```cmd
call .venv\Scripts\activate.bat
python -m lab7.stack status
curl http://127.0.0.1:8770/health/live
```

Pour passer une nouvelle commande fictive sans copier de secret dans la console, ouvrir `python` dans ce deuxième terminal et saisir :

```python
from time import time
from uuid import uuid4
from ops7.profile import load_profile
from lab7 import client

cfg = load_profile()
journal = cfg.home / "observer.sqlite"
client.initialize(journal)
with client.gateway_client() as web:
    session = client.login(web, cfg.credential("customer"))
    offer = client.Offer(time(), uuid4().hex)
    code, order = client.drive(web, session, journal, offer)
    print(code, order)

```

La passerelle écoute sur `8780`, les commandes sur `8781`, les paiements sur `8782`, la collecte et la santé sur `8770`, le broker sur `39092`. `python -m lab7.stack down` demande l’arrêt des seuls processus du superviseur. Pour arrêter ensuite le broker V7 : `docker compose -p ops7-lab -f infra/compose.ops7.yml stop kafka`. Les volumes restent en place.

## Contrat de collecte

Exemple de corps pour `POST /v1/telemetry` (remplacer l’horodatage par l’instant UTC et fournir l’identité `source-fulfilment` dans l’en-tête `Authorization: Bearer …`) :

```json
{"schema":1,"events":[{"id":"c8a53aa0-7bc2-47e3-b7b2-9772264fbeb4","service":"fulfilment","instance":"worker-a","at":"2026-12-13T10:02:00.000Z","kind":"metric","operation":"process","data":{"name":"queue_depth","value":84,"unit":"jobs","interval_s":5}}]}
```

Chaque émetteur possède sa propre identité. Le générateur indépendant `lab7/other_client.py` ne dépend que du contrat HTTP. L’API refuse les champs supplémentaires, les événements d’un autre service et les identifiants réutilisés avec un autre contenu. Un code 202 signifie que l’événement est dans la boîte d’envoi persistante. Le relais le publie, puis le consommateur valide son contenu et enregistre la projection avant de confirmer la progression. Les journaux d’observation n’alimentent pas le détecteur.

`/health/live` confirme uniquement la présence du processus. `status` consulte aussi `/health/ready` avec le rôle de lecture : contrôler le retard, les rejets et le nombre d’événements en attente. La boutique ne bloque pas le paiement sur une réponse de la plateforme. Un tampon saturé peut perdre de la télémétrie avant admission ; les compteurs `*.drops` et le signal `gap` l’indiquent. Ce lot vérifie la collecte, pas une qualification de détection ou d’intervention.
