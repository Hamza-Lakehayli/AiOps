# Avis Qwen sur le worker

L’expérience compare hors ligne huit instantanés de sélection, quatre avec pression et quatre sans, tous issus d’exécutions distinctes choisies par empreinte. Le modèle reçoit le signal diagnostique et les mesures disponibles, sans calendrier des perturbations ni résultat futur. Le contrôleur déterministe observe les mêmes mesures. Toute suggestion de réserve sans alerte et pression simultanées est refusée, de même qu’une citation inconnue ou un champ supplémentaire.

Les sorties possibles sont l’observation, la suggestion d’une réserve et la demande de vérification. Une réponse invalide, manquante ou reçue après 60 s ne donne aucun avis utilisable. Aucun appel n’a accès à l’exécuteur. L’accord avec le contrôleur ne mesure pas l’efficacité préventive. Les tests de schéma utilisent des réponses imposées, distinctes de l’exécution locale décrite dans [le guide](demo-kafka.md).

## Résultat réel sur CPU

Les [huit appels à Ollama](../artifacts/v6/advisor/report.json) ont répondu en moins de 60 s (médiane 14,38 s, P95 14,68 s). Quatre instantanés montraient une pression, mais aucun des huit ne portait d’alerte du détecteur. Le contrôleur a donc conservé l’observation dans les huit cas. Qwen a également proposé `observe` huit fois, chaque fois avec un code motif incompatible avec cette décision. La validation a refusé les huit propositions : **0/8 avis valides et utilisables à temps**, huit abstentions par rejet, aucune demande de réserve injustifiée. L’indicateur d’accord validé est de 0/8 ; l’accord conditionnel parmi les avis valides est indéfini.

Cette sélection ne permet pas d’évaluer la conduite de Qwen face à une alerte authentique. Les temps mesurent des appels hors ligne. Le conseiller demeure désactivé pour l’exécution ; un nouvel essai devrait lier explicitement les choix de motif à l’action dans le schéma de génération, puis tester un autre échantillon sans modifier les résultats présents.
