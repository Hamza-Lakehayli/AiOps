# THESIS-1 · protocole préalable de la démonstration en direct

Décision initiale : **preuve non établie**. Deux copies vierges de la boutique,
réseaux internes séparés, sans profils hôtes ni redémarrage. Les commandes
simulées sont traitées par les vrais services du projet. Le rendu de rapports
est une extension expérimentale à déclarer au jury. Tester aussi 20 achats
ordinaires et la répétition d’une clé, sans rendu ni anomalie.

## Matrice et limites

Par copie : 1 CPU par service, 256 Mio pour le travailleur sans échange et
64 Mio de stockage temporaire sous quota, distinct du volume des commandes.
Refuser la charge en l’absence de ces limites. Affectation aléatoire après
vérification des deux copies ; alterner les emplacements physiques au sein
de chaque série. Un essai, une seule famille, 240 s maximum dont au moins
60 s de stabilité après charge. Horloge monotone commune ; dates UTC pour
lecture uniquement.

| Famille | Observation indépendante | Seule réponse admise sur la copie protégée |
|---|---|---|
| Mémoire | arrêt inattendu, OOM attesté par le superviseur, perte de progression | cache borné, éviction de pages régénérables, flux |
| Stockage | véritable échec ENOSPC du volume sous quota, sortie et perte de progression | flux et retrait des seuls intermédiaires fermés de cet essai |
| File | réception de tâches terminées après plus de 90 s | un consommateur temporaire, même règle de retrait que FIFO-1 |
| Témoins | trafic normal, pic réversible, dérive bénigne, télémétrie absente, réponse indisponible, interruption brusque sans précurseur | compter abstentions, erreurs et interventions inutiles ; aucun crédit pour un redémarrage |

Graines 4100–4104 uniquement pour calibrer le rendu (objectif 60–120 s
avant épuisement, préavis utile ≥20 s). **Verrou avant test** : publier
version, cadence, taille, débit et durée obtenus sur la machine. Aucun essai
réservé sans cet enregistrement. Dix paires par famille (5100–5109), cinq
par témoin (5200–5204), ordre randomisé, aucune relance sélective. Conserver
les échecs, invalides, absences de preuve et dénominateurs.

## Mesure et verdict

Le détecteur reçoit uniquement les mesures courantes : toutes les 2 s,
au moins 50 % d’occupation, deux projections croissantes fraîches vers 90 %
dans ≤60 s, travail qui avance, limite indépendante, âge ≤5 s. File toutes
les 5 s. Le moteur ne reçoit ni le futur, ni le profil, ni les graines,
ni les résultats du témoin. L’adaptateur ne peut agir qu’une fois sur la
cible autorisée. Exiger une réduction d’au moins 20 % ou 30 s de plateau
sous 90 % avec progression. Vérifier le rétablissement des réglages.

Le témoin externe associe chaque offre aux tentatives client, résultats,
reçus signés `accepted` puis `completed` et empreintes de sortie. Mêmes
offres aux mêmes instants relatifs même après la perte du témoin. Aucun
crédit si les horloges sont incohérentes ou les copies non comparables.
Une panne du témoin ne suffit pas : `préavis < effet < arrêt`, identité
initiale protégée continue, commandes toutes acceptées puis terminées
correctement et stabilité vérifiée. Présenter les quatre issues appariées,
écart de risque et incertitude par graine, erreurs client, durées, coûts,
temps avant mitigation, préavis et retards. Une file ralentie n’est pas
un crash. Le transfert indépendant ne teste que la détection.

Seuil de répétition : ≥8/10 succès attestés dans **chaque** famille de
crash, aucun crash uniquement sous traitement, zéro reçu corrompu ou en
double, aucune action sur témoin sain ou hors cible. Sinon `hold`. La
qualification locale n’autorise aucune intervention en exploitation.
