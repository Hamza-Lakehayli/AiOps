# V9.6 — Livraison locale et reprise

Base `production-vision` 7239765. [Critères](v92-platform.md#subsequent-release-gates).
La qualification porte sur le mode direct, sans clé ni modèle, sur Docker
Linux. La collecte du poste dans le conteneur décrit son espace d’exécution.

1. **Paquet.** Image versionnée, base épinglée, dépendances extraites du
   fichier racine, contexte limité, utilisateur non privilégié, port publié
   sur boucle locale, stockage persistant et contrôle de santé. Aucun
   montage du dépôt, du moteur Docker ou de données opérationnelles.
2. **Reprise.** Serveur arrêté, vérifier les bases SQLite et copier les
   profils, dossiers, historiques, brouillons et journaux d’apprentissage.
   Manifeste SHA-256, refus des liens, mutations et destinations existantes.
   Restaurer dans un nouvel espace avant bascule. Tester un incident puis
   l’installation du candidat et le retour à la version précédente sur
   une copie isolée. Mesurer l’accès aux données après reprise.
3. **CI.** Garder les vérifications Windows/Linux ; ajouter un essai Linux
   du paquet avec navigateur automatisé, contrôles Kafka, Collector et
   stockage jetables. Scanner l’image et ses dépendances avec Trivy.
   Refuser la diffusion si le scan manque ou remonte des secrets ou des
   vulnérabilités élevées/critiques corrigeables. Conserver une archive de
   livraison avec empreinte seulement si tous les contrôles passent.
4. **Décision.** Documenter installation, coût, limites, sauvegarde et
   retour en arrière sous Windows CMD. Aucun déploiement automatique.
   Un résultat de laboratoire reste soumis à revue indépendante ; signaler
   séparément les blocages avant pilote.
