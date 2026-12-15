# V9.3.2 — Détection par opération

Base `production-vision` 500616f. [Contre-exemple](../research/v93-market-findings.md).

1. Résoudre localement la méthode et le modèle de route déclaré pour les
   segments serveur OTLP et les mesures HTTP JSON. Transporter uniquement
   une empreinte liée au contrat et au service. Aucun rapprochement par URL,
   chemin brut, nom de segment ou simple proximité horaire.
2. Suivre séparément les erreurs HTTP et délais par opération, conserver
   les contrôles agrégés du service. Deux signaux frais concordants ouvrent
   un dossier ; trois succès frais de la même opération le ferment. Conserver
   la distinction dans les revues, au redémarrage, dans l’historique et le rejeu.
3. Afficher le modèle déclaré dans la console française. Vérifier les deux
   séries de 580 succès catalogue et 20 erreurs commande (dispersées puis
   groupées), un témoin sain, les sources non attribuées, les doublons,
   le transport Kafka réel et la reprise. Aucun crédit de prévention.
4. Publier les limites et les commandes. Intégrer sur `production-vision`
   après la suite locale et la matrice Windows/Linux sur la révision finale.
