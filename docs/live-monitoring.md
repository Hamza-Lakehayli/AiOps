# V8.6.1–6 — Console de supervision en direct

[Plan](plans/v86-live-product.md) · [Feuille de route](ROADMAP.md) · [Contrat documentaire](v84-zero-history.md) · [Apprentissage local](v85-learning.md)

Depuis [V8.7](v87-generalization.md), la même console propose aussi la découverte de règles dans le texte, la collecte OTLP/HTTP JSON, les dépendances observées et les écarts persistants. Les commandes de lancement restent identiques.

## Où voir ce qui se passe maintenant ?

Depuis la racine du dépôt dans **Windows CMD**, avec Python 3.13 et l’environnement du projet :

```cmd
call .venv\Scripts\activate.bat
python -m ops86.server
```

Ouvrir **[http://127.0.0.1:8790/](http://127.0.0.1:8790/)**. Après quelques secondes, les courbes montrent le poste courant et la table contient la sonde de santé de la console. Il n’est pas nécessaire de démarrer Kafka, la boutique, un modèle ou une base historique. Les autres lignes de la capture ont été ajoutées sur un poste où ces services étaient actifs.

![Vue d’ensemble réelle du poste et de trois services HTTP](evidence/v866-live.png)

La collecte fonctionne tant que le processus Python tourne, même si le navigateur est fermé. Le bouton pause suspend seulement l’affichage. `Ctrl+C` arrête la collecte. Les inscriptions, les incidents et les revues s’ouvrent à nouveau au démarrage. Les courbes et les événements récents repartent à vide. Les entrées **En attente**, **Données partielles** et **Sans signal** ne prouvent pas une bonne santé.

### Comprendre les vues

| Vue | Ce qui est mesuré ou consultable |
|---|---|
| Vue d’ensemble | CPU, RAM, disque du projet, octets réseau entrants et sortants, état des applications, dernières observations |
| Applications | Source, dernier signal, mesures par minute, P95 et part des réponses 5xx reçues sur la dernière minute |
| Suivi en direct | Derniers champs par service et courbe du premier indicateur disponible, avec sélection de l’application |
| Infrastructure | Ressources du poste, durée depuis le démarrage et 15 processus principaux par mémoire résidente |
| Logs en direct | Événements filtrables par niveau, application, service, motif et alias de trace ; lien vers le dossier associé |
| Carte des services et connaissances | Versions, liens déclarés, limites, codes, procédures et passages d’origine du contrat importé |
| Incidents et enquête IA | Détections confirmées, rétablissements, observations à la confirmation, hypothèses, contrôles conseillés et questions locales |
| Prévisions | Tendances expérimentales à trois minutes pour les ressources et mesures instantanées |
| Apprentissage | Minutes récentes, admissibilité, révision, motifs masqués, écarts et références par régime |
| Boutique V7 | Connecteur facultatif authentifié vers les mesures V7, prévisions V7.5.4 et enquêtes V8.2 du profil actif |

## 1. Surveiller un serveur HTTP existant

1. Cliquer sur **Ajouter une application**. Donner un nom et un identifiant stable, par exemple `api-commandes`.
2. Choisir **Sonde HTTP locale** et une route GET de santé sans effet de bord, par exemple `http://127.0.0.1:8000/health`. Définir un délai maximal en millisecondes.
3. Cliquer sur **Vérifier les règles**, puis **Démarrer la surveillance**. Vérifier la ligne dans **Applications** et la courbe dans **Suivi en direct**.
4. En laboratoire, arrêter puis redémarrer uniquement le serveur de test. Consulter **Incidents**, ouvrir **Enquêter** et examiner les mesures. La clôture exige un retour durable sous les limites.

L’agent interroge les cibles inscrites environ toutes les deux secondes. Il n’explore pas les ports de la machine. Seuls `localhost` et `127.0.0.1` en HTTP avec port explicite sont admis, sans identifiants, paramètres, redirection ou proxy. L’attente réseau est limitée à 1,5 s par opération. La durée s’arrête à réception des en-têtes. Un échec de connexion ou une expiration produit un code local 503 ou 504, distingué d’une réponse du serveur dans le message.

**Les mesures HTTP concernent les sondes** : le nombre de sondes n’est pas le trafic client. Une réponse 200 à la racine d’un tableau de bord ne garantit pas le bon fonctionnement de ses dépendances. Ajouter un flux applicatif pour suivre les événements internes, les traces ou le trafic métier.

## 2. Importer la documentation et suivre les logs d’une application

Choisir **Documentation + flux JSON**, l’identifiant `dispatch` et le périmètre `parcel/lab/route/dispatch`. Sélectionner [dispatch.md](../knowledge/cold-start/dispatch.md). Le prévisualiseur doit extraire quatre composants, sept règles et trois codes. Examiner les règles avant de démarrer. La fiche affiche les instructions de connexion. Les noms doivent être uniques dans cet espace local. Limite : 12 documents, 8 Mio au total, 16 applications dont la console.

Le parseur utilise les formulations [V8.4](v84-zero-history.md). Les fichiers bruts sont temporaires. Les déclarations reconnues et leur provenance restent dans le contrat local. Ne pas importer de secrets. Les formats pris en charge incluent Markdown, texte, PDF avec texte, DOCX, OpenAPI et les indices de déploiement Compose.

**Fichier texte existant**, dans un autre terminal, en remplaçant le chemin et le service :

```cmd
python -m ops86.forward dispatch routing --follow "C:\Logs\routing.log"
```

Le relais lit les nouvelles lignes UTF-8 après son démarrage, leur donne l’heure de lecture et la version déclarée, puis les transmet à la console locale. Pour une sortie standard, utiliser `votre_commande | python -m ops86.forward dispatch routing`. Le lecteur texte n’extrait pas de valeurs numériques arbitraires. Une signature exacte telle que `DB_ACQUIRE_TIMEOUT` est reconnue ; les mots inconnus sont masqués. Une ligne de succès générique ne suffit pas à démontrer un rétablissement. Pour une rotation de fichier texte, relancer le relais.

**Flux structuré**, par fichier ou API :

- Ajouter une ligne JSON UTF-8 par événement dans `artifacts\live\inbox\dispatch.jsonl`. Le lecteur démarre à la fin d’un fichier préexistant. Les lignes incomplètes sont conservées jusqu’au saut de ligne. Un fichier créé après inscription est lu dès son premier événement.
- Ou envoyer `POST http://127.0.0.1:8790/api/apps/dispatch/events`, avec `Content-Type: application/json` et `X-AiOps: live`. Exemple à exécuter après inscription dans CMD :

```cmd
python -c "import httpx,time,uuid;print(httpx.post('http://127.0.0.1:8790/api/apps/dispatch/events',headers={'X-AiOps':'live'},json=dict(namespace='parcel/lab/route/dispatch',service='routing',version='v3',id=uuid.uuid4().hex,at=time.time(),duration_ms=145,db_used=5,db_wait_ms=8,cpu_ratio=0.32,exclude=['synthetic'])).json())"
```

Les champs suivent le [format V8.4](v84-zero-history.md) et les exclusions [V8.5](v85-learning.md). Pour relier plusieurs étapes d’une requête, donner le même `trace` et des identifiants `id` distincts. Les données reçues depuis plus de 30 s, les versions erronées et les doublons sont refusés. Une trace abrégée est affichée à la place de l’identifiant brut. Les valeurs de mesure et codes connus sont visibles ; les lignes brutes ne sont pas conservées par la console. Les fichiers sources laissés dans le répertoire de collecte restent sous la responsabilité du producteur.

## 3. Distinguer alerte, prédiction et enquête

- Deux signaux défavorables consécutifs du même composant ouvrent un dossier ; trois observations exploitables redevenues normales le clôturent. Un intervalle de plus de 60 s interrompt la série. Les seuils agrégés sur une minute, dont le taux d’erreur de 2 % de la sonde HTTP, peuvent maintenir un incident après le retour du serveur. Un signal absent ne ferme pas un incident.
- Sur le poste, les limites de laboratoire sont 90 % de CPU, 90 % de RAM et 95 % d’espace disque occupé, avec trois observations consécutives. Elles décrivent la machine entière, pas la consommation imputable à une application.
- Les projections génériques utilisent jusqu’à une minute de mesures, au moins six points sur dix secondes, une hausse en deux étapes et une valeur déjà supérieure à la moitié de la limite. Une lacune de plus de dix secondes invalide la projection. Seuls les franchissements estimés dans les trois prochaines minutes sont affichés. Il s’agit d’une extrapolation linéaire, pas d’une prévision qualifiée ou d’une permission d’action.
- **Questions sur les preuves** interprète localement la demande, même « comment resourdre ? ». Les faits, la chronologie et les sources viennent du dossier. NVIDIA Nemotron ou Ollama peuvent formuler des vérifications en français à partir de catégories prédéfinies et de l’état de rétablissement. Les questions, identifiants, mesures et documents restent sur le poste. Le vocabulaire et la portée sont contrôlés ; la réponse indique son origine et tout repli sur les règles locales. Choisir **Règles locales** pour interroger sans modèle. « Et après ? » explore un autre contrôle disponible. Aucune commande corrective n’est exécutée.
- L’apprentissage est propre au contrat de chaque application. Vérifier les minutes avant de les déclarer saines. Huit minutes saines du même régime sont nécessaires pour former une référence. Les écarts comportementaux et les suggestions restent consultatifs ; ils ne déclenchent pas d’incident. Les revues avancées et le retour arrière restent disponibles dans le CLI V8.5.

## 4. Connecter la boutique V7

Avec le même `OPS7_HOME` que la boutique, démarrer la console avec l’option `--shop` au lieu du lancement normal. Démarrer séparément [la boutique V7](v7-operations.md) avec `python -m lab7.stack up` et son courtier Kafka. L’interface reste sur le port 8790.

```cmd
python -m ops86.server --shop
```

Dans **Boutique V7**, entrer la clé locale `viewer` du profil V7. Ce n’est pas la clé NVIDIA. Le navigateur ne conserve la clé V7 qu’en mémoire. La lecture des dossiers fonctionne aussi sur un profil arrêté. Les mesures de plus de 15 s sont signalées comme périmées. La prévision expérimentale V7.5.4 nécessite les modèles scellés [stable01](v754-results.md) et un historique suffisant ; si les données manquent, le statut reste indéterminé. Le bouton d’enquête reconstruit le dossier V8.2 avec les preuves disponibles à l’ouverture.

Le serveur principal est destiné à un **poste local de confiance**. Tout utilisateur du poste pouvant accéder à la boucle locale peut consulter les mesures générales, inscrire des applications et effectuer des revues locales. L’accès aux dossiers V7 est distinct et authentifié. Ne pas exposer ce service sur Internet. Les sources HTTP, incidents et références sont sous `artifacts/live/`. Les 300 derniers événements sont accessibles au navigateur ; la mémoire des courbes du poste est limitée à 450 points. Le retrait d’une inscription efface ses incidents clôturés, mais conserve le journal d’apprentissage et le fichier source. Une application en incident ne peut pas être retirée avant rétablissement.

## Validation

```cmd
python -m pytest -q tests/v86/test_live.py
node --check ops86/static/live.js
```

Sept tests d’intégration couvrent notamment un serveur HTTP réel passant de 200 à 503 puis à 200, un délai réseau, la déduplication, la reprise après redémarrage, l’import documentaire, la lecture partielle de journaux, l’isolation du profil, les références apprises et le refus des réponses IA incompatibles. Le parcours Chrome a vérifié l’inscription des deux interfaces locales et la prévisualisation de sept contrôles. Deux services ont été reliés par trace dans un cas de test isolé et NVIDIA a sélectionné une vérification autorisée. Les mises en page ont été vérifiées à 1 440, 390 et 320 pixels.

Le connecteur a lu les trois dossiers archivés et observé la file passer de 0 à 54 tâches pendant un essai réel de la boutique. La voie V7.5.4 s’est initialisée, avec un niveau `unknown` faute d’historique suffisant. Le témoin de l’essai V7 a rapproché 100 commandes acceptées et terminées, 1 264 événements projetés sur 1 264 et aucun événement manquant à la clôture. Aucune qualification de remédiation ni de précision des projections n’est déduite de ces tests.
