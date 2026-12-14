# FIFO-1 · protocole figé avant évaluation

Version 1, 14 décembre 2026. Le banc déterministe ne modifie aucune
application. Une tâche dure une seconde. Un seul consommateur principal,
une seule réserve de même capacité, préparation 30 s, bail maximal 300 s.
Le contrat `renderer.md` compile `oldest_age > 90` (secondes) et
`queue_depth > 80` (tâches). Un reçu après 90 s est tardif, pas à 90 s.

Chaque seconde, convertir le débit en arrivées entières par report du reste
fractionnaire, espacer les offres dans la seconde et ajouter au plus 100 ms
de gigue. Échauffement 120 s, test 240 s, récupération 360 s puis vidage.
Débit normal 0,6/s ; soutenu 1,6/s ; rampe 0,6 à 1,8/s en 120 s puis 1,8 ;
pic bref 1,8/s sur 20 s ; résorption spontanée 1,4/s sur 90 s ; témoin
normal. Répéter la charge soutenue avec une réserve sans progression.
Graines de développement 2100–2109, de test 3100–3129. Même offre dans
chaque bras et sous visibilité dégradée (fenêtres de 5 s occultées de 175
à 210 s inclus). Une répétition masquée n’est pas une graine indépendante.

Comparer passif, réaction au premier retard observé, trois fenêtres de hausse
avec entrées supérieures au débit positif et estimation du moniteur. Délais
de décision simulés 0, 15 et 45 s. Revalider au consentement et à l’activation.
Une seule activation par essai. Retirer sur vidage, trois observations saines,
absence de progression pendant 10 s, perte de signal, expiration ou arrêt.
Achever les tâches déjà réclamées.

Le témoin contrôle les identifiants et empreintes, compte les retards et le
premier retard, les récidives dans les 120 s, le coût de préparation et de
fonctionnement, les démarrages inutiles et les épisodes ajoutés. Crédit
uniquement si le passif est en retard et le bras traité sans retard. Restituer
les délais et le préavis restant, y compris sur les échecs. Rééchantillonnage
apparié par graine, 1 000 tirages, graine 731, intervalle percentile 95 %.

Décision `hold` sauf si tous les reçus concordent, aucun épisode ajouté,
aucune activation non autorisée ou sur témoin normal, borne basse positive
du gain en tâches sur soutenu + rampe à 15 s en visibilité complète et, à
15 s dans chaque régime, pas plus de retards ni de démarrages inutiles que
le retour simple. Vérification incomplète : `hold`. Le meilleur résultat
possible est `candidate_for_independent_trial`. Mesurer séparément les
consommateurs réels à cadence normale du laboratoire V9.
