# Qwen V6 — Fiabilité des rôles et livraison

Le détecteur expérimental emploie deux rôles successifs du même `qwen3.5:4b` via Ollama. Le premier classe les lignes, le second décide. Chaque référence est contrôlée par le programme. La comparaison ajoute un schéma qui contraint les citations aux identifiants permis puis un appel direct, sans classement. Seul l’appel direct peut citer toutes les lignes fournies. L’absence de preuve pour un avertissement, une référence inconnue ou répétée invalide la réponse.

Les 24 fenêtres viennent de la validation V4, après exclusion des quatre cas du pilote. Les trois variantes partagent la même empreinte d’entrée ; l’ordre d’appel tourne entre les variantes. Les cas/témoins ne permettent pas de calculer un taux journalier. Seuls les jours complets intacts y contribuent. Une anticipation utile exige encore 60 secondes d’avance après le coût de calcul. Une opportunité ignorée ou invalide reste dans le dénominateur de bout en bout. Le protocole peut proposer un candidat à une nouvelle expérience indépendante, jamais le déployer.

Le graphe actuel diffère de l’empreinte V4 : conserver le rapport historique de 14 réponses valides sur 56 et le pilote de quatre entrées. L’ancienne option `--reuse-panels` n’est pas une reproduction à code identique. Les commandes V6 figurent dans [le guide](demo-kafka.md).

## Comparaison appariée, inférence réelle

Les [72 décisions](../artifacts/v6/qwen/report.json) ont été obtenues sur les mêmes 24 fenêtres admissibles avec le même modèle local (empreinte `d8b0f5e9760c…`). Les empreintes des entrées ont été rapprochées une à une entre les trois variantes. Aucune fenêtre ignorée, indisponibilité, expiration du délai d’appel ou abstention explicite. Les 14 rejets du schéma initial concernent un identifiant inconnu au stade de décision. Aucun identifiant inventé n’est accepté.

| Variante | Valides / essais | Positifs à temps / 6 | Alertes sur témoins / 18 | Désaccords avec la règle parmi les valides | Médiane / P95 en s |
|---|---:|---:|---:|---:|---:|
| Deux rôles, schéma initial | 10/24 | 0 | 4 | 4/10 | 43,67 / 74,54 |
| Deux rôles, citations contraintes | 24/24 | 5 | 8 | 12/24 | 27,48 / 55,57 |
| Décision directe, citations contraintes | 24/24 | 6 | 4 | 9/24 | 23,20 / 42,08 |

Sur les 11 fenêtres cas/témoins, les alertes sur les cinq témoins sont respectivement 0, 3 et 4. Le premier schéma n’a produit qu’une réponse valide sur ces 11 entrées. Les 13 autres fenêtres proviennent du panneau de jours complets et ne comprennent aucun positif : leur rappel est indéfini. Sur les cinq jours-emplacements restés intacts après retrait du pilote, on observe respectivement 0,4, 0,6 et 0 avertissement sur témoin par jour. Ces faibles effectifs ne permettent pas une extrapolation à la production.

Le coût médian du classement passe de 18,04 à 10,75 s, celui de la décision de 24,95 à 15,93 s entre les deux graphes. **Seul l’appel direct est candidat à une réplication indépendante** : validité supérieure à 90 %, aucune perte de signal utile et pas davantage d’avertissements sur les 18 témoins au total. Ses quatre alertes sur cinq témoins du sous-ensemble cas/témoins restent une limite importante. Cette comparaison hors ligne ne reproduit pas l’attente en file du rejeu accéléré.

Le rejeu complet suit un autre protocole : un calcul à la première minute suivant de nouvelles lignes, puis vidange de la file après Kafka. L’horloge BGL accélérée rend possible l’expiration d’un résultat même si sa génération prend moins de dix minutes réelles. Le délai utile se mesure à la publication. Les durées observées sous charge CPU partagée n’isolent pas la performance du modèle.

## File complète sur le clip, inférence réelle

Le [rejeu du 13 décembre](../artifacts/v6/rehearsal/report.json) a consommé 35 lignes et calculé 773 décisions. Les 33 fenêtres prévues ont été analysées, sans annulation, avec un maximum de 30 en attente. MiniLM et Ollama ont utilisé le CPU. Kafka a terminé après 287,544 s ; la dernière publication est apparue après 2 122,946 s. Sur 33 résultats, 31 sont arrivés après Kafka. La première publication a été observée à 92,197 s. La médiane et le 95e centile du calcul par fenêtre sont de 57,23 et 106,93 s.

Seulement **10/33** réponses sont valides (huit avertissements et deux décisions négatives, couvrant 11 lignes). Les 23 autres ont cité un identifiant inconnu à la décision. **Les 33 résultats ont expiré** sur l’horloge du rejeu et aucun n’a été présenté comme courant. Le dernier historique commun aux modèles est borné à 50 entrées et ne contient plus que sept avertissements Qwen. Le [rapprochement complet](../artifacts/v6/publication-audit/report.json), recalculé à partir des 33 publications et des neuf références, retrouve les huit avertissements : trois tardifs, cinq sans correspondance, aucune anticipation utile. La vidange est vérifiée ; l’usage prédictif en direct n’est pas qualifié.
