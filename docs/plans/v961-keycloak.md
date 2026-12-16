# V9.6.1 — Authentification Keycloak

Base `production-vision` 685a177. Édition locale protégée, sans déploiement
chez un tiers. Conserver le mode de laboratoire explicitement distinct.

1. Intégrer OpenID Connect par code avec PKCE S256, état à usage unique
   lié au navigateur, nonce, vérification de signature, émetteur, audience,
   client et expiration. Sessions opaques en mémoire, déconnexion et refus
   par défaut. Rôles Keycloak `aiops-viewer` et `aiops-operator`.
2. Protéger les données et mutations côté serveur. Maintenir les sondes de
   santé publiques sans données métier. Limiter les émetteurs sans session
   à l’ingestion de leur application. Aucun secret dans le dépôt.
3. Fournir le domaine Keycloak importable, un démarrage Compose isolé et
   l’affichage français du rôle et de la déconnexion. Tester les refus,
   l’expiration, les deux rôles et la déconnexion avec Keycloak réel.
4. Documenter installation et limites, valider paquet et CI avant fusion.
   Les rôles portent sur un espace de travail et ne confèrent aucune
   autorisation d’intervention opérationnelle.
