# V9.3.3 — Couverture et simulation hors ligne

[Plan](plans/v933-coverage.md) · [Profil](v931-onboarding.md) · [Détection HTTP](v932-operations.md)

Dans CMD, depuis la racine : `python -m ops86.server --advisor off`.
Ouvrir http://127.0.0.1:8790/#apps puis **Couverture** sur la ligne
de l’application. **Actualiser** relit les données retenues. Pour donner
la priorité à une opération, indiquer le booléen `x-aiops-critical` dans
la définition OpenAPI de la méthode avant l’inscription, par exemple :

```json
{
  "openapi": "3.0.3",
  "info": {"title": "Boutique", "version": "2026.1"},
  "paths": {
    "/catalog": {"get": {"responses": {"200": {"description": "OK"}}}},
    "/checkout": {"post": {"x-aiops-critical": true,
      "responses": {"201": {"description": "Commande reçue"}}}}
  }
}
```

Associer une version déployée et le service correspondant. Les opérations
critiques sont affichées en premier, puis les dossiers ouverts de chaque
groupe. Les rappels de décision et d’incident pour un même dossier
d’opération partagent une entrée dans **À votre attention**.

## Interpréter la couverture

Les compteurs correspondent aux échantillons retenus des 60 dernières
secondes, dans la limite de 2 048 points par application. Une mesure
complète fournit un statut HTTP et, si un délai est défini, une durée.
Deux mesures complètes récentes avec une dernière mesure complète donnent
le statut **Observée**, y compris si les requêtes ont échoué. Il ne s’agit
ni d’un taux de disponibilité ni d’une preuve de livraison métier.

La vue indique les opérations sans mesure, périmées, incomplètes ou peu
observées. Les sondes, observations marquées à exclure et réponses sans
attribution ne complètent pas une route. Le dernier état de la sonde est
affiché séparément. Après redémarrage, une opération peut avoir un dossier
ouvert sans échantillon récent. Les observations sont en mémoire ; les
dossiers persistent.

## Simuler hors ligne

Choisir **Simuler hors ligne** sur une opération. Le serveur copie le contrat
dans un espace temporaire, sans appeler la cible, le conseiller ni Kafka.
Seuls les événements générés sont transmis au détecteur. Le vérificateur
compare la séquence observée aux états attendus : `-` aucun dossier, `O`
ouvert, `R` résolu, `!` plusieurs dossiers pour la même opération.

| Essai | Résultat attendu |
|---|---|
| Trafic normal, erreur isolée | Aucun dossier |
| Deux erreurs 503, trois succès | Ouverture au deuxième échec, clôture au troisième succès |
| Succès non attribués après deux erreurs | Maintien du dossier jusqu’aux trois succès attribués |
| Aucune mesure | Aucun incident inventé ; disponibilité inconnue |
| Interruption de 61 s après deux succès | Nouvelle série de trois succès nécessaire |
| Délai individuel configuré | Deux mesures à la limite déclenchent le dossier |

Sur le profil de test `orders` v3, limite de 500 ms, les sept scénarios
ont donné la séquence attendue dans Chrome. Un test de régression désactive
le traitement par opération et vérifie que les quatre scénarios exigeant
une ouverture échouent. `python -m pytest -q tests/v933` contrôle également
les périmètres et l’absence de modification des dossiers, de l’historique,
des observations, des journaux et de la révision d’apprentissage.
Ce contrôle synthétique évalue la logique HTTP, pas l’instrumentation du
client, le réseau, la qualité du diagnostic ou la prévention.

## Essai utilisateur

**En attente de participants.** Recruter cinq développeurs découvrant
AiOps et cinq applications distinctes. Préparer des espaces vides, la
documentation native des services et un accès autorisé à la télémétrie
de test. Chronométrer l’installation à part. Démarrer le second chronomètre
à la remise des documents, sans jeu historique, conseiller distant ni
assistance de l’équipe. Autoriser le guide public.

Un observateur indépendant produit, sur l’application de test, une faute
persistante et un témoin bénin sans annoncer leur ordre. Vérifier le nom
de l’opération, la confirmation, l’absence de fausse clôture pendant une
lacune et la reprise sur le bon trafic. Le bouton de simulation seul ne
valide pas le raccordement. Arrêter le chronomètre au premier contrôle
correct vérifié sur le flux réel du banc. Consigner anonymement pour chaque
participant : durée d’installation, durée du raccordement, assistance,
identification correcte, erreur ou abandon. Conserver cinq participants
au dénominateur. Cible : au moins quatre réussites autonomes en dix minutes
ou moins après installation. Publier séparément les résultats de terrain.
