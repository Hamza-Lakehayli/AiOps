# Transfert indépendant de la détection

Révision de supervision `c39190c`, 14 décembre 2026. Exécuter
`python -m lab_thesis.transfer --fresh --repetitions 3` avec le moteur
Linux Docker. Chaque répétition utilise un projet aléatoire, sans port
publié ; ses volumes sont retirés à la sortie. Le pilote de vote interdit
de franchir une tranche UTC de six heures pendant les 18 minutes de mesure.
Si la première répétition franchirait cette limite, utiliser pour les trois
répétitions le repli prévu PostgREST/PostgreSQL avec réponses contrôlées
par lecture de la ligne attendue et mesure indépendante des attentes SQL.
Le moniteur ne voit que les événements, dans leur ordre d’observation.
Les étiquettes sont jointes après passage des mesures dans le candidat.
Les résultats archivés ne sont pas réutilisés. Cet essai ne déclenche pas
d’intervention et ne qualifie pas la prévention d’un crash.

## Mesures neuves

La fenêtre initiale chevauchait minuit UTC. Après vérification d’une voix
réconciliée dans un nouveau laboratoire Voting, trois collectes **PostgREST
et PostgreSQL** ont été effectuées suivant le repli prévu. Identifiants
éphémères et empreintes des heures de fin (SHA-256) :

| Essai | Empreinte | Lectures | Délai de confirmation |
|---|---|---:|---:|
| `07061e0b08bb4a49a6ada95fd6a3c76a` | `75cd914a94e600479bf508340b66d7386225f96d67e730b9e1dcc85fa5a07090` | 120 | 0,926–0,980 s |
| `7335b4d2f8684d6aa4d63e5165f83910` | `7f4cf5afa0541c975faedcdc15da1757ccc4430ea870a798f430828ed541509c` | 120 | 0,932–0,986 s |
| `2f351e8e8bba413398dccb3ebb73c6ff` | `18e1eb84390f628306a03335616feeb7141bf02ba42414d5ed34654aa078fe7b` | 120 | 0,923–0,955 s |

Sur 360 réponses vérifiées, le seul service instrumenté `catalog` a été
détecté sur 36/36 épisodes soutenus ; les 18 attentes de verrou sont
distinguées des 18 lenteurs de même durée sans verrou. Aucune confirmation
sur les 18 perturbations brèves ou les 18 témoins normaux. Chaque essai
compte 84/120 lectures sans mesure d’attente pendant la requête : 60 témoins
et 24 lectures en fin d’épisode. Une mesure absente ne signifie pas zéro.
L’intervalle est mesuré du début de la première requête à la fin de celle
confirmant l’incident. Le classement interservices en charge n’a pas été
évalué dans cette variante à service unique.
