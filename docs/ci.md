# Vérifications continues

Le workflow [Console contracts](../.github/workflows/ci.yml) vérifie Linux
et Windows sur les demandes de fusion et les envois vers `main`, `production-vision` ou les
branches `plan/v9*`. La matrice utilise uniquement la lecture du
dépôt, Python 3.13, Node 24 et les versions exactes des dépendances de la
console et des tests dans `requirements.txt`. Les références des trois
actions correspondent aux tags indiqués, vérifiés par `git ls-remote`.
L’installation légère évite de télécharger PyTorch, Spark ou des poids de
modèles. Aucun accès à un compte client, à Docker, aux expériences locales
ou aux secrets de déploiement n’est nécessaire.

Pour reproduire depuis Windows CMD à la racine, avec les dépendances installées :

```cmd
node --check ops86/static/live.js
node --check ops86/static/operator.js
node --check ops86/static/signals.js
python -m pytest -q tests/v961 tests/v96 tests/v952 tests/v951 tests/v95 tests/v94 tests/v933 tests/v932 tests/v931 tests/v93 tests/v92 tests/v91 tests/v9 tests/v88 tests/v87 tests/v86/test_live.py -rs
python -m lab94 verify
python -m lab951.study run
python -m lab951.study verify
python -m lab952.study run
python -m lab952.study verify
```

Exiger les deux plateformes vertes pour la révision proposée avant fusion.
Pour la vérification complète séparée, installer `requirements.txt` en entier,
puis `python -m pytest -q tests -rs --tb=short`. Les essais nécessitant des
services réels relèvent de la qualification locale sur ressources jetables ;
signaler distinctement les contrôles ignorés. Le client Kafka permet les
tests hors ligne des reçus. Les cinq tests avec services externes
(Collector, trois Kafka, stockage) sont activés [en local](v93-storage.md#verification).
Les deux essais [MLOps](v94-mlops.md) utilisent `AIOPS_MLOPS94=1`
dans un environnement séparé. La CI légère recalcule les fiches sans ces outils.

Une fois la matrice verte, le travail Linux `delivery` active le Collector,
Kafka et les magasins jetables, puis vérifie le [paquet V9.6](v96-delivery.md)
dans Chrome et teste le [domaine Keycloak](v961-keycloak.md) jetable.
Le scan porte sur l’archive de l’image de la console, sans montage de la
socket Docker. Les demandes de fusion ne publient pas de livrable.
