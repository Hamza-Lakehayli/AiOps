# Stockage SQLite partagé

Les services orders et fulfilment dépendent tous deux de orders.sqlite. Les tables orders, jobs et receipts partagent les transactions locales. Une attente d’écriture peut affecter simultanément l’admission et la fin du traitement. Rechercher des erreurs de stockage et des durées de transaction avant de conclure à une contention. Le service payments utilise séparément payments.sqlite.

## Bail de tâche expiré

Le consommateur réserve une tâche avec un bail de 15 secondes et un numéro d’époque croissant. Une ancienne revendication ne peut plus terminer la tâche après expiration. Examiner l’avancement du consommateur si des tâches sont reprises plusieurs fois. Une reprise n’est pas en elle-même la preuve d’un problème de paiement.
