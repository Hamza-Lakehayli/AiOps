# Rejeu historique BGL · période de test complète

`python -m logml_demo.continuous --inventory` lit `splits.json` et
`bgl.sqlite` dans `artifacts/logml`, sans modifier le scénario court.
Le début est inclus, la fin exclue. Chaque ligne est ordonnée par
horodatage et identifiant d’événement. La lecture par lots n’inclut
aucune annotation. Le chargement du corpus complet n’est pas un
prérequis de la console de supervision.

## Utilisation

Dans un terminal CMD à la racine, avec le [broker de démonstration](demo-kafka.md)
provisionné et les artefacts BGL présents :

```cmd
python -m logml_demo.broker probe --bootstrap 127.0.0.1:29092
python -m uvicorn logml_demo.api:app --host 127.0.0.1 --port 18765
```

Ouvrir `http://127.0.0.1:18765/`. Choisir la période complète, puis
**Démarrer**. Les plafonds sont 50, 200 ou 500 événements par seconde ;
à 200, prévoir au moins 40 minutes. Les minutes silencieuses restent dans
le flux. **Pause** conserve la progression. **Reprendre** utilise le même
identifiant logique et un nouveau topic. Une fin de période reste définitive
jusqu’à confirmation de **Recommencer depuis le début**. Le mode historique
est réservé à la surveillance ; sélectionner l’extrait pour comparer les modèles.

Chaque message consommé est comparé aux champs de la ligne source attendue.
Une transaction dans `artifacts/logml/continuous.sqlite` enregistre la
dernière position traitée, les fenêtres et l’observateur. Une interruption
brutale peut imposer de retraiter un suffixe sans le compter deux fois.
La fin partielle n’ajoute pas de décision fictive. Les 30 minutes précédentes
et les 10 minutes suivantes doivent tenir dans le lot de test. Seules les
positions de la cohorte de 5 % participent aux calculs de qualité.

`python -m lab_readiness.bgl_verify --full --interrupt` réserve un point de
reprise temporaire, interrompt le consommateur et vérifie les résultats face
aux fichiers hors ligne. Avec `--full --direct`, aucun message Kafka n’est
émis : les enveloppes JSON passent par le même validateur et le même moteur,
sans temporisation, avec une pause à 150 000 lignes puis abandon d’un suffixe
de 5 000 lignes non validé en base. Ce mode ne teste pas le débit réseau.

## Résultat de la vérification directe

Du 22 novembre 2005 17:20 UTC au 4 janvier 2006 16:00:06 UTC exclu :
**482 331 événements uniques**, 67 153 emplacements, 61 841 ticks, 8 lignes
dans les six dernières secondes. Empreinte chaînée des identifiants ordonnés :
`9ae67e6222f0cc9971b6af6ca00bad66b9430aebc8c4c57a99533a7cf9dbcb9d`.
Durée 50,338 s, première décision à 12,846 s, 9 581,9 événements/s en
moyenne, pic échantillonné du processus 190,3 Mio (hors rapprochement final).
Cette mesure hors réseau exclut le transport. Aucun accès à la base
opérationnelle par le vérificateur.

## Transport Kafka · 15 décembre 2026

Le premier essai a dépassé le délai de deux heures. Sous Windows, 500
attentes individuelles prenaient 7,485 s au lieu d’une seconde. Après
correction de la cadence monotone et de la fermeture du lecteur SQLite
sur le thread consommateur, la sonde a confirmé `KAFKA_ROUNDTRIP_OK`.

`python -m lab_readiness.bgl_verify --full --interrupt` a ensuite terminé
en **1 885,764 s** (31 min 25,764 s), avec un plafond de 500 événements/s,
un débit moyen de 255,8 événements/s et une première décision à 33,134 s.
Pic échantillonné du processus Python : 205,1 Mio. Écart maximal échantillonné
entre lignes acquittées et traitées : 2 047. Ce compteur n’est pas un délai.
Pause dans la pointe, interruption volontaire du consommateur après reprise,
puis restauration du dernier point validé : mêmes 482 331 identifiants dans
le même ordre, même empreinte, mêmes 61 841 ticks et mêmes résultats par
emplacement qu’en lecture directe. Les trois segments ont partagé le même
identifiant logique. Les volumes du broker de vérification ont été retirés.

## Qualité historique · commune aux deux essais

Sur 24 150 lignes de 3 444 emplacements de la cohorte : 379 243 décisions,
avec égalité par emplacement de l’horodatage, de l’effectif et du score de
sévérité par rapport aux fenêtres gelées. Sur 1 592 épisodes, 78 ont un
préavis évaluable de 60 à 599 s et 23 sont anticipés (29,49 % des couverts,
1,44 % de tous les épisodes ; médiane 371 s). Sur 1 370 notifications,
23 utiles, 16 doublons. Les 1 347 autres, doublons compris, représentent
0,217 par couple emplacement/jour civil actif (6 209 couples) ou 5,115 par
24 h cumulées de minutes évaluables (`nonuseful_per_location_day`).
La journée de pointe à J+8 concentre 204 379 décisions et 342 notifications,
aucun épisode annoté ; hors pointe, 174 864 décisions et 1 028 notifications.
Ce sont des alertes historiques, pas des arrêts de processus.
