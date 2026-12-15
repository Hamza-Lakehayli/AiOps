# V9.5 — Investigation ciblée et mémoire vérifiée

Base `production-vision` 36e1dd0. [Objectifs](../ROADMAP.md#the-investigation-every-release-must-support).

1. **Contrôle actif.** Lorsqu’un segment SQL instrumenté arrive après la
   confirmation d’une lenteur, interroger une fois le graphe local pour le
   segment parent exact. Limite de 30 s après confirmation, graphe borné à
   4 096 segments. Exiger contrat, trace, relation déclarée, parent, temps
   imbriqués, délai enfant dépassé et attente mesurée. Citer les deux
   événements et les limites. Conserver le diagnostic initial. Aucun appel
   externe, aucun changement de plan ou d’autorité.
2. **Mémoire.** Permettre une revue locale explicite et révocable sur dossier
   clos. Séparer mécanisme vérifié, action déclarée et résultat vérifié.
   Relier les récidives au même périmètre, service, opération et symptôme
   seulement. Ne jamais promouvoir une suggestion ou une clôture en preuve.
   Rendre les éléments consultables depuis le dossier français.
3. **investigation01.** Comparer le coordinateur initial, le contrôle direct
   et un candidat LangGraph sur les mêmes observations synthétiques, sans
   modèle. Dix répétitions de chaque cas : attente élevée, faible, absente,
   mauvais parent, mauvaise trace, intervalle invalide, mesure tardive et
   lien non déclaré. Vérité distincte du détecteur. Compter confirmations
   de contention, contre-indices, abstentions, erreurs, citations et P95 du
   contrôle seul. Zéro attribution injustifiée. Garder le chemin direct sans
   gain du graphe. Cette épreuve ciblée ne qualifie pas le diagnostic général.
4. Tester reprise, corrections, isolation de l’historique, console et CI
   Windows/Linux. Publier les agrégats et les limites sans données privées.
