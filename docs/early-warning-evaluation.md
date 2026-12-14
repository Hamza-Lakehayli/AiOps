# Préavis sur scénarios synthétiques

`python -m lab_readiness.evaluate` imprime le rapport JSON complet, par
profil et par étape. Chaque essai utilise un moniteur neuf et une horloge de
mesure et de réception commune. Les huit profils du rapport de revue sont
figés ; bruit uniforme entier ±1 point CPU ou ±5 ms HTTP, pas de 2 s.
Empreintes des entrées : développement (0–19)
`69ac004b31991e259b1451bd5802d72d967d249383d6c46800336e9ab6fd7dc3`,
test réservé (100–119)
`2c18e1c465f91151e2305576b1e68b5aa3df2f8e50eb5b802c750bf92b6c01a0`.

La vérité est recalculée sur la séquence source. Un avis ne peut couvrir
qu’un début de dépassement du même indicateur, strictement futur à 180 s
maximum, sans traverser une lacune. Les répétitions comptent dans le bruit.
Pour la détection, seuls les dépassements persistants sont attendus, avec
10 s au plus de délai. Le taux horaire rapporte le bruit au temps observé
sur ces courts essais, pas au trafic de production. `null` signifie sans
dénominateur. On ne prolonge pas les scénarios après leur fin.

## Test réservé · 20 essais par ligne

| Profil | Ancienne veille : succès / bruit | Nouvelle veille : succès / bruit | Propositions : succès / bruit | Détections / attendues |
|---|---:|---:|---:|---:|
| Progressif | 21 / 0 | 21 / 92 | 18 / 16 | 20 / 20 |
| Saut | 0 / 0 | 0 / 0 | 0 / 0 | 20 / 20 |
| Rampe courte | 20 / 0 | 20 / 0 | 0 / 0 | 20 / 20 |
| Plateau | 0 / 75 | 0 / 179 | 0 / 25 | 0 / 0 |
| Inversion | 0 / 90 | 0 / 51 | 0 / 0 | 0 / 0 |
| Lacune | — | — | — | — |
| HTTP hétérogène | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| HTTP 5xx persistant | 0 / 0 | 0 / 0 | 0 / 0 | 20 / 20 |

Sur la rampe sans bruit, veille à 10 s, proposition à 30 s, franchissement
à 80 s, confirmation à 84 s. Avec bruit, une oscillation ajoute un 21e
franchissement. Le préavis médian passe de 70 à 68 s ; les interruptions
de tendance multiplient les réémissions (précision 18,58 %, 168,98 avis
inutiles/h). Les propositions ont un rappel de 85,71 %, une précision de
52,94 % et 11 s médianes après 30 s de préparation. La rampe courte ne
laisse que 6 s avant préparation. Aucun préavis pour les sauts ou les 5xx.
Le bruit crée 7 franchissements brefs sur les inversions. Couverture de
59,18 % avec lacune (21 franchissements non observés, 64 veilles non
évaluables), 100 % ailleurs. Délai médian de confirmation : 4 s sur CPU,
2 s sur 5xx. **Maintenir la veille à titre indicatif** : moins de bruit
sur inversion, davantage sur plateau et rampe bruitée.

À part : le [rejeu SQL](v88-investigation.md) distingue les 6 verrous des
6 lenteurs sans verrou sur mesures enregistrées. Les 40 épisodes de dérive
bénigne soutenue signalés à tort sur 40 dans la [revue](operator-readiness-review.md)
concernent l’indice comportemental. Aucun de ces chiffres ne prouve qu’une
intervention évite une panne.
