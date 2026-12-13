# Exploitation du pilote V7

**Décision initiale : observation seule.** L’interface locale montre les résultats des règles, les signaux expérimentaux et le journal d’intervention. La qualification, le choix d’un mode de fonctionnement et l’approbation d’une proposition sont trois décisions distinctes. Les sources externes ne peuvent pas exécuter d’action.

## Démarrage dans un dossier neuf

Utiliser un compte Windows standard, Python 3.13 64 bits et Docker Desktop avec les conteneurs Linux. Dans le terminal **Command Prompt** de VS Code à la racine du projet :

```cmd
py -3.13 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python -m pip check
set OPS7_MODE=observe
set OPS7_ADVISOR=off
python -m ops7.profile init
python -m ops7.profile check
docker compose -p ops7-lab -f infra/compose.ops7.yml up -d --wait kafka
python -m ops7.stream verify
python -m pytest -q tests/v7
python -m lab7.stack smoke
python -m lab7.stack up
```

`smoke` démarre et arrête son propre superviseur. `up` reste au premier plan. Ne pas les lancer simultanément. L’interface est sur <http://127.0.0.1:8770/>. Pour un second terminal, exécuter `call .venv\Scripts\activate.bat`. `python -m lab7.stack status` affiche la santé. `python -m lab7.stack down` arrête la pile applicative. Le broker V7 reste disponible jusqu’à `docker compose -p ops7-lab -f infra/compose.ops7.yml stop kafka`. La démonstration académique sur 8765 est indépendante.

Dans l’archive de présentation V7, exécuter `python -m lab7.handoff check-extraction` après installation pour vérifier les fichiers par rapport à `SHA256.json`. Le dossier `reports/` contient des résultats enregistrés ; ce ne sont ni des autorisations ni les données de la session courante. Les modèles et les magasins de travail ne sont pas transférés. Une installation neuve démarre donc avec les règles et indique que la prévision n’est pas disponible. Le [guide de collecte](v7-observe.md) montre comment envoyer une commande et le [contrat public](v7-integration.md) montre comment vérifier le second client.

## Accès à la console

Chaque profil possède son propre répertoire de clés sous `%LOCALAPPDATA%\AiOps-V7`. Pour identifier son dossier **sans afficher de secret**, lancer `python -c "from ops7.profile import load_profile; print(load_profile().private)"`. Dans ce dossier privé, utiliser uniquement la clé du rôle attribué. Saisir celle-ci dans **Clé d’accès locale**. Le rechargement ou la déconnexion efface la session du navigateur. Ne pas placer la clé dans une URL ou dans une capture.

| Identité | Usage |
|---|---|
| `viewer` | Lire l’ensemble des services, les incidents et les traces expurgées |
| `owner` | Consulter la boutique ; les modifications du registre passent par revue de code |
| `operator`, `operator2` | Prendre en charge, analyser, surveiller, proposer et arrêter sur la boutique |
| `approver` | Approuver ou refuser une demande d’un autre opérateur, arrêter |
| `admin` | Examiner, arrêter et désactiver les interventions, sans pouvoir approuver sa propre action |
| `source-*`, `standby`, `observer` | Identités techniques distinctes, sans accès utilisateur à la console |

Un même compte de laboratoire possède les fichiers de clés de tous les rôles. Il s’agit d’une séparation de droits au niveau de l’API, pas d’une isolation équivalente à des comptes d’entreprise indépendants.

## Que faire en cas d’incident ?

1. Examiner la date UTC du dernier calcul et l’état de la collecte. Un indicateur absent ne prouve pas un retour à la normale. Vérifier `/health/live`, puis `status`, l’âge du plus ancien événement et le fichier `coverage.json` du profil.
2. Examiner le dénominateur : les règles de commande exigent 50 tentatives valides ou 50 réponses réussies sur 60 s. Le retard de traitement exige au moins 20 échéances sur cinq minutes. La file et la prévision ont besoin de 15 minutes d’historique. Les erreurs, la latence et les retards ne se confondent pas.
3. Dans **Incidents**, ouvrir une ligne. Vérifier la chronologie, les mesures et les contre-indications. Suivre **Prendre en charge → Lancer l’analyse → Mettre sous surveillance**. Seules 120 secondes consécutives de mesures admissibles et saines permettent la clôture. Une erreur 409 impose de relire la révision avant une nouvelle décision.
4. En cas d’échec du détecteur, garder l’observation. Une demande ne peut cibler qu’une prévision enregistrée sur la file de la boutique. Il faut un autre approbateur, une alerte fraîche, un contrôle des dépendances, le journal disponible et un témoin indépendant. La réserve ne déplace pas les tâches. Délai de mise en service : 30 s ; durée maximale : 300 s ; deux démarrages au plus par heure glissante, espacés de 600 s.
5. En cas de doute, utiliser **Arrêter la réserve** ou, avec le rôle d’administration, **Arrêt d’urgence**. Le blocage persiste après redémarrage. Une rupture de contrôle interdit de nouvelles prises de tâches. Vérifier la fin des travaux en cours et les reçus avant de reprendre. Ne pas modifier les tables pour forcer une qualification. Les tests de réserve active sont des simulations isolées.

Le conseiller facultatif exige un serveur Ollama local et `qwen3.5:4b`. Pour une session expérimentale, définir `set OPS7_ADVISOR=on` avant `up`. Les demandes sont bornées à huit en attente, avec une échéance de 30 s depuis l’envoi en file. Les codes de cause et d’indice sont contrôlés. Les suggestions n’ont pas de droits sur l’exécution.

La réserve est un processus distinct. Dans une étude ultérieure qualifiée et autorisée, le témoin `python -m lab7.witness` lirait les reçus signés et les tentatives du client local ; `python -m shop.standby run` consulterait les permis de cette même installation. Ces deux processus sont facultatifs et ne sont pas lancés par `up`. En observation, le consommateur de réserve refuse de démarrer. Un témoin absent ou périmé ne peut pas justifier un nouveau permis.

## Persistance, incident de collecte et restauration

Les quatre bases SQLite locales sont `platform.sqlite`, `orders.sqlite`, `payments.sqlite` et `observer.sqlite`. Les accusés HTTP 202 indiquent une admission durable. Si le relais devient indisponible, laisser la boutique traiter ses commandes ; contrôler le remplissage et les compteurs `*.drops`. Après retour du broker, réconcilier les identifiants acceptés et projetés, les reçus client et les doublons. Une correction de la connexion ne justifie pas de rejouer des alertes périmées.

Pour une sauvegarde cohérente, fermer le superviseur et le témoin, puis sauvegarder les quatre magasins dans un **nouveau** répertoire local. Voici une procédure Python interactive, depuis le dossier de recherche. Elle garde les anciennes données intactes et ne reprend pas les permis :

```python
from ops7 import maintenance, profile
from pathlib import Path
import os, time

source = profile.load_profile()
target = source.home.parent / ("snapshot-" + str(time.time_ns()))
checksum = maintenance.backup(source.home, target)
os.environ["OPS7_HOME"] = str(source.home.parent / ("restore-" + str(time.time_ns())))
os.environ["OPS7_MODE"] = "observe"
fresh = profile.load_profile()
profile.init(fresh)
counts = maintenance.restore(target, fresh, checksum)
print(fresh.home, counts)
```

Si le profil source est le dossier par défaut `artifacts/v7/state`, choisir pour la restauration un sous-dossier neuf de `artifacts/v7/` distinct de `studies`. Conserver l’empreinte de la sauvegarde séparément. Dans un nouveau CMD, fixer `OPS7_HOME` au chemin restauré puis lancer `python -m ops7.profile check` et `python -m lab7.stack up`. Vérifier les écritures en attente, la rotation des clés et le blocage des autorisations avant toute reprise.

Hors ligne, `maintenance.purge(source.home, time.time())` applique les durées de conservation : sept jours pour les signaux bruts projetés, 30 jours pour les décisions et 90 jours pour les dossiers résolus. L’historique d’action est conservé si la chaîne contient encore un élément récent ou non clôturé ; une chaîne entièrement expirée est remplacée par un point de contrôle. Les preuves d’études scellées et les livraisons non résolues restent distinctes.

## Reproduire une étude

Les commandes suivantes sont destinées au dépôt de recherche complet, avec le broker V7 démarré et le superviseur arrêté. Une exécution dans un répertoire déjà scellé vérifie les empreintes et réutilise le résultat. Un écart demande un nouveau dossier de recherche propre. Ne pas effacer une étude pour faire disparaître un échec. `pilot01` correspond à la version historique `c653e11`. `pilot02` emploie les mêmes charges, paramètres et partitions de validation, avec un correctif de collecte et une nouvelle mesure en temps réel.

```cmd
python -m lab7.workloads freeze --study pilot02
python -m lab7.selection freeze --study pilot02
python -m lab7.evaluate run --study pilot02
python -m lab7.soak run --study pilot02
python -m lab7.trials freeze --study pilot02
python -m lab7.release evaluate --study pilot02
python -m lab7.drill run --study pilot02
python -m lab7.handoff verify --study pilot02
```

Le test chronométré prend 45 minutes plus le démarrage et le drainage. Une suspension de l’hôte invalide le rythme prévu. Les mesures de l’horloge virtuelle sont indépendantes des latences réelles du pilote. La vérification complète nécessite aussi les fichiers de recherche V5/V6, hors archive légère. Le résultat de la commande de livraison se trouve dans `artifacts/v7/studies/pilot02/handoff/`. Ne jamais charger des objets sérialisés reçus d’une source non vérifiée.

### Résultat prédictif de `pilot01`

L’étude sélectionne ses seuils sur 520 charges distinctes avant les 1 280 charges de test. La seule méthode retenue en sélection est le boosting, avec deux décisions consécutives au-dessus de la marge brute 0,9830213919157434. Les chiffres suivants se rapportent à la **réplique à horloge virtuelle**, pas à un système de production.

| Test | Épisodes de retard | Anticipés à 5–10 min | Rappel global | Précision des avertissements |
|---|---:|---:|---:|---:|
| Principal | 192 | 81 | 42,19 % | 98,78 % |
| Trafic alterné | 192 | 64 | 33,33 % | 100 % |

Les deux rappels manquent le minimum de 50 %. Les règles de détection n’atteignent pas les 30 jours d’observation **admissible** requis par famille. Les périodes à faible volume et le drainage des files réduisent l’exposition. Sur le trafic alterné, la règle de retard génère en outre 6,75 notifications non utiles par jour admissible. Avec la dégradation simultanée de télémétrie, aucune fenêtre ne remplit le minimum de couverture ; le rappel est nul et la précision indéfinie. Ne pas interpréter le silence du système comme une réussite. La prévision conserve une valeur diagnostique uniquement. Voir `validation/detection.json` et `validation/forecast.json`.

### Premier essai en temps réel

La première tentative a été invalidée par une interruption de l’horloge de traitement de 1 980 s. Après isolation du flux et ajout du contrôle de cadence, les 2 700 commandes proposées ont toutes été traitées. Les 209 749 événements admis pendant la mesure ont rejoint la projection. Un épisode d’échec et un épisode de latence de commande ont été signalés respectivement 0,38 et 0,82 seconde après confirmation. Deux événements ne suffisent pas à caractériser la distribution en exploitation. Le retard maximal observé de la plus ancienne tâche avoisinait 90 s : aucun dépassement du délai de 120 s n’a été confirmé. Le délai de notification de cette famille reste inconnu.

Le rapprochement après drainage a révélé 2 699 signaux d’acceptation pour 2 700 reçus d’acceptation, malgré 2 700 signaux de fin de traitement. L’intégrité après admission ne mesure pas les omissions en amont. Une écriture commencée avant l’échantillonnage mais validée après celui-ci peut être omise par un curseur temporel. Cette limite fait partie du résultat initial ; elle ne doit pas être effacée par un nouvel essai.

Le test de concurrence `tests/v7/test_sampling.py` reproduit ce cas. Le correctif enregistre chaque transition métier dans une table propre à l’émetteur, dans la même transaction que l’état de commande. L’échantillonneur avance par numéro de transition visible, indépendamment de l’heure de la commande. L’observateur garde un journal séparé : le rapport `business_signals` vérifie chaque paire (identifiant de commande, étape), au lieu de déduire la complétude de l’égalité de deux totaux.

### Vérification du correctif — `pilot02`

La charge commence maintenant après le premier calcul du moteur : la durée variable du démarrage des processus Windows ne décale plus les perturbations. Les 45 minutes du second pilote ont donné 2 725 tentatives pour 2 700 commandes distinctes terminées. Dans la fenêtre de mesure, les 209 766 événements admis ont été projetés, dont 180 000 événements de la seconde application envoyés à 100/s pendant les 30 minutes de charge. Le relevé à la limite temporelle contenait 2 700 signaux d’acceptation et 2 699 de fin. Après drainage, le contrôle par identifiant retrouve **5 400/5 400** signaux attendus, sans omission ni événement supplémentaire.

| Famille | Épisodes confirmés | Délai depuis le début | Délai depuis la confirmation |
|---|---:|---:|---:|
| Erreurs de commande | 1 | 30,33 s | 0,33 s |
| Latence de commande | 1 | 31,25 s | 1,25 s |
| Retard de traitement | 0 | Non mesuré | Non mesuré |

Le P95 du délai admission → projection est de 0,413 s. Le P95 du délai entre l’échéance du calcul et sa publication est de 3,70 s. Ces durées sont descriptives : le poste exécutait aussi des calculs hors ligne. Un seul épisode par famille ne valide pas un objectif de performance en entreprise. Les résultats virtuels de détection et de prévision restent sous leurs critères de qualification. L’absence d’incident confirmé de traitement ne permet pas d’évaluer son délai d’alerte.

### Portée des comparaisons appariées

Sur `pilot01`, les deux séries de 640 charges ont produit chacune 192 charges témoins avec un retard confirmé. Les cinq bras de prévention ont traité les mêmes entrées, soit 6 400 exécutions. Le second essai de récupération a utilisé 1 280 autres charges avec deux bras, soit 2 560 exécutions. Les conditions de qualification n’étant pas remplies, aucune réserve n’a démarré. Le résultat `not_eligible` confirme le respect du refus. Aucune réduction de délai ni aucun bénéfice préventif ne peuvent en être déduits.

Dans un exercice distinct sur le broker V7, une interruption de 60 secondes a accumulé 6 660 événements en attente. Le rattrapage de cette file a pris 3,30 s après reconnexion. Les 500 positions relues lors du redémarrage n’ont pas dupliqué les projections. L’exercice a réconcilié 6 677 événements, 60 commandes et 120 reçus, puis restauré quatre magasins avec de nouvelles clés en mode observation. Le test interrompt le relais du laboratoire, pas le conteneur de la démonstration académique.

La répétition sur `pilot02` après correction a accumulé 6 667 événements pendant les 60 s de déconnexion. La file a été rattrapée en **4,79 s** après reconnexion, sous la limite de 120 s. Les 6 684 événements admis ont été projetés, y compris après relecture de 500 positions. La restauration a conservé les 60 commandes et leurs 120 reçus, avec de nouvelles clés et le mode observation imposé. Ce test mesure la reprise du relais local, pas la haute disponibilité d’un cluster de production.

## Décision avant toute intégration d’entreprise

Le responsable du service doit documenter l’objectif client, les seuils de charge, la classification des données et leur durée de conservation, l’astreinte, les destinataires des notifications, le coût de la réserve et les conditions d’arrêt. Exiger une authentification d’entreprise distincte par personne, des flux chiffrés, des droits minimaux, des journaux conservés indépendamment et des exercices de restauration et de bascule en préproduction. Le démarrage se fait en lecture seule pendant au moins 30 jours, prolongés si trop peu d’incidents indépendants sont observés. Une intervention réelle exige une décision distincte, une procédure de retour arrière et un déploiement limité. Le pilote local ne fournit aucune autorisation de ce type.
