# V7.5.1 — Qualité des alertes et validation des prévisions

[Feuille de route](ROADMAP.md) · [Protocole fixé avant le test](plans/v751-alert-quality.md) · [Étude précédente](v75-results.md)

**Décision : `hold` — observation seule.** La voie de secours réduit fortement les notifications prématurées de commande et la nouvelle politique réduit les rappels de retard. Les escalades restent trop fréquentes en trafic alterné et sur les profils inédits. La prévision gelée de V7.5 manque le seul retard rencontré en temps réel. Le [bilan complet](evidence/v751-quality01.json) conserve les résultats favorables et défavorables, les intervalles et les motifs de refus.

## Résultats appariés : interruptions de l’opérateur

Les chiffres V7.5 sont **recalculés sur les mêmes charges**. Ils ne sont pas repris de l’étude précédente. Chaque ligne concerne 1 600 charges. Une notification supplémentaire pendant le même épisode consomme du budget, même si le moteur a effectivement mesuré une aggravation.

| Trafic et collecte | Répétitions de retard V7.5 → V7.5.1 | Retards détectés V7.5.1 | Précision V7.5.1 | Non utiles / jour V7.5 → V7.5.1 | P95 après confirmation V7.5 → V7.5.1 |
|---|---:|---:|---:|---:|---:|
| Régulier | 66 → 15 | 480/480 | 96,97 % | 0,98 → 0,22 | 6 → 1 s |
| Alterné | 314 → 123 | 480/480 | 79,60 % | 4,67 → 1,83 | 6 → 1 s |
| Inédit | 341 → 198 | 480/480 | 70,80 % | 4,98 → 2,89 | 6 → 1 s |
| Régulier dégradé | 58 → 9 | 457/480 | 93,46 % | 1,28 → 0,58 | 64,25 → 61 s |
| Alterné dégradé | 290 → 68 | 448/480 | 81,01 % | 5,72 → 1,93 | 66 → 61 s |
| Inédit dégradé | 242 → 93 | 460/480 | 79,72 % | 4,53 → 2,09 | 832,5 → 826,25 s |

La formule fondée sur le rang FIFO gagne un pas de cinq secondes sans perte de rappel quand la collecte est intacte. En trafic alterné, la baisse des répétitions est de 60,8 %, sans atteindre l’objectif de moins d’une notification non utile par jour. Sur les profils inédits, les 198 répétitions se décomposent en 109 hausses non linéaires de demande, 86 doubles ralentissements et 3 ralentissements par paliers.

**Compromis sous télémétrie dégradée :** les notifications utiles de retard baissent de 468 à 457, de 469 à 448 et de 475 à 460. L’écart en trafic alterné dégradé est de −4,38 points de rappel (IC 95 % apparié : −6,26 à −2,71). Dans ce régime, 35 notifications arrivent avant la confirmation indépendante, 68 se répètent et deux restent sans correspondance. Le P95 de 826,25 s dans le dernier régime est particulièrement préoccupant : détecter finalement un épisode ne garantit pas une intervention utile. Les durées du tableau sont virtuelles et concernent les notifications appariées uniquement.

### Erreurs et latence à la passerelle

Sans perte, les deux moteurs détectent tous les épisodes de la passerelle, sans émission supplémentaire. Avec pertes, le filtre de corroboration donne les résultats suivants :

| Collecte dégradée | Erreurs utiles V7.5 → V7.5.1 | Latences utiles V7.5 → V7.5.1 | Non utiles / jour de passerelle V7.5 → V7.5.1 |
|---|---:|---:|---:|
| Régulier | 211 → 320 sur 320 | 305 → 320 sur 320 | 2,24 → 0 |
| Alterné | 303 → 320 sur 320 | 296 → 320 sur 320 | 1,24 → 0 |
| Inédit | 449 → 539 sur 640 | 303 → 320 sur 320 | 2,13 → 0 |

Le rappel des erreurs sur le trafic régulier dégradé passe de 65,94 % à 100 % (gain apparié : +34,06 points, IC 95 % : +29,06 à +39,38). Les 109 publications prématurées de V7.5 disparaissent. Mais la médiane de notification passe de 16 à 21 s et le P95 de 236 à 261 s dans cette cellule. Sur les profils inédits dégradés, 101 épisodes d’erreur ne donnent aucune notification utile. La précision de 100 % sur les notifications émises ne résout pas ce problème.

## Généralisation du modèle de prévision gelé

| Trafic et collecte | Utiles / épisodes | Rappel global | Précision | Occasions exploitables | Avance médiane |
|---|---:|---:|---:|---:|---:|
| Régulier | 479/480 | 99,79 % | 100 % | 480 | 459 s |
| Alterné | 441/480 | 91,88 % | 96,08 % | 480 | 489 s |
| Inédit | 284/480 | 59,17 % | 95,95 % | 480 | 379 s |
| Régulier dégradé | 327/480 | 68,13 % | 98,79 % | 392 | 449 s |
| Alterné dégradé | 312/480 | 65,00 % | 94,83 % | 388 | 464 s |
| Inédit dégradé | 179/480 | 37,29 % | 94,21 % | 387 | 374 s |

Sur les profils inédits sans perte, le modèle anticipe 155/160 hausses de demande non linéaires, 129/160 ralentissements par paliers et **0/160 doubles ralentissements**. Une analyse après le test a rapproché le premier début de retard de l’instant du premier ralentissement programmé. L’écart vaut 208 à 273 s, médiane 246 s. Dans les 160 cas, l’action perturbatrice survient donc **après** la dernière occasion de respecter une avance de 300 s. Une fenêtre de mesures existe, mais elle ne contient pas encore l’effet de cette perturbation. Ce calendrier privé a servi uniquement à l’explication après évaluation. Aucun cas n’est retiré du dénominateur.

## Que nous apprennent les retraits de variables ?

Le tableau exprime la **variation du rappel en points par rapport au modèle complet** sur le même test. Un signe négatif signifie que le retrait a fait perdre des anticipations. Les variantes ne remplacent pas le modèle et ne sont jamais triées pour sélectionner un nouveau seuil. La précision, la charge et les intervalles par variante figurent dans `offline.results.<régime>.forecasts` du [rapport JSON](evidence/v751-quality01.json).

| Retrait | Régulier | Alterné | Inédit | Régulier dégradé | Alterné dégradé | Inédit dégradé |
|---|---:|---:|---:|---:|---:|---:|
| Vitesse, accélération et variations de file | +0,21 | −7,50 | −0,42 | +0,42 | −6,46 | −1,04 |
| Marge avant échéance et temps d’écoulement | +0,21 | −5,63 | +0,83 | +0,42 | −3,13 | +0,83 |
| Tendances de demande et de service | +0,21 | +1,25 | +4,38 | −0,21 | −3,33 | +3,13 |
| Écart robuste à la médiane | +0,21 | −1,25 | +1,46 | +0,21 | −0,83 | +1,04 |
| Deux taux de couverture comme entrées du modèle | 0 | 0 | 0 | 0 | 0 | 0 |
| Agrégats des fenêtres de 60, 300 et 900 s | +0,21 | −16,88 | −31,46 | +0,42 | −7,71 | −17,92 |
| Copies dégradées d’apprentissage | +0,21 | +1,46 | −1,88 | +0,83 | −5,00 | −0,42 |
| Charges alternées d’apprentissage | +0,21 | −51,46 | −13,75 | +0,83 | −33,33 | −5,00 |

Les agrégats temporels apportent le gain le plus net sur les nouvelles formes de perturbation : les retirer fait perdre 151 anticipations sur 480 (IC 95 % : −35,21 à −27,71 points) et la précision descend de 95,95 % à 68,21 %. Retirer les charges alternées de l’apprentissage fait chuter la précision en trafic alterné de 96,08 % à 34,64 % ; cet essai réduit aussi le nombre de graines de 240 à 120. Le retrait des copies dégradées coûte 24 anticipations en trafic alterné dégradé, mais son effet est plus faible ailleurs. Le retrait de certaines tendances améliore les profils inédits : leur avantage n’est pas universel.

Les deux colonnes de couverture n’ont pas changé les comptes de notifications. Les règles de fraîcheur et d’abstention demeuraient en vigueur dans toutes les variantes. Le contrôle par marge brute équivalente reproduit chaque heure de publication de la probabilité calibrée sur les 9 600 observations ; il s’agit d’une vérification de seuil, pas d’une comparaison de qualité des probabilités.

## Ce que voit l’opérateur

`python -m ops751.shadow inspect --samples 12` observe la projection locale en lecture seule pendant douze décisions à cinq secondes d’intervalle. Une ligne JSON représente un instant ; les temps `tick` et `published` sont des secondes UTC. L’état `authority: false` est permanent. `page: true` indique qu’une notification **aurait été envoyée**. La commande ne contacte ni l’astreinte, ni le contrôleur. Aucune clé de production n’est nécessaire.

| Événement | Sens | Effet sur le budget d’alertes |
|---|---|---|
| `advisory` | Premier indice, qui doit encore être confirmé | Indicateur visible, sans notification |
| `initial` | Première confirmation d’un épisode | Une notification |
| `escalation` | Dégradation supplémentaire durable d’un épisode sans acquittement | Au plus une notification supplémentaire, comptée même si elle est redondante |
| `visibility_lost` | Données absentes ou volume insuffisant | Indicateur de visibilité indépendant ; ne clôture rien |
| `recovered` | 120 s de mesures admissibles revenues sous le seuil | Fin de l’épisode ; le suivant pourra donner lieu à une nouvelle alerte |

V7.5 répétait un rappel toutes les quinze minutes en l’absence d’acquittement. V7.5.1 conserve la première notification mais exige, après quinze minutes, une aggravation soutenue pendant 60 s par rapport à la première valeur confirmée : +5 points pour les erreurs, +500 ms pour la latence ou +15 points pour les retards. Un acquittement de l’épisode courant bloque une nouvelle escalade. Les essais comparatifs simulent l’absence d’acquittement humain dans les deux bras. Les indicateurs de visibilité et les préalertes ne sont pas assimilés à des notifications utiles.

Pour les commandes observées partiellement, le moteur demande deux intervalles affectés distincts et dix secondes supplémentaires de corroboration avant de commencer la confirmation. Cela peut réduire les alertes prématurées mais aussi retarder une vraie notification. Pour la file FIFO à un travailleur, si chaque intervalle est disponible, le moteur soustrait de la profondeur actuelle les arrivées des 120 dernières secondes. Il n’a donc plus besoin d’attendre que la totalité d’un intervalle de cinq secondes ait dépassé l’échéance. En collecte partielle, seuls les intervalles observés et la tête connue de la file apportent une preuve. Le nombre d’acquittements manquants ne suffit pas à déclarer un retard.

La prévision reste celle de V7.5, gelée avant ce test : deux estimations successives ≥0,8, cinq minutes entre deux avertissements, avance utile de 300 à 600 s avant le prochain début. Le moteur V7.5.1 étudie la distribution des notifications **après confirmation** séparément des avertissements **avant incident**. Une hausse de précision des notifications n’implique pas une amélioration des prévisions.

## Essai de la boutique en temps réel

**Trois incidents détectés, une seule notification simulée par incident, aucune anticipation du retard.** Les 2 460 commandes proposées ont été acceptées puis terminées, pour 2 485 tentatives. Les 4 920 signaux d’acceptation et de fin ont été rapprochés des reçus signés sans écart. Le moteur a effectué 432 calculs, aucun périmé. La réserve n’a jamais été engagée.

| Famille | Épisodes confirmés | Notifications utiles / émises | Délai depuis le début | Délai après confirmation |
|---|---:|---:|---:|---:|
| Erreurs de commande | 1 | 1/1 | 30,022 s | 22 ms |
| Latence de commande | 1 | 1/1 | 30,022 s | 22 ms |
| Retard de traitement | 1 | 1/1 | 60,035 s | 35 ms |

La confirmation exige une dégradation continue de 30 ou 60 s. Les millisecondes mesurent la disponibilité de la décision consultative après cette confirmation, pas la durée depuis le début des problèmes ni la livraison à un opérateur externe. Le P95 échéance de calcul → décision sur les 432 instants est de 39 ms. Un épisode par famille ne permet pas de valider un P95 de détection en entreprise. En fin de drainage, le volume d’échéances devient insuffisant pour confirmer 120 s de retour à la normale. L’épisode de retard reste donc non résolu dans le bilan, bien que toutes les commandes soient terminées.

Le modèle fournit 21 scores. Après le préchauffage, deux instants permettent encore une avance utile, à environ 405 et 345 s avant le début du retard. Les scores sont respectivement de 0,465 et 0,295. Le premier franchissement (0,953) arrive seulement 165 s avant le début, puis le score redescend à 0,152. La règle de persistance ne produit donc aucun avertissement. Le rappel observé pour cette occasion est 0/1 et la précision est indéfinie. Diminuer le seuil sur ce seul exemple invaliderait le test.

La relecture de la projection conservée a reproduit les 21 scores à l’identique. Aux deux instants utiles, une seule tâche attendait, et les débits d’arrivée et de traitement étaient presque égaux. Au premier franchissement, 34 tâches attendaient ; une minute plus tard, la file avait atteint 120 et le score avait pourtant baissé. À ce dernier instant, la profondeur et la latence P95 sortaient des bandes d’apprentissage. Au total, 16 des 21 fenêtres calculées avaient au moins une mesure hors bande. Cela motive une vérification de la généralisation aux changements de régime ; cela ne prouve pas que ces deux variables ont causé l’échec.

## Décision de livraison

Le rappel de détection vise 90 % en collecte normale et 80 % en collecte dégradée, avec une précision de 90 % et moins d’une notification non utile par jour admissible. La prévision doit atteindre 85 % de rappel et 90 % de précision dans chaque régime. Les objectifs de précision et de coût restent manqués sur les retards alternés et inédits ; la prévision manque son objectif de rappel sur quatre des six cellules. Les trois épisodes de l’essai chronométré ne constituent pas les 50 charges positives indépendantes et 30 jours d’exposition nécessaires par famille. Le système reste consultatif.

**Prochaine expérience :** conserver les notifications initiales, mais comparer les escalades actuelles à des mises à jour non interruptives lorsque la gravité n’a pas franchi un nouveau seuil métier. Mesurer le nombre de retards nouvellement détectés après une préalerte et les notifications très tardives sous perte. Pour un choc brutal, évaluer séparément un signal de mitigation à court terme, sans modifier la cible prédictive de 300–600 s. Ajouter une validation prospective sur des charges qui combinent les changements de demande et de capacité observés pendant le test réel.

La double lecture du bilan virtuel a donné le même sceau `bc71d62ce4cc7a5ca4cf21a829f020b5290455f7102a5c223512abc123988e8f`. Le contrôle des 9 600 couples charge/collecte et des 432 observations réelles a produit le sceau de livraison `6f18ad700c0f031841b72b376693f3e40690d92d6fb1a552406b1d080cf46200`. SHA-256 du [rapport agrégé](evidence/v751-quality01.json) : `4cc263766559b0da4557ad61fa7e0716c0265a974eda265a3f0a7b56bcc4501f`.

## Protocole de validation

- **Évaluation virtuelle.** Trois cohortes de 1 600 charges avec de nouvelles graines à partir de 2 100 000. Chaque charge est mesurée avec et sans altération de sa télémétrie. Les deux versions partagent le calendrier de travail, la vérité indépendante, les données visibles et le délai de publication modélisé de 1 s. La dégradation comprend pertes, duplications, retards de 45 s et coupure de trois minutes. Les 9 600 observations appariées ne représentent que 4 800 charges indépendantes.
- **Généralisation.** Les cohortes régulière et alternée reprennent les dix familles antérieures, avec de nouveaux tirages. La troisième présente des formes distinctes : croissance quadratique, ralentissement par paliers, double ralentissement, reprise rapide, erreurs par vagues, latence intermittente, dégradation combinée et trois contrôles bénins. Le simulateur reste commun aux variantes ; il ne remplace pas une validation chez un client.
- **Mesure.** Une notification est utile uniquement si elle est la première entre confirmation et rétablissement. Les répétitions, les publications entre début et confirmation, celles dans les 120 s après rétablissement et les autres sans correspondance restent au débit du budget. Pour la passerelle, une seconde observable simultanément pour les erreurs et la latence n’est comptée qu’une fois dans le coût du service. Le rapport fournit aussi les expositions propres à chaque famille. Les intervalles à 95 % portent sur 1 000 tirages appariés de charges, stratifiés par profil, graine 42.
- **Ablation.** On masque un groupe de variables par réentraînement, y compris ses indicateurs de valeurs manquantes. Deux autres variantes retirent respectivement les copies dégradées ou les exemples de trafic alterné de l’apprentissage. La calibration utilise le même ensemble indépendant (36 charges positives). Le groupe « trafic régulier seul » a aussi moins de graines d’apprentissage : cette comparaison ne sépare pas diversité et taille. Le témoin à marge brute utilise la transformation inverse exacte du seuil calibré. Une décision identique vérifie cette équivalence et ne prouve pas que la calibration est inutile. Les groupes partagent de l’information : leurs variations de rappel ne s’additionnent pas.
- **Essai chronométré.** Une nouvelle boutique locale en observation reçoit des requêtes HTTP pendant 29 minutes puis continue le traitement jusqu’à la minute 36. Elle subit des réponses 503, une dépendance lente et une réduction temporaire de capacité, avec une rampe jusqu’à trois commandes par seconde. Les mesures proviennent du journal indépendant du client et de reçus signés. Seuls les instants déjà disponibles dans la projection alimentent le moteur. Une prévision périmée n’est pas publiée comme actuelle. Les mesures sur cette machine partagée avec des calculs hors ligne restent descriptives.

## Reproduction

Depuis `main`, en CMD avec Python 3.13 et les dépendances de `requirements.txt`. La première étape réutilise le gel original V7.5 s’il est présent. Sur un clone neuf, il faut le reconstruire. Les modèles restent locaux. Les sorties scellées refusent une réutilisation si le code ou les données changent.

```cmd
python -m lab75.protocol freeze --study reliability01
python -m lab75.fit freeze --study reliability01
python -m lab751.protocol freeze --study quality01
python -m lab751.ablation fit --study quality01
python -m lab751.evaluate run --study quality01 --workers 2
python -m lab751.report offline --study quality01
python -m pytest -q tests/v751
```

Pour la mesure réelle, démarrer Docker Desktop. Les ports 8770 et 8780–8782 doivent être libres. Arrêter le superviseur de démonstration avant l’essai. Le générateur crée son propre profil local ; ne pas mettre la machine en veille. Une nouvelle mesure doit utiliser une destination neuve. L’exécution suivante réutilise les sorties si elles existent déjà.

```cmd
docker compose -p ops7-lab -f infra/compose.ops7.yml up -d --wait kafka
python -m lab751.live run --study quality01
python -m lab751.report live --study quality01
python -m lab751.report verify --study quality01
```

Les manifestes, variantes, lots de reprise, chronologies et comptes appariés sont isolés dans `artifacts/v751/quality01/`. La vérification contrôle les identifiants des charges, le nombre de publications, les dénominateurs, l’avance utile, l’équivalence du témoin brut et les autorisations. La décision finale exige des résultats par famille ; elle ne peut pas autoriser une intervention.

Pour suivre sa propre pile sans injection de panne, exécuter `python -m lab7.stack up` puis `python -m ops751.shadow inspect --samples 12` dans un second terminal utilisant le même profil. Le moniteur reconstruit 30 minutes au plus pour retrouver les séquences en cours. Une absence de données ou un préchauffage doit produire une abstention ; il ne s’agit pas d’un diagnostic de bon fonctionnement. Les acquittements du tableau de bord V7 ne sont pas transmis à ce moniteur isolé.
