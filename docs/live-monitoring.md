# Console de supervision en direct

[V9.1 — Vue d’ensemble, activité et décisions](v91-operator.md) · [Plan de l’interface](plans/v91-operator-experience.md)

[Plan](plans/v86-live-product.md) · [Feuille de route](ROADMAP.md) · [Contrat documentaire](v84-zero-history.md) · [Apprentissage local](v85-learning.md)

Depuis [V8.7](v87-generalization.md), la même console propose aussi la découverte de règles dans le texte, la collecte OTLP/HTTP JSON, les dépendances observées et les écarts persistants. Les commandes de lancement restent identiques.

## Où voir ce qui se passe maintenant ?

Depuis la racine du dépôt dans **Windows CMD**, avec Python 3.13 et l’environnement du projet :

```cmd
call .venv\Scripts\activate.bat
python -m ops86.server
```

Pour activer le classement assisté au lieu du mode hors ligne :

```cmd
python -m ops86.server --advisor nvidia
```

Un serveur démarré avec `--advisor local` conserve ce choix jusqu’à son
redémarrage par son propriétaire. Le sélecteur de l’agent, dans **Incidents**,
concerne la conversation. **Priorité : NVIDIA** indique une sélection
acceptée ; la formulation peut rester locale. Un repli ou une clé présente
ne prouve pas que le modèle a contribué. Voir le [bilan](operator-readiness-results.md).

Ouvrir **[http://127.0.0.1:8790/](http://127.0.0.1:8790/)**. Après quelques secondes, les courbes montrent le poste courant et la table contient la sonde de santé de la console. Il n’est pas nécessaire de démarrer Kafka, la boutique, un modèle ou une base historique. Les autres lignes de la capture ont été ajoutées sur un poste où ces services étaient actifs.

[Capture de la première console de supervision V8.6.6](evidence/v866-live.png)

La collecte fonctionne tant que le processus Python tourne, même si le navigateur est fermé. Le bouton pause suspend seulement l’affichage. `Ctrl+C` arrête la collecte. Les inscriptions, les incidents et les revues s’ouvrent à nouveau au démarrage. Les courbes et les événements récents repartent à vide. Les entrées **En attente**, **Données partielles** et **Sans signal** ne prouvent pas une bonne santé.

### Comprendre les vues

| Vue | Ce qui est mesuré ou consultable |
|---|---|
| Vue d’ensemble | Alertes et décisions attendues, CPU, RAM, disque, réseau, état des applications et dernières observations. Déplier **Infrastructure · machine et processus** pour le détail du poste et les 15 processus principaux par mémoire résidente. |
| Applications | Source, dernier signal, mesures par minute, P95 et part des réponses 5xx reçues sur la dernière minute |
| Suivi en direct | Courbes des mesures disponibles, fenêtre commune, marqueurs d’incident et heure du dernier signal |
| Logs en direct | Événements paginés, filtrables par période, niveau, application, service, motif et alias de trace ; lien vers le dossier associé |
| Topologie et connaissances | Composants interactifs, versions, liens déclarés, limites, codes, procédures et passages d’origine du contrat importé |
| Incidents | Une ligne dépliable par incident : premier signal, détection, preuves, prévisions disponibles, solution proposée et rétablissement |
| Prévisions | Tendances en direct, historique, [comparaison synthétique des modèles](http://127.0.0.1:8790/#predictions//models) et scores de la boutique après authentification |
| Prévention | Plans à approuver ou refuser, bénéfice attendu, risque, critère de vérification et décisions passées |
| Activité des agents | Étapes enregistrées de la détection au rétablissement, filtrables par application et étape |
| Laboratoire | Résultats expérimentaux et accès aux essais synthétiques isolés |
| Apprentissage | Minutes récentes, admissibilité, révision, motifs masqués, écarts et références par régime |
| Boutique V7 | Connecteur facultatif authentifié vers les mesures V7, prévisions V7.5.4 et enquêtes V8.2 du profil actif |

## 1. Surveiller un serveur HTTP existant

1. Cliquer sur **Ajouter une application**. Donner un nom et un identifiant stable, par exemple `api-commandes`.
2. Choisir **Sonde HTTP locale** et une route GET de santé sans effet de bord, par exemple `http://127.0.0.1:8000/health`. Définir un délai maximal en millisecondes.
3. Cliquer sur **Vérifier les règles**, puis **Démarrer la surveillance**. Vérifier la ligne dans **Applications** et la courbe dans **Suivi en direct**.
4. En laboratoire, arrêter puis redémarrer uniquement le serveur de test. Consulter le diagnostic déjà calculé dans **Incidents**. Déplier **Preuves et chronologie** et cocher le dossier pour poser une question. La clôture exige un retour durable dans les limites.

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

Dans **Incidents**, les hypothèses, les preuves contraires, les liens parent-enfant et les procédures se trouvent dans la ligne dépliée. Les huit derniers échanges exploitables sont mémorisés par incident sur le poste, sans la formulation des questions. Une sélection de deux à cinq dossiers donne une comparaison éphémère ; changer de sélection ouvre un nouveau dialogue.

### Enquête automatique · V8.7.2

```cmd
python -m ops86.server --shop --advisor nvidia
```

La collecte confirme les incidents sans navigateur ouvert. Le moteur local corrèle les observations disponibles à la confirmation, classe les hypothèses étayées et prépare une première vérification. Le résultat est lisible directement dans [Incidents](http://127.0.0.1:8790/#incidents). Le classement privilégie un mécanisme étayé par une mesure directe par rapport au seul symptôme. Un déclencheur inconnu reste inconnu.

`--advisor nvidia` active la priorisation des vérifications et la formulation de contrôles en arrière-plan. `--advisor local` utilise Ollama ; sans option, le calcul automatique reste local sans inférence. Un seul travailleur traite les incidents actifs. Un échec laisse les contrôles locaux disponibles. L’actualisation de l’interface ne relance pas l’analyse. Les travaux en attente reprennent au redémarrage sur les incidents encore ouverts. Les dossiers anciens déjà résolus disposent d’une synthèse locale. Les questions facultatives disposent de leur propre sélecteur.

Voir [l’origine des explications](v91-operator.md#v913--origine-des-explications) : les procédures citées, les vérifications proposées par le conseiller et les plans prédéfinis portent des étiquettes distinctes. Les seuils et les heures sont issus du dossier. Un nombre de relevés manquant dans un ancien dossier n’est pas reconstitué.

- Deux signaux défavorables consécutifs de même famille sur le même composant ouvrent un dossier ; trois observations exploitables redevenues normales le clôturent. Un intervalle de plus de 10 s pour les sondes et le poste, ou 60 s pour les flux, interrompt la série. Une contradiction suspend le plan initial. Les échecs de sonde incluent les 4xx, 5xx et erreurs de transport. Le taux du contrat (2 %, au moins 20 contrôles) compte les 5xx et les échecs de transport encodés comme tels. Une fenêtre peut rester en dépassement après une réponse 200. Un signal absent ne ferme pas un incident.
- Sur le poste, les limites de laboratoire sont 90 % de CPU, 90 % de RAM et 95 % d’espace disque occupé, avec trois observations consécutives. Elles décrivent la machine entière, pas la consommation imputable à une application.
- Les projections génériques utilisent jusqu’à une minute de mesures, au moins six points sur dix secondes, une hausse en deux étapes et une valeur déjà supérieure à la moitié de la limite. Une lacune de plus de dix secondes invalide la projection. Seuls les franchissements estimés dans les trois prochaines minutes sont actifs. Cette extrapolation linéaire est expérimentale.
- **Questions sur les preuves** interprète localement la demande, même « comment resourdre ? ». Les faits, la chronologie et les sources viennent du dossier. NVIDIA Nemotron ou Ollama peuvent formuler des vérifications en français à partir de catégories prédéfinies et de l’état de rétablissement. Les questions, identifiants, mesures et documents restent sur le poste. Le vocabulaire et la portée sont contrôlés ; la réponse indique son origine et tout repli sur les règles locales. Choisir **Règles locales** pour interroger sans modèle. « Et après ? » explore un autre contrôle disponible. Aucune commande corrective n’est exécutée.
- L’apprentissage est propre au contrat de chaque application. Vérifier les minutes avant de les déclarer saines. Huit minutes saines du même régime sont nécessaires pour former une référence. Les écarts comportementaux et les suggestions restent consultatifs ; ils ne déclenchent pas d’incident. Les revues avancées et le retour arrière restent disponibles dans le CLI V8.5.

### Historique et décision humaine

Depuis [V9](v9-prevention.md), **Prévention** affiche aussi la comparaison des stratégies de réserve et les estimations de capacité des consommateurs instrumentés. Lancer `python -m lab9.demo` pour tester la décision, le retrait du renfort et la vérification des reçus sur [8793](http://127.0.0.1:8793/#prevention). L’approbation d’un dossier sur 8790 reste une décision consultative.

Dans [Prévisions](http://127.0.0.1:8790/#predictions), chaque épisode regroupe les estimations successives du même seuil. Les 200 derniers épisodes terminés sont conservés dans `workspace.sqlite`, sous la liste active. L’historique commence avec cette version. La clôture indique une baisse, un franchissement mesuré, un retrait de la projection, une perte de couverture ou un redémarrage. **Stabilisé** exige au moins trois instants distincts sous le seuil, une dernière valeur inférieure à la dernière projection et aucune reprise du risque pendant le suivi (30 secondes maximum). Ce constat concerne la mesure, pas la santé globale du service.

Les incidents avec un plan applicable et les projections imminentes maintenues au moins dix secondes peuvent alimenter [Prévention](http://127.0.0.1:8790/#prevention). Un plan vient d’un catalogue local et reste lié à son épisode. Examiner la cible, les mesures, le bénéfice, le risque et le critère de vérification. **Approuver le plan** ou **Refuser** enregistre une seule décision datée. Un plan en attente expire à la résolution ou à la fin du risque imminent. Une approbation ne lance aucune commande, ne valide aucune cause et ne devient pas une étiquette d’apprentissage. L’historique suit la durée de conservation de chaque dossier et est supprimé avec l’application.

Essai isolé : `python -m lab87.demo --advisor nvidia`, puis [diagnostics](http://127.0.0.1:8791/#incidents/catalog), [deux projections synthétiques](http://127.0.0.1:8791/#predictions/catalog) et [plans](http://127.0.0.1:8791/#prevention/catalog). Les décisions de cet espace temporaire sont indépendantes de la console de travail.

## 4. Connecter la boutique V7

Avec le même `OPS7_HOME` que la boutique, démarrer la console avec l’option `--shop` au lieu du lancement normal. Démarrer séparément [la boutique V7](v7-operations.md) avec `python -m lab7.stack up` et son courtier Kafka. L’interface reste sur le port 8790.

```cmd
python -m ops86.server --shop
```

Dans **Boutique V7**, entrer la clé locale `viewer` du profil V7. Ce n’est pas la clé NVIDIA. Le navigateur ne conserve la clé V7 qu’en mémoire. La lecture des dossiers fonctionne aussi sur un profil arrêté. Les mesures de plus de 15 s sont signalées comme périmées. La prévision expérimentale V7.5.4 nécessite les modèles scellés [stable01](v754-results.md) et un historique suffisant ; si les données manquent, le statut reste indéterminé. La lecture authentifiée programme la reconstruction V8.2 des dossiers visibles et leur classement avec le conseiller configuré. **Lire le rapport** ouvre le résultat déjà préparé.

Le serveur principal est destiné à un **poste local de confiance**. Tout utilisateur du poste pouvant accéder à la boucle locale peut consulter les mesures générales, inscrire des applications et effectuer des revues locales. L’accès aux dossiers V7 est distinct et authentifié. Ne pas exposer ce service sur Internet. Les sources HTTP, incidents et références sont sous `artifacts/live/`. Les 300 derniers événements sont accessibles au navigateur ; la mémoire des courbes du poste est limitée à 450 points. Le retrait d’une inscription efface ses incidents clôturés, mais conserve le journal d’apprentissage et le fichier source. Une application en incident ne peut pas être retirée avant rétablissement.

## Validation

```cmd
python -m pytest -q tests/v86/test_live.py
node --check ops86/static/live.js
```

Sept tests d’intégration couvrent notamment un serveur HTTP réel passant de 200 à 503 puis à 200, un délai réseau, la déduplication, la reprise après redémarrage, l’import documentaire, la lecture partielle de journaux, l’isolation du profil, les références apprises et le refus des réponses IA incompatibles. Le parcours Chrome a vérifié l’inscription des deux interfaces locales et la prévisualisation de sept contrôles. Deux services ont été reliés par trace dans un cas de test isolé et NVIDIA a sélectionné une vérification autorisée. Les mises en page ont été vérifiées à 1 440, 390 et 320 pixels.

Le connecteur a lu les trois dossiers archivés et observé la file passer de 0 à 54 tâches pendant un essai réel de la boutique. La voie V7.5.4 s’est initialisée, avec un niveau `unknown` faute d’historique suffisant. Le témoin de l’essai V7 a rapproché 100 commandes acceptées et terminées, 1 264 événements projetés sur 1 264 et aucun événement manquant à la clôture. Aucune qualification de remédiation ni de précision des projections n’est déduite de ces tests.
