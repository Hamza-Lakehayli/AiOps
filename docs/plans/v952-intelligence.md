# V9.5.2 — Intelligence des files avant qualification du déploiement

Base `production-vision` 7cd1489. [Résultat antérieur](../v951-prediction.md).
Hypothèse : rapprocher les arrivées, les achèvements, la profondeur et
l’âge évite de confondre un pic résorbé avec une accumulation durable.

1. Utiliser trois intervalles contigus de cinq secondes dans le contrat
   `queue_window`. Vérifier la conservation du travail. Distinguer hausse
   de demande et baisse de débit par rapport à une référence antérieure
   de six intervalles chargés et équilibrés. En cas de lacune, d’ambiguïté
   ou d’absence de référence, s’abstenir. Ne jamais apprendre une référence
   saine automatiquement. Présenter séparément ce contexte temporaire,
   sans modifier le détecteur, les alertes ou les approbations.
2. Projeter l’âge de tête sous débits constants et indiquer le temps
   restant après 30 s de préparation. Comparer au signal simple V9 et à
   l’estimation V9.5.1. Conserver ces résultats en observation uniquement.
3. `queueintel01` : 40 graines inédites 95300–95339 par famille, FIFO
   simulée par seconde, mêmes entrées pour chaque bras. Après une phase
   chargée équilibrée, générer surcharge, baisse de capacité, pic bref,
   trafic stable, perturbation mixte, collecte interrompue et réserve
   indisponible. Séparer la vérité de l’entrée du candidat. Évaluer
   détection de pression persistante, attribution et abstentions, premier
   préavis utile avant retard (>30 s, horizon 180 s, sans trou) puis
   retards et coût face au passif et au signal simple. Un bail de 120 s
   maximum, revalidation au départ et arrêt anticipé. Compter les tâches
   terminées et les démarrages inutiles.
4. Exiger zéro activation sur témoins ou indisponibilité, aucune perte,
   aucune attribution erronée, au moins 90 % de rappels et de préavis
   utiles sur chaque perturbation simple observable. Pour chaque famille
   traitable, exiger au plus autant de retards et de secondes de réserve
   que la règle simple et au moins un gain strict. Sinon `hold`. Publier
   les limites, vérifier la console et les deux plateformes CI.
   Aucun résultat ne vaut autorisation de changement opérationnel.
