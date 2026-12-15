# V9.3.1 — Profil applicatif unifié

Base `production-vision` (`a79d883`). [Critères](../ROADMAP.md#production-priorities).
Objectif : obtenir un premier contrôle sans historique ni modèle, même
avec une spécification incomplète. Conserver la preuve des limites du profil.

1. **Contrat et brouillons.** Séparer titre et version OpenAPI, empreinte du
   fichier, identifiant de service et version déployée confirmée. Conserver
   les opérations déclarées sans exécuter les exemples. Prévisualiser puis
   enregistrer un brouillon local borné, consultable, supprimable et activable
   après redémarrage. Ne conserver que les éléments extraits, jamais les
   fichiers en base64. Refuser les conflits de version et de périmètre.
2. **Collecte.** Associer au profil documentaire une sonde GET locale choisie
   explicitement. Séparer son état des signaux JSON, OTLP et des décisions
   applicatives : une réponse saine ne clôt jamais un incident client.
   Conserver la sonde seule et les anciens contrats. Aucun accès réseau
   depuis la prévisualisation ou le brouillon.
3. **Console française.** Présenter la correspondance, les règles, les
   lacunes, le statut de sonde et la reprise des brouillons dans Applications.
   Vérifier le parcours au navigateur sur un espace jetable.
4. **Qualification.** Tests ciblés et suite de la console Windows/Linux,
   contrôle syntaxique JS, guide CMD et bilan. Vérifier les sceaux antérieurs
   sur leur révision d’origine. Intégrer sur `production-vision` uniquement
   après CI verte. Les décisions par opération relèvent de V9.3.2.
