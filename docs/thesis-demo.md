# Soutenance · essai en direct

**Verdict de la campagne initiale : `hold`.** Les deux mécanismes ont des
succès mesurés en laboratoire, mais l’expérience initiale sur la file n’a
pas établi de bénéfice. Les [six nouvelles paires V9.1.4](v914-reliability.md)
qualifient séparément la révision du laboratoire.
[Bilan chiffré](operator-readiness-results.md) · [Protocole](thesis-live-protocol.md)
· [Transfert indépendant](thesis-transfer.md) · [BGL historique](bgl-continuous.md)

## Avant la séance

Sous Windows, démarrer le moteur Linux Docker Desktop. Prévoir Python 3.13,
les dépendances du `requirements.txt` racine, l’image Python de base et
les paquets HTTP de la boutique. Le premier démarrage peut les télécharger.
Vérifier que le port local 18794 est libre. L’application de démonstration
ne demande ni URL de cible ni accès aux services métier de l’utilisateur.

```cmd
docker info
python -m lab_thesis.stack --smoke
python -m ops8.nvidia check
```

Le contrôle des deux boutiques exige 20 achats terminés par copie, une
répétition idempotente, une identité de travailleur distincte et le retrait
des services. En cas de limite absente ou de projet déjà présent, ne pas
appliquer de charge. Dans les essais, les deux copies ont le même budget
vérifié : 1 CPU par service, 256 Mio mémoire et 64 Mio temporaires par
travailleur. Les projets n’exposent aucun port. La base des commandes
reste distincte de la zone temporaire. Les images n’incluent pas `.env`.

## Lancer la console

Dans CMD à la racine :

```cmd
python -m lab_thesis.console --port 18794 --advisor nvidia
```

Ouvrir [Essai en direct](http://127.0.0.1:18794/). Utiliser `--advisor off`
pour désactiver la priorisation automatique distante. Dans le dialogue,
sélectionner **Règles locales** pour une question sans inférence. Le
conseiller ne décide pas des changements de configuration.

1. Montrer la session vide, puis demander au jury une graine entière
   nouvelle et une charge. Éviter les graines de développement et de campagne.
   Cliquer sur **Lancer un essai**. Le premier identifiant est celui de
   la tentative. Après préparation, relever l’identifiant de mesure, la date
   UTC, les PID et les dates de démarrage des travailleurs.
2. Vérifier les mêmes offres côté **Témoin** et **Protégé**. Le numéro
   `order-<graine>-<rang>` est propre à la commande dans cet essai.
   Le dernier reçu affiché est rapproché du contenu du rapport attendu ;
   le témoin externe contrôle ensuite toutes les signatures et toutes les
   commandes. Un signal périmé ou un flux perdu n’est pas une observation
   saine.
3. **Cache mémoire** : suivre l’occupation réelle et la projection vers 90 %.
   Le témoin garde ses pages. Le protégé peut passer au rendu en flux, évacuer
   les pages régénérables et continuer à terminer les commandes. Vérifier la
   chronologie, l’arrêt mémoire du témoin et la continuité du protégé.
4. **Stockage temporaire** : utiliser une autre graine. Les intermédiaires
   saturent un volume sous quota. Vérifier le motif de sortie, la libération
   du stockage sur le protégé et les reçus ultérieurs. Une sortie sans
   preuve d’ENOSPC ne démontre pas ce mécanisme.
5. Dans [Incidents et agent](http://127.0.0.1:18794/workspace#incidents),
   examiner le signal de confirmation puis le signal actuel. Cocher un
   dossier pour demander « Pourquoi cette alerte ? ». Un risque anticipé
   qui ne dépasse pas sa limite n’est pas enregistré comme une panne.
6. Essayer **File de traitement** puis **Témoin sain**. Pour la file,
   comparer les retards et les reçus ; sans démarrage effectif de renfort,
   une différence de cadence n’est pas un gain attribuable. Ne pas additionner
   ces résultats aux essais virtuels FIFO-1.
7. Montrer le retour à la configuration initiale et l’observation finale.
   **Arrêter** interrompt l’essai, sans crédit ; attendre le nettoyage des
   deux projets. Une nouvelle tentative nécessite une nouvelle graine.
   Les rapports restent sous `artifacts/demo/thesis/<tentative>/` ; aucun
   rapport n’est relu pour initialiser la vue. Fermer par `Ctrl+C` après
   la fin de l’essai. Contrôler `docker ps -a --filter "name=thesis-"`.

Les expériences nécessitent plusieurs minutes réelles chacune. Il s’agit
d’une extension de rendu expérimentale avec quota et trafic généré, pas
d’une preuve de fiabilité générale. La [console opérationnelle](http://127.0.0.1:8790/)
enregistre les décisions sans exécution. Le [rejeu BGL](http://127.0.0.1:8765/)
est indépendant et nécessite son propre broker pour démarrer.

## Répétitions navigateur du 15 décembre

Ces essais ne font pas partie des 60 paires réservées. Après une première
session mémoire (6301, résultat local enregistré avant expiration du serveur),
un redémarrage de la console a bien affiché une session vide.

| Graine | Charge | Mesures observées dans le navigateur |
|---|---|---|
| 6302 | Stockage | Risque confirmé vers 46 s, passage en flux à 48 s, puis sortie 1 ENOSPC du témoin ; préavis 39,34 s. 170/240 contre 240/240 terminées. Retour au réglage initial à 130 s. |
| 6303 | Mémoire | Demande vers 42 s, passage en flux à 44 s, plateau confirmé à 74 s, sortie 137 OOM du témoin ; préavis 47,12 s. 178/240 contre 240/240 terminées. Retour au réglage initial à 132 s. |
| 6304 | File | 210/210 terminées de chaque côté, 56 retards de chaque côté. Aucun renfort. Profondeur maximale 114, âge maximal 120,47 s mais aucune mesure ne franchit les deux limites à la fois. La règle conjointe ne confirme donc pas d’incident de file. |
| 6305 | Témoin sain | 30/30 achats terminés par copie, aucun retard, aucune intervention. |
| 6306 | Arrêt volontaire | Arrêt demandé après les premiers reçus ; état « Essai arrêté », aucun crédit. Aucun conteneur ni volume de la paire ne subsiste. |

Le dossier du témoin de stockage était accessible avec le sélecteur NVIDIA.
Une demande « Pourquoi cette alerte ? » a donné une priorité choisie par
Nemotron en 1,2 s, avec formulation locale. Les reçus des deux bras, l’état
de perte du témoin et la poursuite des achats sont visibles à 1 440 px
et sur la vue de 390 px. Les mesures et les décisions précèdent la vérification
finale ; ne pas annoncer de succès avant la fin du rapprochement.
