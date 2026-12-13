# Surveillance Big Data et alerte précoce à partir des logs

Rapport de projet de fin d’année · Décembre 2026

Établissement : EMSI Maarif & Roudani  
Auteurs : Hamza Lakehayli et Omar Bentayeb  
Filière et année universitaire : 5e Année IAD G5 · 2026–2027  
Encadrant : Ayoub Esswidi  
Organisme d’accueil : [à compléter, si applicable]

## Dédicaces et remerciements

À nos proches, pour leur soutien tout au long de ce projet.

Nous remercions les personnes qui nous ont accompagnés dans la réalisation de ce travail, ainsi que l’équipe pédagogique pour les connaissances mobilisées en ingénierie des données, en apprentissage automatique et en développement logiciel.

## Résumé

Ce projet étudie dans quelles conditions des journaux techniques permettent d’anticiper un épisode d’alerte. Le prototype rejoue les logs publics de Blue Gene/L (BGL) ou des scénarios synthétiques via Kafka. Le tableau de bord sépare les événements observés, les épisodes de référence et les scores recalculés pendant le rejeu.

Sur le test BGL du protocole V3, la règle de sévérité a anticipé 23 des 78 épisodes couverts avec au moins une minute d’avance, contre 3 pour la régression logistique. Spark et Delta Lake sur MinIO ont reproduit les 35 logs et les 773 décisions du clip de référence sans écart. Une charge distincte de 100 000 logs a été réconciliée en Bronze et en Silver.

L’expérience V5 porte sur une autre cible : le blocage d’un processus de traitement dans un simulateur de file d’attente. Sur 960 exécutions, aucun seuil évalué sur le lot de sélection n’a respecté le budget de notifications non utiles. Le système reste donc en mode observation pour cette cible.

La réplication V6 confirme l’avantage de la règle sur d’autres emplacements BGL. Dans le simulateur, le détecteur retenu dépasse le budget sur les charges à double pic. Les cinq stratégies comparées sur 480 charges appariées respectent le refus d’intervention. L’efficacité préventive reste à établir.

**Mots-clés :** observabilité, journaux techniques, Kafka, Spark, Delta Lake, alerte précoce.

## Abstract

This project studies when system logs can provide useful advance warning of an alert episode. The prototype replays Blue Gene/L (BGL) or synthetic logs through Kafka and computes scores from consumed events. The dashboard separates observations, reference episodes and forecasts.

In the BGL V3 evaluation, the severity rule anticipated 23 of 78 covered episodes with at least one minute of lead time, compared with 3 for logistic regression. Spark and Delta Lake on MinIO reproduced all 35 logs and 773 decisions of the reference clip and reconciled a separate 100,000-log ingestion workload.

The V5 experiment uses a distinct target: a stalled worker in a queue simulator. None of the thresholds assessed during policy selection met the notification budget, so the system remains in observation-only mode for this target.

The V6 replication confirms the rule’s advantage at other BGL locations. In the simulator, the selected detector exceeded the notification budget on double-burst workloads. All five strategies respected the intervention gate across 480 paired workloads. Preventive efficacy remains untested.

**Keywords:** observability, system logs, Kafka, Spark, Delta Lake, early warning.

## Liste des abréviations

| Abréviation | Signification |
| --- | --- |
| AP | Précision moyenne (*Average Precision*) |
| API | Interface de programmation applicative |
| BGL | Blue Gene/L |
| FIFO | Premier entré, premier sorti (*First In, First Out*) |
| IC | Intervalle de confiance |
| KPI | Indicateur clé de performance |
| LLM | Grand modèle de langage |
| P50 / P95 | 50e et 95e centiles |
| PFA | Projet de fin d’année |
| UTC | Temps universel coordonné |

## Liste des figures

1. Planning prévisionnel en semaines relatives.
2. Architecture actuelle de la plateforme BGL.
3. Calcul des scores et circuit Qwen.
4. Chaîne analytique Spark et Delta Lake sur MinIO.
5. Cas d’utilisation du prototype.
6. Séquence du rejeu en mode complet.
7. Diagramme des classes principales.
8. Interface du mode « Surveiller BGL ».
9. Interface du rejeu sur la source synthétique.
10. Décision et mesure indépendante dans le laboratoire FIFO.
11. Refus d’intervention à la minute 28 de la paire défavorable.

## Liste des tableaux

1. Planning prévisionnel, avancement et écarts.
2. Exigences fonctionnelles et preuves de recette.
3. Exigences non fonctionnelles et conditions de vérification.
4. Contrats de données et séparation des responsabilités.
5. Comparaison des modèles sur les épisodes couverts.
6. Fiches de validation.
7. Résultats de la comparaison Qwen sur CPU.
8. Résultats des seuils diagnostiques V5.
9. Comparaisons V6 sur emplacements et charges indépendants.

## Table des matières

- Introduction générale
- Chapitre I — Contexte et cadrage du projet
- Chapitre II — Analyse et spécification des besoins
- Chapitre III — Conception et modélisation
- Chapitre IV — Réalisation, implémentation et résultats
- Conclusion et perspectives
- Annexes et références

## Introduction générale

Les applications et les infrastructures produisent des journaux en continu. Dans un environnement universitaire comme industriel, leur volume complique la reconstitution d’une séquence d’erreurs et le suivi des signaux faibles. Un tableau de bord peut signaler une erreur dès sa réception. Pour juger une alerte précoce, il faut en plus savoir quelles données étaient disponibles au moment du calcul et à quel instant l’épisode a commencé.

**Problématique.** Comment collecter et exploiter des logs en flux, puis déterminer si une prévision fournit une avance utile par rapport à une règle simple, sans multiplier les notifications inutiles ?

Le projet poursuit trois objectifs : construire un rejeu traçable, comparer des méthodes de prévision sur un protocole commun et rendre leurs résultats lisibles pour l’opérateur. L’expérience BGL évalue des épisodes annotés. Une expérience distincte utilise un processus simulé dont le blocage peut être confirmé directement à partir de sa file d’attente.

Le premier chapitre délimite le sujet et présente son avancement. Le deuxième décrit les besoins et les données. Le troisième explique la conception. Le quatrième présente la réalisation et son évaluation.

## Chapitre I — Contexte et cadrage du projet

### I.1 Cadre académique et organisme d’accueil

Le projet mobilise trois axes : l’ingénierie Big Data, l’analyse prédictive et la réalisation d’une application de surveillance. La présentation de l’organisme d’accueil — historique, missions et organigramme — reste à compléter à partir des informations de l’établissement.

### I.2 Problématique, objectifs et périmètre

La collecte doit préserver l’ordre des événements et permettre de reproduire les scores. La prévision doit respecter la chronologie du rejeu : un événement postérieur au calcul ne peut pas servir d’entrée. La comparaison associe donc chaque sortie à un instant de décision, un emplacement et un horizon.

Le prototype couvre l’ingestion, l’analyse et la restitution d’alertes. Les annotations BGL ne constituent pas des preuves de crash. L’expérience V5 porte sur un blocage simulé et ne mesure ni un arrêt de processus réel ni l’effet d’une intervention.

### I.3 Gestion du projet

Le diagramme de Gantt présente les semaines prévisionnelles relatives. Le tableau 1 rapproche ces jalons des livraisons vérifiées. Les dates effectives du projet ne sont pas documentées.

Tableau 1 — Planning prévisionnel, avancement et écarts

| Jalon | Travail prévu | Réalisation vérifiée |
| --- | --- | --- |
| J1 | Préparer les logs publics et comparer les premiers modèles | Réalisé : logs et annotations séparés ; évaluations V1 et V3 distinctes. |
| J2 | Rejouer dans Kafka et présenter les résultats | Tableau de bord, comparaison des modèles et analyse Qwen asynchrone. Un mode de surveillance par la règle a ensuite été ajouté. |
| J3 | Instrumenter une source applicative | Réalisé : émetteur de logs et références distinctes pour quatre scénarios. |
| J4 | Déployer la chaîne analytique et valider sa reprise | Chaîne parallèle sur MinIO ; parité, reprise et charge vérifiées. |
| J5 | Prolongement après le socle BGL | Protocole V5 et 960 exécutions simulées. Aucun seuil ne respecte le budget de notifications. |

![Figure 1 — Planning prévisionnel en semaines relatives](diagrams/mermaid/bgl-gantt.png)

### I.4 Analyse des écarts et faisabilité

Le premier écart concerne l’application surveillée. Un traitement documentaire aurait exigé de valider à la fois un moteur métier, ses défaillances et la chaîne d’observation. Un émetteur dédié a permis de contrôler les scénarios, le rythme et les références. En contrepartie, les résultats synthétiques ne peuvent pas être transposés directement à un système de production.

Le deuxième écart concerne la planification de Qwen. La première politique ne gardait que la fenêtre la plus récente en attente. Elle permettait un suivi sans accumulation, mais ne répondait pas à l’objectif d’examiner tout l’extrait. La file actuelle privilégie la couverture : elle traite les fenêtres dans l’ordre, y compris après Kafka. Cette modification améliore la complétude de l’analyse et peut allonger la durée totale du mode complet. L’interface affiche donc deux progressions distinctes.

Enfin, le prototype a d’abord privilégié une référence locale reproductible avec SQLite. La validation de Spark/Delta est un jalon à part entière : la migration commence par la comparaison des sorties, puis vérifie le redémarrage et la charge. Elle ne peut pas être déclarée réussie sur la base d’un simple démarrage des services. Le tableau 1 rend compte des livraisons observées ; les dates réelles ne sont pas déduites du planning prévisionnel.

## Chapitre II — Analyse et spécification des besoins

### II.1 Analyse de l’existant et besoins

La lecture manuelle des journaux et le filtrage par niveau sont utiles pour identifier un événement déjà survenu. Ils donnent peu d’indications sur ce qui devait être observable avant un incident ou sur la fréquence des fausses alertes. La règle explicite sert donc de référence de coût faible et de résultat interprétable avant d’évaluer des modèles plus complexes.

L’opérateur doit pouvoir lancer et arrêter un rejeu, distinguer les niveaux des logs des alertes de référence et connaître la progression des analyses. L’ingénieur de données doit pouvoir réconcilier les volumes et rattacher les résultats à leur source, à un identifiant de run et à des paramètres versionnés. L’évaluateur doit pouvoir reproduire les résultats sans exposer aux modèles les observations futures ni les annotations de référence.

Le clip court vérifie la logique et sert de support à la démonstration. La reprise Spark et les performances de l’ingestion sont évaluées séparément. Le tableau de bord doit rester utilisable lorsque Qwen est lent ou indisponible.

### II.2 Exigences fonctionnelles et non fonctionnelles

#### II.2.1 Exigences fonctionnelles

Tableau 2 — Exigences fonctionnelles et preuves de recette

| Référence | Fonction | Preuve ou condition de recette |
| --- | --- | --- |
| PF-01, PF-04 | Rejouer et calculer sans accès au futur | Comparer les lignes consommées à la source et les décisions aux fenêtres admissibles. |
| PF-02 | Générer une charge de logs contrôlée | Deux générations de même graine produisent les mêmes événements ; une exécution synthétique consomme 30 logs via Kafka. |
| PF-03, PF-08 | Évaluer sur une vérité terrain séparée | Les annotations expliquent le résultat final mais leur modification ne change pas les scores. |
| PF-05, PF-06 | Suivre la règle, les modèles et Qwen | Vérifier les choix de mode, le rafraîchissement, l’arrêt et la distinction valide/rejeté/tardif. |
| PF-07 | Alimenter la chaîne analytique Spark/Delta | Parité vérifiée sur le clip de référence ; 35 logs et 773 décisions, sans écart. |

#### II.2.2 Exigences non fonctionnelles

Tableau 3 — Exigences non fonctionnelles et conditions de vérification

| Propriété | Critère vérifiable | Limite actuelle |
| --- | --- | --- |
| Reproductibilité | Retrouver le corpus, le scénario, les versions et les seuils de l’évaluation. | Recalcul possible à partir des artefacts du projet. |
| Disponibilité | Un rejet ou une attente Qwen laisse progresser les modèles classiques. | Vérifié sur la démonstration locale ; ce n’est pas un engagement de disponibilité. |
| Intégrité et reprise | Réconcilier identifiants, offsets et sorties après redémarrage Spark. | Le second traitement retrouve le checkpoint et préserve les deux offsets et les valeurs binaires, sans doublon. |
| Performance | Mesurer P50/P95, débit, retard, RAM et stockage sur un environnement identifié. | Charge finie de 100 000 logs mesurée pour Bronze et Silver ; latences CPU mesurées pour Qwen. |
| Confidentialité et ergonomie | Pas d’annotation dans le prompt ; état lisible sans dépendre de la couleur. | Périmètre de données publiques et synthétiques ; pas de déploiement public. |

### II.3 Données et protocole BGL

Le corpus Loghub BGL compte 4 747 963 lignes. La cohorte retenue couvre environ 5 % des emplacements : 185 309 lignes d’entraînement, 32 283 de validation et 24 150 de test. Les lots suivent l’ordre chronologique ; les fenêtres et horizons qui chevauchent leurs frontières sont exclus.

Pour chaque emplacement, des annotations espacées d’au plus cinq minutes forment un épisode. La première en marque le début. Le niveau FATAL d’un log ne suffit pas à déclarer un épisode. Les annotations ne sont utilisées que pour l’apprentissage et l’évaluation.

Chaque minute, les modèles utilisent les logs des 30 minutes précédentes pour chercher un début d’épisode dans les dix minutes suivantes. Les seuils sont fixés sur le lot de validation. En V3, une alerte utile précède l’épisode d’au moins 60 secondes et de moins de dix minutes. Chaque épisode compte une fois ; il est dit couvert si au moins une décision était possible dans ce délai.

## Chapitre III — Conception et modélisation

### III.1 Architecture et outils de modélisation

Les schémas d’architecture décrivent la circulation des données et la séparation des références. La modélisation distingue les cas d’utilisation, les échanges pendant le rejeu et les classes du service. Ces figures sont produites avec Mermaid à partir de sources textuelles éditables.

![Figure 2 — Architecture actuelle de la plateforme BGL](diagrams/mermaid/bgl-architecture.png)

Le parseur écrit séparément événements et annotations dans SQLite. Le producteur du rejeu publie des logs et des ticks minute dans un topic Kafka dédié au run. Le consommateur reçoit les événements dans l’ordre du scénario, maintient les fenêtres et calcule les scores avec les artefacts gelés. Les résultats du benchmark sont servis séparément : ils ne remplacent jamais les scores recalculés pendant le rejeu. Un observateur révèle les épisodes annotés lorsque le temps du rejeu atteint leur début. FastAPI publie l’état et les résultats consultés par le navigateur.

![Figure 3 — Calcul des scores et circuit Qwen](diagrams/mermaid/bgl-scoring.png)

### III.2 Chaîne analytique : Spark et Delta Lake

L’émetteur synthétique et le lecteur de BGL alimentent Kafka. Spark Structured Streaming consomme le flux pour Bronze ; Silver et Gold matérialisent un run terminé. Spark calcule les variables Gold. Le scoring gelé est recalculé en Python à partir de Silver, puis importé dans une table Gold distincte. Delta Lake sur MinIO est la base analytique de ce chemin ; SQLite reste la référence et la source par défaut du bouton BGL. Le traitement comprend trois niveaux :

- Bronze : enveloppe reçue, payload, topic, partition, offset et instant d’ingestion.
- Silver : événements typés et dédupliqués, quarantaine motivée pour les entrées invalides ; annotations stockées à part.
- Gold : volumes, statistiques par emplacement et par fenêtre, scores ou résultats d’évaluation, selon la table.

![Figure 4 — Chaîne analytique Spark et Delta Lake sur MinIO](diagrams/mermaid/bgl-lakehouse.png)

Le temps événementiel est distinct de l’ingestion. Bronze conserve les offsets et porte un checkpoint par requête. Les clés et volumes sont comparés à la source au lieu d’inférer une garantie d’intégrité de la configuration seule. Sur le clip BGL, les 10 396 enveloppes Kafka comprennent 35 logs ; Silver les a conservées sans quarantaine. L’export Silver peut alimenter un nouveau rejeu Kafka sans lire la table SQLite d’événements. Cette preuve ne mesure pas le régime continu de Gold.

### III.3 Application légère d’émission de logs

L’émetteur applicatif produit des événements JSON à partir d’une origine et d’une graine fixes. Il propose une exécution saine, un pic bénin et deux dégradations, avec ou sans incident. Les références sont produites à part et seules les enveloppes de logs et de contrôle sont envoyées au producteur Kafka. Cette source sert à contrôler l’intégration ; les scores BGL appliqués à ces logs ne valident pas une prévision d’incident sur la nouvelle application.

### III.4 Cas d’utilisation, séquence et classes

#### III.4.1 Cas d’utilisation

L’opérateur choisit un mode, lance ou arrête le rejeu et consulte les logs, scores et références. L’ingénieur prépare le scénario. L’évaluateur reproduit la comparaison.

![Figure 5 — Cas d’utilisation du prototype](diagrams/mermaid/bgl-use-cases.png)

#### III.4.2 Séquence du rejeu en mode complet

![Figure 6 — Séquence du rejeu en mode complet](diagrams/mermaid/bgl-sequence.png)

Le navigateur demande le démarrage à FastAPI. Le producteur envoie les logs et ticks à Kafka ; le consommateur calcule les scores et alimente la file Qwen en mode complet. Le navigateur interroge l’API pendant l’exécution. Qwen poursuit les fenêtres restantes après la fin du rejeu Kafka.

#### III.4.3 Classes principales

![Figure 7 — Diagramme des classes principales](diagrams/mermaid/bgl-classes.png)

`RunService` coordonne le run et `RunRecord` porte son état. `RuleScorer` calcule la règle ; `LiveScorer` ajoute les autres modèles. `QwenWorker` traite les fenêtres du mode complet et délègue l’analyse à `LocalQwen`.

### III.5 Contrats de données et cycle de vie

Tableau 4 — Contrats de données et séparation des responsabilités

| Objet | Identité et temps | Usage |
| --- | --- | --- |
| Log | Run, identifiant de ligne, emplacement et instant source | Affichage et construction de la fenêtre causale. |
| Décision classique | Run, emplacement, tick et variante | Score, seuil et comparaison entre versions. Un tick peut concerner plusieurs lignes. |
| Épisode BGL | Emplacement, début et fin annotés | Observation et évaluation ; exclu des entrées du modèle. |
| Résultat Qwen | Run et tick, durée d’inférence et horloge de publication | Réponse, citations et indication du retard. |
| Provenance analytique cible | Run, topic, partition, offset et instant d’ingestion | Réconciliation Bronze/Silver et vérification d’une reprise. |

Le run doit pouvoir être suivi indépendamment de l’onglet qui l’a lancé. Le navigateur relit l’état connu du serveur après actualisation ; cette récupération ne doit pas être confondue avec une reprise après redémarrage du serveur. De même, la fin de la consommation Kafka ne signifie pas que le modèle Qwen a terminé. Le service continue à exposer la file jusqu’à sa vidange ou son annulation.

## Chapitre IV — Réalisation, implémentation et résultats

### IV.1 Environnement et technologies

Le prototype a été développé sous Windows. Le rejeu utilise Python 3.13, Kafka dans Docker Compose et SQLite. FastAPI sert une interface HTML, CSS et JavaScript.

Le conteneur analytique utilise Python 3.11, Spark 3.5.6, Hadoop 3.3.4 et Delta Lake 3.3.2. Les tables sont stockées sur MinIO. Les modèles classiques utilisent scikit-learn ; l’encodeur de texte est MiniLM. Qwen s’exécute dans Ollama local. MLflow possède sa propre base SQLite et peut être arrêté sans interrompre le rejeu.

### IV.2 Modèles et interface

La règle de référence compte cinq niveaux de sévérité dans les 30 dernières minutes. La forêt numérique V1 combine neuf statistiques de structure et de cadence. La forêt hybride ajoute une moyenne des vecteurs encodés par MiniLM. Les deux forêts utilisent la même sélection de 119 124 fenêtres d’entraînement.

La régression logistique V3 ajoute six compteurs sur les cinq dernières minutes aux neuf variables de base. Son entraînement utilise 2 751 557 décisions admissibles. Les scores BGL compris entre zéro et un restent des indices, sans calibration en probabilité.

Qwen3.5:4B s’exécute via Ollama dans un graphe LangGraph, avec LangChain pour l’intégration du modèle. Un premier agent classe les indices ; un second propose une alerte, une absence d’alerte ou une abstention. La validation contrôle les citations et distingue les rejets des erreurs techniques. Le résultat reste consultatif.

#### IV.2.1 Tableau de bord et modes de rejeu

L’interface locale s’ouvre sur le tableau de bord ; elle ne comporte pas d’écran d’authentification. La commande **Surveiller BGL** exécute uniquement la règle, depuis SQLite ou l’export Silver. Elle ne charge ni les forêts, ni MiniLM, ni Qwen. Les deux modes de comparaison ajoutent les modèles ; le mode complet ajoute la file Qwen.

![Figure 8 — Interface du mode « Surveiller BGL » après consommation des 35 logs](../artifacts/demo/dashboard-surveillance-bgl.png)

L’interface affiche les lignes traitées, les avertissements des logs, les erreurs et les épisodes de référence. Les vues détaillées présentent les scores et leurs seuils. Lorsqu’une source synthétique est sélectionnée, les incidents simulés sont identifiés comme tels.

Le bilan opérationnel distingue une alerte anticipée (60 à 599 secondes d’avance), une alerte imminente (1 à 59 secondes) et une détection tardive (au début de l’épisode ou après). Il déduplique les épisodes par modèle et pour le total. L’avance de Qwen est calculée à partir de l’instant où la décision devient disponible sur l’horloge du rejeu. Un horizon interrompu reste non résolu. Ce bilan ne change pas le calcul des benchmarks historiques.

![Figure 9 — Interface du rejeu sur la source synthétique](../artifacts/demo/dashboard-platform.png)

### IV.3 Résultats obtenus et discussion

Tableau 5 — Comparaison des modèles sur les épisodes couverts

| Comparaison | Règle | Forêt numérique | Forêt hybride | Régression V3 |
| --- | --- | --- | --- | --- |
| V1, épisodes couverts anticipés | 23/155 | 10/155 | 5/155 | Non évaluée dans V1 |
| V3, épisodes couverts anticipés avec ≥60 s d’avance | 23/78 | Non évaluée dans V3 | Non évaluée dans V3 | 3/78 |

Le test V1 porte sur 379 243 fenêtres et 1 592 épisodes annotés. Le protocole V3 retient 379 241 décisions et 78 épisodes couverts selon son critère d’avance. Les deux dénominateurs ne sont donc pas comparables directement.

La règle est conservée avec un délai de cinq minutes entre deux émissions. Passer ce délai à quinze minutes réduit les émissions rétrospectives de 1 370 à 477, mais diminue aussi les avertissements utiles de 23 à 16.

Les modes vérifiés ont consommé les 35 lignes de référence et calculé 773 décisions. L’extrait contient douze lignes FATAL et neuf épisodes annotés. Avec Kafka réel et une inférence contrôlée, les 35 lignes ont atteint les 33 fenêtres de la file Qwen. Ce contrôle vérifie la livraison de l’ensemble du clip, indépendamment de la qualité des réponses.

Sur le benchmark Qwen effectué sur CPU, 14 des 56 réponses ont passé la validation des preuves. Les panneaux de location-journées complètes ne contenaient pas d’épisode couvert permettant d’y estimer le rappel. Une réponse validée a été obtenue en 42,5 secondes sur un rejeu plus lent ; cela vérifie la possibilité d’une réponse à temps dans cette configuration, sans établir la qualité prédictive. Le passage à un RTX 4060 pourra faire l’objet d’une mesure reproductible sur les mêmes cas ; aucune mesure GPU n’est disponible à ce stade.

### IV.4 Fiches de validation et preuves

Chaque fiche distingue ce qui a été observé du résultat attendu. Une capture d’écran documente l’interface ; les traces d’exécution et sorties de données portent la preuve technique lorsqu’il faut vérifier l’ordre, les effectifs ou l’égalité des scores.

Tableau 6 — Fiches de validation du prototype

| Fiche | Procédure et critère | Résultat et pièce à consulter |
| --- | --- | --- |
| V-01 — Rejeu Kafka | Comparer les compteurs, les fenêtres et les scores sur le même clip. | 35 lignes et 773 décisions ; parité du mode surveillance avec la règle de référence. |
| V-02 — Couverture de la file | Retarder l’inférence, laisser Kafka finir puis vérifier chaque identifiant dans les fenêtres remises au worker. | Observé : 35 lignes dans 33 fenêtres, avec Kafka réel et inférence contrôlée. Tests complémentaires : test_qwen_worker.py et test_api.py. |
| V-03 — Rejet de preuves | Faire référencer une ligne absente ou non classée ; vérifier qu’aucune alerte valide n’est publiée. | Contrat couvert par les tests Qwen ; les rejets de l’essai CPU sont comptés séparément. |
| V-04 — Parité Spark/Delta | Consommer l’extrait figé, comparer les clés et horodatages, reconstruire les fenêtres et comparer les scores. | Observé sur MinIO : 35 logs, 773 décisions, zéro écart ; rejeu depuis l’export avec lecteur SQLite désactivé. |
| V-05 — Reprise et charge | Relancer après un commit en réutilisant le checkpoint, puis augmenter la charge sur un nouveau topic. | Reprise vérifiée entre deux commits ; charge de 100 000 logs réconciliée. Les mesures sont consignées dans le dossier de vérification. |
| V-06 — Expérience worker | Comparer le calcul par lot et en rejeu et évaluer la politique sur le test scellé. | Concordance sur les 108 exécutions du test principal ; verdict d’observation seule. |

#### IV.4.1 Essai de charge de la chaîne analytique

Sur un topic dédié, Kafka a acquitté 100 034 enveloppes, dont 100 000 logs. Bronze et Silver ont réconcilié ces volumes sans retard en offsets ni mise en quarantaine.

La publication a pris 16,76 s. L’ingestion Bronze a pris 157,31 s, soit environ 636 logs/s, et la matérialisation Silver 34,76 s. La mesure utilise une partition Kafka, des micro-lots d’au plus 25 000 offsets, deux fils Spark locaux et un tas pilote de 2 Gio. Le pic de mémoire du conteneur est de 2,34 Gio. Les objets Bronze, Silver et quarantaine occupent au total 6,13 Mio sur MinIO.

Entre l’horodatage Kafka et celui de l’ingestion Spark, le délai médian est de 174,84 s, et le P95 de 189,94 s, attente de démarrage comprise. Ces valeurs ne mesurent ni le temps jusqu’au commit Delta ni le débit soutenu en production. Les durées Bronze et Silver excluent les contrôles de réconciliation intermédiaires.

### IV.5 Analyse de l’écart entre qualité et disponibilité du signal

Le rappel conditionnel décrit le comportement du modèle lorsque des logs permettent réellement une décision. Il ne répond pas à la question « combien d’alertes du système sont anticipées ? ». Sur le protocole V3, seuls 78 épisodes sur 1 592 sont couverts avec l’avance exigée, soit environ 4,9 %. Les 23 épisodes anticipés par la règle représentent 29,5 % des épisodes couverts mais environ 1,4 % de l’ensemble des épisodes. Un modèle plus élaboré ne peut pas, à lui seul, compenser l’absence d’observations avant le début d’un épisode.

Les notifications répétées introduisent une difficulté distincte. À score élevé et données stables, la règle peut émettre plusieurs demandes fondées sur les mêmes lignes après expiration de son délai de refroidissement. Une règle plus stricte visant à éliminer ces répétitions peut également supprimer un vrai avertissement. C’est pourquoi le projet sépare l’agrégation visuelle, qui améliore la lecture, d’un changement de politique, qui doit être évalué avant adoption.

Les résultats Qwen montrent enfin la différence entre une sortie structurée et une décision exploitable. Une réponse lisible peut être rejetée si elle cite un identifiant absent ou non classé. À l’inverse, réussir la validation des citations ne garantit ni que la justification est correcte ni que l’alerte a assez d’avance.

Tableau 7 — Réponses Qwen validées et latences mesurées sur CPU

| Sous-ensemble | Validées / tentatives | Latence médiane / P95 |
| --- | --- | --- |
| Validation, journées complètes | 9 / 16 | 42,7 / 104,3 s |
| Test rétrospectif, journées complètes | 1 / 16 | 58,0 / 94,2 s |
| Validation, cas et témoins | 1 / 12 | 49,3 / 62,3 s |
| Test rétrospectif, cas et témoins | 3 / 12 | 54,3 / 84,2 s |

Aucun témoin du sous-ensemble cas/témoins n’a reçu une réponse valide. Par conséquent, l’absence de fausse alerte enregistrée sur ces témoins ne permet pas de conclure à une bonne spécificité.

Une expérience distincte a comparé deux schémas de citation sur quatre fenêtres appariées de validation. Le schéma d’origine a donné une réponse valide sur quatre ; les trois autres citaient un identifiant inconnu. Le schéma candidat, limité aux identifiants fournis puis classés, a donné quatre réponses valides sur quatre.

Les latences médiane/P95 sont passées de 94,85/130,03 s à 71,81/89,30 s dans cet essai. Un autre traitement partageait les ressources, ce qui empêche d’attribuer cet écart au changement de schéma. L’effectif ne permet pas de conclure à une meilleure prévision. Le benchmark figé à 14/56 reste la référence historique.

### IV.6 Expérience V5 : blocage d’un processus de traitement

Dans cette expérience, un processus traite des tâches dans une file FIFO. L’observateur lit l’état de la file et les acquittements indépendamment des logs transmis aux modèles. Un blocage est confirmé après 120 s sans tâche achevée alors que la file reste non vide. L’avance est mesurée à partir du début de cet intervalle.

Les 960 exécutions simulées couvrent quatre familles de charge. Le protocole sépare l’entraînement, la calibration, la sélection et le test. La famille à deux rafales est réservée à la généralisation. La règle, la régression logistique et le boosting sont comparés sur un horizon de dix minutes, avec au moins deux minutes d’avance pour créditer une alerte utile.

Le test principal couvre 64 épisodes sur 64. La généralisation couvre 139 épisodes sur 139. Malgré cette couverture, aucun seuil n’a respecté sur le lot de sélection le budget d’une notification non utile pour 24 heures-worker. La meilleure fréquence sur ce lot, obtenue par la régression logistique, est de 1,93.

Tableau 8 — Résultats des seuils diagnostiques V5 sur les tests

| Méthode | Test : épisodes anticipés | Test : non utiles / 24 h | Généralisation : épisodes anticipés |
| --- | --- | --- | --- |
| Règle : solde et âge de la file | 17 / 64 | 17,04 | 24 / 139 |
| Régression logistique | 17 / 64 | 2,96 | 0 / 139 |
| Boosting | 5 / 64 | 6,96 | 0 / 139 |

Les seuils du tableau sont diagnostiques : ils ont été figés avant l’ouverture des tests et ne déclenchent aucune alerte dans la démonstration. La meilleure précision moyenne du boosting sur le test principal (0,479) ne se traduit pas par une meilleure anticipation utile. Le verdict est **observation seule**. Les probabilités calibrées décrivent uniquement le risque de blocage dans le corpus simulé ; elles ne sont pas appliquées à BGL.

### IV.7 Réplication et qualification des détecteurs V6

La couverture V5 compte une mesure disponible, même si un autre blocage est en cours. En exigeant une décision hors blocage visant précisément le prochain début, il reste 54 occasions sur 64 épisodes et 120 sur 139. De plus, les 108 exécutions du test principal partagent trois graines. La version V6 attribue une graine différente à chacune des 1 164 charges du protocole de détection.

Sur BGL, 533 des 623 épisodes de validation ne disposent d’aucun événement antérieur permettant une anticipation utile. Le nouveau modèle de boosting complète les quinze variables initiales par cinq mesures de récence, de fréquence et de diversité. Après sélection sur validation, il est évalué sur d’autres emplacements, aux mêmes dates. Les modèles utilisent uniquement les événements antérieurs à la décision.

Tableau 9 — Comparaisons V6 sur emplacements et charges indépendants

| Cible et méthode | Utiles / épisodes | Notifications | Non utiles / jour |
| --- | --- | --- | --- |
| BGL · règle | 24 / 1 435 | 1 254 | 0,206 |
| BGL · boosting enrichi | 7 / 1 435 | 7 263 | 1,215 |
| FIFO · logistique | 10 / 167 | 18 | 0,444 |
| FIFO · double pic | 9 / 72 | 17 | 1,067 |

Sur BGL, seules 80 occurrences sur 1 435 sont couvertes. Le rappel global du boosting enrichi est inférieur à celui de la règle : l’intervalle de confiance à 95 % de l’écart va de −1,73 à −0,65 point, par rééchantillonnage des emplacements. Le coût est rapporté au jour-emplacement sur BGL et à 24 heures de suivi d’un processus sur FIFO. Les deux cibles ne sont pas interchangeables.

Sur FIFO, la sélection utilise 360 charges pour apprendre, 180 pour calibrer et 216 pour fixer la politique. Sur 288 charges de test et 120 à double pic, la logistique anticipe respectivement 10 et 9 blocages. Avec pertes, retards et interruptions de télémétrie, ces nombres tombent à 4 et 3. Sur les doubles pics sans dégradation, huit émissions non utiles en 180 heures dépassent le plafond d’une par jour. Aucun seuil n’est réajusté après ce constat.

Lors d’un rejeu avec Ollama sur CPU, les 35 lignes ont alimenté 33 analyses Qwen. Dix sorties ont satisfait les contrôles de citation et 23 ont été rejetées pour identifiant inconnu. Les 33 réponses ont dépassé leur horizon sur l’horloge accélérée. Kafka a terminé en 288 s, la file en 2 123 s. Les huit avertissements valides sont arrivés trop tard ou sans correspondance. La couverture technique de la file ne garantit donc aucune avance utile.

Sur 24 autres fenêtres de validation, la décision directe à citations contraintes produit 24 réponses valides, contre 10 avec les deux rôles d’origine. Elle signale les six cas positifs à temps, mais aussi quatre des cinq témoins du panneau cas/témoins. Ce résultat exploratoire justifie une réplication indépendante avant toute modification du rejeu.

### IV.8 Laboratoire de prévention et décision de refus

L’agent déterministe peut proposer une réserve temporaire si une alerte autorisée accompagne une file non vide dont le solde sur cinq minutes est positif ou qui présente des reprises. Le contrôleur revérifie les mesures après 30 secondes. La réserve peut ajouter 12 unités de travail par seconde, sans déplacer ni supprimer les tâches. Deux démarrages au plus sont admis en 90 minutes, espacés d’au moins dix minutes. Qwen reste consultatif.

![Figure 10 — Décision et mesure indépendante dans le laboratoire FIFO](diagrams/mermaid/prevention-loop.png)

Les mêmes arrivées et capacités primaires alimentent cinq stratégies : témoin, observation, politique fixe, agent avec retour d’état et réaction à une absence de progression. Les 480 nouvelles charges sont disjointes des données de détection. L’observateur mesure les blocages, les délais de toutes les tâches, y compris celles encore en attente à la clôture, et la durée de réserve engagée. Une intervention après le début d’un blocage mais avant sa confirmation correspond à une atténuation.

Sans détecteur qualifié, les cinq stratégies conservent des trajectoires identiques. Parmi les 360 charges principales, 179 présentent au moins un blocage ; c’est le cas de 60 des 120 charges à double pic. Sur 251 437 tâches admises par stratégie, 141 restent en attente. Le 95e centile du temps de séjour restreint vaut respectivement 381 et 419 secondes. La réserve coûte zéro seconde. Le coût par blocage évité est indéfini.

### IV.9 Lecture d’une paire défavorable

À la minute 28, la marge diagnostique de 0,5964 dépasse le seuil de 0,5920. La file contient 25 tâches. L’échec de la qualification interdit de transformer ce franchissement en alerte autorisée. Le blocage débute à 1 885 s, est confirmé à 2 005 s et prend fin à 2 196 s. Les deux files terminent les 779 tâches après avoir subi le même blocage de 311 secondes.

![Figure 11 — Refus d’intervention à la minute 28 de la paire défavorable](../artifacts/v6/lab-refusal.png)

Deux tests distincts imposent une alerte à 960 s puis engagent la réserve de 990 à 1 290 s. Lorsque la capacité est disponible, la file traitée ne présente pas le blocage observé à 1 041 s chez le témoin. Lorsque la réserve est indisponible, le blocage persiste malgré 300 secondes engagées. Ces scénarios vérifient le mécanisme et son coût ; ils ne mesurent ni la qualité du détecteur ni l’efficacité d’une intervention sur un service réel.

Dans un essai consultatif distinct, Qwen répond en moins de 60 s aux huit instantanés sélectionnés. Aucun ne contient d’alerte du détecteur. Le modèle propose toujours l’observation, comme le contrôleur, mais avec un code motif incompatible. Les huit avis sont rejetés. Cet échantillon ne renseigne donc pas sur sa réaction à une alerte authentique.

## Conclusion et perspectives

Le projet relie l’ingestion de logs par Kafka, le calcul de scores et leur restitution dans une interface de suivi. La voie Spark et Delta Lake a reproduit le clip de référence et a réconcilié une charge distincte de 100 000 logs en Bronze et en Silver. Le travail a mobilisé des compétences en ingestion événementielle, en intégrité des données, en modélisation temporelle et en développement d’interfaces.

Sur BGL, la règle de sévérité reste la référence la plus utile parmi les variantes évaluées. L’expérience V5 déplace la difficulté : les épisodes simulés sont observables à temps, mais aucune méthode ne produit assez peu de notifications non utiles. Les rejets et la latence de Qwen limitent également son usage à une analyse expérimentale.

Le laboratoire V6 vérifie qu’une politique non qualifiée reste inactive. Le résultat ne permet pas de conclure sur le bénéfice d’une intervention. Une suite réaliste exige de définir avec le responsable du service les délais acceptables et le coût de la réserve, de recueillir des traces passives autorisées et de valider le détecteur sur des charges indépendantes. Un essai sur réplique isolée devra ensuite mesurer les effets indésirables et vérifier l’arrêt et le retour à l’état initial.

## Annexes et références

### Annexe A — Reproduire la démonstration

Le guide `docs/demo-kafka.md` décrit l’installation de Python et des dépendances, le démarrage du broker par Docker Compose et le lancement de l’API. Utiliser le scénario fourni pour la démonstration BGL. Le mode **Surveiller BGL** suffit pour vérifier Kafka et le calcul de la règle. Le mode complet exige un Ollama local avec Qwen3.5:4B.

L’expérience worker se reproduit séparément, sans Kafka ni Ollama :

```powershell
python -m logml.worker_benchmark run --out artifacts/worker-v5
```

Pour la version V6, ouvrir le laboratoire depuis la page d’accueil et comparer les deux files. Les commandes de reconstruction et les pièces scellées sont recensées dans `docs/demo-kafka.md` et `docs/prevention-results.md`.

### Annexe B — Pièces à conserver et critères de bascule

- Pour BGL, conserver le manifeste du corpus, les partitions temporelles, le rapport V1 et les résultats rétrospectifs V3.
- Pour Qwen, conserver les résultats validés ou le motif de rejet, les clés des fenêtres, les empreintes et l’identité du modèle. Comparer les révisions sur la validation, avec une sortie séparée du benchmark figé.
- Pour Spark/Delta, conserver le manifeste de rejeu, les versions d’exécution, les volumes Bronze/Silver/Gold, la quarantaine, le contrôle de reprise et le benchmark. En cas d’écart, conserver le chemin SQLite de référence et corriger avant bascule.
- Pour MLflow, importer les rapports agrégés avec leurs empreintes et garder les dénominateurs propres à chaque protocole. Le guide `docs/mlflow-tracking.md` décrit l’installation et la publication.
- Pour V6, conserver les empreintes des charges, les modèles gelés, le refus de qualification et les journaux appariés. Séparer les tests scénarisés de la cohorte d’évaluation.

### Bibliographie et sources techniques

- Loghub, corpus public Blue Gene/L (BGL) : https://github.com/logpai/loghub/tree/master/BGL
- Apache Spark, documentation Structured Streaming : https://spark.apache.org/docs/latest/streaming/index.html
- Delta Lake, documentation du traitement en continu : https://docs.delta.io/latest/delta-streaming.html
- MLflow, serveur de suivi local : https://mlflow.org/docs/latest/self-hosting/architecture/tracking-server/
- Spécification active : SPEC-v4.md.
- Guide du rejeu : `docs/demo-kafka.md`. Évaluations : `docs/bgl-early-warning-results.md`, `docs/bgl-qwen-warning-results.md` et `docs/worker-warning-results.md`.
- Sources éditables des schémas et procédure de rendu : `docs/diagrams/mermaid/`.
