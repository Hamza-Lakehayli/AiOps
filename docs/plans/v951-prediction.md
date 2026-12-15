# V9.5.1 — Préavis utile et prévention gouvernée

Base `production-vision` b870837. [Feuille de route](../ROADMAP.md).
`reserve01`, FIFO-1 et la campagne initiale restent figés. Aucune
autorisation opérationnelle ; les nouveaux calculs restent en observation.

1. Ajouter une estimation robuste distincte de la projection V9.1.4 :
   pentes médianes sur trois fenêtres successives, rupture de tendance,
   qualité et marge après 30 s de préparation. Afficher la justification et
   les abstentions dans Prévisions. Ne pas modifier les alertes de référence.
2. `forecast01` : pour chacune des graines 95100–95129, produire un flux
   de 180 s à pas de 2 s par profil : montée bruitée, plateau, inversion,
   dérive bénigne, saut, mesures rares, interruption. Seuil 90 %. Comparer
   la première publication et les répétitions des deux projections sur
   les mêmes préfixes, sans accès au futur. Compter un préavis utile par
   premier franchissement, strictement supérieur à 30 s, sans lacune de
   plus de 10 s. Distinguer faux, tardifs, répétés, censurés et absents.
3. Sur 30 nouvelles charges par famille (graines 95200–95229, hausse
   progressive, afflux brusque, pic bénin et capacité indisponible),
   comparer par simulation FIFO le témoin, le renfort simple sur croissance
   et le renfort sur projection robuste. Même offre, même capacité primaire,
   préparation de 30 s, un bail borné à 120 s, contrôle au départ et
   retrait anticipé à vidange. Échéance de 30 s. Vérifier l’intégralité
   des tâches, les retards, démarrages inutiles et secondes de réserve.
4. Geler les sources avant la mesure. Publier les résultats par famille.
   Exiger au moins autant de préavis utiles en montée, moins de bruit
   cumulé sur les témoins et au plus une fausse veille par famille témoin.
   Exiger moins de retards que la référence simple sur chaque perturbation
   traitable, aucun démarrage sur témoin ou capacité indisponible, aucune
   perte ni dépassement de bail. Sinon `hold`, au mieux `review_only`.
   Vérifier les tests locaux, la console et la CI Windows/Linux.
