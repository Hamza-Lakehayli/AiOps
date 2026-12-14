# Orders — cycle de vie et idempotence

Le service orders sur 8781 enregistre l’intention avant l’autorisation, puis valide l’acceptation et la création de la tâche dans une même transaction. Il ne conserve pas de verrou de base pendant l’appel de paiement. Une clé d’idempotence réutilisée avec un contenu différent produit un conflit 409. Un nouvel essai de la même commande peut renvoyer son acceptation initiale.

## Commande en attente

Une commande pending n’est pas encore admise dans la file. Si les commandes en attente augmentent sans croissance des entrées de la file, examiner la durée des autorisations et les erreurs du stockage orders-db. Distinguer l’attente avant admission du retard de traitement après acceptation.
