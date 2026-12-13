# V8.1 — Recherche documentaire et mémoire des incidents

[Plan](plans/v81-knowledge.md) · [Résultats vérifiés](evidence/v81-knowledge01.json) · [Enquête V8.0](v8-investigation.md) · [Feuille de route](ROADMAP.md)

**NVIDIA Nemotron 3 Ultra est le fournisseur par défaut.** L’enquête rassemble localement les observations, recherche les fiches approuvées et propose une vérification avec ses références. Le modèle choisit parmi les vérifications compatibles. Il ne peut pas déclarer une cause racine, exécuter une commande ou modifier l’état de la boutique.

## Essayer sans incident réel

Sous Windows CMD, à la racine du projet, avec l’environnement Python 3.13 installé depuis le fichier `requirements.txt` :

```cmd
call .venv\Scripts\activate.bat
python -m ops8.nvidia check
python -m lab81.evaluate demo
```

La démonstration utilise un exemple de file d’attente et une bibliothèque temporaire. Elle n’écrit pas dans le profil de la boutique. Le test `check` vérifie seulement la présence de `NVIDIA_API_KEY` dans le processus. Pour configurer la variable utilisateur, voir le [guide du fournisseur](v8-investigation.md). Si elle vient d’être ajoutée, rouvrir le terminal ou VS Code.

## Préparer la bibliothèque du profil

Utiliser le même `OPS7_HOME` que pour la [boutique V7](v7-operations.md). Les documents et les décisions de revue sont enregistrés dans `knowledge-v81.sqlite`, à côté de `platform.sqlite`. Seul le premier fichier est modifié.

```cmd
python -m ops81.memory install
python -m ops81.memory list
```

`install` ajoute cinq procédures françaises à l’état `draft`. Elles concernent les débits, la profondeur de file, le P95 des paiements, la couverture des traces et la localisation des erreurs de passerelle. Relire `check`, `versions` et `observation` de chaque fiche. Pour valider une fiche, remplacer `REF` par son champ `ref` complet :

```cmd
python -m ops81.memory approve REF
```

Une nouvelle installation ne duplique pas la même révision. Un même nom et un même numéro de révision ne peuvent pas recevoir deux contenus différents. La référence est l’empreinte SHA-256 du document. `python -m ops81.memory withdraw REF` retire une révision approuvée sans réactiver sa devancière. Une modification de procédure nécessite une nouvelle révision dans `ops81/catalog.py` et une nouvelle revue. Cette revue locale repose sur les droits du compte Windows du laboratoire ; ce n’est pas un dispositif multi-utilisateur d’approbation.

## Enquêter et interpréter les citations

```cmd
python -m ops8.investigate
python -m ops8.investigate --incident ID --knowledge current
python -m ops8.investigate --advisor local --retrieval hybrid
python -m ops8.investigate --advisor off
```

- Remplacer `ID` par un identifiant du profil. Sans `--incident`, le dernier incident ouvert est sélectionné, même si son état a changé depuis.
- `--knowledge initial` est le réglage par défaut : les fiches doivent avoir été approuvées à l’instant de la décision d’origine. Une fiche installée aujourd’hui ne sera pas citée dans une ancienne enquête. `--knowledge current` permet de relire cette enquête avec les fiches disponibles aujourd’hui, en conservant les observations et les versions du jour de l’incident. Cette vue est rétrospective. Les précédents doivent toujours avoir été résolus avant le début de l’enquête étudiée.
- `--advisor nvidia` appelle directement Nemotron sans attendre Ollama. `--advisor local` utilise seulement Ollama (`qwen3.5:4b`). `--advisor auto` conserve l’ancien mode Ollama puis NVIDIA après huit secondes de délai. `--advisor off` désactive l’inférence. `--knowledge off` permet de reprendre la simple sélection d’observations de V8.0.
- `knowledge.runbooks` et `knowledge.incidents` affichent au plus trois résultats de chaque type. `advisor.references` renvoie aux observations du dossier. `advisor.runbook` et `advisor.revision` identifient la procédure. `advisor.precedent`, s’il existe, renvoie à une observation passée comparable. Une récupération passée ne prouve pas l’efficacité d’une intervention.
- `no_match` indique qu’aucun document admissible n’a été trouvé. Vérifier les dates de revue, les versions et le profil. `insufficient_evidence` indique une observation incomplète ou contradictoire. `memory_only` ne permet pas de proposer une procédure. `library_unavailable` signale notamment une empreinte incorrecte. En l’absence de procédure approuvée, aucune requête de sélection n’est envoyée.

La recherche filtre le périmètre `pilot/lab`, le parcours `checkout`, le type d’incident, le constat et la version exacte des services concernés **avant** le classement. La dernière déclaration de déploiement doit avoir été disponible au moment de la décision ; elle peut être antérieure à la fenêtre de quinze minutes. Si sa version est inconnue, la recherche s’abstient.

Le classement lexical utilise la similarité cosinus des termes pondérés issus des codes de diagnostic. Le mode `hybrid` combine ce score (60 %) et la similarité MiniLM (40 %). Il réutilise l’encodeur épinglé du projet, avec préférence pour CUDA et repli sur CPU. Le premier chargement peut nécessiter de télécharger le modèle. Si l’encodeur est indisponible, `lexical_fallback` identifie le repli. Ces scores ne sont pas des probabilités.

Le fournisseur ne reçoit que le code du constat, des observations et objectifs prédéfinis, l’existence éventuelle d’un précédent et des références temporaires. Les valeurs mesurées, textes des fiches, identifiants persistants et événements bruts restent locaux. La réponse doit sélectionner une étiquette fournie. Le diagnostic proposé en français est lu dans la fiche locale. L’échec du fournisseur n’efface ni les preuves ni les résultats de recherche.

## Ajouter un incident résolu

```cmd
python -m ops81.memory capture --incident ID
python -m ops81.memory list
python -m ops81.memory approve REF
```

La capture requiert la transition `recovered` du détecteur, un constat étayé et les versions connues. Le brouillon contient des catégories de symptômes et de gravité, une empreinte de l’incident source, la durée observée et l’issue `recovery_observed`. Un dossier ouvert, le dossier courant lui-même ou une résolution ultérieure ne peut pas servir de précédent. Chaque capture doit être approuvée avant réutilisation.

## Vérification

```cmd
python -m pytest -q tests/v81 tests/v8
python -m lab81.evaluate check
python -m lab81.evaluate check --retrieval hybrid
python -m lab81.archive --advisor nvidia
```

Les trois premières commandes n’exigent pas de clé d’inférence. La dernière relit jusqu’à dix incidents du profil actif dans une bibliothèque temporaire ; elle ne valide aucune fiche du profil.

| Vérification | Lexical | Hybride MiniLM |
|---|---:|---:|
| Procédure compatible retrouvée en tête | 5 / 5 | 5 / 5 |
| Précédent de gravité comparable avant un distracteur plus récent | 4 / 4 | 4 / 4 |
| Contrôles négatifs respectés | 40 / 40 | 40 / 40 |
| Brouillons puis révisions retirées exclus | 5 + 5 | 5 + 5 |

Sur les trois incidents V7 archivés de `stable01`, l’essai rétrospectif a produit trois sélections NVIDIA avec citations valides : 2,095 s pour la file, 1,809 s pour les paiements et 1,459 s pour la passerelle. Ces temps couvrent la sélection assistée, pas la reconstruction du dossier. Les deux cas résolus ont franchi le parcours de revue simulé et le cas encore ouvert a été exclu. Les procédures n’ont pas été antidatées.

Ces petites vérifications mesurent la compatibilité documentaire et la résolution des références. Elles ne démontrent ni une supériorité de MiniLM, ni une précision de diagnostic. La prochaine étape V8.2 comparera des hypothèses sur des causes étiquetées indépendamment. **Décision : aide à l’investigation uniquement.** [Rapport agrégé](evidence/v81-knowledge01.json).
