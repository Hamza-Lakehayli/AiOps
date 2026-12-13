# V7.5.2 — Alertes adaptatives et prévisions à court terme

[Feuille de route](ROADMAP.md) · [Protocole fixé avant l’essai](plans/v752-adaptive-alerting.md) · [Résultats V7.5.1](v751-results.md)

## Lire les signaux

Dans un second terminal, avec le même environnement et le même profil que la boutique, exécuter `python -m ops752.shadow inspect --samples 12`. Cette commande observe la projection toutes les cinq secondes. Elle ne crée pas d’incident, n’envoie pas de notification externe et ne dispose d’aucune autorisation d’intervention. Les clés de la boutique et les reçus privés ne sont pas nécessaires au moniteur.

| Champ | Interprétation |
|---|---|
| `indicators.<famille>.event` | `advisory` : indice initial ; `initial` : première confirmation ; `escalation` : aggravation qui justifierait une nouvelle interruption ; `recovered` : retour à la normale confirmé |
| `severity_update`, `worsening_update` | Mise à jour du même incident sans nouvelle interruption |
| `visibility_lost`, `unknown` | Mesures indisponibles ou non exploitables ; une lacune ne clôture pas un incident |
| `short.event` | `warning` : première prévision courte ; `urgency_update` : changement d’urgence sans nouvelle interruption |
| `short.band` | `near` : plus de 60 à 180 s ; `imminent` : plus de 0 à 60 s |
| `short.forecast.eta_s` | Estimation du délai avant le début du dépassement de l’objectif ; ce n’est pas une probabilité |
| `early` | Prévision V7.5 d’origine, exécutée à la minute. L’avance utile exigée reste de 300 à 600 s. |
| `authority` | Toujours `false`. `page` indique une décision simulée de notification. `baseline_page` montre le comportement précédent. |

Un signal imminent ne remplace pas une prévision manquée à cinq minutes. Le délai entre 180 et 300 s ne donne aucun crédit. La première mise en garde courte et les mises à jour suivantes sont mesurées séparément. L’indicateur de couverture combinée ne crédite qu’une fois chaque début. Un délai de 30 s exactement ne laisse pas le temps de terminer 30 s de préparation **avant** le début.

### Coût des interruptions

Le moteur utilise les mêmes valeurs, confirmations et rétablissements que V7.5.1. Il change seulement la diffusion. Une aggravation est visible dans la chronologie. Elle ne déclenche une nouvelle interruption qu’après 900 s, si un palier de gravité inédit persiste pendant 60 s sans lacune et si le dossier n’a pas déjà été pris en charge. Les paliers du laboratoire sont 20 % d’erreurs, 2 s de latence P95 ou 50 % de retards. Un palier déjà connu n’est pas nouveau à l’expiration du délai. Une seule escalade est possible par épisode. La comparaison des stratégies simule une absence d’acquittement humain.

Les notifications prématurées, répétées, postérieures au rétablissement ou sans correspondance restent non utiles. Une seconde où deux indicateurs de la passerelle sont disponibles n’est comptée qu’une fois dans l’exposition de ce service. L’indication d’une perte de visibilité est conservée séparément.

### Comment fonctionne la prévision courte

Le calcul suppose une file FIFO à un seul consommateur. Le délai cible n’est pas le premier dépassement individuel de 120 s : plus de 5 % des commandes dont l’échéance est arrivée sur cinq minutes doivent être en retard. Le moteur estime le temps restant à partir de l’âge de la tête de file, des arrivées et des fins observées, de la vitesse médiane de vieillissement et du nombre d’échéances déjà connues. Il s’abstient si la pression ne se confirme pas, si le volume est insuffisant ou si les dernières mesures sont trop anciennes.

Deux calculs consécutifs sont nécessaires. Les zones de déclenchement de 90 à 150 s et de plus de 0 à 45 s limitent les basculements près des frontières. Les seuils de déclenchement sont distincts des intervalles utilisés pour **évaluer** l’avance réelle. Chaque bande possède un délai de réémission de cinq minutes. Une nouvelle observation plus urgente dans une séquence ouverte actualise le signal existant. Le modèle de prévision longue, sa calibration et son seuil de 0,8 sur deux minutes ne changent pas.

### Contrôle de compatibilité sur le retard déjà connu de V7.5.1

La relecture en lecture seule des 432 instants enregistrés de `quality01` reproduit à l’identique les 21 scores calculables du modèle long. Comme auparavant, celui-ci ne signale pas le retard à cinq minutes. Avec le délai de publication **modélisé** de 1 s, le nouveau calcul court émettrait un avertissement à 99 s du début, puis une mise à jour à 39 s. Cela représente un seul épisode et une seule interruption courte. Cet exemple déjà connu sert de contrôle de compatibilité, pas d’essai prospectif. Il n’entre pas dans les cohortes de `adaptive01`.

## Ce que mesure le test

Deux cohortes de 1 600 charges avec des graines à partir de 3 100 000 explorent des combinaisons de demande variable et de perte de capacité. Chaque cohorte comprend dix profils, dont des pointes bénignes, des erreurs de commande, des variations de latence et des reprises spontanées. Le second régime comporte des chocs plus brusques, notamment deux ralentissements successifs. Chaque charge est également observée avec pertes, retards, doublons et une coupure de trois minutes. Les 6 400 observations représentent **3 200 charges indépendantes**. Les deux politiques reçoivent exactement les mêmes mesures. L’observateur calcule ses épisodes indépendamment. Le délai de publication virtuel est fixé à une seconde.

### Essai distinct d’atténuation

La réplique hors ligne compare la trajectoire passive à deux hypothèses de capacité supplémentaire sur la même file. Dans la stratégie fixe, la préparation commence à la première notification du détecteur et dure 30 s. Dans la stratégie préparée, une prévision courte des 240 s précédentes peut avancer cette préparation. La capacité supplémentaire ne commence jamais avant la notification du détecteur. Un seul intervalle hypothétique de 300 s est permis. La disponibilité est tirée indépendamment avant chaque paire ; un échec coûte le même temps engagé. Aucune exécution de la boutique réelle n’est modifiée.

Les commandes proposées et les historiques avant le début de capacité sont rapprochés. Seules les paires dont le premier incident a été confirmé au même instant et avec un suivi de 600 s sont utilisées pour estimer le rétablissement. Un démarrage antérieur à la confirmation indépendante est isolé. Un dossier admissible sans notification reste dans le bilan. En l’absence de retour confirmé avant 600 s, la durée est plafonnée à 600 s. La durée de préparation est indiquée séparément du coût de capacité. Les intervalles à 95 % utilisent 1 000 rééchantillonnages appariés par charge au sein de chaque profil. Cette analyse de sensibilité n’est ni un essai en production ni une preuve de prévention.

## Reproduction depuis un clone neuf

Python 3.13 et `requirements.txt` à la racine, dans CMD avec l’environnement activé. Le modèle long est reconstruit localement ; ses entrées et ses empreintes sont vérifiées. Ne pas substituer un modèle provenant d’un dépôt non vérifié. Les deux premières commandes sont également utilisables sur un dossier déjà scellé.

```cmd
python -m lab75.protocol freeze --study reliability01
python -m lab75.fit freeze --study reliability01
python -m lab752.protocol freeze --study adaptive01
python -m lab752.evaluate run --study adaptive01 --workers 2
python -m lab752.report offline --study adaptive01
python -m pytest -q tests/v752
```

La comparaison virtuelle ne nécessite ni Kafka ni modèle de langage. Les lots interrompus sont repris à partir de points de contrôle vérifiés. Le programme refuse une modification du protocole ou des entrées sous le même identifiant.

Pour le test chronométré, démarrer Docker Desktop, arrêter le superviseur de démonstration et laisser les ports 8770 et 8780–8782 libres. Éviter la mise en veille. La charge s’exécute sur un profil neuf en observation et utilise de fausses autorisations de paiement.

```cmd
docker compose -p ops7-lab -f infra/compose.ops7.yml up -d --wait kafka
python -m ops7.stream verify
python -m lab752.live run --study adaptive01
python -m lab752.report live --study adaptive01
python -m lab752.report verify --study adaptive01
```

Les résultats locaux sont sous `artifacts/v752/adaptive01/`. `protocol/` contient les recettes sans résultats. `evaluation/` contient les mesures virtuelles et les comptes appariés. `live/` contient la chronologie de la boutique et le rapprochement des reçus. `release/` contient le bilan après vérification croisée. Réexécuter une commande sur un dossier scellé valide la réutilisation ; choisir un nouveau nom d’étude pour une nouvelle expérience.
