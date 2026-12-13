# Prévention de pannes serveur à partir des logs — spécification d’implémentation v3

> **Archive — remplacée par [SPEC-v4.md](SPEC-v4.md).** Le scénario OCR et la prévention de l’OOM ne font plus partie du projet. Cette version reste disponible pour l’historique du cadrage.

**Document de référence pour l’équipe · Big Data / Applications intelligentes / PFA · Statut : conception, avant expérimentation.**

**Sujet proposé à l’encadrant :** « Prédire, à partir de ses logs applicatifs, le risque de crash mémoire d’un serveur d’extraction documentaire conteneurisé et mesurer l’efficacité d’une politique de prévention. » Le serveur visé est le processus qui fournit le traitement OCR. L’API de dépôt peut rester disponible alors que le service d’extraction est interrompu. Il ne s’agit pas de prédire la casse matérielle de l’hôte. Faire valider cette formulation en S1.

Cette version reprend le [cas d’étude](docs/cas-etude-extraction-et-prevention.md) et remplace le scénario principal de la v2. **Les données d’apprentissage principales proviennent d’exécutions de notre application ; BGL sert au benchmark d’ingestion/rejeu.** Aucun résultat, seuil optimal ou crash évité n’est présumé acquis.

## 1. Résultat attendu et priorités

| Priorité | Question | Résultat à livrer |
| --- | --- | --- |
| P0 — sujet du PFA | Les logs disponibles avant une admission de page permettent-ils d’avertir assez tôt et d’éviter un crash sans bloquer indéfiniment le travail ? | Serveur instrumenté, OOM confirmé, modèle léger comparé à une règle, commande de protection, notification, reprise, expériences appariées. |
| P1 — application | Peut-on extraire et conserver une facture PDF/image, puis éviter de publier des valeurs incorrectes ? | Original conservé, quatre champs proposés, validation, retenue pour revue, correction et publication traçables. |
| P1 — qualité de service | Peut-on protéger les délais urgents pendant une arrivée massive de lots ? | Échéances explicites, politique d’admission par priorité et comparaison avec le service sans protection des délais. |
| P2 — intégration par docs | Que peut-on configurer pour un projet à partir de ses documents seuls ? | Profil de surveillance et de réponse proposé, sourcé, approuvé, puis testé sur des logs jamais utilisés pour le rédiger. |

Trois décisions distinctes : **admettre une page sans faire tomber le worker**, **choisir quelle page traiter ensuite**, **autoriser la publication d’un résultat**. Un score unique mélangerait risque système, urgence métier et confiance documentaire. Une facture urgente peut être retardée pour protéger le serveur et retenue pour erreur après extraction.

**Périmètre initial :** factures fictives mono-devise, une ou plusieurs pages dans des bornes configurées, PDF texte, PDF scanné, PNG/JPEG. Un worker conteneurisé, une API, un seul type d’action sur la charge : ajuster l’admission. Pas de gestion commerciale complète, d’éditeur PDF, d’entraînement d’un moteur OCR, de commandes système générées par un agent ou de déploiement de production.

## 2. Parcours de démonstration

1. L’utilisateur soumet une facture et choisit `urgent` ou `bulk`. L’API confirme le dépôt après stockage et création du travail durable. Il peut consulter l’état même si l’OCR redémarre.
2. Une facture lisible est extraite et publiée. Une facture ambiguë produit un montant plausible mais incorrect ; la politique de qualité peut la retenir. Le réviseur voit la source, le champ proposé et le motif, corrige puis approuve.
3. Sous une charge croissante, le worker annonce les caractéristiques de la prochaine page **avant de la décoder**. Le contrôleur estime le risque, enregistre la décision et notifie l’opérateur. En mode protection, le worker cesse d’admettre certaines pages ; les pages déjà actives finissent.
4. Le système relâche progressivement la limitation, termine les lots et affiche l’effet sur les délais. La comparaison avec une exécution témoin montre les OOM réellement observés, le travail accompli et le coût de la politique.

## 3. Architecture et choix techniques

```text
Générateur de factures → client de charge → API de dépôt ──→ MinIO (originaux)
                                               └──────────→ Postgres (jobs, pages, échéances)
                                                                  ↓ réservation durable
                                                        Worker d’extraction isolé
                                                        ├─ PDF texte → extraction
                                                        └─ PDF/image → rendu/OCR borné
                                                                  ↓
                                                propositions → revue ou publication

API / worker / ordonnanceur → logs JSON → Kafka → contrôleur de risque hors worker
                                             │               ├→ Postgres : état désiré d’admission
                                             │               └→ décision + outbox → notification
                                             └→ Spark → Delta Bronze/Silver/Gold → BI et entraînement

Observateur de runtime + sonde OCR + manifeste de vérité des factures
                         → espace d’évaluation séparé (jamais lu par le prédicteur)
```

**Stack de départ.** Python, API FastAPI, PostgreSQL pour l’état transactionnel, file de travaux dans Postgres (pas de second broker de jobs), MinIO pour les fichiers, moteur PDF avec extraction texte et rendu page par page, Tesseract pour les scans. Docker Compose sépare le worker limité du contrôleur et de la base. Valider en S1 le moteur PDF, sa licence, ses dépendances natives et les formats sur la machine de soutenance ; figer ensuite les versions et images. Ne charger un document multipage entier en images ni dans l’API ni dans le collecteur.

**Deux chemins de traitement.** Pour la décision rapide, un petit consommateur dédié tient les derniers événements et applique la règle ou un modèle linéaire en mémoire ; la latence requise dépend du temps avant le prochain décodage. Spark traite les mêmes événements pour le lakehouse, l’entraînement MLlib, les agrégats et le rejeu. Ne pas rendre la survie du worker dépendante de la fermeture d’une fenêtre Spark ou d’un appel LLM. Pour la preuve S1, on peut alimenter le contrôleur à partir d’un journal local avant de brancher Kafka.

**Profils de lancement.** `app` (API, stockage, worker, contrôleur, observateur), `data` (Kafka, Spark, Delta sur MinIO), `viz` (dashboard opérateur et, selon exigences, Superset), `academic` (CDC, Airflow, MLflow, GE, catalogue selon fiche officielle). Conserver le même contrat d’événement entre profils. Mesurer la RAM disponible et le disque sur l’ordinateur réel ; les profils Big Data ne doivent pas créer eux-mêmes la pression mémoire du scénario. Prévoir un guide Windows/Docker Desktop, des volumes nommés et un démarrage hors réseau après préparation.

## 4. Application documentaire et contrats

### API minimale

| Interface | Comportement |
| --- | --- |
| `POST /documents` | Fichier + priorité + clé d’idempotence. Vérifier format réel, limites d’octets/pages/dimensions, calculer le hash et stocker l’original. Répondre `202` avec `document_id` et `job_id`. Même clé/même requête : renvoyer la référence existante ; même clé/contenu différent : conflit. |
| `GET /jobs/{id}` | État, priorité, échéance, avancement, raison d’attente et dernière mise à jour. |
| `GET /documents/{id}/result` | Champs publiés ou statut explicite `pending`/`review_required` ; ne jamais exposer un brouillon comme résultat validé. |
| `GET /reviews` et `POST /reviews/{id}/resolve` | Accès réviseur ; version attendue, corrections par champ, décision, auteur, motif. Refuser un écrasement concurrent. |
| `GET /operations` | Santé, alarmes, état désiré et état réellement appliqué, âge du score, files urgente/lot, temps de reprise. |
| `POST /operations/policy-mode` | Opérateur seulement : `observe`, `approve`, `auto_bounded` ; auditer changement et version. Commandes de pause/reprise limitées aux actions prévues. |

**Dépôt fiable.** La transaction SQL lie document, job et événement de dépôt. L’objet est écrit avant confirmation ; si SQL échoue, nettoyer les objets orphelins via réconciliation. Une nouvelle soumission intentionnelle du même fichier est permise avec une autre clé. Les originaux ne sont pas des messages Kafka.

**Extraction.** Pour chaque page : identifier le texte natif utilisable ; sinon lire les dimensions sans décodage complet, calculer le budget de rendu, réserver la page, puis seulement effectuer rendu/OCR. Pour un PDF, estimer les pixels à partir des dimensions physiques et du DPI choisi ; rejeter ou retraiter séparément les pages dépassant le plafond unitaire. Récupérer numéro, date, fournisseur, total ; normaliser formats de date et montants décimaux, conserver candidats et provenance (page, zone si disponible). Une absence de valeur reste `null`, jamais une valeur inventée. Les échecs récupérables d’OCR ne sont pas des pannes du serveur.

**Cycle de vie :** `queued → running → extracted → published | review_required → published | rejected`. Une tentative interrompue retourne en file après expiration du bail ; après le maximum d’essais elle passe en `failed` avec motif. Suivre la progression par page. Un bail attribué avec version de tentative empêche un ancien worker de valider deux fois un résultat. Le statut « lots suspendus » appartient à l’admission, pas à l’état terminal d’une facture. Le résultat final est unique par document et version d’extraction.

| Stockage | Clé / données minimales |
| --- | --- |
| `documents`, `jobs`, `pages` | Identités, référence de l’original, priorité, heure de dépôt et échéance immuable, état, tentative, bail, dimensions prévues. |
| `extraction_candidates`, `reviews`, `published_results` | Document/version/champ, candidats, justification, correction humaine et version publiée. Séparation des droits lecture/revue. |
| `policy_state`, `decisions`, `notification_outbox` | Worker + génération de politique, décision source, mode, limites désirées/appliquées, observations, horodatages, statut livraison. |
| `evaluation.*` | Vérité des factures, instants de fin de service, OOM confirmés, manifeste des runs, résultats d’appariement. Isoler cet espace du contrôleur. |

## 5. Ressources, panne cible et action de prévention

**Mécanisme à reproduire.** Une page scannée devient beaucoup plus grosse en mémoire que son fichier compressé. Plusieurs pages individuellement admissibles, rendues simultanément, peuvent dépasser ensemble la mémoire du conteneur. Une file prioritaire seule ne protège pas : des pages de lot déjà en cours continuent à occuper la mémoire.

1. Fixer et vérifier la limite mémoire du conteneur OCR ; réserver une marge suffisante à l’hôte, au moteur de conteneurs et aux services voisins. Conserver les limites absolues de pixels, fichiers, parallélisme et durée même dans le témoin. Aucun test d’épuisement mémoire de la machine hôte.
2. En développement, caractériser une page seule puis des combinaisons bornées. Utiliser des documents rendus normalement, sans simple allocation artificielle ni arrêt forcé présenté comme un OOM. Consigner mémoire limite, DPI, concurrence, matériel, versions, distribution des pages et vitesse d’arrivée. Les mesures runtime servent au diagnostic de l’expérience, pas aux entrées du prédicteur « logs seuls ».
3. Le **processus serveur** doit effectivement être perdu. Corréler l’événement OOM du runtime, la terminaison du processus principal du conteneur, son identité/instance et la chronologie de la sonde. Si seul un sous-processus Tesseract meurt et que le serveur continue de servir, classer `ocr_child_failure`, pas `server_oom`. Un code 137, un redémarrage manuel ou un timeout isolé ne suffit pas. En cas de preuve insuffisante : `unknown`, publié comme tel.
4. La sonde indépendante observe le worker (opération légère de disponibilité) et l’API de dépôt séparément. Consigner aussi le dernier travail terminé et le temps jusqu’au premier succès après reprise : un endpoint vivant ne garantit pas que la file avance. Le collecteur est externe au conteneur affecté, sinon la preuve disparaît lors du crash.
5. Construire une montée de charge progressive qui laisse un délai d’action mesurable. Si les pics sont instantanés ou si la pause ne libère rien à temps, le scénario ne valide pas la prédiction : réexaminer l’unité d’admission et la charge **sur développement**, puis refaire le témoin. Ne pas modifier le scénario de test après lecture des scores.

**Protocole d’admission.** Le planificateur du worker publie la description de la prochaine page avant décodage ; un seul ordonnanceur possède le registre des pages actives et réserve les places de façon atomique. Une nouvelle génération de limite s’applique au prochain permis, pas rétroactivement. Pour les admissions les plus risquées, demander une décision corrélée au `candidate_id` et à l’état courant ; en cas de réponse expirée, utiliser le plafond local conservateur et revalider avant lancement. Ne jamais laisser plusieurs pages franchir en parallèle le même « dernier permis ». Mesurer proposition → décision → application effective.

| État | Action effective et sortie |
| --- | --- |
| `NORMAL` | Concurrence configurée ; entre les deux files, favoriser les urgents tout en assurant une progression des lots. |
| `LIMITED` | Réduire les nouvelles admissions à un plafond inférieur ; pas d’interruption des pages en cours. |
| `HOLD_BULK` | Suspendre de nouvelles pages de lot. Les urgentes doivent aussi respecter le plafond de sécurité ; si aucun permis sûr n’existe, attendre. |
| `RECOVERY` | Après plusieurs observations stables, rouvrir graduellement ; rechute → relimiter. Afficher âge des lots et progression réelle. |
| `DEGRADED` | Contrôleur indisponible, événement manquant ou score périmé : plafond conservateur local, notification technique et reprise après resynchronisation. Ne pas assimiler une absence de logs à une baisse de pression. |

Le risque de crash prime sur les délais. L’urgence ne contourne ni le plafond de mémoire ni la revue documentaire. En mode `observe`, journaliser la décision virtuelle sans modifier le comportement témoin ; en mode `approve`, mesurer aussi le temps de réaction humaine ; en `auto_bounded`, seule la politique versionnée de limitation/reprise peut agir. Aucun redémarrage nécessaire pour appliquer un seuil. Une pause qui laisse les travaux en attente indéfiniment est un échec de la protection.

## 6. Logs, collecte et partie Big Data

**Contrat commun :** `schema_version`, `event_id`, `event_type`, `event_ts_utc`, `observed_ts_utc`, `source`, `run_id`, `worker_id`, `worker_instance_id`, `sequence_no` ; `document_id`, `job_id`, `page_id`, `attempt_id` si applicables ; `payload` typé. Identités et `run_id` servent aux jointures/audits, pas aux features. Horloge monotone pour les durées locales, UTC pour les jointures. Vérifier l’écart d’horloge avant chaque run.

| Événement | Exemples de signaux disponibles à cet instant |
| --- | --- |
| `job_queued`, `page_candidate` | Priorité, temps déjà écoulé, pages en file, dimensions prévues, DPI et type d’entrée. |
| `page_started`, `page_finished`, `page_failed` | Début ou fin réelle, pixels réservés/libérés, compteurs actifs et durée **uniquement à la fin**. |
| `worker_snapshot` | Instantané périodique des réservations, compteurs d’admission et âge des files ; permet de se resynchroniser après perte de messages. |
| `extraction_completed` | Nombre de candidats, méthode texte/OCR, confiance si disponible, champs absents et cohérences calculées. |
| `risk_scored`, `policy_applied`, `notification_delivered` | Cible, versions, indices observés, instant de décision, accusé d’application ou de livraison. Sorties d’audit, pas des entrées pour apprendre les précurseurs. |

**Unité d’ingestion.** Un événement = une ligne JSON masquée ; transmettre les logs du processus sans dépendre d’un flush final au crash. Partitionner les événements opérationnels par worker/instance ; dédupliquer par `event_id`, détecter les trous de séquence. Une page dont la fin est perdue ne reste pas active à vie : reconstruire depuis l’instantané autorisé. Au redémarrage, nouvelle instance ; ne pas fusionner ses compteurs avec la précédente.

**Lakehouse.** Bronze : enveloppes reçues, offsets et dates d’ingestion. Silver : événements validés, typés et dédupliqués ; quarantaine par motif. Gold : fenêtres de features par version, scores, décisions, agrégats horaires par priorité/service/type d’événement, efficacité opérationnelle. Labels dans un espace séparé accessible au batch d’évaluation seulement. Contrôler fraîcheur, clés, schéma et réconciliation des entrées. Rejeu versionné vers sorties distinctes ; notifications et commandes physiques désactivées lors du backfill.

**BGL.** Utiliser le ZIP déjà profilé pour un benchmark distinct de volume et de latence Kafka/Spark/Delta. Mesurer débit soutenu, retard et P95 sur machine documentée. Ne pas transformer ses alertes en labels OOM et ne pas mélanger ses lignes aux factures pour augmenter le train. Vérifier en S1 la grille du module : CDC d’une table de configuration, qualité par lot, cube SQL, orchestration, registre et catalogue sont démontrables sans les imposer au chemin d’admission temps réel.

## 7. Production de notre dataset

**Génération.** Produire d’abord un manifeste privé des valeurs exactes de chaque facture, ensuite rendre l’original. Varier mise en page, fournisseurs fictifs, montant/taxes, présence de sous-total, qualité de scan, contraste et rotation. Générer PDF texte, PDF scanné et images à partir de mêmes familles identifiées. Scorer des erreurs du vrai extracteur ; ne pas introduire un mot ou un nom de fichier qui révèle le label. Pour les délais, l’échéance est fixée au dépôt et vérifiée à partir de la disponibilité du résultat extrait (avant revue humaine).

| Famille de runs | Rôle dans l’évaluation |
| --- | --- |
| Faible charge, factures lisibles puis ambiguës | Contrôles sains ; mesurer les erreurs de qualité indépendamment de la pression mémoire. |
| Pic court mais bénin, lots avec petites pages | Faux positifs possibles : volume élevé n’implique pas un OOM. |
| Grandes pages concurrentes, montée progressive | Tester le risque de crash avec et sans signal précoce ; conserver les runs qui ne crashent pas. |
| Lots longs mais peu consommateurs en mémoire + urgents | Retard possible sans risque de crash ; vérifier la politique de délai. |
| Charge mixte et facture urgente ambiguë | Arbitrage sécurité/délai/qualité ; aucune publication forcée par priorité. |
| Pertes de logs, arrêt manuel, panne OCR enfant | Tester les états techniques et la spécificité des labels, sans classer ces cas comme OOM serveur. |

**Manifeste par run :** seed, famille de documents, version générateur/worker, calendrier des arrivées, limites, politiques et mode, machine, début/fin, révision code/modèle et chemins des preuves. Réinitialiser file, cache pertinent et état du contrôleur entre essais. Pour la reproductibilité, les deux membres d’une paire reçoivent les mêmes arrivées suivant le temps prévu, même si le débit de traitement diverge.

**Découpage.** Affecter des groupes entiers au développement, à la validation et au test final avant réglage. Grouper ensemble répétitions d’un même scénario/seed, variantes d’une même facture et runs appariés ; réserver des mises en page inédites pour la qualité. Planifier les partitions avant de générer les runs pour éviter qu’un modèle de facture commun à tout le corpus empêche ces séparations. Ne jamais répartir aléatoirement des lignes ou pages quasi identiques entre train et test. Conserver la fréquence naturelle dans le test d’un scénario et distinguer les résultats du banc d’essai d’une fréquence de panne en production.

## 8. Cibles, modèles et évaluation

| Cible / instant de décision | Entrées autorisées | Vérité terrain, baseline et mesures |
| --- | --- | --- |
| **OOM** : à l’instant `t` d’une proposition d’admission ou d’un tick pendant l’activité | Historique des événements reçus à `t` : pages actives, somme de pixels estimés, taille du candidat, taux d’arrivées/fins et variation de concurrence. | `1` si premier crash OOM confirmé de la même instance dans `(t,t+H]`. Règle de référence : budget fixe de pixels concurrents. Rappel par crash, délai utile, fausses notifications/heure-worker et PR-AUC par décision. |
| **Délai** : dépôt puis ticks d’une facture urgente non terminée avant échéance | Temps restant, longueur et âge des files, pages en cours et vitesses historiques disponibles. | `1` si extraction non disponible à l’échéance. Baseline : temps de file estimé par débit récent vs temps restant. Rappel des délais manqués, avances d’alerte, urgents servis à temps ; mesurer aussi l’âge des lots. |
| **Qualité** : extraction achevée, avant publication | Champs absents, ambiguïtés entre candidats, cohérence numérique, profil OCR/texte, confiance et géométrie. | `1` si un des quatre champs normalisés diffère du manifeste. Baseline : règles obligatoires de format/cohérence. Taux d’erreurs publiées, revues inutiles, charge de revue ; comparer à même budget de revue. |

**Modèle initial** : régression logistique distincte par cible, classes pondérées si nécessaire ; pas de LLM pour scorer un événement. Comparer la règle et le modèle sur exactement les mêmes décisions. Pour la qualité, appliquer dans les deux variantes les rejets déterministes indispensables (ex. total absent) ; mesurer séparément ce que le modèle ajoute pour des résultats plausibles. Ne pas interpréter automatiquement un score comme une probabilité calibrée.

**Protocole crash.**

1. Calibrer sur développement le délai minimal d’action `L` à partir de la latence observation → application du permis, et du temps nécessaire pour que les pages en cours libèrent des ressources. Choisir et figer `H > L`, cadence, fenêtres, seuils, cooldown et hystérésis avant le test. Les cinq/dix minutes de BGL ne sont pas des valeurs par défaut pour un worker OCR.
2. Entraîner d’abord sur des runs sans intervention ; négatif uniquement si le futur requis est observé jusqu’à `t+H` sans panne. Exclure les fenêtres censurées (fin de run prématurée, cause inconnue, perte de l’observateur). Les événements OOM, codes de sortie, manifeste, futures durées et décisions de protection ne sont pas des features. Pour tous les modèles, un événement tardif inconnu à `t` est aussi indisponible dans le rejeu d’évaluation.
3. Comparer à budget de fausses notifications similaire. Compter un seul succès par crash ; une alerte trop tardive pour agir n’est pas une anticipation utile. Rapporter nombres absolus, couverture, faux positifs et dispersion par run. Si les OOM indépendants sont rares, signaler l’incertitude plutôt que multiplier les fenêtres pour grossir artificiellement le test.
4. Figer l’artefact (ordre des features, valeurs manquantes, normalisation, coefficients, seuil et versions). Tester la parité sur fixtures entre transformation batch et contrôleur avant promotion. Garder une règle de secours et garder la règle en service si le modèle n’apporte pas de gain. Le rapport inclut les résultats du modèle même dans ce cas.
5. Évaluer l’effet de l’action **séparément de la prédiction** : paires répétées de runs non protégés/protégés sur scénarios réservés, ordre alterné. Tableau par paire : OOM confirmés, durée d’indisponibilité, pages/jobs terminés, erreurs, délais urgents et temps pour vider la file. Un run qui ne crashe dans aucune condition n’est pas une panne évitée. Une machine préservée en refusant tout le travail n’est pas une réussite. Un run protégé ne fournit pas le label de ce qui serait arrivé sans action.

## 9. Notification, restitution et traitement des erreurs

- Une notification affiche worker, cible, indices observés, version de politique, état de la file, date du score, action **proposée** et action **confirmée**. Exemple : « Nouveaux lots suspendus ; trois pages de lot restent en traitement. » Ne pas écrire « panne évitée » sur la seule base d’un score.
- Enregistrer décision et notification dans une transaction avec outbox et clé d’idempotence. Livraison vers boîte locale/webhook de démo ; retenter avec plafond et statut visible. La protection locale ne doit pas attendre la livraison d’un e-mail. Une notification échouée et une action échouée sont deux états distincts.
- Vue opérationnelle : file par priorité, activité par worker, timeline score → permis → action, sonde indépendante et état de reprise. Vue métier : original/résultat/revue avec droits distincts. Vue d’évaluation : comparaison entre runs, vérité terrain visible après l’expérience seulement.
- Redémarrage : restituer l’état durable, renouveler les baux, ignorer commandes d’ancienne génération et événements issus d’un ancien worker. Réconcilier nombre de documents acceptés, en attente, terminés, retenus ou en échec ; rendre visibles les tentatives sans les compter comme de nouvelles factures.

## 10. Exploitation, données et runbook

Utiliser des factures fictives. Stocker les originaux dans un bucket privé ; séparer opérateur système, réviseur et accès analytique. Les logs ML ne contiennent ni pages, ni texte OCR complet, ni noms de fichiers sensibles. Garder secrets hors dépôt, limiter formats/taille/DPI/durée et conserver une politique de purge de la base, des objets et des exports. Le contrôleur exécute uniquement des commandes d’admission prédéfinies, sans contrôle du runtime de conteneurs. La collecte des preuves runtime peut se faire depuis l’hôte de démo ; ne pas exposer son interface d’administration à l’API.

**Runbook initial** (`docs/runbooks/ocr.md`, à produire) : frontière du service, file/worker concernés, signaux précurseurs, conditions pour suspendre les lots, comportement si page isolée trop grosse, critères de reprise, délai de vérification, contrôle des jobs retardés et cas où escalader à l’opérateur. Second document : définition des quatre champs et critères de revue.

**Phase docs.** Donner uniquement ces documents à l’outil d’onboarding ; extraire un brouillon de profil (service, champs observables, action autorisée, priorité, champs requis et citations). L’opérateur corrige et approuve. Les seuils non documentés restent inconnus. Tester sur runs réservés, comparer au profil expert et compter décisions correctes, faux positifs et suggestions sans source. LLM facultatif, hors chemin critique ; la documentation seule configure un point de départ, pas un modèle dont la performance serait déjà démontrée.

## 11. Organisation de l’implémentation

| Répertoire proposé | Contenu |
| --- | --- |
| `app/api`, `app/worker`, `app/review` | Dépôt, stockage et file ; admission/rendu/OCR ; revue et publication. |
| `platform_risk/` | Contrats d’événements, features temps réel, modèles légers, politique, outbox. |
| `experiments/` | Générateur factures/charge, seeds, observateur indépendant, manifestes, analyse des paires. |
| `data_pipeline/`, `ml/` | Ingestion Kafka, transformations Spark/Delta, BGL, entraînement, splits, évaluation, registre. |
| `infra/`, `dashboards/`, `tests/`, `docs/` | Profils Compose, migrations, dashboards, fixtures, guides, runbooks et rapport. |

Interfaces de commande à implémenter, pas encore disponibles : `bootstrap`, `generate-fixtures`, `run-scenario --seed … --mode observe|auto_bounded`, `train --target oom|deadline|quality`, `evaluate-pair`, `demo`, `replay-bgl`, `stop`. Prévoir scripts compatibles Windows. Chaque run crée son propre répertoire de preuves avec configuration, résumé et liens vers les événements.

| Période indicative | Travail et critères de passage |
| --- | --- |
| **S1 : preuve physique** | Confirmer le sujet avec l’encadrant ; fixer limites machine ; worker minimal rendant de vrais documents, charge reproductible, observation externe. **Porte 1 :** démontrer un OOM serveur confirmé, puis la survie et la progression avec admission précoce sur une charge comparable. Sinon corriger le scénario avant tout ML. |
| **S2 : service et instrumentation** | Dépôt durable, files, baux, extracteur quatre champs, stockage, contrôleur à règle et logs horodatés. Comparer pic bénin et surcharge ; tester reprise sans double publication. |
| **S3 : données et modèle crash** | Générer les runs groupés, intégrer Kafka/Silver, figer partitions et features, entraîner et valider règle/modèle hors ligne. **Porte 2 :** assez d’événements indépendants, absence de fuite, anticipation supérieure au délai d’action sur une partie quantifiée des pannes ; sinon documenter limite et conserver la protection à règle. |
| **S4 : prévention bout en bout** | Brancher score en ligne, limitation et reprise, outbox et dashboard. Geler politique, exécuter les paires indépendantes. **Porte 3 :** expliquer gains/pertes en crashs, disponibilité et travaux réellement terminés. |
| **S5 : protection documentaire et module Big Data** | Revue/correction/publication, baseline qualité, estimation de retard et politique urgente ; comparer à charge de revue/admission comparable. Benchmark BGL et exigences académiques restantes. En équipe, ces travaux démarrent en parallèle dès stabilisation des contrats S2. |
| **S6 : intégration et soutenance** | Tests croisés, scénario mixte, répétition sur machine réelle, export des preuves, rapport et démo. Onboarding par docs seulement après validation de P0/P1. |

**Répartition possible en trinôme :** A possède API, file et extraction ; B possède expérience, vérité terrain et ML ; C possède streaming, contrôleur, notifications et restitution. Revue croisée impérative des contrats et des paires de runs. Si le délai se resserre : garder P0, extraction de quatre champs, revue et politique urgente à règles ; reporter d’abord LLM, modèles secondaires et visualisations supplémentaires, sous réserve des exigences officielles.

## 12. Recette et livrables de soutenance

| Contrôle | Preuve à conserver |
| --- | --- |
| Dépôt/extraction/revue | PDF texte, scan lisible, montant ambigu et format refusé ; résultat correct, brouillon non publié, correction tracée et original intact. |
| OOM réel et isolé | Chronologie runtime + instance du processus principal + état de la sonde ; API et hôte toujours disponibles ; distinguer la mort d’un enfant OCR. |
| Prédiction utile | Test gelé, rappel par crash, faux avertissements, avance avant application effective, comparaison règle/modèle. Exemple réussi **et** cas manqué/limite si observé. |
| Effet de la politique | Comparaison appariée répétée ; nombre de crashs, indisponibilité, travaux terminés, temps de drainage. Preuve de reprise après pause et absence de publication en double. |
| Protection des délais | Run mixte, délai urgent et coût en retard des lots comparés au témoin ; limites globales préservées. |
| Robustesse | Perte contrôleur, commande en double ou expirée, logs en retard, redémarrage worker, page trop grande, canal de notification indisponible. |
| Big Data | Rejeu depuis manifeste, compteurs Bronze/Silver/Gold réconciliés, déduplication, cube et débit/latence mesurés ; démonstration sans effet de bord sur le worker. |
| Reproductibilité | Installation propre, limites machine, versions, seeds, README et chemins des artefacts pour reproduire le témoin et la protection. |

**Soutenance de 10–15 minutes.** Montrer le dépôt d’une facture, puis la chronologie d’un témoin identifié. Rejouer la charge en mode protégé, afficher l’action appliquée et le travail qui continue ; vérifier que les lots finissent après reprise. Montrer ensuite une facture urgente retenue pour revue malgré sa priorité. Terminer avec les résultats agrégés des runs et le benchmark BGL. Préenregistrer le témoin si sa durée est imprévisible ; distinguer ouvertement enregistrement et démonstration live.

**Décisions à figer en premier :** acceptation du périmètre « serveur OCR », exigences obligatoires des modules, machine disponible, limites documentaires, définition de l’échéance urgente et budget acceptable de faux avertissements. Les valeurs de concurrence, l’horizon de prédiction et les seuils d’action seront chiffrés à la sortie des pilotes, avant le test final.
