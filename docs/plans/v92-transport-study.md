# transport01 · protocole avant mesure

Pas d’inférence distante ni de cible opérationnelle. Mesure sur un seul
poste Windows, Python 3.13, 8 processeurs logiques, environ 16 Gio de RAM.
Un seul processus d’analyse, un topic à une partition ; Kafka 4.1.1 dans
un projet jetable unique, stockage et ports distincts de BGL et V7.

1. Pour chaque débit offert de **5 et 20 événements/s pendant 10 s**, créer
   deux contrats de même service/version mais d’espaces distincts. Présenter
   aux deux transports les mêmes identifiants et valeurs, aux mêmes instants.
   Série fixe de dix mesures par service : deux occupations élevées puis
   huit normales. Alterner les applications et les phases, pour détecter les
   fuites. Vérifier les transitions et les déclencheurs par source et la
   cardinalité des enregistrements, pas seulement le nombre total d’alertes.
2. Sur la première série, retenir le conseiller 2 s sur une tâche distincte.
   Vérifier l’absence d’attente du calcul sur cette tâche. Aucun vrai modèle
   ni clé. Injecter sur chaque voie une répétition identique, un conflit,
   une mauvaise version et un relevé déjà périmé. Refuser l’écriture au
   plafond de spool dans un espace distinct de 1 octet.
3. Arrêter uniquement le broker créé par l’essai. Un processus séparé
   enregistre 12 mesures sur deux périmètres hors connexion puis s’arrête.
   Garder le broker arrêté au moins 60 s. Relancer, rouvrir les mêmes
   reçus dans un nouveau processus et vérifier la quarantaine, l’archive,
   le rejeu et l’absence d’effet sur les incidents actifs et l’apprentissage.
   Envoyer ensuite quatre nouvelles mesures admissibles.
4. Budget : 30 s de fraîcheur, 32 Mio de contenu en attente et conservé,
   24 h de rétention ; reprise de la connexion après 1 s, vidage du lot en
   8 s maximum par tentative, renoncement de l’évaluateur après 45 s de
   rattrapage. Ne pas changer les cibles après observation. Le repli à
   débit inférieur nécessite un nouvel identifiant et un nouveau protocole.

Rapporter débit effectif, P50/P95 entre entrée et projection, âge maximal
échantillonné en attente, mémoire RSS échantillonnée et temps CPU du processus
de mesure (deux voies ensemble, hors moteur Docker), délai de reprise,
refus, doublons, pertes et écarts. Un seul essai par niveau : aucune
extrapolation de capacité. `review_only` exige toutes les mesures prévues,
≥90 % du débit offert sur chaque voie, zéro perte d’acquittement, zéro
double décision, aucun mélange de périmètres, même projection sur données
fraîches, aucune exécution, toutes les lignes tardives hors temps réel.
Toute défaillance ou couverture insuffisante donne `hold`. Une issue positive
ne suffit pas à recommander Kafka par défaut ni à autoriser une intervention.
