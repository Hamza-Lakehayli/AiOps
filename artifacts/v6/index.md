# V6 — Index des preuves

Le dossier de présentation se lit avec le [guide CMD](../../docs/demo-kafka.md). Les dossiers d’étude contiennent un `seal.json` pour les sources, les entrées et les sorties. L’empreinte contrôle l’intégrité d’une copie locale ; elle ne remplace pas une signature d’auteur.

| Question | Pièce | Conclusion |
|---|---|---|
| Que mesuraient les versions antérieures ? | [Audit](audit/audit.json) | BGL V3 : 23/78 couverts, 23/1 592 au total. V5 : 54/64 et 120/139 occasions éligibles. |
| Où manquent les signaux ? | [Profil](bgl-profile/report.json) | 533 épisodes sur 623 sans signal antérieur en validation. |
| Le modèle enrichi se généralise-t-il ? | [Gel](bgl-fit/policy.json) et [réplication](bgl-test/report.json) | 7/80 contre 24/80 pour la règle. Conserver la règle. |
| La politique de file est-elle autorisée ? | [Sélection](worker-fit/report.json) et [qualification](worker-test/eligibility.json) | `observe_only` ; 8 notifications non utiles sur 180 heures à double pic. |
| Qu’a fait l’agent ? | [Protocole](prevention-protocol/seal.json), [résumé](prevention/summary.json), [paires](prevention/pairs.jsonl), [journal](prevention/ledger.jsonl) | 480 charges × 5 stratégies, aucune activation. Aucune inférence d’efficacité. |
| Comment tester le mécanisme ? | [Scénarios imposés](mechanics/report.json) | 300 s engagées dans chaque cas ; la réserve indisponible n’a aucun effet. |
| Que montre l’interface ? | [Surveillance](monitor-mobile.png), [comparaison](detection.png), [refus](lab-refusal.png), [mobile](lab-mobile.png) | Captures de navigateur. Les deux enregistrements scénarisés sont identifiés à part. |
| Comment contrôler les essais Qwen ? | [Rôles](../../docs/qwen-role-audit.md) et [conseiller](../../docs/prevention-advisor.md) | Distinguer validation des sorties, délai de publication et effet d’une action. |
| Le classement des indices aide-t-il ? | [24 fenêtres × 3 variantes](qwen/report.json) | L’appel direct mérite une réplication indépendante. Quatre des cinq témoins du panneau cas/témoins ont reçu une alerte. |
| Les réponses arrivent-elles à temps ? | [Rejeu réel](rehearsal/report.json), [publications](publication-audit/report.json) | 10 réponses valides sur 33 ; toutes les publications sont expirées sur l’horloge BGL. |
| Le conseiller FIFO est-il utilisable ? | [Essai consultatif](advisor/report.json) | 8 réponses dans les délais, 8 motifs incompatibles avec l’action proposée, aucun avis accepté. |

Les durées sont propres à ce poste CPU. Les tests Kafka avec inférence contrôlée valident le transport et la vidange. Les tests unitaires d’erreur simulent les indisponibilités. La preuve réelle d’Ollama est distincte. Voir le [journal d’exécution](../../docs/plans/v6-detection-prevention.progress.md).
