# V7.5.4 — Confiance des prévisions et stabilité du rétablissement

[Protocole fixé avant les essais](plans/v754-confidence.md) · [Feuille de route](ROADMAP.md) · [Référence V7.5.3](v753-results.md)

**Décision finale : `hold` — observation seule.** Les premières prévisions courtes atteignent les trois objectifs de précision, de rappel et de coût dans les quatre régimes simulés. La stratégie de rétablissement prédictive reste sous l’objectif, avec une rechute supplémentaire. La détection des incidents de la passerelle échoue sous les chocs dégradés. Le seul essai chronométré ne permet pas de qualifier un P95. [Bilan agrégé vérifié](evidence/v754-stable01.json).

## Prévisions : moins d’interruptions, parfois moins de temps pour agir

Chaque ligne compare les deux versions sur les mêmes 1 200 charges, avec 480 épisodes de retard. Les lignes dégradées réutilisent les mêmes résultats client. Elles ne constituent pas des charges indépendantes supplémentaires. Le tableau porte sur le **premier avertissement court** et exclut les mises à jour d’urgence.

| Régime | Précision V7.5.3 → V7.5.4 | Épisodes anticipés V7.5.4 | Non utiles V7.5.3 → V7.5.4 | Non utiles / jour V7.5.4 | Avance médiane V7.5.3 → V7.5.4 |
|---|---:|---:|---:|---:|---:|
| Progressif | 86,02 → 96,77 % | 480 / 480 (100 %) | 78 → 16 | 0,37 | 114 → 114 s |
| Progressif dégradé | 86,41 → 97,35 % | 477 / 480 (99,38 %) | 75 → 13 | 0,32 | 114 → 114 s |
| Brusque | 85,71 → 97,17 % | 480 / 480 (100 %) | 80 → 14 | 0,34 | 139 → 124 s |
| Brusque dégradé | 86,64 → 97,34 % | 475 / 480 (98,96 %) | 74 → 13 | 0,33 | 134 → 109 s |

Sur les 4 800 observations, le total descriptif passe de 307 à 56 avertissements non utiles (−81,76 %). Parmi les 56, 55 correspondent à des pointes passagères et un est hors de la bande annoncée. Les bornes inférieures des intervalles à 95 % de précision sont de 95,43 %, 95,96 %, 95,81 % et 95,98 %. L’exposition admissible varie de 39,55 à 43,12 jours par régime.

**Contrepartie :** cinq retards supplémentaires sont manqués sur les chocs dégradés (trois ralentissements CPU et deux liés à la mémoire). En suivant l’ordre du tableau, les avertissements laissant plus de 30 s de préparation passent de 480 à 460, de 459 à 437, de 480 à 432 et de 461 à 408. La baisse du bruit ne permet donc pas de conclure que davantage d’actions seraient terminées à temps.

| Régime | Longue utile / 480 | Proche utile / 480 | Imminente utile / 480 |
|---|---:|---:|---:|
| Progressif | 276 | 460 | 480 |
| Progressif dégradé | 267 | 433 | 459 |
| Brusque | 0 | 421 | 480 |
| Brusque dégradé | 0 | 389 | 454 |

Les bandes se recoupent au niveau des épisodes : ne pas additionner les colonnes. Les résultats courts ne valident pas le modèle à 5–10 minutes, silencieux face aux chocs.

### Détection après confirmation

Les deux versions détectent les 480 retards de chaque régime. La règle complémentaire de la passerelle ne change aucun crédit. Les erreurs et la latence sont toutes détectées en progressif, progressif dégradé et brusque intact. En brusque dégradé, **506/720 erreurs (70,28 %) et 519/720 épisodes de latence (72,08 %)** sont détectés, sous l’objectif de 85 %. Aucune notification d’incident non utile n’a été comptée dans les deux services. Les interruptions prédictives restent comptabilisées séparément.

## Rétablissement simulé : la stratégie par paliers fait mieux

Les 480 épisodes de chaque régime sont appariés. Le temps moyen passif atteint la limite de 600 s ; le gain porte sur cette moyenne restreinte. Les valeurs entre parenthèses indiquent les épisodes supplémentaires par rapport à la trajectoire passive. La référence V7.5.3 est recalculée sur les nouvelles charges.

| Régime | Gain V7.5.3 | Gain prédictif | Gain par paliers | Coût prédictif / paliers (s-consommateur) |
|---|---:|---:|---:|---:|
| Progressif | 19,75 % (51) | 22,72 % (0) | **24,45 % (0)** | 261 720 / 278 520 |
| Progressif dégradé | 17,93 % (43) | 20,17 % (0) | **21,74 % (0)** | 265 950 / 279 300 |
| Brusque | 6,64 % (134) | 21,59 % (1) | **23,20 % (0)** | 287 700 / 288 000 |
| Brusque dégradé | 5,50 % (121) | 17,73 % (0) | **19,04 % (0)** | 284 760 / 287 940 |

Le meilleur gain prédictif est de 22,72 % (IC 95 % : 22,02 à 23,32 %). Le bras prédictif réduit la durée moyenne et le nombre total de tâches tardives par rapport à `extended` dans chaque régime. Mais à plafond égal, `staged` fait systématiquement mieux en moyenne et ne produit aucun épisode supplémentaire, pour une consommation légèrement supérieure. Le bras prédictif ne rétablit aucune paire plus vite que `staged` et il est plus lent sur 201, 169, 200 et 157 paires respectivement. Les sept bras terminent toutes les commandes.

Le seul épisode supplémentaire du bras prédictif concerne une cascade brusque. La file comptait 461 tâches avec 2,68 arrivées/s pour 0,87 fin/s. Le plan de 420 + 180 s a expiré avec 758 commandes tardives contre 381 pour 480 + 120 s. **La répartition du même budget compte** : en brusque intact, deux consommateurs pendant 300 s (`aggressive`) donnent le même temps moyen restreint que `staged` (460,80 s), mais 354 épisodes supplémentaires contre zéro, pour une dépense identique de 288 000 s-consommateur.

La politique prédictive était désignée avant l’essai. Le résultat du bras par paliers justifie de le garder comme référence pour une future validation indépendante, pas de le substituer après coup. Aucun bras n’atteint 30 %. La prochaine étape est V8.0 : documenter les observations, les contradictions et les lacunes pour l’investigation, sans donner d’autorité d’action à cette couche.

Sceau de l’évaluation vérifié à la réutilisation : `8e70baf332506971e5bcc077a9e8271738c6643b0804ad4b00ad3f0a69a1b668`. Sceau final : `da1ce47abbc343c50bae556f6da2fb714ce079fb1507034acdae64caf001f78e`. SHA-256 du [rapport publié](evidence/v754-stable01.json) : `e9f72f060dcbc2d7a7de421c125298c909b9bb3f15e9293ded775be72197d688`.

## Boutique en temps réel — `stable01`

**La pointe passagère n’a déclenché aucune interruption.** V7.5.4 est passée en surveillance à la seconde 925, puis à l’état normal à 1 005 s. Lors du ralentissement durable, les deux versions ont annoncé le retard **74,99 s avant son début**, puis actualisé l’urgence 39,99 s avant le début. Les deux émissions ont eu lieu pendant la coupure du flux principal ; la sonde locale a fourni les 36 observations attendues. Le premier avertissement et la mise à jour correspondent à un seul épisode. Le modèle long n’a rien émis.

À la seconde 1 225, le délai FIFO estimé était de 111,38 s et la médiane empirique de 99,99 s. La fréquence de résorption lissée valait 3,70 % sur une tranche de 25 charges d’apprentissage. Le retard a commencé à 1 300 s et le témoin l’a confirmé à 1 360 s. Les deux versions ont produit les mêmes avertissements utiles dans cet essai ; il ne démontre donc pas à lui seul un gain de précision.

| Incident | Notifications utiles / émises V7.5.4 | Délai de publication après confirmation indépendante |
|---|---:|---:|
| Erreurs de commande | 1 / 1 | 0,024 s |
| Latence de commande | 1 / 1 | 0,019 s |
| Retard de traitement | 1 / 1 | 0,035 s |

Les 384 instants de décision, 2 411 tentatives, 2 386 commandes acceptées et terminées et 4 772 signaux métier ont été rapprochés. Aucun signal manquant ou inattendu, aucun démarrage de réserve. La clôture de toutes les tâches ne suffit pas à démontrer le rétablissement de l’indicateur de retard avant la fin du suivi. L’essai n’a qu’un incident par famille. Sceau : `5036c3ade25380ff66bc2263c7f73b3220f7ea0e5622d9fde8f44ac3e88d206f`.

## Utilisation en observation

Préparer les modèles avec les commandes en fin de page. Démarrer la [boutique locale](v7-operations.md), ouvrir un deuxième terminal CMD avec le même profil et lancer :

```cmd
call .venv\Scripts\activate.bat
python -m ops754.shadow inspect --study stable01 --samples 12
```

Chaque ligne JSON correspond à une décision espacée de cinq secondes. `short.level` concerne la file de traitement. Les erreurs et la latence de la passerelle ont leurs propres états dans `indicators`. `authority` reste à `false` : ni l’astreinte ni la capacité de la boutique ne sont modifiées.

| `short.level` | Interprétation | Lecture opérateur |
|---|---|---|
| `unknown` | Données insuffisantes ou décision périmée | Vérifier `source`, la projection et la sonde locale. Ne pas conclure à un rétablissement. |
| `healthy` | Pas de dépassement confirmé ni de pression croissante projetée | Suivre le débit courant. |
| `watch` | Pression à surveiller ou dépassement en attente de confirmation | Examiner la tendance et la possibilité d’une résorption spontanée. Pas d’interruption prédictive. |
| `warning` | Risque proche corroboré | Examiner le délai disponible et les ressources. |
| `critical` | Risque imminent corroboré | Vérifier le service et les commandes proches de l’échéance. |
| `confirmed` | Épisode confirmé encore ouvert | Consulter l’incident et son état de rétablissement. |

`short.event=warning` marque un nouvel avertissement. `urgency_update` actualise l’avertissement ouvert, sans deuxième crédit. Un risque imminent peut constituer le premier avertissement si le signal proche était trop incertain. Le champ `page` d’un indicateur correspond à la notification d’incident simulée, distincte de l’avertissement prédictif. Le moniteur s’amorce avec la projection disponible, puis interroge la file toutes les cinq secondes, voire chaque seconde sous pression. Les lectures intermédiaires servent à repérer un blocage.

## Pourquoi différer certains avertissements ?

La version précédente annonçait parfois une panne lors d’une pointe qui se résorbait d’elle-même. La nouvelle estimation `clear_rate` est la fréquence lissée de retour à une profondeur d’au plus dix tâches dans les 240 s, sans début d’incident pendant cette période. Elle est calculée sur 240 charges de développement indépendantes des essais. Chaque charge contribue au plus une fois par groupe. Les 39 groupes retenus ont au moins cinq observations ; `support` en donne l’effectif. Les groupes tiennent compte des arrivées, des fins de traitement, de la croissance de la file et de la vitesse de vieillissement de la tâche la plus ancienne. Ce taux n’est pas une probabilité calibrée pour une autre entreprise.

Le moteur compare le délai FIFO (`eta_s`) à la médiane empirique V7.5.3 (`learned_eta_s`). Si les deux estimations annoncent un risque proche et diffèrent d’au plus 45 s, le seuil de résorption toléré est de 20 %. Sinon, il est de 8 %. Sans groupe connu, le signal proche reste en observation. La voie imminente reste disponible, y compris sans groupe connu. Les déclenchements nécessitent deux calculs consécutifs dans la même zone (90–150 s ou plus de 0 à 45 s). Le délai de réémission est de 300 s.

L’évaluation utilise l’avance réelle à la publication : imminente sur ]0,60] s, proche sur ]60,180] s, longue sur [300,600] s. Le modèle long conserve le seuil de 0,8 sur deux minutes consécutives. `outlook` relie les horizons pour la lecture ; l’évaluation compte chaque début une seule fois dans l’union. Un avertissement utile de 30 s ou moins ne laisse pas le temps de terminer 30 s de préparation avant le début.

À la passerelle, un dépassement déjà en cours peut traverser un bref manque de données si au moins sept des douze intervalles sont présents, avec une mesure récente, assez de tentatives et trois intervalles affectés. Cette règle ne crée pas à elle seule un début et ne déclare pas le rétablissement. Une coupure prolongée reste une perte de visibilité.

## Protocole de comparaison

Les 2 400 charges indépendantes comprennent deux régimes (progressif et brusque), dix profils et 120 répétitions par profil. Les variations portent notamment sur la durée des perturbations passagères, les montées en charge, la durée des chocs et les pauses entre chocs. Les erreurs de connexion, les nouvelles tentatives et les ralentissements représentent des effets de service simulés. Les 2 400 copies dégradées reprennent les mêmes commandes avec pertes, doublons, livraisons tardives, coupure de 180 s du transport et indisponibilité simultanée des deux voies pendant 45 s. La sonde locale manque également une lecture sur 31.

Les deux politiques observent les mêmes mesures avec un délai virtuel de publication de 1 s, après 900 s d’amorçage. Les tentatives et les échéances client indépendantes définissent les épisodes. Les intervalles à 95 % utilisent 1 000 rééchantillonnages appariés par charge au sein de chaque profil. Le critère principal de prévision concerne la première mise en garde courte ; les bandes proches, imminentes et longues sont détaillées séparément.

La boutique chronométrée est un essai distinct de 32 minutes. Une brève pointe de demande entre les secondes 915 et 955 précède le ralentissement soutenu. Le flux principal des deux moniteurs est masqué entre les secondes 1 170 et 1 350. La sonde de file reste disponible. Le témoin indépendant rapproche les tentatives et les reçus signés après l’essai. Le chronométrage partage l’hôte avec les calculs virtuels. Un essai seul ne qualifie pas un P95 en production.

## Comparer les réponses dans la réplique

| Bras | Réserve simulée | Budget maximal hors préparation |
|---|---|---:|
| `passive` | Aucune | 0 |
| `v753` | Politique précédente, un ou deux consommateurs, libération sur la profondeur | 900 s-consommateur |
| `conservative` | Un consommateur pendant 300 s | 300 |
| `extended` | Un consommateur pendant 600 s | 600 |
| `aggressive` | Deux consommateurs pendant 300 s | 600 |
| `staged` | Deux pendant 120 s puis un pendant au plus 360 s | 600 |
| `predictive` | Choix au moment de la notification, puis contrôle de stabilité | 600 |

Le moteur projette douze minutes d’évolution de la file à débit constant à partir de la profondeur et des taux observés sur la dernière minute. Il compare le dépassement estimé de l’échéance, le risque de remontée après vidage, la profondeur finale et le coût. Cette approximation n’a pas accès à la suite de la charge. Si les données manquent à la notification, la politique prédictive retient le profil `extended` avec contrôle de stabilité.

Pour les deux derniers bras, la libération anticipée finale nécessite quatre contrôles espacés de 30 s. La profondeur doit rester au plus égale à dix, les temps de service du consommateur principal doivent être stables et la demande doit tenir sous 85 % du débit soutenable. La projection à 180 s inclut une marge de demande de 15 %. Une lacune suspend la série. L’expiration du budget ne prouve pas la stabilité. Les coûts réels peuvent donc différer à plafond égal.

La préparation dure 30 s. Une première mise en garde des 240 s précédentes peut l’avancer, mais aucun consommateur ne commence avant la notification du détecteur. Les préparations inutiles et la capacité indisponible (tirage indépendant de 10 %) restent facturées. Une intervention prématurée par rapport au témoin conserve son coût mais ne reçoit aucun crédit de rétablissement. La durée est plafonnée à 600 s après confirmation. Chaque bras utilise la même définition des rechutes : nombre d’épisodes confirmés supplémentaires par rapport au passif sur la même charge. Ce compteur ne prouve pas la cause d’une rechute individuelle.

## Reproduction sous Windows CMD

Avec Python 3.13, à la racine du projet, dans l’environnement installé avec le seul `requirements.txt` :

```cmd
call .venv\Scripts\activate.bat
python -m lab75.protocol freeze --study reliability01
python -m lab75.fit freeze --study reliability01
python -m lab753.protocol freeze --study resilient01
python -m lab754.protocol freeze --study stable01
python -m lab754.evaluate run --study stable01 --workers 3
python -m lab754.report offline --study stable01
python -m pytest -q tests/v754
```

Pour l’essai chronométré, arrêter le superviseur de démonstration, laisser libres les ports 8770 et 8780–8782, démarrer Docker Desktop et empêcher la mise en veille :

```cmd
docker compose -p ops7-lab -f infra/compose.ops7.yml up -d --wait kafka
python -m ops7.stream verify
python -m lab754.live run --study stable01
python -m lab754.report live --study stable01
python -m lab754.report verify --study stable01
```

Les artefacts locaux sont sous `artifacts/v754/stable01/`. Les lots interrompus reprennent depuis des points de contrôle vérifiés. Les sorties scellées sont vérifiées à la réutilisation. Choisir un nouvel identifiant pour une nouvelle expérience. Les chronologies brutes et les identifiants de commande restent locaux.
