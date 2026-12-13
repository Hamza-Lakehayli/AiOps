# BGL V6 — Réplication sur d’autres emplacements

Le [profil de développement](../artifacts/v6/bgl-profile/report.json) explique une limite en amont du modèle : 533 des 623 épisodes de validation ne disposent d’aucun événement dans la fenêtre précédente pour fournir une avance utile. À bornes communes, 43, 90 et 206 épisodes sont accessibles avec respectivement 5, 30 et 60 minutes d’historique. Le dernier chiffre est exploratoire. Sur 2 970 notifications de validation, 2 382 répètent les mêmes événements de sévérité.

Après apprentissage sur 2 751 557 fenêtres, le [choix de validation](../artifacts/v6/bgl-fit/report.json) retient le boosting enrichi. Les cinq ajouts décrivent la récence, la fréquence et la diversité des événements. La [réplication](../artifacts/v6/bgl-test/report.json) porte sur la tranche de hachage suivante, aux mêmes dates de test : 374 326 décisions admissibles, 5 974 jours-emplacements, 80 épisodes couverts sur 1 435. L’avance utile est de 60 à 599 secondes, avec cinq minutes entre notifications.

| Méthode | Anticipés / 80 | Notifications | Non utiles par jour-emplacement | AP utile | Avance médiane |
|---|---:|---:|---:|---:|---:|
| Règle | 24 | 1 254 | 0,206 | 0,01037 | 363 s |
| Logistique récente V3 | 2 | 2 013 | 0,337 | 0,00300 | 99,5 s |
| Boosting, 15 variables | 8 | 7 265 | 1,215 | 0,00337 | 189,5 s |
| Boosting, 20 variables | 7 | 7 263 | 1,215 | 0,00334 | 124 s |

**Conserver la règle.** Elle anticipe 1,67 % de tous les épisodes ; seules 1,91 % de ses notifications sont utiles. Sur 1 000 rééchantillonnages appariés par emplacement (52 avec épisodes, dont 39 contributeurs, aucun tirage exclu), l’écart de rappel global du modèle enrichi par rapport à la règle est compris entre −1,73 et −0,65 point à 95 %. Les deux variantes de boosting dépassent le budget. Le rejeu opérationnel conserve trois décisions prises pendant un épisode : une émission supplémentaire pour la règle et le modèle enrichi, aucun gain d’anticipation.

Sur le clip de 773 scores, le chargement CPU prend 38,63 s et le calcul sans temporisation ni Kafka 71,99 s. Médiane / 95e centile en ms : variables 0,32 / 0,63 ; MiniLM avec cache 0,11 / 0,27 (766 cas), sans cache 75,91 / 106,80 (7 cas) ; forêts 70,18 / 126,29 ; logistique 0,057 / 0,087 ; boosting enrichi 5,36 / 56,32 ; ensemble 77,97 / 181,51. Ces observations sous charge partagée ne constituent ni un engagement de délai ni une comparaison de matériel.
