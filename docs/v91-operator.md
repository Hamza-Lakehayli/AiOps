# V9.1 — Parcours opérateur

[Plan](plans/v91-operator-experience.md) · [Console](live-monitoring.md) · [Diagnostic](v88-investigation.md) · [Prévention](v9-prevention.md)

Dans Windows CMD, à la racine du dépôt :

```cmd
call .venv\Scripts\activate.bat
python -m ops86.server --shop --advisor nvidia
```

Pour NVIDIA, renseigner `NVIDIA_API_KEY` dans le fichier `.env` à la racine du projet puis vérifier avec `python -m ops8.nvidia check` ([instructions Windows](v8-investigation.md#ollama-dabord-nvidia-en-secours)). Rouvrir le dossier d’incident pour actualiser le sélecteur après modification de `.env`. L’option `--advisor nvidia` choisit le conseiller automatique au démarrage.

Omettre `--shop` sans profil V7 et `--advisor nvidia` pour les analyses automatiques hors ligne. Après une mise à jour, redémarrer le processus puis actualiser le navigateur. Le sélecteur de thème conserve uniquement la préférence clair/sombre de cette origine.

## De l’alerte à la décision

1. Dans [Vue d’ensemble](http://127.0.0.1:8790/#home), les quatre compteurs ouvrent les applications, incidents, prévisions et décisions. **À votre attention** montre les priorités. Les mesures du poste et les processus se trouvent sous les applications. Le badge **En direct** décrit la collecte du poste ; chaque service possède son propre état.
2. Dans [Activité des agents](http://127.0.0.1:8790/#activity), filtrer par application et étape. Les dates proviennent des dossiers enregistrés. Les spécialistes sont synthétisés au moment où le registre de preuves est produit. Les anciens dossiers ne reçoivent pas de dates estimées pour les étapes manquantes.
3. Dans **Incidents**, déplier le signal pour lire **Preuves et chronologie**. Cocher de un à cinq dossiers pour poser une question à l’agent à côté de la liste. Sur petit écran, ouvrir **Agent (n)**. Les filtres conservent la sélection, y compris les dossiers masqués. Quitter la page la réinitialise. Les outils secondaires se trouvent dans **Plus**.
4. Dans [Prévention](http://127.0.0.1:8790/#prevention), le signal concordant doit dater d’au plus 10 s pour le poste, les sondes HTTP et les prévisions, ou 60 s pour les flux documentés. Un changement de signal, un premier relevé normal ou un redémarrage suspend l’approbation de l’incident jusqu’à une nouvelle observation concordante. Le serveur contrôle de nouveau la fraîcheur à la confirmation. Le refus reste disponible sur les plans en attente. Aucune décision sur 8790 ne déclenche de commande.

![Dossier synthétique du catalogue, preuves et dialogue en mode sombre](evidence/v91-investigation.png)

## Explorer sans perdre le contexte

### V9.1.4 · Files et avertissements répétés

Deux dépassements consécutifs de **la même limite** de profondeur ou d’âge
peuvent ouvrir un incident. Le dossier distingue le symptôme mesuré de
l’hypothèse d’engorgement conjoint. Lire **Signal actuel** si l’autre limite
est franchie plus tard. Un relevé partiel ne suffit pas à confirmer le retour.

Dans **Prévention**, une estimation de réserve distingue la réduction de
la file de la limitation de sa croissance. Le délai de service calculé à
débits constants n’est pas l’âge de tête observé. Une approbation sur 8790
reste sans exécution. Les [essais V9.1.4](v914-reliability.md) utilisent une
boutique jetable isolée.

Dans **Prévisions**, « Répétition filtrée » indique qu’un signal proche
du précédent a été regroupé après son retrait. Le premier signal reste
dans l’historique. La surveillance continue : dix secondes de risque
imminent soutenu peuvent produire une nouvelle proposition.

### V9.1.3 · Origine des explications

Dans [Incidents](http://127.0.0.1:8790/#incidents), déplier une ligne puis ouvrir **Preuves et chronologie**. Les étiquettes indiquent comment lire chaque passage :

- **Mesure du poste**, **Configuration de la sonde** ou **Contrat de l’application** : comparer les observations de confirmation aux limites utilisées pour cet incident. Le fichier `http.md` est créé par la sonde ; il ne provient pas du client. Un échec de connexion ne constitue pas une réponse HTTP du serveur.
- **Documentation importée** : la ligne dépliée présente l’extrait enregistré avec son fichier, son emplacement et sa référence. La console vérifie son empreinte. Pour proposer une procédure d’un autre service, il faut une dépendance établie sur la requête concernée. La citation atteste le contenu de la procédure, pas son efficacité.
- **Règles locales** : le logiciel rapproche les faits et les hypothèses, y compris les contre-indices. **Catalogue local** : texte prédéfini choisi selon le signal. Dans **Solution proposée**, ouvrir **Pourquoi cette option ?** pour lire les éléments du dossier qui motivent son examen. Les critères de retour utilisent les comparateurs enregistrés : une alerte à `≥ 300 ms` exige un retour sous `300 ms` ; une alerte à `> 2 %` accepte `2 %`.
- **Suggestion IA** : le conseiller peut sélectionner une priorité et formuler des contrôles distincts. Seule la partie produite par le modèle porte son nom. Le filtrage des réponses vérifie notamment le format, le vocabulaire et les références fournies ; il ne confirme ni la cause ni la solution. Si l’inférence échoue, le repli est indiqué. Les anciens échanges dont les parties ne sont pas identifiables restent signalés comme historiques.

Exemple reproductible : lancer `python -m lab88.demo`, puis ouvrir le dossier **catalog** dans la [démo synthétique](http://127.0.0.1:8791/#incidents/catalog). Une requête de **455 ms** dépasse le seuil de **300 ms** ; l’attente de verrou de **245 ms** dépasse sa propre limite de **150 ms**. La procédure `catalog.md` invite à comparer ces durées. Le dossier ne désigne pas la transaction responsable. Une clôture ne démontre pas qu’un plan a été exécuté.

Pour activer les suggestions automatiques locales sur les nouveaux incidents, démarrer Ollama avec `qwen3.5:4b` installé, puis lancer `python -m ops86.server --advisor local` (ajouter `--shop` si le profil est disponible). Sans `--advisor`, le diagnostic automatique utilise les règles locales. Le dialogue a son propre sélecteur.

### V9.1.2 · Incidents et comparaison des modèles

Dans [Incidents](http://127.0.0.1:8790/#incidents), les alertes en cours précèdent les dossiers résolus. Filtrer par application ou par état. Cliquer sur une ligne, ou activer le bouton du signal avec Entrée ou Espace. Plusieurs dossiers peuvent rester dépliés pendant l’actualisation. La chronologie distingue l’heure de la première mesure défavorable de l’heure de confirmation et de la clôture. La durée de l’alerte n’est pas une mesure de l’indisponibilité client.

**Comment et pourquoi ?** présente la source, la règle, les mesures et la conclusion. **Solution proposée** distingue une proposition du contrôle diagnostique et d’une correction réellement appliquée. **Retour à la normale** suit les trois observations saines nécessaires pour les dossiers génériques. Si plusieurs mécanismes restent plausibles, aucune correction unique n’est proposée. Les anciens dossiers conservent leurs données d’origine : pas de calcul rétroactif à partir des relevés actuels.

Dans **Prévisions**, choisir une source :

- [Suivi en direct](http://127.0.0.1:8790/#predictions) : estimations linéaires par indicateur, limites et dernière observation. L’état indique aussi les séries incomplètes, périmées ou déjà au seuil. V8.5 compare la dernière minute exploitable à son régime de référence. Ces deux sorties ne sont pas des probabilités d’incident. Les nouveaux dossiers figent la projection disponible avant le premier signal pour la même application, le même service, le même champ et le même seuil, et la référence de la minute précédente si disponible.
- [Comparer les modèles](http://127.0.0.1:8790/#predictions//models) : sélectionner une minute du rejeu synthétique de la boutique. Les trois séries montrent le risque calibré de début de retard dans 5 à 10 minutes. À la minute 47, les estimations sont de 97,0 % (régression logistique V7), 97,5 % (gradient boosting V7) et 98,8 % (gradient boosting V7.5). Le retard débute 7 min 15 s plus tard. Un seul exemple ne mesure pas la précision. Le tableau distingue les marges brutes, les probabilités, les indices Isolation Forest et MAD, le temps de vidage et l’âge de tête projeté. Un résultat absent n’est pas zéro. Les seuils sont ceux de comparaison des études, pas des autorisations d’action.
- [Boutique V7](http://127.0.0.1:8790/#predictions//shop) : ouvrir le profil avec la clé de lecture dans **Boutique V7** puis consulter les scores. La comparaison à la minute exige les modèles locaux vérifiés et suffisamment de télémétrie récente. Le délai FIFO, l’estimation empirique et la résorption spontanée V7.5.4 ont des significations distinctes. Pour les dossiers de retard, seuls les scores publiés 300 à 600 secondes avant le début sont admissibles. Les décisions V7 viennent du journal de la boutique ; les comparaisons complémentaires sont limitées aux 90 dernières publications de la session. Aucun score de la boutique n’est appliqué au CPU du poste ou aux sondes HTTP.

![Comparaison des modèles sur une charge synthétique](evidence/v912-comparison.png)

Pour reproduire le [rejeu publié](../ops86/static/forecast-example.json) avec les dossiers scellés `pilot02` et `reliability01` disponibles, lancer `python -m lab91.compare --verify`. Le générateur utilise la première répétition de test `rising_demand`, les extracteurs temporels de chaque version et les modèles figés. La vérité indépendante est jointe après le calcul des 16 instantanés. Le navigateur lit uniquement le résultat synthétique publié. Les forêts du banc BGL restent spécifiques à leurs journaux et à leur cible.

### V9.1.1 · « Quel impact ? »

La réponse distingue la mesure à la confirmation, l’effet possible sur les personnes et la donnée métier à vérifier. Pour une sonde, le taux porte sur des contrôles HTTP, pas sur les utilisateurs. Un dernier contrôle réussi peut coexister avec un taux d’erreur élevé sur la fenêtre précédente. Le délai de clôture de l’alerte ne prouve pas une indisponibilité de même durée.

Le sélecteur de conversation privilégie NVIDIA si la clé est configurée, sinon Ollama. `--advisor local` donne la priorité à Ollama. Pour utiliser le modèle local déjà installé `qwen3.5:4b`, démarrer le service Ollama sur le poste, par exemple avec `ollama serve` dans un autre terminal. Les mesures apparaissent immédiatement. Si le modèle répond et que sa sortie est acceptée, **Impact possible** affiche son nom et le temps de génération. Le modèle reçoit la catégorie de source, les catégories de signaux et des états qualitatifs, jamais la question, le nom du service, les chiffres, les identifiants ou les documents.

Si le modèle est indisponible ou sa réponse rejetée, le constat reste affiché et l’interface signale le repli. **Règles locales** choisit volontairement une réponse sans inférence. Le choix du conseiller de conversation est indépendant de l’analyse automatique en arrière-plan.

- **Prévisions** : six épisodes par page, groupés par jour, avec filtre par issue. Une interruption de collecte n’est ni une stabilisation ni une prédiction réussie. Ces comptes ne mesurent pas la précision du modèle.
- **Topologie** : sélectionner un composant pour voir sa version, ses dernières mesures, ses liens documentés et ses incidents. Les appels observés concernent les cinq dernières minutes.
- **Suivi en direct** : les graphiques partagent le même intervalle de temps. Les traits verticaux signalent l’ouverture d’un incident ; les liens sous les courbes ouvrent les preuves.
- **Logs en direct** : recherche, surlignage dans le message et filtres de période et de niveau. Les 300 derniers événements de la réponse sont consultables par pages de 10 sur petit écran ou 25 sur grand écran.
- **Connaissances** : rechercher un service, un document ou un seuil dans les contrats. **Apprentissage** affiche la progression vers les huit références du régime.
- **Développement → Laboratoire** : consulter les comparaisons simulées et ouvrir le laboratoire isolé. Les dossiers d’exploitation ne servent pas à lancer ces essais.

Pour tester sur des exemples, lancer `python -m lab88.demo` dans un autre terminal, puis ouvrir [les incidents du catalogue](http://127.0.0.1:8791/#incidents/catalog). Cocher `storefront` puis `catalog`, demander « Ces incidents sont-ils liés ? ». L’appel de 455 ms est inclus dans celui de 520 ms. Cliquer sur `B · E4` pour retrouver l’attente de verrou dans le second dossier. Remplacer `catalog` par `facturation` : aucun lien direct n’est établi. Une comparaison reste temporaire. Un dossier seul conserve les huit derniers échanges. Les événements synthétiques ne sont envoyés qu’au démarrage ; la suspension des approbations après une minute est donc attendue.

## Validation

Contrôles sur navigateur aux largeurs de 320, 390, 768, 1 440 et 1 920 pixels : navigation, mesures, topologie, décision ciblée, dialogue, filtres et pagination. Sur un écran de 390 px, les messages et le bouton d’ouverture des logs sont accessibles sans défilement horizontal. Une confirmation laissée ouverte pendant la perte de fraîcheur s’est désactivée sans enregistrer de décision. La touche Échap rend le focus au bouton du menu mobile.

```cmd
python -m pytest -q tests/v91 tests/v9 tests/v88 tests/v87 tests/v86/test_live.py
```
