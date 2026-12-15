# V9.3 — Historique des dossiers et comparaison du stockage

Base `048928d` · [Feuille de route](../ROADMAP.md) · [Critères](v92-platform.md#subsequent-release-gates)

## Décision à prendre

Peut-on retrouver les faits connus à la confirmation d’un incident, même
après sa résolution et sa sortie de la fenêtre active ? Quel gain justifierait
une migration ? Le chemin de référence reste local, sans service externe.
Comparer uniquement sur des données synthétiques. Garder les expériences
scellées et `PFA` intactes. Une décision de stockage n’accorde aucune action.

## Exigences et exécution

Branche `plan/v93-storage`, un commit par tâche, état local dans
`docs/plans/v93-storage.progress.md`. Depuis la racine, sous Python 3.13 :

1. **T0 · Protocole** — vérifier `main`, le statut propre, les références
   distantes et `python -m pytest -q tests/v92 tests/v86/test_live.py`.
   Consigner les intégrations ignorées. Figer ce plan avant le code.
2. **T1 · R1, R2 : historique local** — `ops93/history.py`, `ops86/server.py`,
   `tests/v93/test_history.py`. Enregistrer les révisions factuelles dans la
   transaction du dossier, sous clé d’application et empreinte du contrat.
   Conserver version, mesures, références, état de revue et de résolution,
   sans conversation, texte documentaire ni réponse du modèle. Lire la
   dernière révision disponible à la borne demandée, jamais le dossier
   courant par substitution. Aucun effet sur les décisions. Purger à 30 jours
   ou 10 000 révisions par application, signaler une couverture tronquée,
   effacer à la désinscription. Tester reprise, limite, horloge, suppression,
   conflit de périmètre et rollback via `python -m pytest -q tests/v93/test_history.py tests/v86/test_live.py`.
   Si un dossier ancien n’a pas de révision, déclarer la lacune.
3. **T2 · R3 : métadonnées** — `lab93/metadata.py`, `tests/v93/test_metadata.py`.
   Sauvegarder puis restaurer le journal SQLite dans une cible isolée,
   comparer au transfert PostgreSQL avec deux rôles restreints, politiques
   de lignes et restauration logique. Vérifier l’inventaire complet,
   la suppression, l’expiration et le retour à la copie d’origine.
   `python -m pytest -q tests/v93/test_metadata.py`. Interdire toute
   restauration dans un espace actif, y compris en cas d’échec partiel.
4. **T3 · R4 : journaux et traces** — `infra/compose.v93.yml`, configuration
   Tempo, `lab93/fixtures.py`, `lab93/signals.py`, tests associés. Ressources
   jetables épinglées, écoute publiée uniquement en boucle locale, secrets
   éphémères. Même lot de journaux masqués pour `ops92.archive` et Loki ;
   mêmes spans OTLP pour Tempo et Jaeger. Contrôler les réponses, y compris
   les parents et les identifiants réutilisés. `python -m pytest -q tests/v93`.
   Prévalider les formats sur quelques témoins avant la campagne.
5. **T4 · R3–5 : qualification** — `lab93/study.py`, `tests/v93/test_study.py`.
   Exécuter `python -m lab93.study run --study storage01`. Sceller avec
   `lab7.evidence` le protocole, les versions, les sources et les résultats
   agrégés. Une indisponibilité ou un défaut interdit la promotion ;
   ne pas remplacer une mesure par une simulation. Garder les écarts.
6. **T5 · R5, R6 : publication** — guide français CMD et limites, agrégats
   dans `docs/evidence/`, liens dans `docs/ROADMAP.md`, ajouter les tests
   portables à la matrice existante. Vérifier `python -m lab93.study verify
   --study storage01`, `python -m lab92.study verify --study transport01`,
   suite de la console avec `tests/v92 tests/v93`, `git diff --check` et CI
   Windows/Linux verte sur la révision exacte avant fusion.

## storage01 · protocole fixé avant mesure

Un poste Windows, Docker Linux, un lecteur séquentiel, deux périmètres aux
identifiants locaux identiques. Aucun accès aux données de la console.

* **Métadonnées** : par périmètre, 100 dossiers × trois révisions
  (ouverture, contradiction, clôture). 60 recherches par moteur réparties
  entre les périmètres et les trois états, oracle calculé depuis la série
  source, puis inventaire intégral après sauvegarde/restauration. Essayer
  aussi une lecture et une insertion étrangères, la suppression d’un seul
  périmètre et l’expiration sur l’autre. Conserver la source pour le retour.
* **Journaux** : 50 enveloppes masquées par périmètre, disponibilité
  distincte de l’heure source. 20 lectures alternées par moteur, bornes à
  mi-lot et en fin de lot, comparaison des identités et contenus ordonnés.
* **Traces** : dix paires parent/enfant par périmètre ; réutiliser les IDs
  entre périmètres, différencier les services. 20 lectures par moteur.
  Un mélange, même détectable après filtrage, disqualifie la configuration.
* Attendre au plus 90 s le démarrage puis 20 s la visibilité avant mesure ;
  enregistrer les absences. Relever P50/P95 au rang supérieur, nombre
  de lectures exactes, taille des fichiers locaux et mémoire instantanée
  des conteneurs. Aucun chiffre de capacité soutenue ou de coût financier.
* **Adoption** : zéro perte, fuite, mutation active ou lecture anticipée ;
  isolation, rétention, suppression ciblée, restauration et retour vérifiés ;
  gain de P95 d’au moins 25 % à charge comparable. Une propriété non testée
  ne vaut jamais réussite. Sans référence comparable ou avec un seul essai,
  au mieux proposer une étude indépendante. Verdict par candidat `hold`
  ou `review_only` ; aucune migration automatique. Les services de signaux
  sont des index secondaires jetables, pas des sauvegardes. Détruire le
  projet à la fin n’est pas une preuve d’effacement sélectif.
