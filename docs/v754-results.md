# V7.5.4 — Confiance des prévisions et stabilité du rétablissement

[Protocole fixé avant les essais](plans/v754-confidence.md) · [Feuille de route](ROADMAP.md) · [Référence V7.5.3](v753-results.md)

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
