# Production des rapports

## Service exports v4

Exports appelle catalogue.
Exports alimente attente.
Latence P95 : 1,5 s.
Taux d'erreurs : 3 %.
Erreur EXPORT_TIMEOUT : l’export attend une réponse du catalogue.
Vérifier : comparer les délais sur la même requête.

## Service catalogue v1

Latence P95 : 600 ms.
Taille du pool : 16 connexions.
Délai d'acquisition : 950 ms.
Utilisation CPU : 85 %.
Erreur ACQUISITION_TIMEOUT : aucun accès au stockage dans le délai prévu.
Vérifier : rapprocher le nombre de connexions occupées et la durée d’acquisition.

## File attente v2

## Consommateur rendu v3

Rendu consomme attente.
Profondeur de file : 80 tâches.
Âge de tête : 90 secondes.
Erreur TACHE_RETARDEE : des rapports attendent leur rendu.
Vérifier : distinguer un afflux d’exports d’un ralentissement du consommateur.
