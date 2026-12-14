# Fulfilment — file FIFO et retard de traitement

Le consommateur primaire traite les tâches par ordre d’admission. La durée nominale simulée est de 0,5 s par tâche, hors attente et concurrence d’écriture. Le retard client se mesure à partir de l’acceptation. Plus de 5 % d’échéances de 120 s manquées sur cinq minutes, avec au moins 20 échéances et 60 s de persistance, confirment un incident.

## Diagnostic de croissance de la file

Comparer arrivals et completions sur 60 et 300 secondes. Si la profondeur queue_depth et l'âge oldest_age augmentent ensemble, examiner séparément une hausse de la demande et une baisse du débit. Une pointe peut se résorber seule. Une tête de file qui n’avance plus justifie de vérifier l’activité du consommateur et les écritures de fin de tâche.

## Stabilité du rétablissement

Une file temporairement vide ne démontre pas que le débit primaire peut absorber la demande. Vérifier la stabilité après la fin de la pression et rechercher une rechute. Une clôture nécessite 120 s de retour confirmé. Aucun démarrage de réserve n’est autorisé par cette procédure documentaire.
