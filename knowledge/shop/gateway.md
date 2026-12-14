# Gateway — erreurs de commande et isolation du premier saut

Le service gateway écoute sur 8780. Une réponse 503 à POST /checkout peut provenir d’une indisponibilité de la passerelle, d’une erreur de transport vers orders ou d’une erreur renvoyée par une dépendance. Comparer les segments en échec côté passerelle et côté commandes, puis vérifier la présence des segments parents. Des erreurs visibles uniquement à l’entrée ne suffisent pas à identifier la cause interne.

## Session et refus client

Une session expire au bout de 3 600 secondes. Une authentification absente ou expirée produit une erreur 401. Un paiement refusé produit 402. Ces réponses ne doivent pas être interprétées comme des échecs serveur. Comparer les tentatives au nombre de commandes uniques afin de repérer les répétitions.

## Indicateurs checkout

Les objectifs sont évalués sur 60 secondes avec au moins 50 tentatives pour les erreurs ou 50 succès pour la latence. Une proportion d’erreurs supérieure à 2 % ou un P95 supérieur à 1 000 ms maintenu 30 secondes confirme un incident. Une perte de télémétrie peut empêcher la confirmation même si les clients sont affectés.
