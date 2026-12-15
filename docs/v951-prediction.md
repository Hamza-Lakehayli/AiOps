# V9.5.1 — Marge de préavis et renfort temporaire

[Protocole](plans/v951-prediction.md) · [Résultats scellés](evidence/v951-forecast01.json)

**Décision : `hold`.** La méthode robuste reste en comparaison. Elle ne
crée ni proposition ni autorisation. Le filtre des notifications V9.1.4
et les dossiers de prévision existants restent les références de la console.

Dans **Prévisions → Modèles en direct → Tendance robuste**, consulter
l’estimation du délai et la marge après 30 secondes de préparation. Par
exemple, une projection à 55,3 s laisse 25,3 s avant prise en compte du
temps de décision. Cette soustraction ne garantit pas un bénéfice.

L’estimateur résume trois fenêtres de dix secondes par les médianes des
dates et des valeurs. Il retient la médiane des trois pentes entre ces
centres. Une série lacunaire, des valeurs contradictoires à date égale,
une inversion, une forte rupture de pente ou une hausse trop faible par
rapport au bruit conduisent à l’abstention. Les points exclus ne servent
pas à l’estimation expérimentale. L’horizon maximal est de trois minutes.

## Prévision sur 210 séries synthétiques

Chaque colonne donne la référence linéaire brute puis la méthode robuste.
L’étude compte les entrées en veille avant regroupement des notifications.
Il ne s’agit pas du nombre de sollicitations reçues par un opérateur.

| Profil (30 séries) | Préavis utiles | Fausses veilles | Autres émissions |
|---|---:|---:|---|
| Montée bruitée | 30 / 30 | 0 / 0 | 345 / 20 répétitions, 0 / 7 tardives |
| Plateau | — | 440 / 69 | — |
| Inversion | — | 202 / 38 | — |
| Dérive bénigne | — | 298 / 203 | — |
| Saut | 0 / 0 | 0 / 0 | 30 franchissements manqués par méthode |
| Mesures rares | 0 / 0 | 0 / 0 | 30 franchissements manqués par méthode |
| Interruption | 0 / 0 | 0 / 0 | 242 / 36 veilles censurées |

En montée, la marge médiane utile passe de 71 à 59 secondes. Les trois
témoins cumulent 940 puis 310 fausses veilles. Chaque famille dépasse
le plafond fixé à une fausse veille pour les trente séries. Les séries
durent 180 s : une veille sans franchissement avant leur fin est comptée
comme fausse sur ce scénario, sans observation au-delà de la fin. Les
graines sont appariées entre méthodes ; les séries ne constituent pas
210 services indépendants.

## Effet simulé sur 120 charges FIFO

La capacité primaire est de dix tâches par seconde. La référence simple
utilise profondeur, âge et débit ; le candidat extrapole le temps avant
une profondeur de 300 tâches. Un départ nécessite une capacité disponible
et une pression encore présente après préparation. Le renfort fournit six
tâches par seconde pendant au plus 120 s, avec arrêt à vidange. Une tâche
est tardive au-delà de 30 s. Aucune commande externe n’est exécutée.

| Charge | Tâches par bras | Retards passif / simple / robuste | Secondes de renfort simple / robuste |
|---|---:|---:|---:|
| Hausse progressive | 87 131 | 30 223 / 0 / 0 | 2 395 / 2 973 |
| Afflux brusque | 76 511 | 30 236 / 0 / 0 | 1 820 / 2 007 |
| Pic bénin | 60 131 | 0 / 0 / 0 | 0 / 0 |
| Capacité indisponible | 87 131 | 30 223 / 30 223 / 30 223 | 0 / 0 |

Les 30 demandes par stratégie en indisponibilité ont produit zéro
démarrage. Les deux stratégies traitent toutes les tâches et évitent
les mêmes retards lorsque le renfort est disponible. Le candidat consomme
765 secondes supplémentaires. La stricte supériorité exigée échoue.
Ce résultat ne remplace ni `reserve01` ni la campagne sur boutiques réelles
de laboratoire. Une modification des seuils exigera de nouvelles charges.

## Reproduction dans Windows CMD

```cmd
python -m pytest -q tests/v951
python -m lab951.study run
python -m lab951.study verify
```

`run` conserve la première publication locale sous `artifacts/demo/v951`.
`verify` contrôle les empreintes et refait les calculs déterministes.
Un contrôle logiciel réussi confirme la reproduction du refus de promotion.
