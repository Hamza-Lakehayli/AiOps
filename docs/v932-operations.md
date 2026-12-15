# V9.3.2 — Détection et retour à la normale par opération HTTP

[Plan](plans/v932-operations.md) · [Inscription](v931-onboarding.md) · [Constat initial](research/v93-market-findings.md)

Après avoir inscrit un service avec sa spécification OpenAPI, fournir
la **méthode** et le **modèle de route exact**. Pour les segments OTLP
serveur (`kind: 2`), utiliser `http.request.method` et `http.route`.
Pour les événements JSON, ajouter par exemple ces deux champs :

```json
{"method":"POST","route":"/checkout"}
```

Ils complètent les champs de périmètre, service, version, ID, instant
et statut HTTP de l’événement. Pour `/orders/{id}`, transmettre le modèle
déclaré, jamais une URL contenant un identifiant. Une route inconnue,
une méthode absente ou un segment client ne permettent pas d’attribuer
une opération. Le signal reste disponible au niveau du service.

Deux erreurs 5xx ou deux dépassements du délai individuel du service,
consécutifs pour la même opération et la même famille de signaux,
confirment un incident. Le serveur conserve les contrôles agrégés du
service, qui peuvent donner lieu à un dossier distinct. Les taux et les
centiles de service ne deviennent pas des objectifs par route.

Dans **Incidents**, déplier le dossier pour voir la méthode, le modèle
et les critères de retour. Il faut trois réponses 2xx consécutives sur
cette opération, sous le délai si configuré. Un autre service, une autre
méthode, le catalogue, une sonde ou une mesure marquée synthétique ne
confirment pas le retour. Une interruption ne vaut pas rétablissement.
La preuve porte sur les réponses HTTP, pas sur la livraison métier.

## Vérification

Les essais synthétiques `tests/v932/test_operations_http.py` utilisent
un espace temporaire. Chaque série directe comporte 600 segments serveur.

| Catalogue | Commandes | Résultat avant les succès de reprise |
|---|---|---|
| 580 succès | 20 erreurs dispersées | Un dossier POST /checkout ouvert |
| 580 succès | 20 erreurs groupées | Un dossier POST /checkout ouvert |
| 580 succès | 20 succès | Aucun dossier |

Les deux dossiers se ferment au troisième succès de commande. Un essai
distinct vérifie les méthodes GET et POST simultanées et le taux global.
Le contrôle Kafka réel utilise un lot court de trois segments, puis compare
le dossier actif à la reconstruction isolée. L’enveloppe de schéma 2
transmet une empreinte liée au contrat et au service. La lecture locale
retrouve le libellé déclaré. Les anciens événements sans empreinte restent
au niveau du service. Vérifier les campagnes scellées V9.2 et V9.3 sur
leur révision d’origine `c86ee46`.

Sous Windows CMD, avec le [courtier jetable V9.2](v92-telemetry.md) :

```cmd
set AIOPS_REAL_KAFKA=1
python -m pytest -q tests/v932 -rs
```
