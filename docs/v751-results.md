# V7.5.1 — Qualité des alertes et validation des prévisions

[Feuille de route](ROADMAP.md) · [Protocole fixé avant le test](plans/v751-alert-quality.md) · [Étude précédente](v75-results.md)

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
