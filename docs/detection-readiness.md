# V6 — État de la détection

## Décision de présentation

Suivre les [commandes CMD et le déroulé chronométré](demo-kafka.md). Toutes les exécutions utilisent l’API locale sur `127.0.0.1:8765`. Le broker dédié a répondu à la sonde Kafka. Les tests d’intégration emploient un vrai transport et les modèles numériques gelés ; leurs réponses Qwen sont contrôlées.

| Mode | Source, calcul et vérification | Statut |
|---|---|---|
| Surveiller BGL | SQLite ou export Delta. Règle CPU sans MiniLM. 35 logs, 773 décisions, neuf références, six colonnes après resynchronisation à 360 et 1 280 px. [Capture](../artifacts/v6/monitor-mobile.png) | Démontrable |
| Tester les modèles | Forêts V1, MiniLM CPU sur ce poste et logistique V3. Retour aux douze cellules, 35/773. [Capture](../artifacts/v6/detection.png) | Démontrable |
| Modèles et agents Qwen | `qwen3.5:4b` sur Ollama. Contrôle de transport : 33 fenêtres, 35 lignes. Dans le navigateur, annulation après Kafka avec 32 fenêtres en attente puis retour à la règle sans réponse résiduelle. | Expérimental |
| Application simulée | Comparaison uniquement. Le scénario de dégradation du navigateur affiche 30/30 lignes et les incidents simulés comme tels. | Intégration uniquement |

La fenêtre vide ne produit aucun score. Les tests de défaillance isolés couvrent le broker indisponible, l’absence du modèle et l’indisponibilité d’Ollama. Les deux derniers cas sont injectés à l’initialisation de l’inférence et aboutissent à `unavailable`, sans décision courante. Les mesures Spark et MinIO antérieures sont conservées ; l’export Delta a été relu sans recalcul Spark.

**Inférence réelle, distincte des tests contrôlés :** 33 fenêtres traitées, 10 réponses valides, toutes les réponses expirées sur l’horloge du rejeu. Aucune anticipation utile. Voir le [détail des rôles et de la publication](qwen-role-audit.md). Pour la soutenance, privilégier la surveillance et la comparaison numérique.

Hors ligne, l’appel direct à citations contraintes produit 24 réponses valides sur 24 et six signaux à temps sur six cas positifs, avec quatre avertissements sur 18 témoins. Ces quatre avertissements se concentrent sur les cinq témoins du panneau cas/témoins. Un essai indépendant reste nécessaire. Le graphe en direct utilise toujours les deux rôles d’origine.

## Repères scientifiques

Les modèles prévoient un début d’épisode annoté sur Blue Gene/L. Le niveau d’un log décrit ce qui vient d’être observé. Une demande de vérification n’est pas une intervention.

| Protocole | Données et résultat | Lecture pour la soutenance |
|---|---|---|
| [V1](../artifacts/logml/report.json) | Règle 23/155, forêt numérique 10/155, hybride 5/155 | Le premier signal hybride du clip sélectionné ne justifie pas son déploiement. |
| [V3](bgl-early-warning-results.md) | 23/78 couverts pour la règle, 3/78 pour la logistique récente, 1 592 épisodes au total | La règle anticipe 1,44 % de tous les épisodes ; 23 de ses 1 370 notifications ont une avance utile. |
| [Qwen V4](bgl-qwen-warning-results.md) | 14/56 réponses valides sur les panneaux CPU | Les rejets ne valent pas des décisions négatives. |
| [V5](worker-warning-results.md) | Aucun seuil admissible ; observation seule | Une mesure disponible ne garantit pas une possibilité d’anticipation du prochain blocage. |

L’[audit V6](../artifacts/v6/audit/audit.json) vérifie les empreintes et recompte les occasions hors épisode qui ciblent précisément le prochain début avec 120 à 600 s d’avance. Pour deux blocages à 2 103 et 2 231 s, la décision de 2 100 s vise le premier, trop proche. Elle ne peut donc pas être créditée pour le second. Sur le test principal, 64/64 épisodes disposent d’une mesure, mais seulement 54/64 d’une occasion admissible ; sur la généralisation, les effectifs sont 139/139 et 120/139. Les 108 exécutions du test principal partagent trois graines. Le résultat historique reste inchangé. Les compteurs de diagnostic incluent toutes les émissions avant de leur attribuer ou non un crédit ; les intervalles non mesurés restent inconnus.
