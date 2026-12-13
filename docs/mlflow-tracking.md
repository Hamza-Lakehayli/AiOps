# Suivi local des expériences BGL avec MLflow

MLflow est inclus dans le fichier `requirements.txt` à la racine. Si cet environnement est déjà installé, utiliser son Python depuis la racine du projet, dans PowerShell :

```powershell
$python = '.\.venv-logml\Scripts\python.exe'
```

Pour une installation de suivi indépendante, utiliser plutôt :

```powershell
py -3.13 -m venv .venv-mlflow
$python = '.\.venv-mlflow\Scripts\python.exe'
& $python -m pip install -r requirements-mlflow.txt
```

Démarrer le serveur avec le Python choisi :

```powershell
New-Item -ItemType Directory -Force artifacts/logml/mlflow | Out-Null
& $python -m mlflow server --host 127.0.0.1 --port 5000 --workers 1 --backend-store-uri sqlite:///artifacts/logml/mlflow/tracking.db --artifacts-destination artifacts/logml/mlflow/artifacts
```

Dans un autre terminal, redéfinir `$python` avec le même chemin, puis :

```powershell
& $python -m logml.tracking publish
```

Ouvrir <http://127.0.0.1:5000/>. Les trois expériences `bgl-v1`, `bgl-v3` et `bgl-qwen` contiennent au total dix runs à partir des rapports existants. Comparer les variantes **dans le même protocole et sur le même split/panneau**. Un rappel absent n’est pas zéro ; vérifier l’effectif couvert. Les résumés agrégés et les empreintes sont associés aux runs. Les logs bruts, poids et sorties Qwen individuelles ne sont pas publiés.

La commande se relance après une nouvelle évaluation. Avec le même contenu, elle réutilise les runs terminés ; exécuter une seule publication à la fois. Pour arrêter ce serveur, utiliser Ctrl+C dans son terminal : le rejeu et le stockage analytique Spark/Delta ne dépendent pas de lui.

La recette locale a retrouvé les dix mêmes identifiants après redémarrage, avec un seul résumé agrégé par run. L’import d’une copie modifiée a été vérifié dans une expérience de recette isolée. Le bouton rapide a traité les 35 logs BGL et calculé 773 décisions alors que le serveur de suivi était arrêté.
