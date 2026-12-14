# V8.1.1 et V8.1.2 — Documents d’application et graphe de dépendances

[Objectif produit](ROADMAP.md) · [Plan documentaire](plans/v811-documents.md) · [Plan du graphe](plans/v812-topology.md) · [Résultats](evidence/v812-context01.json)

La question de départ est « où commence le ralentissement du parcours client ? ». Les documents décrivent le fonctionnement attendu. Les traces montrent les appels réellement observés. L’enquête rapproche ces deux sources sans transformer une relation déclarée en preuve de panne.

## Essai immédiat sous Windows CMD

Depuis la racine du dépôt avec Python 3.13 :

```cmd
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python -m lab812.demo
```

La démonstration utilise 60 traces synthétiques de paiement lent et des procédures approuvées dans une bibliothèque temporaire. Elle ne demande ni boutique active ni modification du profil. NVIDIA Nemotron 3 Ultra est utilisé par défaut pour choisir une vérification. Pour Ollama, ajouter `--advisor local`. Pour examiner uniquement les documents, les mesures et le graphe, utiliser `python -m lab812.demo --advisor off`. Pour la recherche hybride, ajouter `--retrieval hybrid`.

Dans cet exemple, le client attend 1 350 ms et l’autorisation de paiement prend 1 250 ms. La chaîne des trois segments est observable. La mesure `pool_usage` vaut 0,875. La documentation précise qu’il s’agit du nombre de requêtes HTTP actives divisé par 16 et plafonné à 1. Le nombre de connexions SQL occupées et le délai d’acquisition ne sont pas instrumentés. **L’enquête peut signaler la latence de paiement, mais elle ne peut pas conclure à une fuite de connexions.** Les P95 des services imbriqués ne s’additionnent pas.

## Installer le dossier de la boutique

Le profil V7 doit être initialisé. Les commandes suivantes utilisent son répertoire `OPS7_HOME`. Seul `application-context.sqlite` est écrit. Le [manifeste de référence](../knowledge/shop/application.json) relie sept fichiers aux composants et aux procédures concernées.

```cmd
python -m ops811.library stage knowledge\shop\application.json
python -m ops811.library show REF
python -m ops811.library approve REF
```

Remplacer `REF` par la valeur `draft` imprimée par la première commande. `show` permet d’examiner les passages, les versions et les liens avant approbation. Le contenu des sources est figé à l’import. Réimporter le même contenu est sans effet. Pour le modifier, augmenter `revision` et revoir la nouvelle empreinte. `python -m ops811.library withdraw REF` retire la révision ; son retrait ne réactive aucune ancienne version.

```cmd
python -m ops811.library search "Que mesure pool_usage ?" --node payments
python -m ops811.library search "Attente avant admission" --retrieval hybrid
python -m ops811.library cite CITATION
python -m ops811.library graph gateway
python -m ops811.library graph fulfilment
```

Remplacer `CITATION` par la chaîne `empreinte-du-dossier:empreinte-du-passage` du résultat. Chaque passage contient le nom relatif du fichier, son SHA-256, un repère dans la source, le numéro de fragment et le texte. Pour retrouver une révision historique, utiliser `--at SECONDES_UNIX` correspondant au champ `application_context.library_cutoff`. La commande `graph` seule affiche la topologie déclarée ; elle ne simule pas d’appels.

### Enquête sur un incident enregistré

Installer et approuver également les procédures nécessaires via [la mémoire V8.1](v81-knowledge.md). Elles restent nécessaires pour demander un avis au modèle. Le graphe et les documents restent consultables sans fournisseur.

```cmd
python -m ops8.investigate --advisor off
python -m ops8.investigate --incident ID --knowledge current --retrieval hybrid
python -m ops8.investigate --incident ID --advisor local
```

Remplacer `ID` par l’identifiant local d’un incident. Par défaut, les documents doivent avoir été approuvés au moment de la décision initiale. Pour un incident antérieur à l’installation, `--knowledge current` utilise les documents approuvés aujourd’hui avec les **versions et observations d’origine**. Il s’agit d’une relecture rétrospective. `--knowledge off` désactive les deux bibliothèques. Le temps de décision reste distinct de la date de consultation documentaire.

| Champ | Interprétation |
|---|---|
| `application_context.status` | `ready` : dossier compatible ; `no_approved_package` : aucun dossier à cette date ; `unknown_or_mismatched_release` : au moins une version manque ou diffère ; `context_unavailable` : bibliothèque inaccessible ou incohérente. |
| `documentation.hits` | Jusqu’à cinq extraits locaux classés à partir du symptôme et des codes d’observation sur les composants accessibles depuis le symptôme. Ce ne sont pas des probabilités de cause. |
| `topology.dependencies` | Un chemin déclaré le plus court vers chaque dépendance. Les relations `consumes` et `produces` décrivent l’utilisation d’une file, pas une pile d’appels HTTP. |
| `topology.potential_impact` | Chemins inverses vers les consommateurs potentiellement touchés ; aucun impact réel n’est déduit de la seule accessibilité. |
| `topology.shared` | Dépendances déclarées utilisées par plusieurs composants, par exemple le stockage commun aux commandes et au traitement. |
| `topology.edges` | `corroborated` : appel déclaré et observé ; `declared_only` : lien déclaré sans segment correspondant ; `observed_only` : appel observé non déclaré, à examiner. |
| `topology.observed_paths` | Chaînes de segments liés par la même trace et les bons identifiants parents, avec le nombre de traces distinctes. Deux appels sur deux requêtes différentes ne forment pas un chemin observé. |
| `resources` | Mesures disponibles et informations manquantes. Le statut `quality` du dossier indique aussi les lacunes de télémétrie. |
| `advisor.passage`, `advisor.observed_edges` | Références documentaires et appels locaux associés au contrôle choisi, en complément des observations et de la procédure V8.1. Une citation absente n’est pas inventée. |

Les requêtes, extraits, chemins, identifiants et valeurs mesurées restent locaux. Le modèle reçoit les catégories prévues en V8.1 et deux indicateurs : présence d’une documentation compatible et existence d’un chemin d’appels corroboré. Il choisit une étiquette autorisée. Le texte des documents n’est jamais traité comme une commande. Cette étape prépare le classement des causes de V8.2 ; elle ne lui délègue pas une exécution.

## Préparer une autre application

Copier le répertoire `knowledge/shop` et adapter `application.json`. Une révision décrit une application dans un environnement et un parcours donnés. Les noms de périmètre et de composant sont des identifiants courts en minuscules. Chaque nœud a une version et un type : `service`, `worker`, `database`, `queue`, `cache` ou `external`.

```json
{
  "scope": "studio/test",
  "journey": "export",
  "application": "renderer",
  "revision": 1,
  "nodes": {
    "producer": {"kind": "service", "version": "v3"},
    "exports": {"kind": "queue", "version": "v2"},
    "renderer": {"kind": "worker", "version": "v4"}
  },
  "edges": [
    ["producer", "produces", "exports"],
    ["renderer", "consumes", "exports"]
  ],
  "sources": [{"file": "renderer.md", "nodes": ["renderer", "exports"]}]
}
```

Créer `renderer.md` dans le même répertoire. Importer et approuver le dossier, puis utiliser `python -m ops811.library graph renderer --namespace studio/test/export/renderer`. Le même `--namespace` s’applique à `search` et `cite`. Cette inscription documentaire ne branche pas à elle seule l’application sur le collecteur V7. L’adaptateur d’enquête en temps réel cible encore la boutique.

**Relations.** Un service ou un consommateur peut appeler (`calls`) un service, un consommateur ou un système externe, lire ou écrire (`reads`, `writes`) une base ou un cache, produire ou consommer (`produces`, `consumes`) une file. Une file peut être stockée dans une base (`stored_in`). Les références inconnues, doublons et boucles directes sont refusés. Les cycles entre plusieurs composants sont parcourus une seule fois par nœud.

**Documents.** `sources` associe chaque fichier local à une liste non vide de nœuds. Le champ facultatif `checks` relie une source à des codes de procédure. Formats : Markdown et texte UTF-8, PDF avec texte extractible non chiffré, DOCX (paragraphes et lignes de tableaux), OpenAPI 3 JSON ou YAML (opérations, résumés, descriptions et réponses). Les liens externes ne sont pas suivis. Les scans exigent une reconnaissance de caractères en amont. Une source sans texte est refusée. Limites du pilote : 100 fichiers, 8 Mio par fichier, 32 Mio cumulés, 200 pages PDF, 1 200 passages de 960 caractères au maximum. Aucun fichier distant n’est téléchargé par l’importeur.

**Classement.** Les textes sont classés localement à la demande après filtrage. Le mode lexical compare les termes pondérés du texte et des repères ; le mode hybride combine 60 % de score lexical et 40 % de similarité MiniLM. L’encodeur existant privilégie CUDA puis le processeur. En cas d’indisponibilité, `lexical_fallback` indique le repli. Ces limites et le calcul à la demande conviennent au laboratoire, pas encore à un fonds documentaire d’entreprise.

## Vérification et décision

```cmd
python -m pytest -q tests/v811 tests/v812 tests/v81 tests/v8
python -m lab812.evaluate --lexical-only
python -m lab812.evaluate
python -m lab812.evaluate --archive --advisor nvidia
```

L’évaluateur approuve le dossier uniquement dans un répertoire temporaire. La dernière commande relit les incidents du profil local actif. [Rapport agrégé](evidence/v812-context01.json) : 7 sources, 18 passages, 7 nœuds et 8 dépendances. Les deux modes ont classé en tête le passage attendu sur les dix questions préparées. Ce sont des tests de compatibilité avec le corpus, pas un jeu indépendant de questions d’entreprise.

| Relecture de `stable01` | Traces complètes passerelle → commandes → paiements sur 60 s | Document cité | Durée totale |
|---|---:|---|---:|
| Retard de traitement | 169 | `fulfilment.md` | 4,590 s |
| Latence de commande | 62 | `payments.md` | 2,527 s |
| Erreurs de commande | 58 | `gateway.md` | 1,674 s |

Les trois sélections NVIDIA ont des références valides. Les 169 traces HTTP observées au moment du retard ne prouvent pas un appel HTTP du consommateur. Seuls deux liens HTTP sur huit sont corroborés ; les six autres restent déclaratifs. Les mesures de durée comprennent la reconstruction, la recherche et l’avis. **Décision : poursuivre vers V8.2 en lecture seule.** Aucun score d’exactitude de cause racine et aucune permission de remédiation ne sont accordés sur ces trois cas.
