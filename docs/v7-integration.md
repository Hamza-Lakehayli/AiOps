# Intégrer une application au laboratoire V7

L’API locale collecte les événements de la boutique et d’un second client, un générateur de rapports CSV en mémoire. Le code de ce second client se trouve dans `lab7/other_client.py`. Il n’importe ni le magasin ni la plateforme. Son identité n’accorde aucun droit sur les commandes ou sur la réserve.

## Contrat v1

Le client envoie `POST http://127.0.0.1:8770/v1/telemetry`, avec `Content-Type: application/json` et l’en-tête `Authorization: Bearer <clé de la source>`. L’objet comprend `schema: 1` et `events` (1 à 100 éléments, corps maximal 256 Kio). Chaque événement comporte `id` au format UUID en minuscules, `at` en UTC terminé par `Z`, `service`, `instance`, `operation`, `kind` et `data`. Les champs non prévus sont refusés. Ne pas envoyer de nom, carte, adresse, clé, corps HTTP ou texte libre.

| Service / instance | Opérations | Identité |
|---|---|---|
| `gateway` / `gateway-a` | `checkout`, `catalog`, `session` | `source-gateway` |
| `orders` / `orders-a` | `submit`, `status` | `source-orders` |
| `payments` / `payments-a` | `authorize` | `source-payments` |
| `fulfilment` / `worker-a` | `process` | `source-fulfilment` |
| `reports` / `renderer-a` | `render` | `source-reports` |

| `kind` | `data` |
|---|---|
| `log` | `level` et `code` contrôlés ; par exemple `info` et `succeeded` |
| `metric` | `name`, `value`, `unit`, `interval_s` ; par exemple `heartbeat`, `1`, `count`, `5` |
| `span` | `trace_id`, `span_id`, `parent_id` (nul à la racine), `dependency`, `duration_ms`, `result` |
| `business` | `transaction_ref` opaque, `stage`, `result`, `elapsed_ms` |
| `change` | `version` telle que `v1.2`, `resource` parmi `deployment`, `configuration` |

Les identifiants de trace, segment et transaction sont 32 chiffres hexadécimaux en minuscules. Les dimensions, unités et résultats exacts sont dans `ops7/contracts.py`. Les versions des services et leurs identités sont fixées côté serveur. Ajouter une application distincte exige une modification revue du registre `ops7/profile.py`, des types et autorisations `ops7/contracts.py` et `ops7/identity.py`, puis une nouvelle installation isolée. Ne pas réutiliser les identités de la boutique pour une autre application.

## Vérifier la connectivité sans révéler de clé

Avec le superviseur actif et l’environnement Python du laboratoire ouvert, cet exemple local provisionne les en-têtes uniquement en mémoire et rejoue **les mêmes** événements :

```python
from lab7 import other_client, stack
from ops7.profile import load_profile

cfg = load_profile()
batch = other_client.render(0)
with stack.http(8770) as api:
    for _ in range(2):
        reply = other_client.send(api, cfg.credential("source-reports"), batch)
        print(reply.status_code, reply.json())
```

Le premier envoi accepte cinq événements, le second doit annoncer cinq doublons. Les champs du reçu sont `receipt`, `accepted` et `duplicate`. Un code 202 confirme l’écriture dans la boîte d’envoi ; la projection Kafka vient ensuite. Si le client perd la réponse, il envoie les mêmes identifiants et contenus. Un identifiant réutilisé avec un contenu différent donne 409 et refuse tout le lot. Les erreurs 401/403 indiquent une identité ou un périmètre incorrect ; 413/422 exigent de corriger la taille ou le schéma ; 429/503 imposent d’espacer les tentatives. Le plafond est de 50 lots/s par source et 100 000 événements en attente pour le profil.

L’horloge du producteur ne doit pas avancer de plus de cinq secondes. Une mesure de plus de 30 secondes à la réception est historique. Une mesure tardive ne modifie pas une notification déjà émise. En cas de perte, déclarer le code `gap` et conserver un compteur local. La collecte doit rester indépendante du traitement métier. Un service non qualifié ne peut pas fournir une autorisation de réserve.
