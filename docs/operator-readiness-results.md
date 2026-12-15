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

## Essais en direct · 15 décembre 2026 · décision `hold`

[Protocole préenregistré](thesis-live-protocol.md) · [Démonstration](thesis-demo.md)
· [Transfert de détection](thesis-transfer.md) · [Rejeu historique](bgl-continuous.md)

`python -m lab_thesis.run --campaign` : 60 tentatives, 60 dossiers témoins
et 60 résultats locaux. Identifiant `campaign-b5c67099ebfd482c9d57cce7ac6f06b0`,
SHA-256 de `summary.json` :
`902bae0d4b53513c4cc2ad3df9e97ff70e3129874fd50ce5778dad564a46e87a`.
Le dossier `artifacts/demo/thesis/` est local, non publié. Les décisions
reposent sur les identités des processus, les sorties observées, les mesures
de limite, les requêtes réelles, les reçus vérifiés et les empreintes des
rapports. Ce sont des boutiques expérimentales avec un moteur de rendu
ajouté à la boutique de référence, pas des incidents de clients.

| Famille | Les deux sortent | Témoin seul | Protégé seul | Aucun | Invalides | Préventions créditées |
|---|---:|---:|---:|---:|---:|---:|
| Mémoire | 0 | 10 | 0 | 0 | 0 | 10/10 |
| Stockage | 1 | 9 | 0 | 0 | 0 | 8/10 |
| File | 0 | 0 | 0 | 8 | 2 | aucune intervention |
| Sain / pic / dérive | 0 | 0 | 0 | 15 | 0 | aucune intervention |
| Mesures absentes | 5 | 0 | 0 | 0 | 0 | aucune intervention |
| Réponse indisponible | 5 | 0 | 0 | 0 | 0 | aucune intervention |

Cinq interruptions volontaires supplémentaires sont exclues du tableau des
crashs : aucune action, aucun crédit. Les paires invalides restent dans les
dénominateurs d’essai mais hors des sommes de reçus des paires vérifiables.
Le contrôle « mesures absentes » masque le flux pendant la pression ; le
contrôle « réponse indisponible » désactive la capacité d’intervention.

| Famille | Offertes par bras | Acceptées témoin / protégé | Terminées témoin / protégé | Erreurs client témoin / protégé | P95 client médian (ms) |
|---|---:|---:|---:|---:|---:|
| Mémoire | 2 400 | 2 400 / 2 400 | 1 780 / 2 400 | 0 / 0 | 99,60 / 95,80 |
| Stockage | 2 400 | 2 382 / 2 384 | 1 675 / 2 295 | 18 / 16 | 65,27 / 63,05 |
| File, huit paires | 1 680 | 1 680 / 1 680 | 1 680 / 1 680 | 0 / 0 | 97,82 / 98,48 |

- **Mémoire** : 10 interventions, préavis médian de 47,15 s avant sortie,
  effet observé après 2,00 s en médiane, 877,89 s cumulées en mode modifié.
  Les dix témoins ont subi un arrêt mémoire corroboré ; les dix processus
  protégés ont traité toutes les commandes.
- **Stockage** : 10 interventions, préavis médian de 39,16 s, délai médian
  de 2,01 s, durée cumulée 880,89 s (jusqu’à la fin d’observation si retour
  absent). Graine 5102 : les deux processus sortent de manière non classée,
  sans preuve de saturation du volume. Graine 5101 : le témoin subit bien
  ENOSPC et le protégé survit, mais seulement 239/240 commandes aboutissent.
  Aucun crédit pour ces deux paires. Succès : 5100 et 5103–5109.
- **File** : le planificateur ne voit pas de vidage suffisant avec un renfort
  de capacité égale à l’excès de débit. Aucune activation, 415 retards contre
  414, donc aucun bénéfice attribuable. Les graines 5104 et 5105 échouent au
  rapprochement des reçus. Les résultats FIFO-1 simulés restent séparés.
- **Témoins** : aucune activation sur les 30 paires de contrôle. La perte
  de télémétrie ou d’action disponible laisse les deux bras vulnérables.

La différence de risque de sortie (témoin moins protégé) vaut 1,00 pour la
mémoire et 0,90 pour le stockage. Intervalles bootstrap appariés à 95 % par
graine : [1,00 ; 1,00] et [0,70 ; 1,00]. Le premier intervalle est dégénéré
car les dix différences observées sont identiques. Ces petits échantillons
ne garantissent pas une prévention parfaite. La survie seule ne valide pas
l’intégrité du travail. Les deux seuils de 8/10 sont atteints mais les deux
paires de file invalides interdisent une qualification globale.

**Transfert** : trois nouvelles instances PostgREST/PostgreSQL, 360 lectures,
36/36 épisodes persistants détectés, aucune alerte sur les 36 témoins.
Ce transfert vérifie la détection, pas le mécanisme de prévention.

### Vérification finale

`python -m pytest -q tests -rs --tb=short` : **508 réussites, 8 tests
optionnels ignorés** en 87,03 s. Les cinq tests Kafka ont aussi été joués
séparément ; les trois essais MinIO/Spark ne sont pas qualifiés. Sous charge
simultanée, un contrôle chronométré de V9 a parfois retiré le renfort pour
dégradation avant le délai d’absence de progression ; conserver cette
limite du banc de tests. Le contrôle passe sans charge concurrente.
Les empreintes de `lab_readiness.evaluate` et les 36 groupes de
`lab_readiness.trial --verify` ont été reproduits. Le recalcul du tableau
à partir des 60 fichiers `result.json` correspond au rapport de campagne.
Les essais de présentation, distincts des graines réservées, figurent
dans le [journal de soutenance](thesis-demo.md#répétitions-navigateur-du-15-décembre).

**Décisions séparées** : parcours logiciel vérifié en local ; transport et
parité BGL vérifiés ; transfert de détection vérifié sur PostgREST seulement ;
seuils de prévention mémoire et stockage atteints dans cet essai contrôlé ;
atténuation de la file non démontrée ; qualification globale et passage en
exploitation suspendus. La suite doit expliquer les reçus absents et comparer
une politique de file révisée sur une nouvelle partition, sans ajustement
sur les graines réservées déjà utilisées.
