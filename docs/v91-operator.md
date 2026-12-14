# V9.1 — Parcours opérateur

[Plan](plans/v91-operator-experience.md) · [Console](live-monitoring.md) · [Diagnostic](v88-investigation.md) · [Prévention](v9-prevention.md)

Dans Windows CMD, à la racine du dépôt :

```cmd
call .venv\Scripts\activate.bat
python -m ops86.server --shop --advisor nvidia
```

Omettre `--shop` sans profil V7 et `--advisor nvidia` pour les analyses automatiques hors ligne. Après une mise à jour, redémarrer le processus puis actualiser le navigateur. Le sélecteur de thème conserve uniquement la préférence clair/sombre de cette origine.

## De l’alerte à la décision

1. Dans [Vue d’ensemble](http://127.0.0.1:8790/#home), les quatre compteurs ouvrent les applications, incidents, prévisions et décisions. **À votre attention** montre les priorités. Les mesures du poste et les processus se trouvent sous les applications. Le badge **En direct** décrit la collecte du poste ; chaque service possède son propre état.
2. Dans [Activité des agents](http://127.0.0.1:8790/#activity), filtrer par application et étape. Les dates proviennent des dossiers enregistrés. Les spécialistes sont synthétisés au moment où le registre de preuves est produit. Les anciens dossiers ne reçoivent pas de dates estimées pour les étapes manquantes.
3. Dans **Incidents**, **Preuves et questions** ouvre une page dédiée. Les mesures et le dialogue restent visibles ensemble sur grand écran. Les liens mènent aux logs, aux dossiers de la même trace ou au plan exact. Le dossier se met à jour sans remplacer le champ de saisie.
4. Dans [Prévention](http://127.0.0.1:8790/#prevention), le signal concordant doit dater d’au plus 10 s pour le poste, les sondes HTTP et les prévisions, ou 60 s pour les flux documentés. Un changement de signal, un premier relevé normal ou un redémarrage suspend l’approbation de l’incident jusqu’à une nouvelle observation concordante. Le serveur contrôle de nouveau la fraîcheur à la confirmation. Le refus reste disponible sur les plans en attente. Aucune décision sur 8790 ne déclenche de commande.

![Dossier synthétique du catalogue, preuves et dialogue en mode sombre](evidence/v91-investigation.png)

## Explorer sans perdre le contexte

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

Pour tester sur des exemples, lancer `python -m lab88.demo` dans un autre terminal, puis ouvrir [les incidents du catalogue](http://127.0.0.1:8791/#incidents/catalog). Les événements synthétiques ne sont envoyés qu’au démarrage ; la suspension des approbations après une minute est donc attendue.

## Validation

Contrôles sur navigateur aux largeurs de 320, 390, 768, 1 440 et 1 920 pixels : navigation, mesures, topologie, décision ciblée, dialogue, filtres et pagination. Sur un écran de 390 px, les messages et le bouton d’ouverture des logs sont accessibles sans défilement horizontal. Une confirmation laissée ouverte pendant la perte de fraîcheur s’est désactivée sans enregistrer de décision. La touche Échap rend le focus au bouton du menu mobile.

```cmd
python -m pytest -q tests/v91 tests/v9 tests/v88 tests/v87 tests/v86/test_live.py
```
