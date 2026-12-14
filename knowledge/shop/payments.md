# Payments — latence des autorisations

Le simulateur payments sur 8782 traite POST /authorizations. Un P95 élevé sur les traces complètes gateway → orders → payments peut expliquer une partie de la latence du checkout. Comparer la durée de payment authorization à la durée totale sur les mêmes requêtes. Mesurer la couverture des requêtes en échec avant de conclure. Il n’y a pas de fournisseur bancaire externe dans ce laboratoire.

## Interpréter pool_usage sans inventer de saturation SQL

La métrique pool_usage vaut min(1, requêtes HTTP actives / 16), échantillonnée toutes les cinq secondes. Ce ratio de concurrence HTTP ne mesure ni les connexions de base de données occupées ni leur temps d’attente. Pour soutenir l’hypothèse d’épuisement des connexions, il faudrait une limite de pool réelle, des compteurs d’acquisition et des durées d’attente. Ces mesures sont absentes ici.

## Délai dépassé après validation

Le mode de laboratoire timeout_after_commit peut renvoyer 504 après enregistrement de l’autorisation dans payments-db. Un délai dépassé ne prouve pas un double paiement. Vérifier la clé d’idempotence et le résultat enregistré avant de proposer une nouvelle tentative.
