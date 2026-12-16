# V9.6.1 — Connexion Keycloak

[Plan](plans/v961-keycloak.md) · [Livraison locale](v96-delivery.md)

## Première installation sous Windows CMD

Depuis la racine, avec Docker Desktop en mode Linux, réserver les ports
18080 et 18960. Arrêter toute console de démonstration sur le même port.
Choisir un projet distinct du laboratoire. Définir `KC_BOOTSTRAP_ADMIN_PASSWORD`
dans l’environnement local avec un secret unique et long. Ne pas le placer
dans le dépôt. Dans la même fenêtre :

```cmd
docker compose -p aiops961 -f infra\compose.v961.yml up -d --build
```

1. Attendre l’ouverture de http://localhost:18080/admin/. Se connecter
   comme `aiops-admin` dans `master` avec le secret initial. Créer un
   administrateur permanent distinct et retirer l’administrateur temporaire
   après vérification de l’accès.
2. Sélectionner le domaine **aiops**. Dans **Users → Create new user**,
   renseigner le nom d’utilisateur et les informations de profil. Dans
   **Credentials**, définir un mot de passe temporaire à renouveler.
3. Dans **Role mapping → Assign role**, sélectionner les rôles du domaine
   et attribuer **aiops-viewer** (lecture) ou **aiops-operator** (gestion).
   Le rôle opérateur inclut la consultation. Un compte sans rôle AiOps
   est refusé. L’administrateur `master` ne sert pas de compte console.
4. Ouvrir **http://127.0.0.1:18960/**. Saisir les identifiants sur la
   page de Keycloak. Le bouton de rôle ouvre les informations de session et
   **Se déconnecter**.

Le domaine est importé à la première initialisation. Le volume `identity`
conserve les comptes et les droits ; une nouvelle importation au démarrage
ne remplace pas un domaine existant. Ne pas supprimer ce volume pour
mettre à jour un rôle. La sauvegarde du répertoire AiOps ne couvre pas la
base Keycloak. Le secret initial n’est pas un mécanisme de rotation.

Pour utiliser le serveur Python avec Keycloak, démarrer uniquement le
service `keycloak` du même projet puis exécuter :

```cmd
docker compose -p aiops961 -f infra\compose.v961.yml up -d keycloak
python -m ops86.server --keycloak --advisor off
```

Adresse Python : http://127.0.0.1:8790/. Les deux adresses de rappel
sont exactes. Le mode Python sans `--keycloak` et le fichier
`compose.v96.yml` seul restent des laboratoires locaux **sans authentification**.
Un espace ouvert avec Keycloak conserve un marqueur `.keycloak-required`.
Cette version refuse ensuite de le rouvrir sans authentification. Les versions
antérieures ne connaissent pas ce marqueur ; ne pas leur confier cet espace.

## Périmètre des droits

Le lecteur consulte les applications, les incidents, leurs preuves et les
métriques de tout l’espace. L’opérateur peut aussi inscrire une application,
poser des questions, simuler, examiner des fenêtres et enregistrer des
décisions. Cela ne donne aucun droit d’exécution sur les services observés.
Les contrôles `/health/live` et `/health/ready` (conteneur) restent publics.
`X-AiOps: live` reste requis sur l’API, en plus de l’authentification.

Pour une source automatisée, créer dans `aiops` un client confidentiel
`aiops-ingest-<clé>` avec comptes de service activés, flux standard et
mot de passe direct désactivés. Ajouter un mapper **Audience** vers
`aiops-console` dans le jeton d’accès. Obtenir un jeton par
`client_credentials` auprès de
`http://localhost:18080/realms/aiops/protocol/openid-connect/token`.
Envoyer `Authorization: Bearer <jeton>` avec les en-têtes habituels sur
les POST de cette application : `events`, `forward`, `prometheus` ou
`v1/{logs,metrics,traces}`. Le producteur doit gérer son renouvellement.
Le jeton ne donne pas accès à la lecture de la console. La configuration
Collector V9.2 sans jeton ne suffit pas pour cette édition.

## Limites et vérification

L’édition locale utilise HTTP sur boucle locale, Keycloak en `start-dev`,
un seul processus et des sessions opaques en mémoire. Le navigateur ne
reçoit pas les jetons dans le JavaScript. Le serveur vérifie le code avec
PKCE S256, l’état lié au navigateur, le nonce, la signature RS256, le
client, l’émetteur, l’audience et la validité temporelle. Le domaine fourni
fixe une durée de jeton de dix minutes. Une révocation ou un changement
de rôle peut attendre l’expiration de la session locale ; un redémarrage
la supprime. La déconnexion locale reste effective si Keycloak est indisponible.

Cette configuration ne fournit ni isolation entre clients ni accès distant
sécurisé. Pour un pilote distant, prévoir HTTPS, cookies Secure, stockage
Keycloak externe sauvegardé, gestion de la révocation et revue indépendante.

```cmd
python -m pytest -q tests/v961
docker build -f infra/Dockerfile.v96 -t aiops-console:9.6.1 .
python -m lab961.keycloak
```

Le dernier essai exige Chrome et des ports libres. Il crée ses propres
comptes aléatoires dans un projet temporaire et retire ses volumes à la fin.
