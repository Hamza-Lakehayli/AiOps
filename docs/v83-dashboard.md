# V8.3 — Enquêtes interactives

[Plan](plans/v83-dashboard.md) · [Moteur V8.2](v82-investigation.md) · [Feuille de route](ROADMAP.md)

L’espace d’enquête permet de comparer les hypothèses, d’ouvrir les mesures et passages cités, de poser des questions sur le dossier et de consigner une correction. Il ne commande ni la boutique ni la réserve.

![Démonstration de la latence du paiement, avec hypothèses, mesures et assistant](evidence/v83-demo.png)

## Démarrage dans Windows CMD

Depuis la racine du dépôt, avec Python 3.13 et les dépendances du fichier `requirements.txt` :

```cmd
call .venv\Scripts\activate.bat
python -m ops83.server
```

Ouvrir [http://127.0.0.1:8785/](http://127.0.0.1:8785/). Le mode par défaut propose les douze scénarios synthétiques de V8.2, sans boutique ni Kafka. Il utilise une bibliothèque temporaire et conserve les revues de démonstration sous `artifacts/v83/demo/`. La démonstration est accessible aux utilisateurs du poste sans clé V7. Les appels IA utilisent la configuration du serveur. Arrêter avec `Ctrl+C`.

### Exemple : distinguer saturation SQL et latence

1. Ouvrir **Latence du paiement**. Le calcul initial est local. Cliquer sur **Pool SQL** pour examiner les mesures et sur **payments.md** pour consulter le passage. Les mesures SQL supplémentaires sont simulées ; la boutique réelle n’émet pas ces mesures par défaut.
2. Dans **Assistant d’enquête**, cliquer sur **Analyser** pour demander un classement à NVIDIA Nemotron. Alternatives : **Ollama · Qwen** ou **Règles locales**. L’état distingue une sélection validée du repli sur les règles. Vérifier `NVIDIA_API_KEY` avec `python -m ops8.nvidia check` dans le terminal du serveur.
3. Essayer « Quel impact client ? », « Que disent les traces ? », « Et le CPU ? », puis « Pourquoi ? ». Ouvrir la référence d’une réponse. Chaque référence mène à la mesure, au passage ou au précédent du dossier sélectionné.
4. Comparer avec **Signaux contradictoires** et **Traces incomplètes**. Le moteur peut conserver la localisation tout en refusant de départager plusieurs mécanismes. Une relation déclarée dans le schéma n’est pas un appel observé.
5. **Réviser** permet de proposer une autre conclusion ou « Cause indéterminée » et de préciser le motif. Ouvrir ensuite le journal des revues. **Exporter le rapport** télécharge le rapport Markdown V8.2 original, sans conversation ni correction.

### Dossiers de la boutique

Pour utiliser un profil existant, ouvrir un autre terminal CMD avec le même `OPS7_HOME` que la [boutique V7](v7-operations.md) :

```cmd
call .venv\Scripts\activate.bat
python -m ops83.server --profile --port 8786
```

Ouvrir [http://127.0.0.1:8786/](http://127.0.0.1:8786/) et saisir la **clé locale V7** du rôle approprié. La clé NVIDIA reste côté serveur. Les identités V7 disposant du droit de lecture sur le parcours peuvent consulter les dossiers ; seuls `operator` et `operator2` peuvent ajouter des revues. La clé de session reste en mémoire dans la page, jusqu’au rechargement ou à la déconnexion.

La liste affiche les 100 incidents `pilot/lab` → `checkout` les plus récents, y compris ceux qui sont résolus. **Actualiser** recharge la liste. Les avertissements expérimentaux ne sont pas des incidents V7. Pour enrichir les analyses, préparer les [fiches V8.1](v81-knowledge.md) et le [dossier d’application](v812-context.md). **Consulter les guides actuels** active la vue rétrospective, tout en conservant les observations du moment de la confirmation.

## Limites et conservation

- Le bouton **Analyser** invoque le moteur V8.2. Le dialogue utilise une sélection locale de thèmes français ou anglais et des réponses françaises construites à partir du rapport. Ce n’est pas un chat généraliste. Les questions, les corrections et les journaux bruts ne sont pas envoyés au modèle. Une nouvelle analyse ou un changement de dossier efface le fil local.
- Chaque requête de suivi cible une empreinte de rapport liée à l’identité. Le serveur conserve au maximum 32 rapports pendant 30 minutes, et limite à deux les analyses simultanées. Si une enquête expire, actualiser le dossier.
- Les revues sont ajoutées dans `investigation-reviews.sqlite`, séparément de `platform.sqlite`. Le journal affiche les 50 dernières entrées, avec auteur, date, empreinte du rapport, conclusion initiale, proposition et justification. Une révision concurrente est refusée. Les revues ne modifient pas les preuves, le modèle ou la mémoire approuvée. C’est un journal local, sans garantie contre la modification directe du fichier par son propriétaire.
- Le serveur écoute uniquement sur la boucle locale. L’espace d’enquête est indépendant de la console d’exploitation V7 et ne propose aucune intervention.

## Vérification

```cmd
python -m pytest -q tests/v83 tests/v82 tests/v812 tests/v811 tests/v81 tests/v8 tests/v754 tests/v7
node --check ops83/static/workspace.js
```

93 tests réussis. Le parcours de test couvre les douze scénarios, neuf questions par dossier, la résolution des références, le repli en cas de délai, les droits, les conflits de revue et le refus des requêtes hors périmètre. La lecture authentifiée des trois dossiers `stable01` a été contrôlée séparément.

Chrome : affichage vérifié à 1 440 × 900 et 390 × 844, sans débordement de page à 320 px. Vérification d’un avis NVIDIA, d’une mesure citée, d’un passage documentaire, du changement d’incident et d’une correction conservée après rechargement dans un profil temporaire. Ces contrôles valident le fonctionnement de l’interface ; ils ne mesurent pas encore le gain de temps pour une équipe d’astreinte.
