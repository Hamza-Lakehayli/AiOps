# V8.8 — Enquête automatique et comparaison des causes

[Plan](plans/v88-autonomous-investigation.md) · [Console](live-monitoring.md) · [Rejeu contrôlé](evidence/v88-generalize02-replay.json) · [Feuille de route](ROADMAP.md)

## Essai en local

Dans Windows CMD, depuis le dépôt avec les dépendances racines installées :

```cmd
call .venv\Scripts\activate.bat
python -m ops86.server --shop --advisor nvidia
```

Ouvrir [Incidents](http://127.0.0.1:8790/#incidents). Omettre `--shop` sans profil V7.
`--advisor local` utilise Ollama. Sans `--advisor`, les enquêtes automatiques sont
calculées sans inférence. Pour les questions aussi, sélectionner **Règles locales**.

Pour reproduire les quatre incidents synthétiques dans un second terminal :

```cmd
call .venv\Scripts\activate.bat
python -m lab88.demo --advisor nvidia
```

Les mesures du poste restent réelles. Le catalogue et les traitements sont des
exemples synthétiques dans un répertoire temporaire. Les segments de la carte
expirent, mais les preuves du dossier restent consultables jusqu’à l’arrêt de la démo.

| Dossier | Lecture attendue |
|---|---|
| [storefront](http://127.0.0.1:8791/#incidents/catalog) | Requête de 520 ms, dont un appel `catalog` de 455 ms. Les identifiants et les bornes temporelles concordent. Une attente SQL de 245 ms a été mesurée pendant cet appel. |
| `catalog` | L’attente dépasse les 150 ms documentées. La transaction responsable reste inconnue. |
| [facturation](http://127.0.0.1:8791/#incidents/processing) | 24 connexions occupées et 1 540 ms d’attente d’acquisition. La mesure CPU de 34 % contredit la piste du seuil CPU de 90 %. |
| `livraison` | L’attente d’acquisition, l’occupation du pool et le CPU à 97 % sont élevés. Le système garde les deux pistes et ne propose pas de correction pour cet incident. |

## Lire et interroger les preuves

À la confirmation, cinq modules locaux examinent les mesures, les journaux
masqués, les ressources, les documents et les dépendances. Ils inscrivent les
éléments disponibles dans un registre propre à l’incident. Le coordinateur
classe les explications par niveau de preuve et distingue symptômes, mécanismes
étayés, contre-indices, lacunes et liens non vérifiés. Les identifiants `E1`,
`E2`… ne valent que dans ce dossier. Les preuves déjà enregistrées restent
lisibles après redémarrage. Un ancien dossier ne récupère pas les mesures d’aujourd’hui.

Dans **Preuves et questions**, développer une hypothèse, puis **Sources de
l’enquête**. Une procédure citée provient du document local, pas du modèle.
Essayer « Pourquoi pas le CPU ? », « Et les logs ? », « Autres hypothèses ? »,
« Que montre E2 ? », « Quelles sources ? » et « Comment résoudre ? ».
Le serveur conserve localement les huit derniers échanges exploitables par
dossier : sujet, thème, réponse, références et origine de la recommandation.
La formulation de la question n’est pas enregistrée. **Effacer la conversation**
invalide aussi une réponse tardive. Le retrait d’une application supprime ses dossiers.

Le modèle peut classer et formuler des vérifications en lecture seule. Il reçoit
des catégories prédéfinies, des alias temporaires et des indications de soutien,
de contradiction ou de manque. Les noms réels, les questions, les réponses
précédentes, les mesures, les journaux et les documents ne sont pas inclus.
Une référence retournée doit correspondre au contrôle visé. Un texte hors
vocabulaire ou une référence incorrecte entraîne un repli local affiché.
Les modules ne sont pas cinq modèles génératifs indépendants. L’interprétation
des questions et le classement des faits restent déterministes ; une question
hors périmètre peut demander une précision.

## Vérification et limites

Le [rejeu](evidence/v88-generalize02-replay.json) utilise les **mêmes 120 lectures**
de [generalize02](v87-generalization.md) et son sceau d’origine. Il ne constitue
pas une nouvelle campagne de terrain. Les étiquettes servent au décompte après
analyse. Chaque groupe comporte six épisodes.

| Situation | Latence seule | Latence et attente mesurée |
|---|---|---|
| Verrou durable | 6 pistes incomplètes | 6 pistes étayées |
| Lenteur sans verrou | 6 pistes incomplètes | 6 pistes contredites |
| Verrou bref | 0 incident | 0 incident |
| Lecture normale | 0 incident | 0 incident |

Le rejeu vérifie 12 rattachements documentaires avec la latence seule et 24 avec
la mesure supplémentaire. Pour le reproduire, disposer de la collecte scellée
originale dans `artifacts/v87/generalize02/`. Les tests ne nécessitent pas cette collecte.

```cmd
python -m pytest -q tests/v88 tests/v87 tests/v86/test_live.py
python -S -m lab88.replay
```

Le rapprochement utilise au plus 32 segments présents au moment de la confirmation.
Il exige la même application, la même trace, les identifiants parent-enfant et un
intervalle inclus. Un appel asynchrone hors de cet intervalle reste non attribué.
Une mesure contraire ne prouve pas l’absence d’un incident à un autre instant.
Les recommandations sont consultatives. Les plans de prévention restent soumis
à la décision humaine et à la qualification indépendante de V9 avant exécution.
