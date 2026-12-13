# V2 — Simplifier le tableau de bord BGL

Type: FEATURE (refonte UX du tableau de bord existant)  
Executor: Luna, avec `run-plan`, après demande d’exécution. Progression : `docs/plans/v2-dashboard-streamline.progress.md` (hors Git).

## Objectif

En ouvrant la page, un nouveau spectateur sait où cliquer et quoi regarder ensuite : **Simulate → indicateurs → graphique → détails**. La page reste en français, avec le libellé **Simulate** conservé. Le rejeu continue de passer par le vrai Kafka et de calculer des scores avec les trois variantes V1 gelées.

| ID | Exigence | Critère d’acceptation | Source |
| --- | --- | --- | --- |
| R1 | Rendre le démarrage évident. | Sur Chrome à 1280×800 et à 360×800, **Simulate** et le statut Kafka sont visibles sans défiler ; une ligne explique ce que lance le bouton. Pendant un run, **Arrêter** est disponible. | Utilisateur : « I don’t even know where to start ». |
| R2 | Montrer l’essentiel en haut. | Quatre cartes affichent l’horloge UTC, les logs acquittés, les logs consommés et les décisions scorées. Le graphique arrive immédiatement sous les cartes. | Utilisateur : « KPI cards and a graph ». |
| R3 | Mettre les détails sous le graphique. | Deux panneaux sur écran large, empilés dans le même ordre sur mobile : historique des logs, puis dernière décision avec score, seuil et lecture pour chaque variante. Avertissements simulés et alertes observées restent identifiables. | Utilisateur : « below it is the logs history and model decision ». |
| R4 | Conserver le benchmark et sa portée. | « Résultats du test complet V1 » est fermé par défaut, ouvrable au clavier ; les résultats et la limite « alertes BGL, pas crashes » restent lisibles même sans Kafka. | Dérivé de l’engagement V2 et du besoin de désencombrer la vue principale. |
| R5 | Préserver la fiabilité du parcours. | Un vrai run charge 4 logs et affiche 16 décisions avec les données actuelles ; référence révélée seulement après le curseur. Stop, relance, rechargement, indisponibilité et absence de débordement à 360 px vérifiés. | Dérivé : la refonte doit rester utilisable pendant la présentation. |

## Point de départ vérifié

- `logml_demo/static/index.html` place actuellement une grande introduction, un panneau de commande et deux panneaux détaillés avant le graphique. Le benchmark entier se trouve ouvert sous la chronologie. La capture existante `artifacts/demo/kafka-live.png` documente cette hiérarchie et sert de référence avant refonte.
- `logml_demo/static/demo.css` définit déjà les couleurs OKLCH, les états, les tables et les styles responsive. Sur écran étroit, `order` inverse actuellement l’ordre visuel des panneaux sans changer la navigation clavier.
- `logml_demo/static/demo.js` relie `refreshHealth`, `updateRunSnapshot` et `setRunStatus` aux compteurs et commandes ; `appendLog`, `renderScores`, `addWarning`, `renderReferences` et `renderChart` construisent le contenu. `renderChart` répète trois pistes, plafonne le ratio à 2× et réécrit `#timeline-summary`, écrasant des résumés ajoutés par d’autres fonctions.
- `boot`, `bindCurrentRun`, `poll`, `syncEvents` et `processEvent` gèrent la reprise et le flux. `processEvent` peut faire régresser le statut ou l’horloge en rejouant d’anciens événements après lecture d’un snapshot plus récent ; `poll` retente indéfiniment un run devenu inconnu (`404`). `RunService._snapshot` expose `timeline` et `references` ; `RunService.get_events` expose les pages d’événements, `latest_seq` et la reprise par `oldest_seq`. Aucun changement d’API requis.
- `docs/demo-kafka.md` décrit la recette. Le broker dédié `bgl-demo` a été observé en état sain ; l’ancien Uvicorn a terminé sur le délai de la commande de test. Vérifier à nouveau les deux au démarrage.

## Décisions et périmètre

```text
Rejeu BGL · statut Kafka                      [Simulate] [Arrêter]
Rejouez un extrait BGL et suivez les scores calculés en direct.
État du rejeu · progression
[ Horloge UTC ] [ Logs acquittés ] [ Logs consommés ] [ Décisions scorées ]
[ Évolution des scores : graphique partagé, seuil et marques d’événements ]
[ Historique des logs                    ] [ Dernière décision             ]
▸ Résultats du test complet V1
```

- Présentation sobre : une seule couleur d’action, chiffres tabulaires, titres explicites, fond calme, pas de bande décorative ni de grand titre répété. Garder une phrase visible sur la cible BGL et signaler que l’extrait est illustratif. Les détails de méthode restent près de leur contenu.
- Graphique unique : axe X = horloge UTC du clip ; axe Y = `score / seuil` pour chaque variante, car une règle de comptage et deux scores de forêt n’ont pas la même unité. Une ligne de référence « Seuil (1×) », une légende nommée avec traits distincts, des marqueurs d’avertissements simulés et des lignes verticales pour les alertes BGL déjà révélées. Axe Y depuis zéro jusqu’à `max(2, ceil(maximum des ratios observés))` ; aucun plafonnement silencieux. Ratio absent si seuil non positif ou donnée non finie : ne pas inventer de zéro, garder les valeurs brutes dans le détail. Interrompre le trait sur les minutes sans décision. Afficher un état vide qui invite à cliquer **Simulate**, sans courbe factice.
- Dans les détails, afficher les logs consommés les plus récents en premier (heure, niveau, composant, texte), au plus 200. Le panneau « Dernière décision » montre le tick et les trois scores bruts avec leurs seuils ; un tick `no_score` affiche « Pas assez de logs » au lieu de laisser croire que les scores précédents sont actuels. Les avertissements simulés et les résultats des alertes de référence restent dans des sous-sections séparées. Conserver les termes « anticipée », « à l’instant ou après », « manquée » et « non déterminée » selon les données du service.
- Modifier seulement `logml_demo/static/{index.html,demo.css,demo.js}` et, à la fin, le parcours dans `docs/demo-kafka.md`. Garder la pile actuelle, les endpoints, les modèles, le dataset, les artefacts V1 et les conteneurs existants. Pas de framework, de CDN, de métrique calculée sur des données simulées ni de nouveau workflow de déploiement. Pas de revue de code séparée à ce stade.

## Tâches

### T0 — Relever le point de départ
- Implements: R5 (prérequis). Depends on: none. Risk: low.
- Files: `docs/plans/v2-dashboard-streamline.progress.md`.
- Do: exécuter `git status --short --branch`. Si le dossier reste sans dépôt, ne pas initialiser Git ; utiliser uniquement le fichier de progression. Si un dépôt a été créé depuis, suivre `run-plan` avec la branche `plan/v2-dashboard-streamline` sans écraser de changements existants. Relever l’ordre visuel de `artifacts/demo/kafka-live.png`. Identifier si le port 8765 est libre ou déjà servi par le projet avant de lancer Uvicorn.
- Check: `node --check logml_demo/static/demo.js` → code 0 ; `python -m pytest tests/logml tests/logml_demo -q` → 35 réussites et deux skips Kafka attendus dans l’environnement V2 (consigner tout écart).
- Commit: `chore: checkpoint current BGL dashboard`.

### T1 — Réorganiser la page autour de Simulate
- Implements: R1, R2, R3, R4. Depends on: T0. Risk: low.
- Files: `logml_demo/static/index.html`, `logml_demo/static/demo.css`, `logml_demo/static/demo.js`.
- Do: `index.html` : remplacer `.intro` et l’entête de `.control-panel` par un bloc court avec l’unique h1 et les actions ; placer état/progression, puis cartes, graphique, détails et benchmark dans cet ordre dans le DOM. Utiliser un `<details>` natif fermé avec un `<summary>` « Résultats du test complet V1 » ; rendre le constat V1 visible après ouverture et conserver ses chiffres et limites. Garder les IDs lus par le JS ou mettre à jour leur sélecteur dans cette tâche. `demo.css` : retoucher les styles existants, supprimer les règles de l’ancien layout qui ne servent plus, garder les régions de table accessibles au clavier ; grille KPI 4 colonnes sur desktop, 2 à 360 px ; détails empilés sans CSS `order` sous 900 px. `demo.js` : aligner les messages d’attente et de disponibilité. Quand le broker est prêt, afficher près du bouton « Cliquez sur Simulate pour lancer le rejeu ». Une erreur Kafka comporte une action « Vérifier Kafka » qui réutilise `refreshHealth` sans boucle de vérification.
- Check: lancer `python -m uvicorn logml_demo.api:app --host 127.0.0.1 --port 8765` dans un processus à durée suffisante ; ouvrir `http://127.0.0.1:8765/` dans Chrome. À 1280×800 puis en émulation 360×800, vérifier boutons et statut visibles, ordre DOM identique à l’ordre visuel, benchmark fermé puis ouvrable au clavier, et `document.documentElement.scrollWidth === document.documentElement.clientWidth`.
- Commit: `feat: put replay controls and KPIs first`.

### T2 — Dessiner un graphique partagé et simplifier les détails
- Implements: R2, R3. Depends on: T1. Risk: high.
- Files: `logml_demo/static/demo.js`, `logml_demo/static/index.html`, `logml_demo/static/demo.css`.
- Do: remplacer le rendu des trois pistes dans `renderChart` par l’axe partagé décrit ci-dessus, en réutilisant `svgNode`, `view.timeline`, `view.warnings`, `view.references` et les formateurs UTC. Rendre le graphique lisible à 360 px : réduire les graduations à début/fin sous 640 px, sans changer l’échelle des données. Prévoir un résumé textuel indiquant la dernière décision, ses scores et le nombre de références révélées ; une seule fonction écrit ce résumé. Modifier `appendLog` pour insérer en tête et retirer l’élément le plus ancien à la limite de 200 ; conserver `textContent` et le texte intégral. Modifier `renderScores` et `processEvent` pour gérer le dernier tick scoré ou vide ; retirer les seuils codés en dur de l’HTML et les réinitialiser à « — » entre deux runs.
- Check: `node --check logml_demo/static/demo.js` → code 0. Dans Chrome, effectuer un run réel et inspecter le SVG et sa légende : trois séries, ligne 1×, point hybride à 03:24 vers 3,03×, avertissement distinct de la référence de 03:31:31, dernière décision à 03:34 UTC. À 360 px les axes restent lisibles ; les quatre logs sont en ordre décroissant et le panneau affiche les scores et seuils des trois variantes.
- Fallback A: si les textes du SVG deviennent illisibles au redimensionnement, conserver le même SVG pour les tracés et placer graduations et légende en HTML autour du graphique. Garder les mêmes critères de données et de largeur.
- Commit: `feat: show score trends above log and decision details`.

### T3 — Garder un affichage cohérent au fil du rejeu
- Implements: R1, R3, R5. Depends on: T2. Risk: high.
- Files: `logml_demo/static/demo.js`.
- Do: `updateRunSnapshot` reste la source de l’état, des compteurs et du curseur. `processEvent` alimente les détails sans appliquer les événements `status`/`clock` historiques à ces indicateurs. Dans `poll`/`syncEvents`, capturer l’ID demandé et ignorer une réponse devenue obsolète après un changement de run. Lire les pages restantes jusqu’à `latest_seq`, y compris après observation d’un état terminal ; garder un seul cycle de polling. En cas de tampon expiré, remettre à zéro les détails et rejouer depuis `oldest_seq - 1`, puis réconcilier les scores et références par timestamp/ID avec le snapshot pour restaurer les éléments encore disponibles sans doublons. Signaler les historiques expirés. Sur `404` du run actuel, consulter une fois `/api/runs/current` pour rattacher le dernier run ou revenir à l’état d’attente avec un message. Ne pas déclencher de nouveau POST au rechargement.
- Check: `node --check logml_demo/static/demo.js` → code 0 ; dans Chrome, démarrer, recharger en cours de run, laisser terminer puis recharger à nouveau : même ID, compteurs et horloge sans recul, aucun POST de relance sur reload et pas de polling récurrent après la dernière page. Relancer et arrêter un nouveau run : ID différent, contenu réinitialisé, aucun résultat ancien mélangé. Vérifier le traitement d’une réponse `404` avec une interception locale dans un contexte de test si le cas ne se présente pas naturellement.
- Fallback A: si les appels simultanés depuis les boutons et le timer causent des courses, confier mise à jour du snapshot et lecture des pages à une seule boucle asynchrone par ID de run ; annuler la boucle précédente au changement de run et conserver la même cadence de 750 ms et les mêmes checks.
- Commit: `fix: keep dashboard state consistent through replay and reload`.

### T4 — Vérifier le parcours et actualiser le guide
- Implements: R1–R5. Depends on: T1, T2, T3. Risk: high.
- Files: `docs/demo-kafka.md`, `docs/plans/v2-dashboard-streamline.progress.md`.
- Do: effectuer la recette finale ci-dessous ; mettre à jour le parcours de deux minutes dans `docs/demo-kafka.md` avec l’ordre des panneaux et l’ouverture du benchmark. Consigner dans la progression les dimensions vérifiées, les états exercés et les résultats réels. La capture V2 existante sert de comparaison ; si une nouvelle capture de preuve est nécessaire, enregistrer uniquement un run réussi sous `artifacts/demo/dashboard-streamline.png`.
- Check: parcours final réussi dans Chrome DevTools, console sans erreur inattendue ; `docs/demo-kafka.md` nomme les nouvelles sections ; suites unitaires et Kafka vertes.
- Fallback A: si Chrome DevTools est inaccessible, utiliser le Playwright configuré pour la même recette ; si seul Kafka est indisponible, valider le dashboard et le scénario d’erreur en navigateur, puis marquer la recette live bloquée jusqu’au rétablissement du broker. Une fixture ne compte pas comme preuve live.
- Commit: `docs: verify and document the streamlined demo`.

## Recette finale

1. `node --check logml_demo/static/demo.js` → code 0. `python -m pytest tests/logml tests/logml_demo -q` → suite verte, deux skips Kafka attendus si l’opt-in est absent.
2. `docker compose -p bgl-demo -f infra/compose.kafka-demo.yml ps` → broker du projet joignable ; le lancer avec `up -d kafka` sur le même fichier si nécessaire. `python -m logml_demo.broker probe --bootstrap 127.0.0.1:29092` → `KAFKA_ROUNDTRIP_OK`. Si le scénario manque, `python -m logml_demo.scenario prepare`. Sous PowerShell, `$env:LOGML_DEMO_REAL_KAFKA='1'`, puis `python -m pytest tests/logml_demo/test_kafka_integration.py tests/logml_demo/test_demo_e2e.py -q` → deux réussites sans skip.
3. Chrome sur `http://127.0.0.1:8765/` : effectuer Simulate → fin, Stop → relance et reload sans lancement ; vérifier la référence absente avant son heure et les **4/4 logs, 16 décisions** après la fin avec le clip actuel. À 1280×800 et 360×800, vérifier l’ordre, la lisibilité, le focus clavier, les débordements et le benchmark fermé par défaut. Inspecter la console et exécuter un audit Lighthouse d’accessibilité si disponible ; corriger les défauts introduits.
4. Tester l’indisponibilité avec un second Uvicorn sur 8766 configuré avec `DEMO_KAFKA_BOOTSTRAP` pointant vers un port local inutilisé ; garder le broker réel en marche. Vérifier **Simulate** désactivé, « Vérifier Kafka » accessible, aucune donnée factice et benchmark consultable. Fermer uniquement ce serveur de test.

| Exigence | Tâches | Preuve finale |
| --- | --- | --- |
| R1 | T1, T3, T4 | Recette 3–4 : point d’entrée visible, contrôles et récupération. |
| R2 | T1, T2, T4 | Recette 3 : quatre compteurs, graphique et seuil. |
| R3 | T1, T2, T3, T4 | Recette 3 : logs, dernière décision et alertes séparées. |
| R4 | T1, T4 | Recette 3–4 : benchmark distinct, au clavier et hors connexion Kafka. |
| R5 | T0, T3, T4 | Recette 1–4 : tests, Kafka réel, navigateur et états. |
