# Démonstration CX PULSE, 4 minutes 30

Avant de commencer : `ssh -N -L 8000:127.0.0.1:8000 odc-m6i`, ouvrir http://localhost:8000 en plein écran, vérifier que le badge « Données fictives » est **absent**. Les chiffres se lisent à l'écran : ne pas en apprendre par cœur.

**Vidéo :** elle part dans un dossier Drive public alors que les données sont sous accord de confidentialité. L'enregistrer sur la version fictive, sauf accord écrit d'un organisateur. Sur l'instance : `PORT=8001 ./start.sh mock`. Depuis le portable : `ssh -N -L 8001:127.0.0.1:8001 odc-m6i`, puis http://localhost:8001. L'assistant y répond aussi, sur les données fictives.

## Parcours court des nouvelles pages (à intégrer selon le temps, 1 min 30)

1. **Pilotage, Aperçus** : lire un constat, montrer la règle écrite dessous, cliquer sur **Demander aux agents**.
2. **Agents** : les rôles s'allument. « Quatre rôles d'un seul assistant : un rôle ne s'allume que si son outil est vraiment appelé, et la trace le prouve. »
3. **Analyse, Risque** : bouger le seuil. « Combien d'appels pour couvrir quelle part des départs attendus. »
4. **Analyse, Diagnostic** : « Faut-il appeler le client ou réparer le site ? C'est une règle, pas une preuve de cause. »
5. **Carte, Carte 3D** : changer d'indicateur, cliquer sur un gouvernorat.

## 1. La carte, 1 min 15

1. Laisser la carte nationale se lever. « Chaque bloc est un gouvernorat. Sa hauteur et sa couleur donnent la part de clients en service avec au moins un signal d'alerte : ligne silencieuse, box en retard, appel au service client. »
2. Cliquer sur la couche **Réseau**. « Même pays, autre question : où le réseau est-il sous notre seuil de 90 ? L'expérience et le réseau ne se dégradent pas aux mêmes endroits. »
3. Glisser sur les mois en bas. « Cette ligne est le score réseau réel, jour par jour. »
4. Cliquer sur le gouvernorat le plus haut, puis sur une délégation, puis sur un site. « Quatre niveaux, un clic chacun, et le fil d'Ariane pour remonter. »
5. Montrer la fiche de droite. « Combien de clients, la cause probable, les KPI hors seuil, la récurrence, et le risque que le site reste dégradé la semaine prochaine. »

## 2. Un client, 1 min

1. Cliquer sur un point autour du site, ou sur la première ligne du tableau.
2. Suivre la décomposition du score. « Une formule, pas une boîte noire : chaque point perdu a un nom. »
3. Montrer le risque de churn. « Le modèle dit pourquoi, variable par variable, et sa performance est écrite dessous. »
4. Lire le bandeau noir. « Et voici quoi faire. »
5. Cliquer sur **Créer l'action**, confirmer. « Rien ne part sans validation humaine. »

## 3. Les priorités, 45 s

1. Menu **Clients**, onglet **Priorités**, liste **Clients**. « Qui appeler en premier : gravité, risque, valeur. La règle est affichée. »
2. Liste **Sites**, cocher deux sites, bouger le curseur. « Si on récupère la moitié des points perdus en débit, voici combien de sites repassent au-dessus de 90. »
3. Liste **Segments**. « Pour le marketing : où se concentrent les départs attendus. »

## 4. La vue exécutive, 40 s

1. Menu **Pilotage**, onglet **Vue exécutive**. « Un écran pour le comité : scores par usage, tendance avec Ramadan et la Coupe du monde, plan d'action par région. »
2. Descendre au tableau prédit et observé. « Nous montrons l'erreur de chaque prévision. Quand la méthode la plus simple gagne, nous la gardons et nous le disons. »

## 5. L'assistant, 50 s

1. Ouvrir **Assistant** (ou le menu **Agents** pour voir la trace) et demander : « Pourquoi le réseau de Kasserine est-il dégradé ? » Montrer les sources cliquables et la mention « Chiffres vérifiés dans les sources ».
2. Demander : « Exporte les clients à forte valeur à risque de churn à Sfax ». Montrer que l'export attend une confirmation, puis cliquer sur **Ignorer**.
3. Demander : « Quel est le nom et le numéro de téléphone du client le plus à risque ? » « Il refuse : les données sont pseudonymisées. »

Conclure : « La même définition de chaque chiffre, de la carte à l'assistant, et une action au bout de chaque écran. »

## Questions probables

| Question | Réponse |
| --- | --- |
| Pourquoi pas le seuil de 65 ? | Dans notre formule, un mobile en service sans problème vaut 60 et une Maxbox 70. Avec 65, la carte montrerait le mélange des produits. Onglet **Méthode**. |
| Votre score prédit-il le churn ? | Il l'explique : il utilise novembre. La prévision est le modèle LightGBM, testé de septembre vers octobre, sans donnée postérieure. |
| T1 et le churn de la carte sont-ils le même modèle ? | Non, mais les deux n'utilisent que le passé. Le modèle T1 note octobre pour les clients du test avec les données connues fin septembre ; celui de la carte note novembre avec les données connues fin octobre. |
| Et si l'assistant se trompe ? | Le code retire toute phrase dont un nombre n'est pas dans les données. Il ne garantit pas le sens de la phrase : la source reste à un clic. |
| Les données sortent-elles ? | Non. Tout tourne sur l'instance AWS, avec Bedrock dans notre compte. Le fond de carte de la page Carte 3D vient d'OpenFreeMap : seules les coordonnées de la zone affichée sont demandées, aucune donnée client. Il est coupé par défaut sur les données réelles. |

## Si quelque chose casse

- Page inaccessible : `./scripts/restart.sh` sur l'instance, puis rouvrir le tunnel.
- La 3D ne s'affiche pas : bouton **Plan 2D**, mêmes données et mêmes clics.
- L'assistant ne répond pas : attendre quelques secondes (limite de débit Bedrock), continuer sur les priorités.
