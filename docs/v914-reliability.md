# V9.1.4 — Fiabilité de la prévention

[Protocole préalable](plans/v914-prevention-reliability.md) · [Correction de la veille](plans/v914-warning-followup.md)
· [Résultats agrégés](evidence/v914-reliability.json) · [Campagne initiale](operator-readiness-results.md)

**Décision : `limited_lab_pass` pour six nouvelles paires.** La campagne
initiale reste `hold`. Il s’agit d’un essai sur le même poste avec de
nouvelles commandes, pas d’une estimation d’efficacité en production. La
console 8790 est en observation et revue humaine uniquement.

## Ce que montrent les anciens reçus

Les clés des réponses 201 correspondent aux reçus d’acceptation dans les
huit bras réexaminés. Les sorties 1 non classées ne permettent pas de
déduire rétrospectivement une cause système.

| Graine | Constat |
|---|---|
| File 5104 | Un rapport du témoin sans reçu de fin ; 129 commandes acceptées non terminées côté témoin et 141 côté protégé. Deux sorties 1 non classées. |
| File 5105 | Un rapport sans reçu de fin côté protégé ; 144 commandes acceptées non terminées. Le témoin termine les 210. |
| Stockage 5101 | Une réponse 503 côté protégé. Les 239 commandes acceptées sont terminées mais l’offre de 240 n’est pas entièrement honorée. |
| Stockage 5102 | 18 réponses 503 côté témoin et 15 côté protégé. Les deux processus sortent sans preuve OOM ou ENOSPC. |

Dans le moteur expérimental, le rapport, la fin de tâche et le reçu sont
désormais écrits sous une même transaction après contrôle du bail, du
propriétaire et de l’époque de la tâche. Une erreur de reçu annule aussi
le rapport. Les seules reprises SQL concernent les contentions temporaires.
Une requête sans réponse, 503 ou 504 peut être renouvelée **une fois**
avec la même clé ; les statuts initiaux sont conservés. Aucun essai suivant
n’a nécessité de nouvelle tentative HTTP. Les tests couvrent cette voie ;
les nouvelles paires ne mesurent donc pas son gain réel.

## Capacité et confirmation

L’alerte de profondeur ne dépend plus d’un dépassement simultané de l’âge
de tête. Deux observations fraîches d’une même règle sont nécessaires.
Un âge reçu seul ne peut pas emprunter une ancienne profondeur pour déclarer
un engorgement conjoint. Le calcul de capacité utilise les observations
de la file, indépendamment du battement du travailleur, qui doit rester frais.

Après trois fenêtres en hausse avec traitement effectif, le planificateur
considère aussi un renfort qui stabilise la file. Il projette les tâches
après 30 s de préparation et estime le temps de service en divisant la
profondeur projetée par la capacité correspondante. Si le scénario passif
dépasse l’échéance, le scénario assisté doit rester sous cette échéance au
début et à la fin du bail. Les deux débits sont supposés constants. Le
laboratoire revalide le signal, limite le bail à 180 s, mesure le travail
du renfort et vérifie son retrait.

## Six paires nouvelles · révision `e6ed5b3`

| Charge | Graine | Terminées témoin / protégé | Retards témoin / protégé | Résultat |
|---|---:|---:|---:|---|
| File | 7140 | 210 / 210 | 45 / 0 | 83 tâches par le renfort |
| File | 7141 | 210 / 210 | 44 / 0 | 83 tâches par le renfort |
| File | 7142 | 210 / 210 | 44 / 0 | 84 tâches par le renfort |
| Stockage | 7143 | 170 / 240 | — | ENOSPC du témoin, préavis 39,10 s |
| Stockage | 7144 | 170 / 240 | — | ENOSPC du témoin, préavis 39,11 s |
| Sain | 7145 | 30 / 30 | 0 / 0 | Aucune intervention |

Pour chaque file : estimation vers 15 s, activation observée vers 46 s,
incident témoin vers 85 s, retrait confirmé entre 142 et 144 s. Sur les
trois paires, 630 commandes par bras, **133 retards contre zéro** ; aucun
reçu manquant ni dupliqué. Pour le stockage, les deux travailleurs protégés
conservent leur identité, terminent toutes les commandes et restaurent leur
configuration. Pas de nouvelle mesure mémoire dans cette série.

## Répétitions de veille

Le premier filtre (7100–7119) réduit les répétitions en montée de 94 à 43,
mais ramène les propositions utiles de 20/22 à 12/22. Il a été écarté.
La révision suivante dissocie la notification de la confirmation. Après
retrait, une projection similaire reste discrète au plus 60 s. Passage au
niveau imminent, hausse de huit points de pourcentage du seuil, perte de
couverture, franchissement ou dix secondes d’imminence continue lèvent le
filtre. Les propositions expirées ne redeviennent jamais valides.

Sur la série distincte 7200–7219, la référence et le candidat font face aux
mêmes entrées. Première veille à 10 s sur la rampe propre. Les répétitions
sur rampe bruitée passent de **97 à 51**, les fausses veilles sur plateau
de **187 à 62** et sur inversion de **58 à 20**. Les deux variantes
anticipent les 21 franchissements en rampe, avec 40 s de préavis médian
pour les propositions. Il reste **26 fausses propositions sur plateau**
et 12 propositions répétées sur rampe dans les deux variantes. Les sauts
brusques et les échecs HTTP sans précurseur n’ont pas été anticipés. Les
intervalles aveugles ne rapportent aucun succès.

## Vérifier depuis Windows CMD

```cmd
python -m pytest -q tests/readiness/test_reliability.py tests/readiness/test_resource_watch.py
python -m lab_readiness.trial --verify
python -m lab_readiness.reliability audit
python -m lab_readiness.reliability verify
```

La suite `python -m pytest -q tests -rs --tb=short` a donné **522 réussites
et 8 tests d’intégration ignorés** (Kafka et lakehouse). Dans Chrome, la
fixture isolée a montré la limite de profondeur seule, l’estimation de
stabilisation à débit constant et « Répétition filtrée » sans erreur console.

Le test FIFO-1 utilise explicitement son ancien contrôleur. `audit` et
`verify` nécessitent les dossiers locaux d’origine et comparent les
enregistrements aux résultats publiés ; ils ne rejouent pas les charges.
La commande de collecte `python -m lab_readiness.reliability live` est à
usage unique et refuse un dossier existant. Pour une démonstration avec
une autre graine, suivre le [guide de soutenance](thesis-demo.md).
