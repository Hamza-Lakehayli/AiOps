# V6 — Résultats de la prévention simulée

**Décision : `not_eligible`.** Le [détecteur](worker-v6-results.md) n’est pas qualifié. Les cinq stratégies ont donc tourné sans autorisation d’agir : témoin, observation avec propositions, politique fixe, agent avec retour d’état et comparateur réactif diagnostique. Les 2 400 exécutions vérifient l’application du refus. Elles ne permettent pas d’estimer l’effet d’une réserve active.

| Groupe | Charges | Avec blocage | Épisodes | Durée bloquée | Tâches terminées / admises | En attente | P95 restreint |
|---|---:|---:|---:|---:|---:|---:|---:|
| Principal | 360 | 179 | 205 | 41 167 s | 185 514 / 185 625 | 111 | 381 s |
| Double pic | 120 | 60 | 71 | 14 051 s | 65 782 / 65 812 | 30 | 419 s |

Résultats identiques dans chaque bras : aucune activation, aucune perte ni duplication, coût nul et coût par blocage évité non défini. Les durées restreintes incluent chaque tâche non terminée jusqu’à la fin commune des 90 minutes. Les intervalles de différence [0 ; 0] obtenus par 1 000 tirages appariés par famille reflètent uniquement le verrouillage. Une charge sans blocage dans les deux bras ne reçoit aucun crédit.

### Lire la première paire défavorable

L’[exemple](../artifacts/v6/prevention/examples.json) `00bd435a…` est le premier par empreinte, sans recherche d’un cas favorable. À 1 680 s, la marge diagnostique vaut 0,5964, au-dessus de 0,5920. Les 25 tâches en attente justifieraient un examen, mais aucun signal autorisé n’est transmis à l’agent. Le blocage commence à 1 885 s, est confirmé à 2 005 s et se termine à 2 196 s. Chaque file termine les 779 tâches ; le cumul des temps de séjour vaut 127 051 secondes-tâches dans les deux cas.

### Tests scénarisés, hors étude

Les [deux enregistrements](../artifacts/v6/mechanics/report.json) imposent une alerte à 960 s. La réserve est engagée de 990 à 1 290 s. Avec 12 unités supplémentaires par seconde, la file traitée n’a pas le blocage du témoin (début à 1 041 s). Si la réserve est indisponible, le même blocage persiste malgré les 300 s engagées. L’agent demande une vérification à 1 200 s. Ces tests n’évaluent pas le détecteur.

Le [protocole](../artifacts/v6/prevention-protocol/seal.json) fixe avant exécution les graines 220000–220479, les cinq bras et les limites. Les [paires](../artifacts/v6/prevention/pairs.jsonl), le [journal](../artifacts/v6/prevention/ledger.jsonl) et le [bilan](../artifacts/v6/prevention/summary.json) permettent le contrôle. Le résultat principal compare les proportions de charges avec au moins un blocage. Une activation après le début et avant confirmation est une atténuation, pas une anticipation. La recommandation exige notamment un gain précoce strictement positif à la borne basse à 95 % dans les deux groupes, aucun blocage induit, aucune perte de service et un coût moyen inférieur ou égal à 10 % du temps.
