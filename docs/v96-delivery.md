# V9.6.0 — Installer et restaurer la console locale

[Protocole](plans/v96-delivery.md) · [CI](ci.md) · [Profil applicatif](v931-onboarding.md)

**Candidat local à examiner.** Docker Desktop en mode Linux ou moteur Linux,
Compose récent, port 18960 libre. L’image exécute un seul processus de
supervision sans modèle, clé, boutique ni courtier. Le navigateur communique
sur la boucle locale. Les mesures système reflètent l’environnement Docker,
et `localhost` dans une sonde désigne le conteneur, pas Windows. Préférer
les événements JSON ou OTLP envoyés depuis le poste pour un service externe
au conteneur. Les installations Python existantes conservent leur espace.

## Démarrer sous Windows CMD

À la racine de la révision examinée :

```cmd
docker compose -p aiops96 -f infra\compose.v96.yml up -d --build --wait console
curl.exe --fail http://127.0.0.1:18960/health/ready
curl.exe --fail http://127.0.0.1:18960/metrics
```

Ouvrir http://127.0.0.1:18960/. La disponibilité exige un relevé récent
du collecteur. Le contrôle ne garantit pas la couverture des applications
inscrites. L’image fonctionne avec l’utilisateur 10001 et un système de
fichiers en lecture seule, hors volume de travail et répertoire temporaire.
Le serveur reste réservé à un poste de confiance, sans identité multi-utilisateur.

Pour installer **l’archive CI** plutôt que reconstruire, vérifier sa révision
et comparer les deux empreintes au fichier `SHA256SUMS` du livrable examiné.
Dans son répertoire décompressé :

```cmd
certutil -hashfile console.tar SHA256
certutil -hashfile compose.v96.yml SHA256
docker image load -i console.tar
docker compose -p aiops96 -f compose.v96.yml up -d --no-build --wait console
```

Les commandes suivantes utilisent le chemin du dépôt ; retirer `infra\`
pour le livrable. Conserver le même nom de projet. La CI garde le candidat
sept jours, sans publication de registre ni déploiement automatique.
Les empreintes détectent les changements de fichiers ; elles ne remplacent
pas une signature indépendante. Reconstruire peut modifier les correctifs
Debian ou les dépendances transitives. Pour reproduire une installation,
conserver l’archive exacte et le manifeste.

## Sauvegarde à froid et restauration

Suspendre les émetteurs et arrêter le serveur. Utiliser un nom inédit.
La maintenance refuse une base occupée par cette édition, les liens, les
journaux résiduels et l’écrasement d’une sauvegarde ou d’un espace existant.

```cmd
docker compose -p aiops96 -f infra\compose.v96.yml stop console
docker compose -p aiops96 -f infra\compose.v96.yml run --rm -T maintenance backup avant-mise-a-jour
docker compose -p aiops96 -f infra\compose.v96.yml up -d --no-build --wait console
```

Pour restaurer la copie dans le volume `recovery` encore vierge :

```cmd
docker compose -p aiops96 -f infra\compose.v96.yml stop console
set AIOPS_SLOT=recovery
docker compose -p aiops96 -f infra\compose.v96.yml run --rm -T maintenance restore avant-mise-a-jour
docker compose -p aiops96 -f infra\compose.v96.yml up -d --no-build --wait console
```

Contrôler les dossiers, les brouillons, les révisions d’apprentissage et
les dernières observations avant de reconnecter les émetteurs. Conserver
`AIOPS_SLOT=recovery` pour utiliser cette copie dans les terminaux suivants.
Pour revenir au volume original, arrêter la console, exécuter `set AIOPS_SLOT=primary`
puis relancer. Pour revenir aussi à une image antérieure, sélectionner sa
balise locale préalablement vérifiée via `set AIOPS_IMAGE=...` avant le
démarrage, avec un instantané antérieur compatible. Les écritures faites
après la sauvegarde ne sont pas rejouées.

La copie contient des données locales sensibles. Elle réside dans un volume
du même moteur, pas sur un site de secours. Ne pas employer `down --volumes`
sur une installation à conserver. Une sauvegarde externe chiffrée et un
exercice sur un autre hôte restent nécessaires avant un pilote.

## Qualification locale

Avec l’image 9.6.0 construite, Chrome disponible, les dépendances de test
installées et le port 18960 libre : `python -m lab96.drill`. Le banc utilise
un projet aléatoire et le code V9.5.2 de `7239765`, réemballé avec les
dépendances corrigées et le lanceur adapté. Il ne s’agit pas d’une image
historique publiée. Il vérifie l’ouverture du dossier dans Chrome, la
reprise du brouillon et la restitution d’un incident et de la révision
d’apprentissage. Les contrôles de corruption sont dans `tests/v96`.

Une exécution locale sur Docker Linux a mesuré **7,61 s** pour démarrer
le candidat après arrêt et **10,05 s** pour restaurer puis relancer la
version précédente, hors construction et téléchargement. Image candidate :
276 779 636 octets rapportés par le moteur. Les premiers contrôles Trivy ont
signalé des correctifs système, PDF et dépendances des outils d’installation.
La nouvelle image applique les mises à jour système, utilise pypdf 6.21.4
et retire les outils d’installation inutiles. Le contrôle local a ensuite
accepté l’archive : aucun secret détecté ni vulnérabilité haute ou critique
avec correctif disponible selon la base consultée. Ce constat est daté de
l’exécution et non une garantie permanente. Aucune autorisation d’intervention.
