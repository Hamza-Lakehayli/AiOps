# V8.5 — Apprentissage local après installation

[Protocole](plans/v85-continuous-learning.md) · [Bilan agrégé](evidence/v85-learning01.json) · [Démarrage sans historique](v84-zero-history.md) · [Feuille de route](ROADMAP.md)

**Décision : observation seule.** Le moniteur a détecté des écarts invisibles aux seuils documentés. Il a aussi signalé trop de variations légitimes. Le résultat `cold` de V8.4 reste disponible à chaque événement. La comparaison apprise ne modifie aucune décision de V8.4 et ne déclenche ni notification externe ni action.

## Essai en une commande

Depuis Windows CMD, à la racine du dépôt avec Python 3.13 :

```cmd
python -m lab85.demo
```

Cette démonstration utilise une horloge virtuelle et un répertoire temporaire vide. Le banc simule la vérification de huit minutes saines puis de trois incidents. Sur le quatrième ralentissement, le P95 atteint environ 473 ms, sous le seuil documentaire de 800 ms mais au-dessus de la borne apprise d’environ 154 ms. Le modèle propose une cause déjà confirmée sur trois incidents comparables. L’annulation de la dernière confirmation ramène le support à deux cas : le modèle s’abstient de nouveau. Aucun exemple n’alimente un profil opérationnel.

## Observer un flux réel

```cmd
python -m ops84 onboard knowledge\cold-start\dispatch.md --namespace parcel/lab/route/dispatch --out artifacts\v85\dispatch.json
python -m ops85 watch artifacts\v85\dispatch.json --home artifacts\v85\parcel --follow C:\Mesures\dispatch.jsonl
```

Si le contrat existe, sauter la première commande. Le fichier à suivre doit déjà exister. Le lecteur commence à sa fin. Sans `--follow`, la commande lit les nouvelles lignes JSON sur l’entrée standard. Utiliser le [format V8.4](v84-zero-history.md) : `namespace`, `service`, `version`, `id`, `at`, et des mesures ou un journal. Un seul lecteur par espace de travail. Pour une nouvelle version ou un autre contrat, choisir un autre `--home`.

Le champ facultatif `exclude` est une liste de motifs : `maintenance`, `deployment`, `synthetic`, `incident`, `gap`, `uncertain`. Le producteur doit signaler ces périodes. Exemple de métadonnée à ajouter à une observation : `"exclude":["maintenance"]`. Aucune donnée du flux ne peut s’autodéclarer saine ou confirmer une cause. Un test synthétique doit utiliser son propre répertoire temporaire ou porter le marquage `synthetic`.

Le résultat `cold` est immédiat. `closed` contient les bilans des minutes UTC révolues au prochain événement ou à la fin de l’entrée. En l’absence de trafic, il n’y a pas de minute inventée. Les minutes non terminées ne sont pas apprises à l’arrêt. Chaque bilan comprend :

| Champ | Signification |
|---|---|
| `ref`, `revision` | Empreinte de la fenêtre et révision utilisée **avant** sa revue |
| `window.templates`, `window.transitions` | Fréquences des formes masquées et des successions proches |
| `window.values`, `window.exclusions` | Mesures agrégées et motifs de mise à l’écart |
| `comparison` | Support historique, médiane, dispersion, bornes, nouveaux motifs et écarts |
| `phase` | `pending` : à vérifier ; `excluded` : non admissible comme référence saine |
| `shadow` | Suggestion séparée issue des causes confirmées ; aucun droit d’action |

### Vérifier une minute et apprendre

Dans un second terminal, reprendre le même contrat et le même répertoire. Remplacer `REF` par l’empreinte de la fenêtre :

```cmd
set CONTRACT=artifacts\v85\dispatch.json
set WORK=artifacts\v85\parcel
python -m ops85 inspect %CONTRACT% --home %WORK%
python -m ops85 export %CONTRACT% --home %WORK% > artifacts\v85\revue.json
python -m ops85 healthy %CONTRACT% REF --home %WORK%
```

`inspect` liste notamment les fenêtres récentes et la révision du modèle. `export` fournit les agrégats nécessaires à la revue. Utiliser `healthy` uniquement après vérification indépendante de la période. Pour ignorer un bilan, utiliser `reject` à la place de `healthy`. Les minutes de maintenance, de déploiement ou de simulation explicitement marquées ne sont pas conservées pour revue.

### Proposer, confirmer et corriger

```cmd
python -m ops85 propose %CONTRACT% REF --home %WORK% --incident INC-42 --cause network_delay
python -m ops85 confirm %CONTRACT% REF --home %WORK% --cause dependency_latency --action configuration --outcome recovered
```

`propose` enregistre une hypothèse, pas une étiquette d’apprentissage. Utiliser l’identifiant **du même incident** pour toutes ses fenêtres : une seule proposition peut être enregistrée par incident dans le journal. `confirm` exige une vérification de la cause en dehors du moniteur. L’action déclarée et son résultat sont distincts ; `unverified` est le résultat par défaut. Déclarer une récupération n’établit pas que l’action en est responsable.

La revue V8.3 peut informer cette analyse humaine, mais elle n’est pas automatiquement reliée à une autre application V8.4. La séparation entre proposition et confirmation est celle du processus local : le logiciel n’authentifie pas deux personnes distinctes. Utiliser `python -m ops85 confirm --help` pour les catégories acceptées.

### Retour arrière et effacement

```cmd
python -m ops85 rollback %CONTRACT% --revision 11 --home %WORK%
python -m ops85 forget %CONTRACT% REF --home %WORK%
python -m ops85 reset %CONTRACT% --expect-contract EMPREINTE --home %WORK%
```

Ces exemples sont indépendants. Remplacer `11` par la révision courante. `rollback` annule le dernier ajout sain ou la dernière confirmation si la révision correspond. Il avance le numéro de révision et ne permet pas de remonter une chaîne de suppressions. `forget` retire une fenêtre ou un cas précis du calcul futur. `reset` exige l’empreinte du contrat fournie par `inspect` et vide les données du journal. Arrêter le lecteur avant une remise à zéro. Ces opérations ne détruisent pas les exports déjà réalisés ni les copies de sauvegarde. V8.4 reste accessible via `python -m ops84 watch %CONTRACT%`.

## Ce que le moteur apprend

**V8.5.1 — Formes et séquences.** Un vocabulaire limité conserve les termes structurels ; les autres mots, identifiants, adresses et valeurs sont remplacés par `<*>`. Deux messages espacés de plus de dix secondes ne forment pas une transition. La fenêtre retient au plus 64 formes et 64 transitions ; un dépassement interdit la revue saine. Cette méthode peut fusionner des messages très différents. Aucun corps de journal, identifiant libre de requête ou identifiant de trace n’est écrit dans le journal d’apprentissage. Les références et les identifiants d’incident sont des empreintes locales.

**V8.5.2 — Comportement.** Chaque contrat est isolé par empreinte. Les références sont séparées par service, tranche UTC de six heures et volume inférieur ou supérieur ou égal à 60 événements par minute. Les mesures requises par le contrat, hors codes d’erreur, doivent couvrir les quatre quarts de minute avec au moins 20 observations par champ. Les événements désordonnés, les retards de plus de cinq secondes, les erreurs, les dépassements documentés et les anomalies détectées ne mettent pas à jour le profil sain. La couverture d’une minute ne garantit pas à elle seule l’absence de panne.

Le moteur compare les P95 par minute, ou le taux de réponses 5xx, aux 64 dernières minutes saines admissibles, après au moins huit revues. La limite haute est la médiane augmentée du maximum entre six écarts absolus médians, 30 % de la médiane et une marge minimale par mesure. Un nouveau motif ou une transition inconnue déclenche aussi un indice. La révision observée à l’ouverture de la minute détermine les antécédents admissibles. Le journal conserve jusqu’à 72 fenêtres saines par groupe, 128 autres fenêtres récentes et 256 dossiers de retour d’expérience. Au-delà de cette dernière limite, il faut gérer explicitement les dossiers avant d’en ajouter. Les données restent dans `learning-v85.sqlite`.

**V8.5.3 — Retour d’expérience.** Le modèle expérimental compare la signature des écarts, formes, transitions, seuils dépassés et codes reconnus dans le même groupe. Une cause exige au moins trois cas antérieurs confirmés et 80 % d’accord. C’est une fréquence locale sur des signatures identiques, pas une probabilité calibrée ni un réentraînement du modèle de langage. Le calcul standard fonctionne sans dépendances externes, fournisseur distant ou jeu de données client préalable.

## Évaluation `learning01`

```cmd
python -m pytest -q tests/v85 tests/v84
python -m lab85.evaluate
```

Vingt répétitions chronologiques par contrat, deux applications internes et un espace vide par répétition. Le banc vérifie les périodes de référence et trois causes avant de figer chaque modèle pour les essais suivants. Les étiquettes de test ne sont pas transmises au lecteur. Sur 680 minutes de test, 440 sont admissibles (64,71 %). Les 240 autres couvrent données rares ou tardives, lacunes, déploiement, maintenance et simulation. Les expériences ne représentent pas du temps réel en entreprise.

| Résultat par application | Routage | Rendu |
|---|---:|---:|
| Minutes d’incident admissibles | 100 | 100 |
| Signalements V8.4 | 20 | 20 |
| Signalements V8.4 ou comportementaux | 100 | 100 |
| Minutes normales signalées par V8.4 | 0 / 120 | 0 / 120 |
| Minutes normales signalées avec apprentissage | 49 / 120 | 51 / 120 |
| Nouveautés associées à une perturbation | 40 / 60 | 40 / 60 |
| Suggestions correctes parmi les incidents ayant reçu une suggestion | 20 / 40 | 20 / 40 |
| Incidents sans suggestion de cause | 60 / 100 | 60 / 100 |
| Suggestions sur des minutes normales | 29 | 31 |

Les changements d’identifiants et de régime de trafic n’ont produit aucune alerte dans ces essais. En revanche, les 40 nouveautés bénignes et 60 des 120 minutes de dérive progressive ont été signalées. Chaque application ne fournit que deux heures de contrôle admissibles : les taux normalisés de 588 et 612 minutes signalées par jour ne sont pas des estimations fiables de notifications quotidiennes. Le délai médian sur les cas détectés est de 57 s pour V8.4 et de 60 s pour le système combiné, sur des dénominateurs différents.

Un ralentissement de dépendance et un retard réseau peuvent présenter la même signature. Le modèle a proposé la même cause pour les deux. En comptant les abstentions, il n’a trouvé la bonne cause que pour 20 % des minutes d’incident. L’augmentation du rappel ne suffit donc pas à justifier une promotion. Tester la persistance, la différence entre nouveauté et gravité et des indices discriminants sur de nouvelles charges avant de modifier les seuils.

**Test de contamination :** les 480 minutes consécutives d’un ralentissement simulé de huit heures, sous le seuil documentaire, ont toutes été refusées à la revue saine. L’empreinte des 16 minutes de référence est restée identique. Le journal final conservait 128 fenêtres exclues et les 16 fenêtres saines. Ce test vérifie une panne donnée après amorçage ; il ne protège pas d’une validation humaine incorrecte des toutes premières minutes.

Le [bilan publié](evidence/v85-learning01.json) inclut les empreintes des sources et du protocole. SHA-256 : `97e419ff93f73fafb94ccd95663e80773ddbdfdc9034cec3ea24450b31f93da7`. Prochaine étape : [V8.6, transfert indépendant](plans/v85-learning-and-v86-transfer.md).
