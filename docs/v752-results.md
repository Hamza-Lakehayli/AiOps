# V7.5.2 — Alertes adaptatives et prévisions à court terme

[Feuille de route](ROADMAP.md) · [Protocole fixé avant l’essai](plans/v752-adaptive-alerting.md) · [Résultats V7.5.1](v751-results.md)

**Décision : `hold` — observation seule.** La politique de diffusion atteint le budget des notifications d’incident dans les quatre régimes. La prévision courte signale le retard de la boutique près de 100 s avant son début. Mais sa couverture se dégrade avec la télémétrie, la détection du retard réel dépasse 5 s après confirmation et l’atténuation simulée reste sous l’objectif. [Rapport agrégé vérifié](evidence/v752-adaptive01.json).

## Résultats appariés : moins d’interruptions, avec une contrepartie

Chaque ligne compare **les deux politiques sur les mêmes 1 600 charges**. Les copies dégradées servent à mesurer l’effet des pertes, pas à augmenter la taille de l’échantillon indépendant. Le coût ci-dessous porte sur les notifications d’incident du service de traitement. Les prévisions consultatives sont comptées séparément.

| Régime | Répétitions V7.5.1 → V7.5.2 | Retards détectés utilement V7.5.1 → V7.5.2 | Précision V7.5.2 | Non utiles / jour V7.5.1 → V7.5.2 |
|---|---:|---:|---:|---:|
| Mixte | 288 → 0 | 480 → 480 sur 480 | 100 % | 4,20 → 0 |
| Brusque | 395 → 0 | 480 → 480 sur 480 | 100 % | 5,76 → 0 |
| Mixte dégradé | 151 → 0 | 474 → 467 sur 480 | 97,29 % | 2,95 → 0,23 |
| Brusque dégradé | 194 → 7 | 478 → 466 sur 480 | 95,69 % | 3,74 → 0,38 |

**Aucune première notification n’a été supprimée.** Sans dégradation, les 683 répétitions deviennent des mises à jour. En régime brusque, la baisse est de 5,76 interruptions par jour admissible (IC 95 % apparié : 5,60 à 5,93). Avec pertes, une première notification peut précéder la confirmation indépendante. Les rappels de l’ancienne version ont ensuite obtenu un crédit dans sept épisodes mixtes et douze épisodes brusques où V7.5.2 ne renvoie plus de notification. Le rappel baisse respectivement de 1,46 et 2,50 points. Il faut distinguer le traitement d’une **première confirmation fiable** du simple renvoi d’un rappel.

Pour la passerelle, les résultats des deux versions sont identiques. Aucune notification non utile, mais en régime brusque dégradé les erreurs de commande ne sont détectées que dans **500/640 épisodes (78,13 %)**, sous la cible de 80 %. La latence est détectée dans 671/800 cas (83,88 %). Le P95 virtuel après confirmation des retards atteint 736 s en trafic mixte dégradé et 831 s en trafic brusque dégradé. Même avec un bon rappel final, ces délais peuvent rendre un signal inutilisable.

## Résultats des prévisions : ne pas confondre les horizons

Chaque cellule indique **épisodes anticipés sur 480 ; précision des émissions**. Les bandes d’une et trois minutes incluent des diagnostics d’urgence qui ne sont pas de nouvelles interruptions. La dernière colonne ne compte que les premières mises en garde courtes, avec un seul crédit par épisode.

| Régime | Longue, 300–600 s | Proche, >60–180 s | Imminente, >0–60 s | Avertissement court initial |
|---|---:|---:|---:|---:|
| Mixte | 426 ; 90,25 % | 480 ; 91,78 % | 480 ; 100 % | 480 ; 91,78 % |
| Brusque | 0 ; indéfinie | 480 ; 91,08 % | 480 ; 100 % | 480 ; 91,08 % |
| Mixte dégradé | 235 ; 85,14 % | 265 ; 94,31 % | 300 ; 100 % | 300 ; 94,94 % |
| Brusque dégradé | 0 ; indéfinie | 243 ; 91,01 % | 234 ; 99,15 % | 281 ; 91,53 % |

Sans perte, l’avance médiane du premier avertissement court est de **119 s** en trafic mixte et **139 s** en trafic brusque. Dans ce dernier régime, le modèle long reste silencieux. La voie courte détecte les 480 retards à temps mais émet aussi 47 avertissements sans suite. Ces 47 cas, comme les 43 avertissements courts sans suite du trafic mixte, concernent des charges qui se rétablissent spontanément. La réussite sur les retards avérés ne rend pas le signal infaillible.

Avec pertes, le rappel court global descend à **62,50 %** (300/480 ; IC 95 % : 58,33 à 66,67) et **58,54 %** (281/480 ; IC 95 % : 54,17 à 62,92). La visibilité ne permet qu’une occasion exploitable dans 301 et 304 épisodes respectivement. Parmi les 300 et 281 avertissements utiles, 269 et 252 laissent plus de 30 s avant le début. L’union dédupliquée des prévisions longues et courtes couvre 356/480 épisodes mixtes dégradés, dont 121 uniquement grâce au court terme. En régime brusque dégradé, elle reste à 281/480. Les 480 mises à jour d’urgence de chaque régime intact **ne doublent pas** le nombre de succès.

Le budget des notifications confirmées ne justifie pas de convertir toutes les prévisions en alertes opérateur. Par exemple, en trafic mixte intact, les deux horizons produisent ensemble 89 émissions non utiles, sur 83,33 jours après préchauffage, avant même de restreindre le temps aux mesures admissibles.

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

## Essai prospectif de la boutique — `adaptive01`

Le moniteur a émis un avertissement court **99,96 s avant le début du retard**, puis une mise à jour **39,97 s avant ce début**. Les deux instants sont dans les bandes annoncées, avec un seul crédit pour cet épisode. Le premier calcul prévoyait un délai de 127,48 s ; le second, 37,98 s. La prévision longue a franchi son seuil de persistance environ 150 s avant le début. Cette émission tardive ne reçoit aucun crédit pour l’objectif de 300 à 600 s. Sur les 21 calculs longs exploitables, 17 comportaient une mesure au moins hors des bornes d’apprentissage.

| Incident | Notifications simulées utiles / émises | Délai depuis le début | Délai depuis la confirmation |
|---|---:|---:|---:|
| Erreurs de commande | 1/1 | 30,017 s | 0,017 s |
| Latence de commande | 1/1 | 30,022 s | 0,022 s |
| Retard de traitement | 1/1 | 65,038 s | **5,038 s** |

Chaque version a produit la même première notification et aucun rappel dans ce test. Le troisième délai dépasse la limite stricte de 5 s. À la seconde 1 335, le témoin mesurait 37 retards sur 569 échéances (6,50 %) et le calcul disponible pour le détecteur en estimait 4,79 % sur 564 échéances. Il a dépassé 5 % au pas suivant. La confirmation de 60 s s’est donc achevée un pas après celle du témoin. À la clôture, le débit était insuffisant pour démontrer une période complète de rétablissement : la fin de toutes les tâches ne remplace pas cette vérification.

Le client indépendant a enregistré 2 488 tentatives, 2 463 commandes acceptées et autant de commandes terminées. Les 4 926 signaux métier correspondent aux reçus signés, sans manque ni ajout. Les 432 décisions sont arrivées dans leur intervalle, avec un P95 de 63 ms entre l’échéance du calcul et la disponibilité du résultat. Ce dernier indicateur n’est pas le délai depuis la confirmation du témoin. L’essai a partagé le processeur avec les comparaisons virtuelles. Un seul incident par famille ne permet pas de conclure sur la performance en entreprise. Aucune réserve réelle n’a démarré.

## Ce que mesure le test

Deux cohortes de 1 600 charges avec des graines à partir de 3 100 000 explorent des combinaisons de demande variable et de perte de capacité. Chaque cohorte comprend dix profils, dont des pointes bénignes, des erreurs de commande, des variations de latence et des reprises spontanées. Le second régime comporte des chocs plus brusques, notamment deux ralentissements successifs. Chaque charge est également observée avec pertes, retards, doublons et une coupure de trois minutes. Les 6 400 observations représentent **3 200 charges indépendantes**. Les deux politiques reçoivent exactement les mêmes mesures. L’observateur calcule ses épisodes indépendamment. Le délai de publication virtuel est fixé à une seconde.

### Essai distinct d’atténuation

La réplique hors ligne compare la trajectoire passive à deux hypothèses de capacité supplémentaire sur la même file. Dans la stratégie fixe, la préparation commence à la première notification du détecteur et dure 30 s. Dans la stratégie préparée, une prévision courte des 240 s précédentes peut avancer cette préparation. La capacité supplémentaire ne commence jamais avant la notification du détecteur. Un seul intervalle hypothétique de 300 s est permis. La disponibilité est tirée indépendamment avant chaque paire ; un échec coûte le même temps engagé. Aucune exécution de la boutique réelle n’est modifiée.

Les commandes proposées et les historiques avant le début de capacité sont rapprochés. Seules les paires dont le premier incident a été confirmé au même instant et avec un suivi de 600 s sont utilisées pour estimer le rétablissement. Un démarrage antérieur à la confirmation indépendante est isolé. Un dossier admissible sans notification reste dans le bilan. En l’absence de retour confirmé avant 600 s, la durée est plafonnée à 600 s. La durée de préparation est indiquée séparément du coût de capacité. Les intervalles à 95 % utilisent 1 000 rééchantillonnages appariés par charge au sein de chaque profil. Cette analyse de sensibilité n’est ni un essai en production ni une preuve de prévention.

| Régime | Paires admissibles | Sans réserve | Réponse fixe | Préparation anticipée | Gain vs sans réserve | Gain vs fixe |
|---|---:|---:|---:|---:|---:|---:|
| Mixte | 480 | 600 s | 563,40 s | 531,01 s | 11,50 % | 5,75 % |
| Brusque | 480 | 600 s | 547,18 s | 534,07 s | 10,99 % | 2,39 % |
| Mixte dégradé | 467 | 600 s | 581,43 s | 565,18 s | 5,80 % | 2,80 % |
| Brusque dégradé | 466 | 600 s | 574,06 s | 570,27 s | 4,96 % | 0,66 % |

Ces moyennes sont **restreintes à dix minutes**. Le témoin plafonne dans tous les cas : on ne connaît pas la durée non plafonnée à partir de cette mesure. Treize et quatorze démarrages prématurés sont exclus de la mesure du rétablissement en collecte dégradée, mais leurs coûts restent comptés. Chacun des deux bras actifs engage 480 × 300 s, soit 40 heures de capacité par régime ; 48 réserves mixtes et 42 brusques sont indisponibles. Le temps entre avertissement et notification n’est pas inclus dans ces 40 heures. Aucune commande n’est perdue et aucun nouveau blocage n’est induit dans la réplique.

Le meilleur gain par rapport à la trajectoire passive est de 11,50 % (IC 95 % : 10,91 à 12,02 %), sous l’objectif de 30 %. Préparer plus tôt ne profite pas à toutes les charges : en régime brusque intact, 58 paires ont davantage de tâches tardives qu’avec la politique fixe. La moyenne des P95 par charge passe de 73,94 à 74,14 s. Le gain moyen ne suffit pas à recommander l’activation.

## Décision suivante

1. **Préserver un chemin de confirmation après une préalerte.** Tester une réévaluation dès que la visibilité revient et mesurer les confirmations perdues, les reprises prématurées et les notifications superflues sur de nouvelles charges.
2. **Mesurer les périodes aveugles.** Séparer les erreurs faute de signal des erreurs de score. Tester un indicateur indépendant de progression de la file et une collecte plus fréquente près du seuil de 120 s.
3. **Ne pas augmenter le budget de réserve sur la base de ce test.** Comparer des durées et des conditions de libération alternatives sur un autre échantillon avec le coût de préparation, le nombre de tâches tardives et les effets défavorables par paire. Obtenir davantage d’incidents réels indépendants avant d’envisager une diffusion.

Le bilan virtuel et sa réutilisation ont donné le même sceau `4862d6e369c7c5a77389c7456c339cb34a7ff2de723f0cc42ffd150daf859e7e`. Le rapprochement des 6 400 observations et des 432 instants réels a produit le sceau `3301972c5dcaf070b68cc2bc448ee1f0ce5370f319e1766cb95c61f7e7241a17`. SHA-256 du [rapport agrégé](evidence/v752-adaptive01.json) : `6a6032729d279e93505a29cf9cbf659e74291784b228366472c305f9b43e9c8a`.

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
