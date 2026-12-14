# Contrôle du parcours opérateur

Le 14 décembre 2026, Chrome local. `python -m lab_readiness.console --port 18792`
puis `http://127.0.0.1:18792/#incidents`. Base éphémère, sans collecte réseau
ni boutique. Le conseiller automatique est désactivé, la clé absente et le
rejet local après une seconde est **injecté pour tester l’interface**.
Les exemples de charge et les incidents de cette fixture sont synthétiques.

| Fenêtre CSS | Agent | Haut / bas du champ (px) | Débordement horizontal de page |
|---|---|---:|---|
| 320 × 844 | Feuille | 735 / 779 | Non |
| 390 × 844 | Feuille, sombre | 735 / 779 | Non |
| 768 × 844 | Feuille | 735 / 779 | Non |
| 1 440 × 900 | Panneau, sombre | 817 / 861 | Non |
| 1 920 × 900 | Panneau | 817 / 861 | Non |

- Cocher `storefront` puis `catalog` et demander « Ces incidents sont-ils liés ? ».
  Réponse sur la même page, 455 ms dans 520 ms, `[B · E4]` affiche les 245 ms
  d’attente du bon dossier. Dans le navigateur, un POST groupé par question.
  Avec `facturation` à la place du catalogue : aucun lien direct. Effacer
  la comparaison laisse les tours individuels intacts.
- Espace sur la case et Entrée sur le bouton ont des effets indépendants.
  La deuxième page permet une troisième sélection. Filtrer « Machine locale »
  conserve les deux dossiers cachés, le brouillon et les réponses. Le champ
  garde le focus après au moins trois actualisations. Le dossier temporaire
  coché disparaît après 30 s : la puce est retirée et un message apparaît.
- Demander une priorité puis changer la sélection avant la réponse :
  aucun tour hérité. Sans changement, le rejet donne un repli explicite.
  Un échange sur un seul dossier réapparaît dans son historique. Hors ligne
  pendant l’envoi, « Réessayer » restaure le flux après reconnexion.
- Les 13 destinations sont accessibles, y compris les sous-vues modèles et
  boutique sans session. Le lien d’activité ouvre la bonne ligne ; Retour
  revient au fil. Avec un identifiant de 32 zéros, dossier indisponible.
  Échap rend le focus au bouton de feuille ou de menu. La confirmation
  d’une proposition devenue périmée se désactive sans soumission.
- La vue d’ensemble montre un risque imminent malgré les incidents ouverts.
  Contrôle de redistribution à 720 × 450 avec densité 2 (équivalent de
  surface à 200 %, pas un test du zoom natif), mouvement réduit et thèmes
  clair/sombre. Aucun avertissement ou erreur JS dans les parcours connectés.
  L’échec réseau volontaire est distinct. Pas de qualification d’accessibilité.

`python -m pytest -q tests/readiness tests/v91 tests/v88` : 73 tests réussis.
