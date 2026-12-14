# Rejeu historique BGL · période de test complète

`python -m logml_demo.continuous --inventory` lit `splits.json` et
`bgl.sqlite` dans `artifacts/logml`, sans modifier le scénario court.
Le début est inclus, la fin exclue. Chaque ligne est ordonnée par
horodatage et identifiant d’événement. La lecture par lots n’inclut
aucune annotation. Le chargement du corpus complet n’est pas un
prérequis de la console de supervision.
