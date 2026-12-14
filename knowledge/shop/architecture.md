# Parcours de commande et frontière asynchrone

Une session client appelle la passerelle (gateway). POST /checkout transmet la commande au service orders. Celui-ci demande une autorisation à payments. L’acceptation enregistre une tâche dans jobs. Le client peut recevoir 201 avant la fin du traitement par fulfilment. Une commande acceptée n'est donc pas nécessairement livrée. Le générateur de rapports est un autre parcours.

## Corrélation des traces

Chaque requête racine a un identifiant de trace. Le segment enfant doit partager cet identifiant et référencer le segment parent. Une durée côté passerelle inclut déjà une partie du temps des dépendances : ne pas additionner les P95. Un segment absent peut provenir du transport ou d’une requête jamais transmise. Vérifier la couverture avant d’interpréter une rupture.

## Limites du diagnostic

Une dépendance déclarée décrit une relation possible. Un appel observé ne démontre pas une panne. Le stockage et la file ne produisent pas ici de segments SQL. Une version déployée juste avant un incident est une piste temporelle ; comparer l'évolution du symptôme et les versions concernées avant d'attribuer une régression.
