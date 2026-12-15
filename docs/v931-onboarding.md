# V9.3.1 — Un profil pour plusieurs sources

[Protocole](plans/v931-onboarding.md) · [Console](live-monitoring.md) · [Télémétrie](v92-telemetry.md)

Depuis Windows CMD à la racine du dépôt, après installation des dépendances :

```cmd
python -m ops86.server --transport direct --advisor off
```

Ouvrir http://127.0.0.1:8790/#apps. Un seul serveur doit utiliser cet espace
de travail. Redémarrer le processus pour charger la nouvelle version.

## De la spécification au premier contrôle

1. Dans **Ajouter une application**, choisir **Documentation + télémétrie +
   sonde locale**. Une sonde seule ou des documents seuls restent possibles.
   Saisir explicitement une URL HTTP locale de santé sans effet de bord.
   Le serveur n’utilise jamais les adresses `servers` d’OpenAPI.
2. Importer par exemple ce fichier `orders.json` avec **Documents locaux** :

   ```json
   {"openapi":"3.0.3","info":{"title":"Orders API","version":"2026.1"},
    "paths":{"/orders/{id}":{"get":{"responses":{"200":{"description":"OK"}}}}}}
   ```

3. Choisir **Vérifier les règles**. Le titre peut contenir des espaces.
   L’opération apparaît dans l’inventaire. Sans association, enregistrer le
   **brouillon**. Il survit au redémarrage sans collecte ni acceptation
   d’événements. Les 16 brouillons au maximum contiennent les éléments
   extraits et les paramètres locaux, pas les fichiers importés en base64.
   Limite : 1 Mio par contrat extrait en brouillon.
4. Cliquer sur **Reprendre**. Sans nouvel import, les éléments extraits sont
   conservés. Un nouvel import remplace la totalité des fichiers. Dans
   **OpenAPI**, saisir par exemple `orders` pour le service, `v4` pour la
   version déployée et `v2` pour l’API. Le document reste en `2026.1` ;
   son empreinte SHA-256 identifie son contenu. Vérifier les valeurs auprès
   de l’application. Une version déployée contradictoire avec un guide
   est refusée. Un profil accepte une spécification OpenAPI et des documents
   complémentaires. Les contrats déjà inscrits conservent leur configuration.
5. Si le service doit répondre en moins de 500 ms et que son guide ne le
   précise pas, indiquer `500` pour le délai du service. La limite de la
   sonde reste distincte. Sans règle applicative, une sonde peut surveiller
   la disponibilité locale ; la fiche indique cette limite de couverture.
6. Vérifier à nouveau puis **Démarrer la surveillance**. Le brouillon
   disparaît lors de l’inscription. La fiche donne le périmètre et les
   paramètres JSON et OTLP. Les mesures doivent correspondre à `orders`
   et `v4`, avec un identifiant unique et l’heure originale.

Une sonde complémentaire affiche son dernier état dans Applications. Elle
ne produit pas de dossiers, de prévisions ni de fenêtres d’apprentissage
pour le trafic client. Le mode sonde seule conserve son circuit d’incidents.
Les opérations de l’inventaire ne sont jamais exécutées automatiquement.
Le suivi par opération est prévu en V9.3.2.

## Vérifications et limites

`python -m pytest -q tests/v931` vérifie les conflits, la suppression, la
reprise, les destinations refusées et le premier incident sans historique.
Trois réponses saines de la sonde n’ont pas clos l’incident du service.
Dans Chrome, sur un espace temporaire, un profil `Orders API` a été
prévisualisé, enregistré, repris sans réimport et activé. La sonde
indépendante a répondu. Ces essais ne mesurent pas le temps de prise en
main par un nouvel utilisateur.

Le serveur de cette branche a évolué depuis `storage01`. Vérifier cette
étude avec la révision `c86ee46` et ses artefacts scellés, sans remplacer
les empreintes. Pour revenir à l’ancienne console, utiliser une sauvegarde
préalable du répertoire de travail. Les anciennes versions ne collectent
pas les sondes complémentaires.
