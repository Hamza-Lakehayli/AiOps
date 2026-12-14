# V9 — Prévention adaptative : réserve temporaire de traitement

[Plan figé](plans/v9-adaptive-prevention.md) · [Bilan simulé](evidence/v9-reserve01.json) · [Audit des paires](evidence/v9-audit.json) · [Essais chronométrés](evidence/v9-workstation.json) · [Contrôles de transfert](evidence/v9-transfer.json)

**Décision : `review_only`.** Le candidat satisfait les critères simulés prédéfinis pour une file FIFO. La politique plus simple de retrait sur mesure produit toutefois moins de tâches tardives dans les quatre régimes. De nombreux renforts auraient démarré sur des charges qui auraient récupéré seules. Le poste opérationnel reste en observation ; seule la file jetable du laboratoire peut recevoir un consommateur temporaire.

## FIFO-1 · essai distinct à partir des estimations du moniteur

Le [protocole](fifo-readiness-protocol.md) et les [agrégats](evidence/fifo-readiness.json)
comparent quatre bras sur 180 charges de test par délai et visibilité.
`python -m lab_readiness.trial --verify` recalcule les 36 groupes. **Décision :
`hold`**. À 15 s de délai, en visibilité complète, 18 070 tâches tardives sans
intervention, 14 481 en réaction, 6 831 avec le simple retour sur débit et
12 979 avec le moniteur sur 101 490 tâches par bras. Le moniteur évite 33
épisodes contre 60 avec la règle simple, mais sans les 30 départs inutiles
de cette dernière. Le gain médian n’est pas le critère : l’intervalle à 95 %
de la réduction moyenne face au passif (soutenu + rampe) est positif
[73,467 ; 100], mais le critère face à la règle simple échoue.

Avec la lacune imposée et 15 s de délai : 6 831 retards pour le moniteur,
13 662 pour la règle simple. La lacune change l’instant de la première
offre et donc l’unique occasion de démarrage ; ces répétitions appariées
ne démontrent pas que perdre de la télémétrie améliore le système.
Un refus, une contradiction ou un signal périmé ne permet pas de démarrer.
L’horloge et les accords sont simulés. Les décisions de la console ne lancent rien.

`python -m lab_readiness.trial --smoke` teste séparément les threads réels
du laboratoire à lots fixes : abstention sur le témoin bénin, 41 → 0 retards
sous pression, 41 → 41 avec renfort bloqué, retiré après 1,646 s sans progrès.
Les deux bras ont rendu leurs 100 reçus dans chaque essai lancé. Ces durées
dépendent du poste. Une validation sur application indépendante et des
observations d’effet restent nécessaires avant toute utilisation opérationnelle.

## Essayer la prévention sur son poste

Depuis la racine du dépôt, dans Windows CMD avec les dépendances du fichier `requirements.txt` installées :

```cmd
call .venv\Scripts\activate.bat
python -m lab9.demo
```

Ouvrir [Prévention · laboratoire](http://127.0.0.1:8793/#prevention). Cette commande crée un espace temporaire indépendant de la boutique, des dossiers d’exploitation et des modèles. Elle n’a besoin ni de Kafka ni d’une clé IA.

1. **File sous pression** prépare deux lots identiques de 100 tâches synthétiques. Examiner le délai de 10 s, le coût maximal et le nombre de retards projetés. L’accord est valable trois minutes pour ce lot seulement. **Refuser** ne lance rien.
2. **Approuver et lancer l’essai** démarre le témoin et la file expérimentale. Après 0,5 s, un second consommateur prend des tâches dans la file expérimentale, pour 12 s au maximum. Les deux files partagent le même poste et utilisent des threads distincts. La durée nominale de chaque tâche est de 160 ms.
3. **Arrêter la réserve** empêche de nouvelles prises en charge. Les tâches déjà attribuées se terminent une seule fois. Le consommateur initial continue. Le système retire aussi le renfort sur vidage confirmé, dégradation, absence de progression ou expiration du budget. La chronologie distingue le retrait du rapprochement final.
4. **Réserve sans progression** simule l’indisponibilité du renfort. **Charge bénigne** présente un lot de 18 tâches : aucune intervention proposée. Consulter **Essais précédents** pour comparer les résultats de la session. Le laboratoire conserve au plus vingt essais précédents en mémoire ; fermer le serveur invalide les propositions et ne reprend aucune tâche au prochain lancement.

![Deux files synthétiques comparées pendant une exécution du laboratoire](evidence/v9-queue.png)

Le témoin de vérification connaît les identifiants attendus et le résultat de chaque tâche. Un doublon, un résultat incorrect ou une tâche absente invalide la comparaison. Les barres montrent les reçus terminés, pas les tâches simplement réclamées. Le navigateur n’envoie ni commande, ni destinataire, ni durée. Les contrôles d’origine de la console restent ceux d’un poste local de confiance, sans identité d’approbateur d’entreprise.

### Essais au chronomètre

Trois parcours réalisés par automatisation du navigateur dans ce laboratoire, sans approbation opérationnelle. Chaque essai a rapproché 100 reçus par file. Il s’agit d’un test fonctionnel de l’autorisation et du retrait, pas de trois mesures de performance représentatives.

| Scénario | Retards témoin → essai | Coût de réserve | Fin |
|---|---:|---:|---|
| Pression | 43 → 0 | 9,120 s | Vidage confirmé |
| Réserve indisponible | 42 → 42 | 1,645 s | Retrait automatique |
| Arrêt demandé | 42 → 40 | 0,294 s | Deux tâches déjà attribuées terminées |

L’estimation avant démarrage était de 38 retards sans intervention. Le chronomètre inclut l’ordonnancement du poste. Le gain de deux tâches après arrêt ne vaut pas validation d’une stratégie.

## Observer une application réelle

```cmd
python -m ops86.server --shop --advisor nvidia
```

Dans [Prévention](http://127.0.0.1:8790/#prevention), la console présente les propositions existantes et les comparaisons de capacité admissibles. Les résultats de qualification sont dans [Laboratoire](http://127.0.0.1:8790/#lab). Sans profil V7, omettre `--shop`. Une décision sur ce port ne crée ni consommateur ni permis. Les autres actions restent des recommandations à étudier.

Exemple de source : inscrire [renderer.md](../knowledge/cold-start/renderer.md) avec `studio/lab/export/renderer`. Envoyer les relevés courants à `POST /api/apps/renderer/events` avec les en-têtes `Content-Type: application/json` et `X-AiOps: live`, ou dans le fichier JSONL de l’application. Illustration de structure Python pour un consommateur supervisé :

```python
import time
from uuid import uuid4

event = dict(namespace="studio/lab/export/renderer", service="rendu", version="v3",
             at=time.time(), id=uuid4().hex, queue_depth=52, oldest_age_s=43,
             queue_window=dict(seconds=5, arrivals=10, completed=5, reserve_per_s=2))
```

Remplacer les valeurs par des mesures réelles du même intervalle. Les débits proviennent des entrées et sorties comptées sur 5 à 60 secondes. `reserve_per_s` est une capacité supplémentaire explicitement renseignée, jamais déduite de la concurrence HTTP. Seul un consommateur versionné relié à une file avec âge et profondeur documentés est admissible. Aucun changement n’est nécessaire pour les anciens flux sans `queue_window`.

Trois relevés croissants sur au moins cinq secondes sont nécessaires, sans lacune de plus de dix secondes. Il faut des sorties observées, des entrées supérieures aux sorties, une capacité stable et un franchissement estimé à plus de 30 et au plus 180 secondes. Le calcul compare la profondeur projetée sans renfort et avec un consommateur après 30 s de préparation. Le budget est limité à 300 s ; l’interface masque l’estimation périmée ou associée à un incident actif. Cette extrapolation à débits constants est distincte du modèle appris sur la boutique simulée.

## Évaluation `reserve01`

La campagne comprend 544 charges de développement et 1 088 charges de test inédites, avec leur reproduction sous perte de télémétrie. Chaque régime contient 544 paires. Les observations dégradées partagent leurs commandes avec la série intacte. Ne pas additionner les deux comme des charges indépendantes. Les pertes combinent une interruption de 180 s et des pertes périodiques. Une réserve indisponible reste facturée dans le simulateur.

Les douze profils représentent des effets de charge, CPU, mémoire, base, réseau, réessais, cascade, disque, dépendance et livraison logicielle, plus fonctionnement normal et pointe passagère. Les variantes brèves et à résorption spontanée ont des durées réduites. Le score repose sur les reçus, pas sur le nom du scénario. Ce sont des effets simulés sur la file, pas des pannes physiques infligées à ces composants.

Les sept bras sont passif, réactif, fixe 300 s, différé 300 s, paliers 480 + 120 s, retrait sur mesure jusqu’à 600 s et candidat appris. Le premier signal exige trois hausses de pression admissibles à cadence de cinq secondes. Le réactif attend un âge supérieur à 120 s pendant une minute. Le délai de départ est de 30 s, ou de 120 s pour le bras différé. Le modèle choisit localement la durée et le retrait à partir de la bande de croissance observée. Le coût de développement est `5000 × épisodes supplémentaires + tâches tardives + 0,03 × (préparation + secondes-consommateur)`. Les observations dégradées ne doublent pas l’apprentissage. Aucune décision humaine n’est utilisée comme preuve de succès.

Le candidat a retenu le départ différé pour la croissance modérée (26 paires), le retrait sur mesure pour les croissances intermédiaire (259) et forte (59). En l’absence de signal ou de huit paires utilisables, il s’abstient. L’apprentissage reste expérimental et ne modifie pas le budget du laboratoire ni l’application supervisée.

| Régime | Épisodes évités / passifs | Ajoutés | Gain net, IC 95 % | Réduction de durée restreinte | Retards passif → candidat | Retards retrait seul |
|---|---:|---:|---:|---:|---:|---:|
| Progressif | 145/158 | 0 | 86,88–95,57 % | 91,68 % | 149 525 → 12 508 | 12 383 |
| Progressif dégradé | 147/158 | 0 | 88,46–96,77 % | 92,96 % | 149 525 → 12 442 | 12 383 |
| Brusque | 98/162 | 0 | 53,70–67,68 % | 60,23 % | 245 244 → 36 995 | 36 685 |
| Brusque dégradé | 100/162 | 0 | 55,15–68,94 % | 62,60 % | 245 244 → 36 121 | 35 387 |

**Interprétation.** Le temps restreint part de la confirmation passive, vaut zéro pour un épisode évité et est plafonné à 600 s. Ce gain n’est pas une accélération équivalente des rétablissements restants. Pour les incidents qui surviennent encore, la durée moyenne restreinte depuis leur propre confirmation est respectivement de 545,38, 579,55, 503,83 et 502,42 s. Les populations restantes diffèrent. Un épisode demeure non rétabli à la fin dans chaque série progressive. Les intervalles du gain net proviennent de 1 000 rééchantillonnages appariés stratifiés par profil et variation.

**Coût et décision.** Sur 322, 273, 358 et 321 demandes simulées, respectivement 164, 115, 196 et 161 concernent des témoins sans incident confirmé. La consommation est de 120 780, 154 800, 141 360 et 189 000 secondes-consommateur, hors préparation. Toutes les commandes ont été rapprochées. Les critères imposaient de faire au moins aussi bien que les bras fixe et par paliers pour les retards. Ils ne garantissent pas de battre le retrait sur mesure seul. Le prochain essai doit intégrer ce concurrent, les démarrages superflus et le délai d’approbation humain sans réajuster ce test.

**Transfert négatif.** Le rejeu des observations scellées de l’application de vote (2 592 observations dont 432 du consommateur, 547 votes) et de PostgREST (120 lectures) n’a autorisé aucune estimation de réserve sans capacité renseignée. Ce contrôle vérifie l’abstention hors périmètre, pas l’efficacité d’une intervention sur ces logiciels.

## Reproduire et vérifier

```cmd
python -m pytest -q tests/v9
python -m lab9.study run --study reserve01
python -m lab9.study verify --study reserve01
python -m lab9.audit
python -S -m lab9.transfer
```

`run` enchaîne `freeze`, `train`, `evaluate` et `verify`. Les sorties scellées sont réutilisées sous `artifacts/v9/`. L’audit indépendant régénère les offres et rapproche les paires, les choix et les coûts. `transfer` nécessite les collectes locales scellées `transfer01` et `generalize02`. Les données publiées sont des agrégats. Sceau de publication : `61762c939ac957542ff6ba8387b10904cd817c1e8421896ff456d412915fdefb`.
