# V7.5.3 — Détection résiliente et optimisation du rétablissement

[Protocole fixé avant les essais](plans/v753-resilience.md) · [Feuille de route](ROADMAP.md) · [Étude précédente](v752-results.md)

**Décision finale : `hold` — observation seule.** La sonde locale a permis d’anticiper le retard pendant une coupure de trois minutes. Les prévisions courtes restent trop fréquentes sur les pointes passagères, les indicateurs de la passerelle restent vulnérables aux pertes et la réponse adaptative entraîne des rechutes dans la réplique. Aucune action automatique n’est autorisée. [Bilan agrégé vérifié](evidence/v753-resilient01.json).

## Boutique en temps réel : que change la sonde locale ?

Les deux moniteurs ont observé les mêmes tentatives dans chaque essai. Le délai de notification part de la **confirmation par le témoin indépendant**, 60 s après le début du retard. L’avance d’un avertissement part de sa publication et se termine au **début** du retard.

| Essai de 32 min | Avance courte V7.5.2 → V7.5.3 | Délai de notification du retard V7.5.2 → V7.5.3 | Commandes terminées | Signaux rapprochés |
|---|---:|---:|---:|---:|
| Charge variable (`wave`) | 99,98 s → 99,98 s | 5,051 s → 0,033 s | 2 267 / 2 267 | 4 534 / 4 534 |
| Coupure de 180 s (`blackout`) | aucune → **94,99 s** | 445,023 s → **0,050 s** | 2 395 / 2 395 | 4 790 / 4 790 |

Pendant la coupure, la sonde locale a fourni les 36 mesures de file attendues. V7.5.3 a publié son avertissement vers la seconde 1 230, puis une mise à jour environ 40 s avant le début du retard à 1 325 s. Le témoin l’a confirmé à 1 385 s. V7.5.2 a finalement publié à 1 830 s. La coupure affectait l’entrée des moniteurs ; la base opérationnelle, les services et le client restaient accessibles. Ce résultat ne couvre pas la perte de l’hôte ou de la base.

Les deux politiques ont détecté les six incidents confirmés, avec une seule notification par incident. Pour V7.5.3, les quatre délais après confirmation sur la passerelle se situent entre 9 et 54 ms. Le modèle long a averti trop tard dans `wave` (164,93 s d’avance) et n’a pas averti dans `blackout`. Le concurrent empirique est resté silencieux dans `wave` et a anticipé le retard de `blackout` de 90,00 s. Les deux mises à jour d’urgence du calcul FIFO ne constituent pas des succès supplémentaires.

Les 768 instants de décision ont été rapprochés des chronologies. Le client a enregistré 4 714 tentatives pour 4 662 commandes terminées ; les 9 324 signaux correspondent aux reçus signés, sans manque ni ajout. La sonde a effectué 520 puis 545 lectures intermédiaires supplémentaires. Aucune réserve n’a démarré. Dans les deux essais, la fin des commandes ne suffit pas à constater un rétablissement complet selon la règle de service. **Deux épisodes par famille ne permettent pas de qualifier un P95 en entreprise.**

## Résultats sur les nouvelles charges

Chaque régime comprend 1 200 charges dont 480 avec un retard de traitement. Les lignes dégradées réutilisent les mêmes offres et les mêmes résultats client. Les nombres ci-dessous comparent V7.5.2 et V7.5.3 sur ces mêmes données, pas sur les études précédentes.

| Régime | Retards confirmés utilement V7.5.2 → V7.5.3 | Prévisions courtes utiles V7.5.2 → V7.5.3 | Précision courte V7.5.3 | Avance médiane | Non utiles / jour de prévision |
|---|---:|---:|---:|---:|---:|
| Progressif | 480 → 480 | 480 → 480 | 86,49 % | 114 s | 1,74 |
| Progressif dégradé | 457 → 480 | 280 → 480 | 88,56 % | 114 s | 1,51 |
| Brusque | 480 → 480 | 480 → 480 | 86,33 % | 139 s | 1,83 |
| Brusque dégradé | 467 → 480 | 264 → 480 | 87,59 % | 134 s | 1,72 |

**Dans la réplique dégradée, la file reste visible pendant environ 93 % du temps où le transport seul était aveugle.** Sur 5 400 000 secondes après préchauffage par régime, la durée sans mesure de file passe de 1 404 000 à 97 520 s en progressif et à 97 540 s en brusque. L’amélioration exige un autre chemin d’observation. Elle ne démontre pas une capacité à prédire sans données.

Les 36 confirmations supplémentaires de retard (23 et 13) ne coûtent aucune confirmation perdue. Le P95 virtuel après confirmation reste toutefois de 61 s et 101,25 s sous dégradation. En régime brusque dégradé, les deux versions ne détectent que 535/720 incidents d’erreurs (74,31 %) et 520/720 incidents de latence (72,22 %), sous la cible de 80 %. Aucun des deux services n’a de notification d’incident non utile avec V7.5.3. Les avertissements prédictifs sont comptés séparément.

### Le gain de couverture ne suffit pas à qualifier la prévision

Avec pertes, le gain apparié de rappel court est de 41,67 points en progressif (IC 95 % : 37,29 à 45,83) et de 45 points en brusque (40,41 à 49,58). Parmi les 480 avertissements utiles par régime dégradé, 463 et 465 laissent plus de 30 s pour se préparer. Les 75, 62, 76 et 68 avertissements courts sans suite, dans l’ordre du tableau, proviennent tous du profil passager. La précision reste sous 90 % et le coût dépasse une émission non utile par jour admissible.

| Régime | Longue utile / 480 | Proche utile / 480 | Imminente utile / 480 | Précision du concurrent empirique | Exposition empirique |
|---|---:|---:|---:|---:|---:|
| Progressif | 250 | 480 | 480 | 90,74 % | 2,01 j |
| Progressif dégradé | 245 | 460 | 458 | 92,31 % | 1,82 j |
| Brusque | 0 | 480 | 480 | 92,66 % | 1,53 j |
| Brusque dégradé | 0 | 460 | 447 | 93,20 % | 1,39 j |

Les diagnostics par bande peuvent concerner le même épisode. L’union des avertissements initiaux courts et longs couvre 480/480 épisodes par régime. Le modèle long reste silencieux lors des chocs. Le concurrent empirique signale également 480/480 épisodes par régime mais ne calcule une estimation que lorsque la pression est mesurable et la tranche suffisamment représentée. Son exposition reste très inférieure aux 30 jours requis ; il ne remplace pas le calcul FIFO.

### Rétablissement et effets défavorables

Les 480 épisodes de chaque ligne sont appariés. La durée moyenne passive atteint le plafond de 600 s dans les quatre régimes. Le tableau indique les durées moyennes restreintes, le gain de la réponse adaptative sur la trajectoire passive, puis le nombre de charges où l’on observe davantage d’épisodes distincts avec cette réponse qu’en restant passif.

| Régime | Fixe | Préparée | Adaptative | Gain sur le passif | Charges avec épisode supplémentaire |
|---|---:|---:|---:|---:|---:|
| Progressif | 553,01 s | 531,31 s | 489,29 s | 18,45 % | 44 |
| Progressif dégradé | 561,28 s | 540,22 s | 496,45 s | 17,26 % | 47 |
| Brusque | 542,90 s | 523,15 s | 559,80 s | 6,70 % | 137 |
| Brusque dégradé | 554,97 s | 538,33 s | 565,70 s | 5,72 % | 121 |

Le meilleur gain est de **18,45 %** (IC 95 % : 17,54 à 19,32 %), sous l’objectif de 30 %. La réponse adaptative utilise de 162 240 à 203 640 secondes de capacité par régime contre 144 000 pour la réponse préparée. Toutes les commandes finissent dans la réplique. Le total des tâches tardives diminue, mais ce résultat masque des régressions : en régime brusque intact, 285 charges ont davantage de tâches tardives et 206 un rétablissement plus lent qu’avec la réponse préparée. Sur les 137 charges avec épisode supplémentaire, 106 sont des pointes de demande et 31 des ralentissements liés à la pression mémoire simulée.

Le compteur `induced` du bras adaptatif compare le **nombre** d’épisodes au passif, ce qui inclut une rechute après une amélioration temporaire. Les bras historiques comptent seulement l’apparition d’un incident sur une charge initialement sans incident. Ces compteurs ne sont donc pas directement comparables. Avant tout essai d’action, il faudra contrôler la stabilité après libération et évaluer le coût à capacité égale.

Le rapprochement des 4 800 observations et la réutilisation de l’évaluation ont confirmé le sceau `5760bc3d1c5bf666f5113993527f37f8145bc1f5814c671f6f582523d13d4cb0`. Le sceau final des essais et du bilan est `c38e0a15f538cf8724f7b4284292607fe3aa6987096afa0c71490ece61202fd5`. SHA-256 du [rapport publié](evidence/v753-resilient01.json) : `b02d4423bc486df6cb5b35d44996ee1368d2ec1a4b88a4c1cc6d06b754361778`.

## Lire le moniteur

Préparer le modèle et l’étude avec les commandes ci-dessous. Démarrer la [boutique V7](v7-operations.md), ouvrir un autre terminal CMD à la racine du projet et utiliser le même profil :

```cmd
call .venv\Scripts\activate.bat
python -m ops753.shadow inspect --study resilient01 --samples 12
```

Le moniteur produit une ligne JSON toutes les cinq secondes. Il prend les mesures de la passerelle dans la projection de télémétrie et lit l’état de la file locale en lecture seule. Il n’a pas besoin du journal du client ni des reçus signés. Chaque essai démarre sans historique ; en mode `inspect`, le moniteur peut amorcer ses fenêtres avec la projection des 30 dernières minutes. Les données historiques ne déclenchent pas de notification.

| Champ | Comment l’interpréter |
|---|---|
| `source` | `local` : les deux voies sont présentes, la file locale est privilégiée ; `local_only` : seule la sonde locale voit la file ; `transport` : seule la télémétrie habituelle la voit ; `blind` : aucune voie disponible. |
| `confidence` | Qualité de la mesure de traitement : `full`, `limited` ou `unknown`. Ce n’est pas une probabilité de panne. |
| `stall` | La même tête de file reste visible pendant au moins quatre intervalles consécutifs d’une seconde. Vérifier la progression du consommateur. Cet indice seul ne confirme aucun incident. |
| `indicators.fulfilment_delay` | `visibility: recheck` suspend la décision lorsque le taux de retard est incertain. `initial` signale la première confirmation ; `page` indique une interruption simulée. |
| `short.forecast.eta_s` | Temps estimé au moment de la mesure avant le dépassement de l’objectif de service. Une valeur absente indique que le calcul s’abstient. |
| `learned` | Estimation empirique concurrente, effectif d’apprentissage `support` et avertissement théorique. Elle n’est pas utilisée pour décider de la capacité. |
| `outlook` | Horizon actuellement le plus urgent ; `long_context` indique qu’une prévision longue est encore ouverte. L’affichage disparaît après expiration ou confirmation. |
| `authority` | Toujours `false`. Aucun envoi à l’astreinte, aucun lancement de réserve. |

### Que faire si la télémétrie disparaît ?

1. Vérifier `source` et `confidence`. Avec `local_only`, la file peut encore être observée mais les erreurs et la latence de la passerelle restent dépendantes du flux principal.
2. Avec `blind`, vérifier le transport et l’accès à la base opérationnelle. Une absence de mesure ne signifie ni service normal ni rétablissement.
3. Au retour des mesures, vérifier la nouvelle confirmation et le délai depuis le début. Un avertissement isolé reste consultatif. Les périodes aveugles ne sont jamais réécrites.

La sonde utilise les heures d’acceptation et de fin des commandes validées pour mesurer le débit, la profondeur et l’âge de la tête. Elle passe de cinq à une seconde si l’âge atteint 15 s ou la profondeur 30. Les observations intermédiaires servent à reconnaître une absence de progression ; les décisions d’incident restent espacées de cinq secondes. Cette source est indépendante **du transport**, mais partage la base et l’hôte de la boutique. Elle suppose une file FIFO et un seul consommateur principal. Le coût des lectures et les droits d’accès doivent être évalués avant tout autre usage.

En l’absence de mesure fraîche de la file, une confirmation en attente est réinitialisée. Si la fenêtre de 420 s est incomplète, un taux de retard supérieur à 5 % mais inférieur à 8 % reste incertain avant confirmation. Le retour à la normale d’un épisode ouvert exige à nouveau une fenêtre complète. La durée requise de dépassement reste de 60 s pour le traitement, 30 s pour la passerelle et 120 s de stabilité pour la clôture.

## Comparaison des prévisions

Le calcul FIFO de V7.5.2 reste la prévision courte principale. Le concurrent apprend sur 160 charges distinctes une médiane par tranche d’âge et de vitesse de vieillissement de la tête de file. Les tranches comptant moins de huit observations sont exclues. La cible est plafonnée à 360 s, y compris lorsqu’aucun incident ne suit. Les 55 tranches retenues ne sont pas réajustées sur les essais. Les observations d’une même charge peuvent être corrélées : `support` compte des mesures, pas des incidents indépendants.

Chaque avertissement est évalué à sa publication : plus de 0 à 60 s pour la bande imminente, plus de 60 à 180 s pour la bande proche et 300 à 600 s pour le modèle long V7.5. Le modèle long conserve le seuil de 0,8 sur deux minutes consécutives et son délai de réémission de cinq minutes. L’intervalle entre 180 et 300 s n’est crédité à aucune bande. Une mise à jour d’urgence n’est pas une seconde interruption. La couverture combinée utilise l’union des débuts correctement annoncés.

## Contrôle historique, hors qualification

V7.5.2 avait perdu 19 confirmations utiles en supprimant des rappels après une notification prématurée. La commande `python -m lab753.retrospective` relit les résultats locaux scellés de `adaptive01`, reproduit les sept cas mixtes et les douze cas brusques avec la politique d’origine, puis applique la nouvelle voie d’observation. **19 confirmations utiles, aucune répétition** : onze à 1 s, deux à 6 s, quatre à 11 s, une à 16 s et une à 66 s après confirmation. Cette sélection de cas déjà connus ne permet pas d’estimer le rappel sur de nouvelles charges.

## Essais indépendants

**Réplique.** Deux régimes, progressif et brusque, comprennent chacun 1 200 charges avec dix profils équilibrés : trafic normal, perturbation passagère, pointe de demande, pression mémoire croissante, saturation CPU, épuisement du pool de connexions, latence réseau, vague de nouvelles tentatives, cascade et latence intermittente. Les scénarios reproduisent les effets sur les temps de service, les délais et les réponses. Ils ne provoquent pas d’épuisement réel des ressources. Les clients simulés réessaient une seule fois avec la même clé.

Chaque charge est également observée avec une perte sur dix, un retard de 45 s sur une livraison restante sur sept, des doublons et une interruption de 180 s. La sonde locale perd alors une mesure sur 31 et partage une coupure de 45 s avec le transport. Les 4 800 observations représentent 2 400 charges indépendantes. Les décisions virtuelles sont publiées avec un retard de 1 s. Le témoin utilise les tentatives et les échéances client. Les intervalles à 95 % reposent sur 1 000 rééchantillonnages appariés par charge et stratifiés par profil.

**Boutique.** Deux essais de 32 minutes sur des profils isolés comparent les deux versions au même moment. `wave` fait varier la charge périodiquement. `blackout` augmente le débit de référence de 6 % et masque le flux principal des deux moniteurs pendant 180 s, entre les secondes 1 170 et 1 350. La collecte du témoin reste intacte. Les tentatives du client et les reçus signés servent à calculer les épisodes après la collecte. Le délai de publication est mesuré sur l’horloge réelle. Les deux essais partagent le processeur avec des calculs hors ligne.

### Réplique d’atténuation

Les quatre politiques reçoivent les mêmes commandes. La trajectoire passive conserve le seul consommateur principal. La réponse fixe démarre 30 s après la première notification de retard. La réponse préparée peut anticiper ces 30 s grâce à un avertissement court des 240 s précédentes. Toutes deux engagent un consommateur supplémentaire pendant 300 s. La réponse adaptative reprend le même instant que la réponse préparée et engage deux consommateurs si la profondeur observée atteint 250, un sinon. Elle libère la réserve dès que trois observations espacées de 30 s montrent une profondeur au plus égale à dix, avec une limite de 450 s.

Chaque hypothèse reste postérieure ou simultanée à la notification. Les 10 % d’indisponibilité théoriques sont tirés avant la comparaison. Le coût de la préparation, y compris inutile, est séparé des secondes de capacité engagées, même en cas d’échec. Un démarrage avant la confirmation indépendante est exclu du calcul du rétablissement mais garde ses coûts. La moyenne du temps de rétablissement est restreinte à 600 s après confirmation. L’analyse mesure une atténuation simulée, sans crédit de prévention.

## Reproduire sous Windows CMD

Avec Python 3.13 et les dépendances du `requirements.txt` racine :

```cmd
call .venv\Scripts\activate.bat
python -m lab75.protocol freeze --study reliability01
python -m lab75.fit freeze --study reliability01
python -m lab753.protocol freeze --study resilient01
python -m lab753.evaluate run --study resilient01 --workers 2
python -m lab753.report offline --study resilient01
python -m pytest -q tests/v753
```

Pour la boutique chronométrée, fermer le superviseur de démonstration, laisser libres les ports 8770 et 8780–8782, démarrer Docker Desktop et éviter la mise en veille. Le programme lance et ferme lui-même les deux profils.

```cmd
docker compose -p ops7-lab -f infra/compose.ops7.yml up -d --wait kafka
python -m ops7.stream verify
python -m lab753.live run --study resilient01
python -m lab753.report live --study resilient01
python -m lab753.report verify --study resilient01
```

Les sorties locales se trouvent dans `artifacts/v753/resilient01/`. `protocol` contient le modèle empirique et les recettes, `batches` les points de reprise, `evaluation` les lignes appariées, `wave` et `blackout` les chronologies et `release` le bilan agrégé. Une nouvelle exécution sur un dossier scellé vérifie la réutilisation. Changer l’identifiant pour effectuer une nouvelle expérience. Les données de travail et les identifiants de commande ne sont pas publiés.
