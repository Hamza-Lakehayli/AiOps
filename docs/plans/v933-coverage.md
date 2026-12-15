# V9.3.3 — Couverture et simulation isolée

Base `production-vision` 2a9bf20. [Feuille de route](../ROADMAP.md).

1. Afficher dans Applications une vue française des opérations déclarées :
   priorité explicite, incident ouvert, seuil individuel, contrôles, dernière
   observation, nombre de mesures retenues sur 60 s, lacunes et prochaine
   vérification. Indiquer les limites de rétention et les signaux non attribués.
   Séparer les sondes, simulations et exclusions du trafic. Regrouper les
   rappels d’une même opération sans fusionner les dossiers.
2. Tester une opération choisie sans appeler la cible : injecter des
   observations synthétiques dans un moniteur temporaire avec horloge
   virtuelle, sans modèle, sans transport externe ni autorité. Seul le
   vérificateur connaît l’issue attendue. Scénarios : succès, erreur isolée,
   erreurs persistantes, absence de mesures, perte de visibilité pendant
   un incident, dépassement du délai lorsqu’il existe. Comparer l’ouverture
   et le retour à chaque étape ; conserver les échecs visibles.
3. Vérifier les contrôles d’accès, la reprise, les périmètres et l’absence
   d’effet sur les données actives. Tester dans Chrome puis exécuter la
   matrice de la console, les intégrations locales et la CI Windows/Linux.
4. Publier le guide et le protocole utilisateur. Cinq développeurs découvrent
   chacun une application différente, hors installation. Objectif : au
   moins quatre obtiennent un contrôle vérifié en dix minutes sans aide.
   Conserver les abandons. Aucun test automatisé ne remplace les participants.
   Statut de cette cible : à mesurer.
