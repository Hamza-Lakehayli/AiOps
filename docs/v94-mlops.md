# V9.4 — Évaluation automatisée hors ligne

[Protocole](plans/v94-mlops.md) · [27 fiches scellées](evidence/v94-scorecards01.json) · [CI](ci.md)

**Décision : suivi local uniquement.** Les fiches recalculent des indicateurs
sur des campagnes historiques. Elles ne constituent pas une nouvelle mesure
de la version en exploitation. Elles n’entraînent ni modèle ni intervention.
L’[essai utilisateur V9.3.3](v933-coverage.md#essai-utilisateur) reste à réaliser.

## Reproduire depuis Windows CMD

À la racine du dépôt avec Python 3.13 :

```cmd
python -m lab94 verify
python -m lab94 evaluate
```

`verify` contrôle les quatre empreintes d’entrée, recalcule les fiches,
crée si nécessaire le dossier local `artifacts/demo/v94/scorecards01`,
puis compare le résultat et le sceau à la publication. `evaluate` affiche
le JSON. Ces deux commandes fonctionnent sans serveur ni dépendances MLOps.
Sur le poste détenant les archives privées, `python -m lab94 evaluate --originals`
vérifie aussi les inventaires scellés de V7.5, V8.2 et V9 et compare les
rapports aux agrégats publiés. V8.5 dispose d’une empreinte du fichier
publié et de références aux entrées, sans sceau de publication équivalent.
Ne pas réutiliser `scorecards01` pour des entrées ou un calcul différents.

## Lire les résultats

| Famille | Fiches | Unité et résultat significatif |
|---|---:|---|
| [Détection](v85-learning.md) | 4 | Minutes admissibles. Le F1 passe de 33,33 % à 80,32 % en routage et 79,68 % en rendu, mais 100 des 240 minutes normales sont signalées avec apprentissage. |
| [Prévision](v75-results.md) | 8 | Épisodes de retard. En trafic alterné dégradé, V7.5 anticipe 305/480 épisodes. V7 n’émet rien ; sa précision est indéfinie. |
| [Diagnostic](v82-investigation.md) | 3 | Douze cas synthétiques, neuf attribuables. Premier choix correct : 9/9 pour la référence, 8/9 pour le modèle, 9/9 avec repli. Deux réponses du modèle sont indisponibles pour le classement. |
| [Prévention](v9-prevention.md) | 12 | Quatre régimes, trois bras sélectionnés par régime. Le retrait sur mesure laisse moins de tâches tardives que le candidat dans les quatre régimes. |

Pour la détection et la prévision, F1 = 2 × succès / (émissions + positifs).
Les fenêtres d’une même panne et les variantes d’une même charge ne sont
pas indépendantes. Le coût du renfort est exprimé en secondes-consommateur,
la préparation séparément. Le diagnostic fournit une latence au 95e centile
de 2,762 s pour le modèle. Faute de facture ou de relevé de jetons, le coût
monétaire d’inférence reste `null` ; les métriques non mesurées sont omises
dans MLflow et conservées comme inconnues dans les fiches.

## Suivi et planification facultatifs

Dans un environnement dédié contenant les dépendances du `requirements.txt`
racine, sans profil Prefect distant, choisir l’une des commandes :

```cmd
python -m lab94 publish
python -m lab94 tick
python -m lab94 schedule
```

* `publish` force une vérification et une publication. Le client MLflow
  écrit dans `artifacts/demo/v94/tracking.sqlite` ; les résumés sont dans
  `reports/` sous ce même répertoire. Les quatre expériences commencent
  par `aiops94-`. Une clé de contenu réutilise les exécutions terminées.
* `tick` exécute le cycle horaire avec Prefect local. `schedule` exécute
  le premier cycle immédiatement puis reprend à l’heure UTC suivante
  tant que la commande reste ouverte. Arrêt par Ctrl+C. Deux nouvelles
  tentatives espacées de deux secondes sont prévues en cas d’erreur.
* `schedule.sqlite` sérialise les publications et enregistre le dernier
  créneau réussi. Après redémarrage, les créneaux intermédiaires manqués
  sont dénombrés et regroupés dans une vérification actuelle des mêmes
  entrées immuables. Aucun historique fictif n’est créé. Le premier
  démarrage n’invente pas de créneaux antérieurs.

Le processus de supervision ne dépend pas du planificateur. La commande
de planification refuse une URL d’API Prefect configurée ; utiliser un
profil local vierge. La télémétrie des outils est désactivée par le lanceur.
Seules des données agrégées autorisées sont destinées au suivi expérimental.

## Vérifications effectuées

```cmd
set AIOPS_MLOPS94=1
python -m pytest -q tests/v94 -rs
```

Le contrôle d’intégration a utilisé MLflow 3.18.0, Prefect 3.9.0,
Pandera 0.36.0 et pandas 3.1.2. Une interruption après quatre écritures
validées a déclenché une reprise Prefect. Les quatre identifiants ont été
réutilisés. Une avance simulée de quatre heures puis une publication
forcée ont laissé 27 exécutions terminées et 27 résumés. Les créneaux
manqués ont été testés avec une horloge contrôlée, sans attendre quatre heures.

Les tests refusent une source altérée, des effectifs impossibles, une
colonne supplémentaire, une famille inconnue ou un droit d’action. Une
panne simulée du processus de publication entre deux observations HTTP
n’a pas empêché l’ouverture du dossier local. Les contrôles de lots
portent sur les agrégats de ce protocole ; ils ne qualifient pas un
entraînement sur de nouvelles données d’entreprise.
