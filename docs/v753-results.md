# V7.5.3 — Détection résiliente et optimisation du rétablissement

[Protocole fixé avant les essais](plans/v753-resilience.md) · [Feuille de route](ROADMAP.md) · [Étude précédente](v752-results.md)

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
