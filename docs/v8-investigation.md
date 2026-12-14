# V8.0 — Enquête locale sur un incident

[Plan](plans/v8-investigation.md) · [Feuille de route](ROADMAP.md) · [Démarrage de la boutique](v7-operations.md)

Depuis [V8.1](v81-knowledge.md), NVIDIA est le fournisseur par défaut. Les commandes suivantes reproduisent explicitement les modes V8.0 sans bibliothèque.

Le dossier d’enquête lit la première décision confirmée du profil V7 actif. Il utilise les tables locales en lecture seule et ne modifie ni l’incident, ni les notifications, ni les autorisations de réserve. Les avertissements expérimentaux V7.5.x ne créent pas d’incidents dans ces tables.

## Ouvrir un dossier sous Windows CMD

Ouvrir un terminal à la racine du projet avec le même `OPS7_HOME` que la boutique. Le profil doit contenir au moins un incident de commande, même résolu.

```cmd
call .venv\Scripts\activate.bat
python -m ops8.investigate --knowledge off --advisor off
python -m ops8.investigate --knowledge off --advisor local
python -m ops8.investigate --knowledge off --advisor auto
```

Sans identifiant, la commande choisit le dernier incident ouvert, y compris s’il a été résolu depuis. Pour choisir un autre dossier, ajouter `--incident ID` en remplaçant `ID` par l’identifiant local de l’incident. Avec `--advisor off`, l’enquête reste entièrement déterministe, sans requête d’inférence.

Le champ `cutoff` correspond à l’instant de la décision initiale, même en cas de rappel ou de clôture ultérieure. Seule la projection du parcours `pilot/lab` → `checkout` est admise. Les événements futurs, historiques ou disponibles après cet instant sont exclus. L’enquête s’arrête si la fenêtre de quinze minutes dépasse 50 000 événements admissibles à la lecture.

`evidence` contient des agrégats avec une référence stable, un service et une fenêtre. `hypotheses` distingue les éléments favorables (`support`), les contradictions et les mesures manquantes. `unknown` indique que l’hypothèse n’est pas suffisamment étayée. Une modification récente est un élément de contexte, pas une preuve de causalité. Les codes `queue_pressure`, `payment_latency` et `gateway_only_errors` décrivent des observations à vérifier, pas une cause racine garantie.

## Ollama d’abord, NVIDIA en secours

Le mode `local` utilise uniquement `qwen3.5:4b` sur le port local 11434. En mode `auto`, après un délai d’attente de huit secondes pour Ollama, l’enquête essaie [Nemotron 3 Ultra](https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b/apireference) avec un délai réseau de vingt secondes. Un refus de connexion ou une réponse locale invalide ne déclenche pas ce relais. Le dossier de base reste disponible si l’inférence échoue.

Pour garder la clé sur ce poste, à la racine du projet (à côté de `requirements.txt`), ouvrir ou créer le fichier `.env` dans CMD :

```cmd
notepad .env
```

Ajouter une seule ligne `NVIDIA_API_KEY=` suivie de la clé sur la même ligne. Enregistrer en UTF-8 sous le nom `.env`, sans extension `.txt`. Git ignore ce fichier local. Seule cette clé est lue, sans exécuter le contenu du fichier. Si `NVIDIA_API_KEY` est déjà définie et non vide dans le processus Windows, elle a priorité sur le fichier.

```cmd
python -m ops8.nvidia check
```

`configured` confirme la présence et le format de la clé sans afficher sa valeur ni appeler le fournisseur. `python -m ops8.nvidia probe` effectue, sur demande, un test distant avec une phrase synthétique. `connected` confirme que le modèle a répondu.

L’assistant choisit uniquement une référence parmi des observations autorisées. Il reçoit le code du constat et des libellés tels que `E1: net_jobs`, sans valeur mesurée, identifiant persistant, texte brut, transaction ou trace. La vérification proposée en français est produite localement à partir de la référence validée. Aucun texte libre du modèle n’est exécuté ou inséré dans le dossier. `advisor.status=validated` valide la référence, pas l’exactitude d’une cause.

## Vérification initiale

Relecture locale des trois incidents enregistrés dans le profil de la boutique `stable01`, à la date de leur première confirmation. Les mesures proviennent de la projection V7, pas de la voie expérimentale masquée de V7.5.4.

| Incident | Constat | Temps total avec essai local et secours NVIDIA |
|---|---|---:|
| Retard de traitement | File en croissance, 504 tâches en attente | 13,02 s |
| Latence de commande | P95 des paiements élevé sur le parcours corrélé | 10,55 s |
| Erreurs de commande | Six erreurs à la passerelle, aucune sur les 58 appels observés aux commandes | 14,89 s |

Ollama a dépassé le délai dans les trois cas. Le fournisseur de secours a renvoyé trois références valides. Cet essai vérifie le chemin de secours et la résolution des citations ; il ne mesure pas la précision d’un diagnostic sur des cas inconnus. Les essais automatisés fonctionnent sans clé ni connexion externe : `python -m pytest -q tests/v8`.
