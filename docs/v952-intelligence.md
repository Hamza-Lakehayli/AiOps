# V9.5.2 — Distinguer la demande du ralentissement

[Protocole](plans/v952-intelligence.md) · [Agrégats](evidence/v952-queueintel01.json)

**Décision : observation seule, intervention `hold`.** Le traitement
supplémentaire réduit les retards sur la perturbation mixte mais utilise
plus de réserve que la règle simple. Les approbations existantes ne
dépendent pas de ce calcul.

## Lire une file dans la console

Lancer `python -m ops86.server --advisor off` depuis la racine. Inscrire
[renderer.md](../knowledge/cold-start/renderer.md) comme flux documentaire.
Pour le consommateur `rendu` v3, joindre aux observations du
[contrat FIFO](v9-prevention.md) les valeurs simultanées suivantes :

```json
{"queue_depth":40,"oldest_age_s":9.5,
 "queue_window":{"seconds":5,"arrivals":20,"completed":10,"reserve_per_s":3}}
```

Ce fragment complète les champs habituels (périmètre, service, version,
identifiant et instant source). Fournir des fenêtres contiguës de cinq
secondes, horodatées à leur fin. La profondeur doit correspondre à la
profondeur précédente plus les entrées moins les achèvements. Les files
avec abandons invisibles ou comptages incompatibles ne satisfont pas
cette hypothèse. Une lacune, une contradiction ou une observation
partielle réinitialise le contexte. Après dix secondes sans mise à jour,
l’estimation devient périmée. Les 24 fenêtres au maximum sont volatiles.

Dans **Prévisions → Files · analyse conjointe**, trois intervalles
successifs avec croissance de l’âge, de la profondeur et excès des
arrivées confirment la pression. Pour en proposer une explication, le
calcul cherche six intervalles antérieurs consécutifs avec du travail
en attente et un écart d’au plus une tâche entre entrées et fins par
intervalle. Cette comparaison temporaire n’alimente pas les références
saines revues. Une hausse des arrivées de plus de 15 % avec débit traité
stable suggère un afflux ; une baisse de débit de plus de 15 % à demande
stable suggère un ralentissement. Une variation simultanée reste ambiguë.

À débits constants, l’âge de tête augmente approximativement de
`1 − débit traité / arrivées` seconde par seconde. Un écart absolu de
plus de 0,2 avec la pente mesurée empêche la projection. Pour quatre
arrivées et deux fins par seconde, avec un âge de 9,5 s et une limite de
90 s, le délai estimé vaut 161 s. Après préparation il reste 131 s,
hors décision humaine. Ce calcul ne donne pas une probabilité.

## queueintel01 — 40 graines par famille

Les comptes suivants portent sur la première veille de chaque trajectoire
passive. Le premier achèvement tardif est mesuré indépendamment des
estimations. Les mêmes graines sont réutilisées entre variantes et les
familles de collecte ou de disponibilité ne sont pas indépendantes.

| Famille | Pressions détectées | Attribution correcte / abstention | Préavis utiles simple / conjoint |
|---|---:|---:|---:|
| Afflux | 40 | 40 / 0 | 40 / 40 |
| Ralentissement | 40 | 40 / 0 | 40 / 40 |
| Perturbation mixte | 40 | 0 / 40 | 11 / 40 |
| Pic bref | 0 | 0 / 40 | Aucun retard |
| Stable | 0 | 0 / 40 | Aucun retard |
| Coupure | 15 | 0 / 40 | 0 / 0 |
| Réserve indisponible | 40 | 40 / 0 | 40 / 40 |

La marge médiane utile après préparation passe de 22 à 57,5 s sur
l’afflux et de 19 à 51,5 s sur le ralentissement. Sur la perturbation
mixte, elle passe de 2 à 15,5 s sur des dénominateurs différents.
L’estimateur V9.5.1 s’abstient partout : deux points par tranche de
dix secondes au lieu des trois requis. Ce résultat mesure une limite
de couverture à cette cadence, pas une infériorité à cadence égale
de couverture. Les témoins courts ne démontrent pas une diminution
générale des faux positifs de V8.5.

| Famille | Retards passif / simple / conjoint | Secondes de renfort simple / conjoint |
|---|---:|---:|
| Afflux | 47 024 / 0 / 0 | 2 740 / 3 237 |
| Ralentissement | 31 380 / 0 / 0 | 2 279 / 2 970 |
| Perturbation mixte | 88 431 / 34 603 / 9 629 | 4 497 / 4 602 |
| Coupure | 47 024 / 44 383 / 47 024 | 250 / 0 |
| Indisponibilité | 47 024 / 47 024 / 47 024 | 0 / 0 |

La simulation démarre avec 20 tâches et traite dix tâches par seconde
avant perturbation. Le renfort ajoute six tâches par seconde, sous un
bail maximal de 120 s, après 30 s de préparation. Ni pic bref ni témoin
stable ne déclenche de démarrage. Toutes les tâches sont rapprochées.
Le gain sur la charge mixte coûte 105 secondes supplémentaires et la
coupure prive le candidat de tout préavis utile. Le critère de coût
n’est donc pas atteint. Aucun essai n’agit sur un processus client.

```cmd
python -m pytest -q tests/v952
python -m lab952.study run
python -m lab952.study verify
```

Les calculs sont déterministes. Le dossier `artifacts/demo/v952` conserve
le résultat local. Utiliser un nouveau protocole et de nouvelles charges
pour toute modification de la règle.
