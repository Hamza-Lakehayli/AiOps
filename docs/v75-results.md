# V7.5 — Détection avec télémétrie incomplète et anticipation des retards

[Feuille de route](ROADMAP.md) · [Plan et critères fixés avant l’évaluation](plans/v75-reliability.md) · [Exploitation V7](v7-operations.md)

**Décision `hold` : conserver V7.5 en observation.** La prévision des retards satisfait les critères hors ligne. La détection des incidents en cours échoue sur la précision et la charge de notification. Aucune politique automatique n’est activée. [Résultats agrégés vérifiables](evidence/v75-reliability01.json).

## Test indépendant : prévision des retards

Chaque régime comprend 1 600 charges virtuelles inédites, dont 480 avec retard confirmé. Chaque charge est également rejouée avec pertes, retards, doublons et coupure. Les 6 400 lignes appariées représentent donc **3 200 charges indépendantes**, pas 6 400. Les deux moteurs reçoivent la même demande et les mêmes perturbations. La référence est recalculée sur ces charges, pas reprise du test initial de V7.

| Trafic et collecte | Utiles V7 / 480 | Utiles V7.5 / 480 | Rappel V7.5 | Précision V7.5 | Avance médiane | Non utiles / jour |
|---|---:|---:|---:|---:|---:|---:|
| Régulier | 172 | 480 | 100 % | 480/480 = 100 % | 449 s | 0 |
| Alterné | 155 | 437 | 91,04 % | 437/451 = 96,90 % | 489 s | 0,17 |
| Régulier, collecte dégradée | 0 | 344 | 71,67 % | 344/348 = 98,85 % | 434 s | 0,05 |
| Alterné, collecte dégradée | 0 | 305 | 63,54 % | 305/325 = 93,85 % | 484 s | 0,27 |

Sur les deux tests sans dégradation supplémentaire, les gains de rappel sont de **64,17** et **58,75 points** ; leurs intervalles à 95 % valent respectivement [62,71 ; 65,42] et [56,25 ; 60,83]. Les 1 000 rééchantillonnages appariés par charge, stratifiés par profil, n’ont exclu aucun tirage pour ces écarts. Les 100 % sur le trafic régulier concernent les scénarios simulés de cette étude. La même famille de simulateurs sert à l’apprentissage et au test ; des graines inédites ne démontrent pas une généralisation à des services réels.

Avec pertes, V7 s’abstient partout : sa précision est indéfinie. V7.5 dispose de 401 puis 391 occasions exploitables sur 480 ; le rappel **conditionnel** atteint 85,79 % et 78,01 %. Le rappel global du tableau compte également les épisodes sans occasion. Le seuil de 65 % concerne les tests sans perturbation supplémentaire. Sur le trafic alterné dégradé, le modèle manque 175 épisodes au total, dont 89 sans occasion. Il anticipe 82/160 ralentissements isolés et 129/160 hausses progressives de demande. Ces différences justifient des tests sur d’autres formes de charge.

Sur les fenêtres étiquetées et calculables, le score de Brier vaut 0,00404 contre 0,02487 pour la fréquence constante en trafic régulier et 0,00572 contre 0,02539 en trafic alterné. Sur ce dernier, 9 662 des 120 569 fenêtres calculées sortent de la bande d’apprentissage pour le temps de séjour médian sur cinq minutes. Ce compteur inclut les fenêtres qui se chevauchent ; il ne mesure pas un nombre d’incidents.

## Détection des incidents en cours : pourquoi le déploiement est refusé

Le rappel ci-dessous exige une première notification entre confirmation et rétablissement du témoin. Une répétition pendant le même épisode consomme du budget sans donner un second crédit. Chaque cellule indique **utiles / épisodes ; précision ; notifications non utiles par jour admissible**.

| Régime | Erreurs de commande | Latence de commande | Retard de traitement |
|---|---|---|---|
| Régulier | 320/320 ; 100 % ; 0 | 320/320 ; 100 % ; 0 | 480/480 ; 89,55 % ; 0,83 |
| Alterné | 320/320 ; 100 % ; 0 | 320/320 ; 100 % ; 0 | 480/480 ; **61,15 % ; 4,54** |
| Régulier dégradé | 215/320 ; **67,19 % ; 1,90** | 311/320 ; 97,19 % ; 0,16 | 471/480 ; 88,70 % ; **1,08** |
| Alterné dégradé | 296/320 ; 92,50 % ; 0,72 | 296/320 ; 92,50 % ; 0,73 | 473/480 ; **61,43 % ; 5,45** |

**Premier problème : les rappels.** En trafic alterné sans perte, les 305 notifications de retard non utiles sont toutes des répétitions. Avec pertes, 281 des 297 notifications non utiles sont répétées et 16 sont sans correspondance. Le protocole simule l’absence d’acquittement opérateur ; ce n’est pas une mesure de fatigue réelle du personnel.

**Deuxième problème : les signaux partiels.** Sur les erreurs en régime régulier dégradé, 105 des 320 notifications ne sont pas appariées à un épisode confirmé : 57 dans le profil de temporisation et 48 après régression. Il faut distinguer dans une nouvelle étude les signaux prématurés, les vrais faux positifs et les notifications postérieures au rétablissement. La simple absence de correspondance ne permet pas d’attribuer une cause.

Les expositions de détection vont de 33,10 à 67,73 jours admissibles par cellule. Le P95 virtuel de confirmation → notification des retards est de 6 s sans dégradation, puis 61 et 66 s avec dégradation. La latence réelle de bout en bout de V7.5 reste à mesurer. La couverture restaurée n’implique donc pas une détection assez rapide.

### Décision suivante

Tester sur de **nouvelles charges**, avant toute promotion : une notification initiale par incident, puis un rappel conditionné à une aggravation mesurable ou à une échéance d’escalade ; séparer les préalertes sous visibilité partielle des notifications confirmées. Conserver un rôle de suivi pour chaque épisode ouvert, mesurer les incidents manqués et le coût sur le même dénominateur. Comparer la généralisation sur des perturbations non vues et vérifier la latence sur un service instrumenté en observation. Ne pas retirer rétroactivement les répétitions du présent score.

Le même résultat a été relu après vérification du sceau `3b4e26ee56255427c80fd519a63b1871311bf16314f9e0bd66581ae4eaa2b6bd`. Un contrôle distinct a réconcilié les 6 400 couples charge/état de collecte, les dénominateurs, les émissions, les expositions et les bornes d’avance. SHA-256 du [rapport agrégé](evidence/v75-reliability01.json) : `a602b3559bc8c66f5ea2c8c7c1390d331f2df1defea1961286da2acd123a06b6`.

## Ce qui change pour l’opérateur

La voie V7.5 est consultative. Elle lit les mesures déjà admises et projetées, sans écrire dans le magasin de la plateforme, émettre de page, modifier un incident ou demander une réserve. L’interface de commande V7 conserve sa propre politique. Une sortie du modèle V7.5 ne peut pas la remplacer.

| État | Signification | Décision opérateur |
|---|---|---|
| `healthy` | Mesures suffisantes sous les seuils | Continuer la surveillance |
| `anomalous` | Écart inhabituel ou dégradation non confirmée | Examiner la tendance et les dépendances |
| `at_risk` | Franchissement persistant pour les 5 à 10 minutes à venir | Examiner le risque annoncé et l’âge des indices |
| `critical` | Condition de service soutenue sur les observations disponibles | Vérifier l’impact client et le niveau de visibilité associé |
| `degraded_visibility` | Couverture partielle mais encore exploitable | Vérifier l’émetteur et le transport ; les estimations sont provisoires |
| `unknown` | Signal trop ancien, absent, en préchauffage ou volume insuffisant | Restaurer les mesures ; ne conclure ni à un incident ni à un rétablissement |

L’état de détection et la visibilité sont distincts. Un incident peut être détecté avec une visibilité partielle. Une fenêtre inconnue interrompt une série de confirmation ou de rétablissement. Le seuil normal de couverture est de 90 % ; la voie de secours exige au moins 60 % d’intervalles et une dernière observation âgée de dix secondes au maximum. Un trou complet suspend la décision. Un message retardé ou dupliqué ne crée pas un second échantillon.

Les échecs et la latence de commande sont mesurés sur 60 secondes. Le chemin normal requiert 50 observations ; le chemin partiel en exige au moins 30 et un volume estimé à fenêtre complète d’au moins 50. Pour les retards de traitement, l’échéance reste de 120 s. Dans la file FIFO à un seul consommateur, la tâche la plus ancienne encore en attente permet d’identifier des arrivées postérieures qui attendent aussi. Les fins reçues avec un délai supérieur à 120 s fournissent une autre preuve. Un acquittement manquant ne suffit pas à prouver le retard. **Cette hypothèse doit être réévaluée si plusieurs consommateurs peuvent terminer les tâches dans un ordre différent.**

## Protocole et modèle

Les dix profils du laboratoire sont conservés, avec des graines indépendantes à partir de 1 100 000, une variation supplémentaire de ±10 % de l’intensité et de la durée de perturbation et deux régimes de demande. L’apprentissage, la calibration et la sélection comportent chacun des profils réguliers et alternés. Une charge et sa copie dégradée restent dans la même partition. L’observateur étiquette les épisodes à partir des tentatives et échéances, sans consulter les scores. Le modèle ne reçoit ni le scénario, ni la graine, ni le calendrier de perturbation.

La comparaison oppose le boosting V7 sélectionné (marge 0,9830213919157434 sur deux décisions consécutives) au candidat V7.5. Il s’agit du modèle V7 **diagnostique** : le mode automatique de V7 reste désactivé. Les deux méthodes rencontrent les mêmes charges et les mêmes perturbations de collecte. Les décisions sont comparées au prochain début hors épisode avec 300 à 600 s d’avance **à la publication** et un délai minimal de 300 s entre alertes. Le délai de publication simulé de 1 s n’est pas une mesure de performance réelle.

Les nouvelles entrées décrivent la vitesse et l’accélération de la file, les changements de demande et de temps de séjour, le temps d’écoulement, le délai restant, l’écart à la médiane et les taux sur 60, 300 et 900 secondes. Les valeurs manquantes sont indiquées séparément. Les intervalles du 1er au 99e centile d’apprentissage signalent des observations atypiques ; ce sont des indices à examiner, pas une preuve de dérive durable ni un ordre de réentraînement.

Le choix a été verrouillé après **240 charges d’apprentissage, 120 de calibration et 160 de sélection**. La calibration disposait de 36 charges positives distinctes. Le candidat retenu exige deux estimations consécutives d’au moins 0,8. Sur la sélection uniquement : 48/48 retards anticipés et une émission non utile sans perte ; 40/48 et une émission non utile avec perturbations. Ces chiffres ne sont pas les résultats de test.

## Reproduction (Windows CMD)

Dans un environnement Python 3.13 installé via `requirements.txt`, à la racine du dépôt complet. Les dossiers de travail ne sont pas dans Git. Pour recréer la référence V7 si elle est absente, exécuter d’abord les deux premières commandes. Aucun broker, compte externe ni GPU n’est nécessaire à l’étude virtuelle.

```cmd
python -m lab7.workloads freeze --study pilot02
python -m lab7.selection freeze --study pilot02
python -m lab75.protocol freeze --study reliability01
python -m lab75.fit freeze --study reliability01
python -m lab75.evaluate run --study reliability01
python -m pytest -q tests/v75
```

Les trois étapes V7.5 produisent des dossiers scellés dans `artifacts/v75/reliability01/`. `protocol/report.json` décrit les charges, `fit/report.json` les seuils, les essais et les bandes de référence, `evaluation/report.json` les résultats agrégés et `evaluation/paired.jsonl` les comptes par charge. Relancer une commande sur la même version vérifie les empreintes avant réutilisation. Choisir un autre identifiant d’étude pour une modification. Utiliser uniquement les modèles sérialisés produits localement par une source de confiance.

Pour lire la projection locale pendant que `python -m lab7.stack up` tourne dans un autre terminal :

```cmd
python -m ops75.shadow inspect --study reliability01
python -m ops75.shadow inspect --study reliability01 --samples 12
```

La commande renvoie du JSON sans messages bruts ni identifiants de clients. Elle observe au plus 720 pas de cinq secondes. Chaque vecteur utilise 15 minutes de mesures ; la lecture de 30 minutes permet de reconstruire la persistance et le délai entre alertes. L’âge des mesures, le niveau de couverture et la raison d’abstention sont affichés. Après dix secondes, la prévision de la minute n’est plus présentée comme nouvelle. Le profil par défaut est `artifacts/v7/state`. Utiliser le même `OPS7_HOME` que la pile. Une base absente ou périmée doit donner `unknown`.

Les mesures de la réplique utilisent des intervalles alignés. La projection réelle est regroupée à la première échéance disponible, avec les retards d’ingestion et les variations d’horloge du service. La parité sur un flux de test aligné ne garantit pas la même distribution en exploitation. Une validation temporelle indépendante reste nécessaire avant toute utilisation décisionnelle.

## Vérification sur la projection conservée de la boutique

La lecture rétrospective de `pilot02` à dix secondes après chacune des deux confirmations du témoin retrouve l’état `confirmed` pour la bonne famille : 67 tentatives pour l’épisode d’erreurs et 59 réponses réussies pour celui de latence. Le nombre de lignes de la projection est resté inchangé. Sur le profil arrêté, la commande s’abstient et renvoie `unknown`. La tâche en attente la plus ancienne n’a atteint que 90,45 s pendant le pilote : il n’existe aucun épisode réel de retard de traitement à créditer. Les deux instants ont été choisis après observation pour contrôler l’intégration ; ils ne constituent ni un test de rappel ni une mesure du délai d’alerte V7.5.
