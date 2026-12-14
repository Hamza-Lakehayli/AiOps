# Operator readiness — point de départ

14 décembre 2026 · code `9ce1ddf`, revue et [plan](plans/operator-readiness.md)
`b16267c`. Windows, Python 3.13.0, Node 25.1.0. Les reproductions utilisent des
répertoires temporaires et une horloge contrôlée, sans inscription de service.

## Reproductions avant modification

Sur une sonde limitée à 500 ms, un 404 rapide suivi deux secondes plus tard
d’un 200 de 750 ms ouvre à tort un incident de durée. Deux 503 espacés de
22 s ouvrent aussi un incident malgré la péremption. Dans les deux cas la
proposition est éligible. Deux 404 produisent un incident mais le taux affiché
est de 0 : il ne compte que les 5xx.

Sur 29 succès suivis d’un 503 puis d’un succès à intervalles de 2 s, la
fenêtre glissante dépasse bien la limite de 2 % deux fois (1/30). Il faut
distinguer ces deux observations du taux de deux requêtes en échec.

## Contrôles de référence

- `python -m pytest -q tests -rs --tb=short` : 407 réussites, 8 tests ignorés
  en 95,39 s. Cinq nécessitent Kafka réel ; trois nécessitent Kafka, MinIO
  ou Spark. Même périmètre que dans la revue.
- `python -S -m lab88.replay` : 120 lectures historiques, 6 verrous étayés,
  6 lenteurs sans verrou distinguées et aucune alerte sur les 12 témoins.
- `python -m lab91.compare --verify` : 16 instantanés synthétiques conformes.
- `python -m lab9.study verify --study reserve01` et `python -m lab9.audit` :
  version scellée vérifiée, 2 176 paires.
- `python -S -m lab9.transfer` : abstention sur 2 712 observations enregistrées.
  Aucune nouvelle expérience de transfert.
- Moteur Linux de Docker inaccessible. Le test de connexion Kafka échoue ;
  aucun service MinIO détecté sur le port local standard. Le port local
  d’Ollama répond. `python -m ops8.nvidia check` indique une clé configurée
  sans appel réseau. Les essais d’inférence sont séparés des tests hors ligne.

Ces vérifications ne prouvent ni la prévention d’un arrêt de processus ni
l’efficacité du détecteur en production.
