# V8.2 — Enquête et classement des causes possibles

[Protocole](plans/v82-investigation.md) · [Résultats agrégés](evidence/v82-diagnosis01.json) · [Documents et topologie](v812-context.md) · [Feuille de route](ROADMAP.md)

**Décision : aide à l’investigation uniquement.** La version distingue la localisation du symptôme, le mécanisme immédiat compatible avec les mesures et le déclencheur sous-jacent encore inconnu. Le moteur ne dispose d’aucun droit d’intervention. Une sélection valide du modèle n’est pas une preuve de causalité.

## Démonstration dans Windows CMD

Depuis la racine du dépôt, avec Python 3.13 et les dépendances du fichier `requirements.txt` :

```cmd
call .venv\Scripts\activate.bat
python -m lab82.demo --scenario pool --markdown
python -m lab82.demo --scenario authorization --advisor off --markdown
python -m lab82.demo --scenario ambiguous --advisor off --markdown
python -m lab82.demo --scenario broken_trace --advisor off --markdown
```

La démonstration prépare une bibliothèque temporaire et des observations synthétiques. Aucun lancement de boutique n’est requis. Dans `pool`, la durée est dominée par le paiement et des mesures distinctes attestent une saturation avec attente. Dans `authorization`, les mesures SQL manquent : la localisation au paiement peut être retenue, mais pas la saturation. Dans `ambiguous`, la pression CPU et la saturation SQL sont simultanées ; le moteur conserve la localisation sans choisir arbitrairement entre les deux mécanismes. Dans `broken_trace`, les segments ne permettent pas de reconstruire un chemin complet.

Sans `--markdown`, la sortie JSON comprend les références et les valeurs locales. Le fournisseur par défaut est NVIDIA Nemotron 3 Ultra (`NVIDIA_API_KEY`). Utiliser `--advisor local` pour Ollama ou `--advisor off` pour le classement déterministe. L’analyse locale est disponible même si l’inférence échoue.

## Enquêter sur la boutique

Sélectionner le même `OPS7_HOME` que la boutique. Le profil doit avoir enregistré une confirmation V7. Les avertissements expérimentaux V7.5.x ne créent pas à eux seuls de dossier. Installer les [fiches approuvées](v81-knowledge.md) et le [dossier d’application](v812-context.md) pour enrichir le résultat.

```cmd
python -m ops82.investigate --advisor off
python -m ops82.investigate --incident ID --knowledge current --retrieval hybrid
python -m ops82.investigate --advisor off | python -m ops82.report
```

Remplacer `ID` par l’identifiant local de l’incident. Par défaut, l’enquête utilise le dossier le plus récemment ouvert. Les mesures sont limitées à la confirmation initiale. `--knowledge initial` exige que les documents aient déjà été approuvés à cette date. `current` consulte les connaissances actuelles en conservant les observations et versions historiques. Ce mode est rétrospectif. `off` désactive l’enrichissement documentaire.

### Lire le résultat

- `impact` : symptôme, effectif et mesure au moment de la confirmation. `timeline` situe le début, la confirmation et les changements récents.
- `location` : service compatible avec les observations, ou `unknown`. `immediate` : premier mécanisme retenu ou abstention. `underlying_trigger` reste `unverified` ; un déploiement récent ne suffit pas à prouver une régression.
- `confidence` : `location_only` pour la localisation, `mechanism_supported` pour une explication plus précise ou `abstain`. Ce ne sont pas des probabilités.
- `alternatives` : tests favorables, contradictions et éléments manquants. Les références renvoient à `observations`. `deterministic` est le classement de référence ; `ranking` est le classement final.
- `tools` : contrôles locaux effectués. `follow_up` : vérification complémentaire, résultat, références et prochaine question à examiner. Les contrôles autorisés sont la couverture des traces, la simultanéité des pressions, l’évolution des débits et la présence de changements.
- `advisor.status` : `validated` signifie que la réponse respecte le format et les hypothèses admissibles ; `rejected`, `timeout` ou une indisponibilité laissent le résultat local disponible. Une abstention explicite valide ne peut pas être remplacée par un diagnostic forcé.
- `documentation`, `topology`, `knowledge` : passages, dépendances, fiches et précédents accessibles. Un précédent similaire ne prouve pas que la cause actuelle est identique.

### Ce que mesurent les contrôles

La référence est une fenêtre de 60 s **se terminant 120 s avant le début**. La fenêtre récente couvre les 60 s précédant la confirmation. La référence est un point de comparaison et peut déjà être dégradée.

Pour chaque requête lente réussie, les segments doivent être uniques et reliés par identifiant de trace et de parent. Le moteur calcule séparément la durée de paiement, la durée de commande hors paiement et la durée de passerelle hors commande. Il compare la médiane de leurs parts sur les requêtes appariées. Il faut au moins cinq requêtes lentes, 80 % de chemins complets, des mesures disponibles et une part dominante d’au moins 60 %. Le résidu inclut notamment le transport ; il n’identifie pas une ligne de code fautive.

Pour les erreurs, le moteur localise le niveau le plus profond où l’erreur est observée. Il demande au moins deux erreurs, dix succès et une couverture suffisante des appels réussis. Des segments manquants sur les échecs peuvent encore biaiser cette localisation.

Pour le traitement asynchrone, le moteur compare les arrivées et les fins observées à la référence. Une hausse de la demande d’au moins 40 % et une baisse du débit d’au moins 25 % constituent deux hypothèses distinctes. Une file en retard et en croissance est requise. Si les deux causes sont étayées, il s’abstient de les départager.

### Diagnostics complémentaires de paiement

Le simulateur actuel publie une concurrence HTTP, pas le nombre de connexions SQL occupées. V8.2 accepte un export numérique local facultatif, limité à 64 Kio et 60 mesures. Il ne se connecte pas directement à un serveur de base de données. Exemple **fictif** de format :

```json
{
  "scope": "pilot/lab",
  "journey": "checkout",
  "incident": "ID_DU_DOSSIER",
  "service": "payments",
  "version": "v1",
  "samples": [
    {"at": 3580, "available": 3581, "db_used": 50, "db_limit": 50, "db_wait_ms": 1110, "cpu_ratio": 0.4},
    {"at": 3585, "available": 3586, "db_used": 49, "db_limit": 50, "db_wait_ms": 1050, "cpu_ratio": 0.3},
    {"at": 3590, "available": 3591, "db_used": 50, "db_limit": 50, "db_wait_ms": 1200, "cpu_ratio": 0.4}
  ]
}
```

```cmd
python -m ops82.investigate --incident ID --diagnostics C:\Mesures\paiements.json
```

`at` et `available` sont les secondes Unix de mesure et de disponibilité. Seules les observations du périmètre, de la version et du dossier attendus sont admissibles. Les mesures tardives ou futures sont ignorées. La série doit comporter au moins trois observations sur dix secondes et la dernière ne doit pas avoir plus de dix secondes. L’hypothèse SQL exige simultanément ≥95 % d’utilisation et ≥500 ms d’attente sur au moins 67 % des lectures appariées. La pression CPU exige une médiane ≥90 %. Ces seuils sont expérimentaux. Un export externe est déclaré comme tel ; la validation du format ne garantit pas son authenticité.

## Rôle du modèle

Les contrôles déterministes collectent les observations et testent chaque hypothèse. Le modèle reçoit le symptôme codé, les noms des hypothèses, des prédicats favorables, contradictoires ou manquants, la présence de documents et précédents compatibles et la liste des vérifications autorisées. Il ne reçoit pas le classement local, les étiquettes d’injection, les identifiants de production, les valeurs numériques, les textes des documents ni les journaux bruts. Il peut ordonner jusqu’à trois hypothèses admissibles, s’abstenir et choisir une vérification complémentaire. La réponse est validée localement. Une hypothèse incompatible ou une opération non enregistrée fait rejeter la réponse entière.

Il s’agit d’un classement contraint sur un catalogue de mécanismes de la boutique. La découverte de mécanismes inconnus, les connecteurs d’infrastructure réels et les corrections par l’opérateur restent à valider séparément.

## Étude `diagnosis01`

| Comparaison | Premier choix juste | Présent dans les trois premiers | Abstentions correctes sur les contrôles |
|---|---:|---:|---:|
| Règles locales, 240 observations synthétiques | 180/180 | 180/180 | 60/60 |
| Règles locales, sous-échantillon apparié | 9/9 | 9/9 | 3/3 |
| NVIDIA seul, mêmes 12 cas | 8/9 | 8/9 | 2/3 |
| Résultat avec repli local, mêmes 12 cas | 9/9 | 9/9 | 3/3 |

Les douze scénarios comprennent neuf mécanismes attribuables et trois contrôles. Chaque scénario a vingt répétitions. Les étiquettes sont fixées par le générateur avant l’enquête. Elles ne sont pas transmises au moteur. Les profils restent construits dans le même laboratoire que les règles : le résultat local parfait indique une bonne séparation sur ces exemples et ne mesure pas la généralisation. Le petit nombre d’hypothèses admissibles limite également l’interprétation du top trois.

Sur le premier exemplaire de chaque scénario, NVIDIA a renvoyé dix réponses validées et deux réponses rejetées : latence de paiement sans mesure du mécanisme et signaux simultanés de pression CPU et SQL. Les rejets ne sont crédités ni comme diagnostics ni comme abstentions du modèle. Le P95 synthétique est de 2,76 s avec NVIDIA et de 17,5 ms pour le traitement déterministe sur l’ensemble local. Les contrôles structurels ont vérifié 4 194 références locales et 207 sur les rapports assistés. La validité structurelle d’une référence ne prouve pas que la conclusion est vraie.

### Relecture distincte de trois incidents chronométrés `stable01`

| Incident | Constat à la confirmation | Résultat NVIDIA | Temps de relecture |
|---|---|---|---:|
| Erreurs de commande | 6 erreurs sur 64, aucune erreur aval observée | Validé | 1,377 s |
| Latence de commande | 35 requêtes lentes sur 62 ; part médiane du paiement : 96,84 % | Rejeté, repli local | 2,336 s |
| Retard de traitement | 504 tâches en file ; débit de 1,88 à 0,48 tâche/s | Validé | 3,291 s |

Les trois localisations correspondent au composant perturbé selon le calendrier du laboratoire et les débuts du témoin indépendant. Aucune mesure CPU ou SQL complémentaire n’a été fournie. Le moteur n’a pas attribué la latence à une fuite. Ces durées mesurent une relecture avec bibliothèque temporaire approuvée aujourd’hui, et non le temps de détection ou une garantie de service. Le classement hébergé n’atteint pas la cible de 95 % dans les trois premiers choix ; le taux de déclarations non étayées sur des cas réels reste inconnu. Aucun modèle n’est qualifié pour intervenir.

## Reproduire les vérifications

```cmd
python -m pytest -q tests/v82 tests/v812 tests/v811 tests/v81 tests/v8 tests/v754 tests/v7
python -m lab82.evaluate freeze --study diagnosis01
python -m lab82.evaluate run --study diagnosis01 --advisor nvidia
```

Le mode `--advisor off` permet la comparaison synthétique locale sans clé. `--advisor local` sélectionne Ollama ; cette étude n’a pas mesuré ses performances. Pour la relecture, il faut le profil privé V7 issu de l’essai `stable01`, avec les trois dossiers aux temps du témoin publié. Dans le terminal qui pointe vers ce profil :

```cmd
python -m lab82.evaluate archive --study diagnosis01 --advisor nvidia
python -m lab82.evaluate verify --study diagnosis01 --advisor nvidia
```

Les résultats sous `artifacts/v82/` sont scellés et réutilisés à l’identique. Changer d’identifiant pour une nouvelle expérience. Sceau final : `189e09822637346a8a0e9887aebee57972499840101883ae561fb19c2221e670`. SHA-256 du [bilan publié](evidence/v82-diagnosis01.json) : `a3fe815122c69d9bf9e5c9419deec356b7e3584b281cd9cca4aed39271a7424f`.
