# V9.5 — Contrôle complémentaire et mémoire des dossiers

[Protocole](plans/v95-investigation.md) · [Résultats](evidence/v95-investigation01.json)

Dans CMD, lancer `python -m ops86.server --advisor off`. Inscrire le
[catalogue](../knowledge/transfer/catalog.md) avec la découverte activée.
Dans **Incidents**, déplier le dossier du service appelant.

Lorsqu’un segment enfant avec une mesure `aiops.db.lock_wait_ms` arrive
après la confirmation d’une lenteur, le serveur cherche le parent exact
dans la carte locale. Cette lecture s’effectue à réception, sans requête
à la base du client. Elle exige une relation déclarée, un même contrat,
une trace commune, des durées imbriquées et un dépassement du délai
individuel du service enfant. Le dossier doit être ouvert, non contredit,
depuis au plus 30 secondes. Les limites de fraîcheur à l’entrée restent
applicables.

Le premier résultat admissible est conservé séparément du constat initial.
**Contrôle complémentaire** indique les durées, les limites et les références
des deux événements et des documents. Une attente sous la limite contredit
cette piste pour cet appel. Une attente élevée étaye une contention mais
n’identifie pas la transaction responsable. Ce contrôle ne modifie ni le
classement initial ni le plan de prévention.

## Revue et correction

Sur un dossier clos avec contrôle complémentaire, choisir **Consigner une
vérification**. Après vérification indépendante, sélectionner la cause,
la catégorie de l’action réellement tentée et son résultat. Sans action,
le résultat reste non vérifié. Une contention sous le seuil ne peut être
confirmée par ce formulaire. **Corriger la revue** permet aussi de retirer
la confirmation. La révision empêche un second onglet de l’écraser.

Les trois derniers dossiers compatibles encore conservés sont consultables
depuis un nouveau dossier de même application, contrat, service, opération
et symptôme. La revue doit précéder ou coïncider avec sa date d’ouverture.
Un retrait invalide la suggestion ; une correction ultérieure ne sert pas
à expliquer rétroactivement une ouverture passée. L’historique par date
conserve les révisions. La revue est une attestation locale, sans identité
authentifiée, sans apprentissage automatique et sans exécution.

## Étude synthétique investigation01

| Lecture | Attentes élevées / faibles identifiées | Abstentions | P95 du contrôle |
|---|---:|---:|---:|
| Classement au moment de la confirmation | 0 / 0 | 80 | 0,004 ms |
| Vérification directe après réception | 10 / 10 | 60 | 0,0689 ms |
| Même vérification via LangGraph | 10 / 10 | 60 | 2,409 ms |

Les deux variantes complémentaires citent les 20 paires attendues et les
références du contrat. Elles s’abstiennent sur les 60 contrôles. Les
conditions sont générées et répétées dix fois ; ce ne sont pas 80 pannes
indépendantes en entreprise. Le premier bras lit le résultat déjà calculé
des cinq spécialistes, sans le nouveau segment. Le gain provient donc
de la disponibilité d’une mesure supplémentaire. Les durées excluent la
collecte, l’attente du segment, la compilation du graphe et la persistance.
Le graphe exécute le même contrôle sur un nœud. Aucun appel de modèle.
**Décision : conserver la lecture locale directe.** La qualification
générale des causes et la vérification causale des corrections restent ouvertes.

```cmd
python -m pytest -q tests/v95
python -m lab95.study run
python -m lab95.study verify
```

`run` nécessite LangGraph 1.2.24 et crée ou relit l’étude locale dans
`artifacts/demo/v95/investigation01`. `verify` compare son sceau à celui
publié. Un essai sur un autre poste aura ses propres latences et ne pourra
pas reproduire à l’identique l’empreinte d’origine.
