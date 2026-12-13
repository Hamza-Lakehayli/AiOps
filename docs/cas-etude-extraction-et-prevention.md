# Cas d’étude PFA : prévenir la chute d’un serveur d’extraction documentaire

**Décision de périmètre.** Le sujet déclaré reste la prévention de pannes de serveurs à partir des logs. La plateforme documentaire fournit une charge réelle et un environnement reproductible. Le scénario principal proposé est une panne du processus serveur d’extraction par épuisement mémoire dans son conteneur. Il ne s’agit pas d’une panne physique de l’hôte. Confirmer avec l’encadrant que ce niveau de service répond au sujet déclaré.

## Fonctionnalité retenue : traitement documentaire

- Une API de soumission et de suivi, une file à deux priorités (urgent et lot), un service d’extraction à capacité partagée. Les deux priorités passent par le même extracteur.
- Première version : factures PDF et images ; numéro, date, fournisseur et total. Stocker séparément l’original, le résultat proposé et l’enregistrement publié.
- **Qualité** : comparer règles de validation et score de risque d’erreur avant publication. Retenir le résultat douteux pour revue, conserver l’original. Mesurer erreurs publiées, résultats corrects retenus et volume de revue.
- **Délais** : prédire le risque de dépassement d’une échéance urgente ; suspendre l’admission de nouveaux travaux de lot, laisser finir les travaux en cours, puis reprendre. Mesurer échéances manquées et retard imposé aux lots.
- Ces deux incidents sont distincts d’un crash. Une facture urgente reste soumise aux mêmes contrôles de qualité.

## Scénario principal proposé : crash mémoire du serveur OCR

1. Isoler le serveur OCR de l’API et lui attribuer une limite mémoire fixe, inférieure à la capacité disponible de la machine de démo. Le même service traite en concurrence des pages numérisées ; plusieurs images décodées en mémoire peuvent dépasser ensemble la limite. Ne pas provoquer de pression mémoire sur l’hôte. Utiliser des documents de test bornés et un simple générateur de charge.
2. Émettre des logs JSON d’application avant et pendant le traitement : admission, début/fin de page, dimensions connues avant décodage, nombre de pages actives par priorité, temps d’attente et durée des étapes terminées. Calculer les signaux uniquement à partir de ce qui était observable à l’instant de décision. Ne pas journaliser le contenu des documents.
3. Collecter **séparément**, pour les labels, les événements du runtime et la disponibilité du worker suivie par une sonde externe. Définir le crash cible comme la terminaison du processus serveur attribuée à un OOM du conteneur ; vérifier l’identité du processus si le moteur OCR utilise des sous-processus. Le code de sortie 137 seul ne démontre pas un OOM. Une erreur OCR, un simple ralentissement ou une indisponibilité de la sonde seule n’est pas un crash confirmé.
4. Première action : réduire la concurrence et arrêter d’admettre de nouvelles pages de lot **avant** le prochain décodage ; conserver les travaux en file. Reprendre progressivement après retour à un état stable. Une page trop grande pour tenir seule nécessite un traitement spécifique (fractionnement ou rejet contrôlé), pas simplement une pause des lots.
5. Première preuve, **avant le ML** : avec les mêmes documents, limite mémoire, cadence et configuration de départ, reproduire un OOM sans intervention, puis vérifier qu’une intervention suffisamment précoce l’évite et que les travaux peuvent reprendre. Si le crash est instantané ou impossible à reproduire, ne pas présenter ce scénario comme prédictible.

## Jeu de données et démonstration

Une collecte commune (`run_id`, `job_id`, `document_id`, `worker_id`, horodatages), trois cibles séparées : crash futur du worker, délai urgent dépassé, valeur extraite incorrecte. Conserver les vérités terrain et les paramètres du générateur hors des features. Inclure fonctionnement normal, pics bénins et surcharges progressives. Un document difficile n’implique pas une surcharge ; une surcharge n’implique pas une extraction incorrecte.

Pour le crash, entraîner et tester initialement sur des exécutions sans intervention ; fixer l’horizon selon le temps réellement nécessaire pour agir sur les runs de développement. Comparer une règle de concurrence ou de pixels actifs et un modèle léger à budget de fausses alertes comparable. Séparer les runs entre entraînement et test, et regrouper les variantes d’une facture et les modèles de facture pour l’évaluation d’extraction. Évaluer ensuite la politique sur des paires de runs contrôlés, répétés avec et sans intervention. Rapporter crashs confirmés, délai d’anticipation, fausses alertes, indisponibilité, travaux terminés et temps de récupération de la file. Un run protégé sans crash n’est pas automatiquement un exemple négatif pour l’apprentissage.

**Ordre d’implémentation proposé** : worker minimal + file + charge reproductible → paire de runs crash/protection → collecte, baseline et modèle → branchement notifications et démo → extensions qualité, délais et intégration par runbook. BGL reste utilisable indépendamment pour mesurer le débit et le rejeu Big Data.
