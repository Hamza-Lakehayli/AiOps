# Préparation opérateur · bilan

[Revue](operator-readiness-review.md) · [Plan](plans/operator-readiness.md) · [Feuille de route](ROADMAP.md)

## Logiciel · 14 décembre 2026

Windows, Python 3.13.0, Node 25.1.0, Chrome local. Les essais ont utilisé
des dossiers temporaires. [Référence](operator-readiness-baseline.md) :
407 réussites, huit tests d’intégration ignorés. Le moteur Linux de Docker
était inaccessible au premier contrôle. Après démarrage, les cinq tests
Kafka optionnels ont réussi séparément (`LOGML_DEMO_REAL_KAFKA=1`, 478,66 s).
Les trois essais MinIO/Spark restent non vérifiés.

Le 15 décembre, le [rejeu historique complet](bgl-continuous.md) sur Kafka
a rapproché 482 331 événements uniques et 379 243 décisions après pause
et interruption du consommateur. La règle anticipe 23/78 épisodes avec
préavis évaluable et 23/1 592 au total. Aucun crédit de prévention.

`python -m pytest -q tests -rs --tb=short` : **452 réussites, 8 tests
ignorés** (5 Kafka, 3 lakehouse) en 103,18 s. Les scripts de la console
passent `node --check`. Liens locaux et `git diff --check` vérifiés.

Depuis la racine, lancer `python -m ops86.server` hors ligne ou
`python -m ops86.server --advisor nvidia` pour la priorisation automatique.
Un processus déjà lancé avec `--advisor local` reste sur Ollama jusqu’à son
redémarrage. Dans **Incidents**, cocher deux dossiers et demander
« Ces incidents sont-ils liés ? », « Lequel vérifier en premier ? » ou
« Comparer les impacts ». Le [parcours navigateur](operator-journey-checks.md)
donne les mesures de disposition, la navigation et les contrôles négatifs.

### Assistance

`python -m ops8.nvidia probe` : connecté. `python -m lab88.demo --port 18791 --advisor nvidia`
sur incidents synthétiques, sans envoi des dossiers. Durées en ms :

| Service | Classement | Impact | Résolution |
|---|---:|---:|---:|
| catalog | accepté 4 282 | accepté 3 445 | sélection acceptée 1 879 |
| facturation | accepté 1 214 | rejeté 3 588 | sélection acceptée 2 268 |

Le classement et la sélection de preuve laissent la formulation aux règles.
Pour l’impact rejeté, seul le constat local est affiché. Ces six appels ne
mesurent pas la qualité générale du modèle. Le mode `--advisor off` et
**Règles locales** restent disponibles ; les comparaisons de liens ne font
aucun appel externe.

### Mesures séparées

- `python -m lab_readiness.evaluate` : [préavis et bruit](early-warning-evaluation.md).
  Veille à 10 s avant un franchissement à 80 s sur la rampe propre. Aucun
  préavis sur le saut. Sous bruit, 92 réémissions sur le profil progressif.
- `python -m lab_readiness.trial --verify` : 36 groupes, 30 graines par
  groupe, quatre bras, reçus rapprochés. [Verdict FIFO-1 : hold](v9-prevention.md).
  À 15 s en visibilité complète, le moniteur réduit les retards face au
  passif mais en laisse 6 148 de plus que la règle simple.
- `python -m lab_readiness.trial --smoke` : lots fixes réels, 41 → 0 et
  41 → 41 avec renfort bloqué ; témoin bénin sans démarrage. Ce résultat
  ne démontre pas la prévention d’un arrêt de processus.
- `python -S -m lab88.replay` : 120 reçus historiques. `python -m lab91.compare --verify` :
  16 instantanés. `python -m lab9.study verify --study reserve01` et
  `python -m lab9.audit` : version d’origine intacte, 2 176 paires.
  `python -S -m lab9.transfer` : 2 712 abstentions, zéro action. Le code
  `ops9.shadow` a changé (retrait d’une estimation contredite), pas les
  données ni les résultats archivés.

Les décisions sur 8790 sont enregistrées sans exécution. Un retour à la
normale n’établit pas qu’une intervention en soit la cause.
