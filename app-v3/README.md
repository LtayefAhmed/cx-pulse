# CX PULSE, équipe Borntowin

Une application web qui réunit les trois épreuves (churn T1, typologie T2, score QoE T3) pour les équipes service client, réseau, marketing et direction : carte 3D de la Tunisie jusqu'au client pseudonymisé, vue exécutive, fiche client, priorités chiffrées, assistant IA.

## Où est le code

| Dossier | Rôle |
| --- | --- |
| `app-v3/` | application et calcul (machine utilisée : m6i.2xlarge, Amazon Linux 2023) |
| `work/ahmed/release/T3_code/` | T3, score QoE : formule, reproduction (`README.md`, `T3_FORMULA.md`) |
| `work/ahmed/release/T1_code/` | T1, churn d'octobre (`README.md`, entraîné sur g4dn.2xlarge, Tesla T4) |
| `work/ahmed/t2/release/T2_code/` | T2, typologie des contacts (`README.md`, r6i.2xlarge) |

Le dépôt ne contient aucune donnée. Les tables dérivées sont écrites dans le dossier donné par `CXP_DATA_ROOT`, hors du dépôt, et ne quittent pas l'environnement de l'épreuve.

Fichiers soumis : T1 `t1_clean_v15.csv` (PR-AUC public 0,5663), T2 `t2_v8_more_seeds.csv` (F1 pondéré public 0,4056), T3 `t3_v22_1_maxbox_refit.csv` (Pearson public 0,6818). Chaque dossier contient un README qui décrit la méthode, les données lues sur S3 et les commandes pour reproduire le fichier. T1 n'utilise aucune information postérieure au 30 septembre 2026 pour les clients du test : les versions qui utilisaient les sessions SmartCare de novembre et décembre ont été retirées à la suite de la règle publiée le 14/12 à 10:01.

## Installer et démarrer

```bash
cd app-v3
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt   # une fois
export PYTHON=$PWD/.venv/bin/python CXP_S3_ROOT=s3://<bucket>/Data   # bucket des organisateurs, accès réservé
(cd web && npm ci && npm run build)      # une fois, ou après un changement de l'interface (Node 22 ou plus)
./build/run_all.sh                       # reconstruit toutes les tables depuis S3, environ 4 minutes
./start.sh                               # API + application web, 127.0.0.1:8000
```

Python 3.12 (3.10 minimum) : le `python3` d’Amazon Linux 2023 est en 3.9. Les versions de `requirements.txt` sont figées : pandas 3 fait échouer la construction.

Voir l'application depuis un portable, par tunnel SSH (aucun port n'est ouvert sur Internet) :

```bash
ssh -N -L 8000:127.0.0.1:8000 <votre-instance>     # puis http://localhost:8000
```

Autres commandes :

| Commande | Effet |
| --- | --- |
| `./scripts/restart.sh` | redémarre le service en arrière-plan |
| `./build/refresh_models.sh` | après un changement de `config/models.json` : recalcule les tables clients et redémarre (environ 1 min 30) |
| `./start.sh mock` | même application sur des données **fictives** (`python build/mock.py`), badge « Données fictives » permanent |
| `python scripts/check_api.py` | contrôle toutes les routes : codes HTTP, temps, tailles, aucune valeur |
| `python scripts/test_agent.py` | 20 questions à l'assistant, pièges compris |

`config/models.json` est le seul endroit où changer les fichiers T1, T2, T3, les poids du score QoE et les scores publics affichés. La construction s'arrête si les poids ne redonnent pas exactement le fichier T3.

## Les pages

| Menu | Pages |
| --- | --- |
| Carte | **Carte** : relief Three.js, du pays au client, sans aucun service externe. **Carte 3D** : MapLibre et deck.gl, fond et bâtiments OpenFreeMap |
| Pilotage | **Aperçus** : constats du mois calculés par des règles écrites sous chaque carte. **Vue exécutive** : scores, tendance avec erreur mesurée au test, plan d'action à valider |
| Analyse | **Risque** : clients au-dessus d'un seuil de probabilité. **Diagnostic** : signal client croisé avec le score du site, une règle et non une preuve de cause. **Segments** |
| Clients | **Clients** : fiche avec jauge, trois facteurs, voisins de site, sorties T1, T2, T3 ou « en attente ». **Priorités** |
| Agents | **Salle des agents** : quatre rôles d'un seul assistant, allumés par les outils réellement appelés, avec leur trace |
| Méthode | **Méthode** et **Fiche modèle** : PR-AUC, ROC-AUC, taux de base, lift, calibration, facteurs |

Fond de carte externe : coupé par défaut sur les données réelles, car les tuiles demandées révéleraient la position des sites ; `CXP_TILES=1 ./start.sh` l'active. Il est actif sur les données fictives.

## Données lues sur S3

Base : `$CXP_S3_ROOT` (bucket des organisateurs, région eu-north-1, identifiants du rôle de l'instance).

- `lot_teams/bss/bss_mobile_2026.csv`, `lot_teams/bss/bss_maxbox_2026.csv`
- `lot_teams/reclamations/reclamations_mobile_2026.csv`, `reclamations_maxbox_2026.csv`
- `lot_teams/kpi_radio/kpi_radio_{2g,3g,4g,5g}_daily.csv`
- `lot_teams/kpi_radio_hourly/kpi_{4g,5g}_hourly_2026-11.csv.gz`, `kpi_hourly_dictionnaire.csv`
- `lot_teams/incidents/incidents_2026.csv`, `incidents_sites_2026.csv`
- `lot_teams/inventaire/inventaire_sites.csv`
- `competition/t2_typology/typologies.csv`

Fichiers produits par nos modèles, hors du dépôt :

- `$CXP_DATA_ROOT/inputs/` : prédictions T1 et T2
- `submissions/` du dossier de travail T3 (`T3_DIR` dans `build/common.py`) : score T3 ; son dossier `cache/` : agrégats SmartCare par client et par jour (voix, data mobile, data Maxbox) et risque de churn de novembre, calculés depuis `lot_teams/smartcare/` et `lot_teams/smartcare_userplane/`

À partir d'une machine vide, il faut donc d'abord produire ces fichiers : `models/t3/` contient le code T3 (`t3c_daily.py` pour les agrégats SmartCare, `t3h_risk.py` pour le risque de novembre, `t3_final_check.py` et `T3_FORMULA.md` pour la formule) ; les prédictions T1 et T2 viennent des carnets de l'équipe et se déposent dans `$CXP_DATA_ROOT/inputs/` sous les noms donnés par `config/models.json`. Tout le reste est reconstruit depuis S3 par `build/run_all.sh`. Sans ces fichiers, `./start.sh mock` montre toute l'application sur des données fictives.

## Architecture

```text
S3 (CSV) -> build/*.py (DuckDB, pandas, LightGBM) -> $CXP_DATA_ROOT/real/*.parquet
                                                       |
                         api/ (FastAPI, DuckDB en mémoire) -> 127.0.0.1:8000
                           |- service.py : toutes les mesures, une seule définition
                           |- agent.py   : Amazon Nova Lite (Bedrock) + outils sur service.py
                           '- web/dist   : React, TypeScript, Three.js
```

| Étape | Script | Sortie |
| --- | --- | --- |
| 1 | `build/b01_network.py`, `b01b_hourly.py` | notes KPI par site et par jour, incidents, étiquettes horaires de novembre |
| 2 | `build/b02_sites.py` | score réseau par site, cause probable, récurrence, délégation (M1, M2) |
| 3 | `build/b03_churn.py` | risque de churn de novembre, raisons, contrôle prédit / observé (M6) |
| 4 | `build/b04_customers.py` | table client : QoE, valeur, segment, contacts, priorité, action (M3, M4, M5, M10) et rapport qualité |
| 5 | `build/b05_forecast.py` | prévisions et leur erreur (M7, M8) |
| 6 | `build/b06_meta.py` | fiches modèles, sources, qualité |

API documentée sur `/api/docs`. Filtrage et pagination côté serveur. Réponses sous 300 ms.

## Les modèles et ce qu'ils utilisent

| Modèle | Données utilisées | Performance | À savoir |
| --- | --- | --- | --- |
| **T3, score QoE** : formule fixe, sans apprentissage | état de la ligne en octobre (BSS) ; appels du 12/11 au 30/11 et sessions data du 22/11 au 30/11 ; trafic Maxbox du 01/12 au 08/12 ; contacts d'octobre et de novembre | public : Pearson 0,6818, Spearman 0,6778 | Il utilise le mois à expliquer, et même décembre pour la Maxbox : il **explique** le churn de novembre plus qu'il ne l'annonce. Plusieurs poids ont été choisis sur le classement public, donc le score privé sera sans doute plus bas. Il mesure la continuité de service, pas la qualité radio. |
| **T1, churn d'octobre** : modèle soumis, clients du test T1 seulement | historique BSS jusqu'en septembre 2026, contacts et réseau jusqu'en septembre, réponses d'octobre des clients d'entraînement | PR-AUC public 0,5663, validation 0,532 | **Aucune donnée postérieure au 30 septembre** pour les clients notés. Moyenne d'un modèle LightGBM et de trois réseaux de neurones sur la suite mensuelle BSS. |
| **T2, typologie des contacts** : contacts sans motif dans le CRM | BSS, réseau, historique du client, et **autres contacts enregistrés à la même seconde que le contact à classer** | F1 pondéré public 0,4056 | Ces contacts jumeaux aident beaucoup ; en production ils ne seraient connus qu'après coup. Les motifs prédits sont signalés « prédit par T2 ». |
| **Churn de novembre** : LightGBM par ligne de produit, **différent du modèle T1** | uniquement BSS et contacts des mois **antérieurs** au mois prédit | appris avril-août, testé septembre vers octobre. Mobile : AUC 0,909, PR-AUC 0,638. Maxbox : AUC 0,772, PR-AUC 0,152 | C'est la vraie prévision de l'application, avec ses raisons variable par variable. |
| **Site sous 90 la semaine suivante** : LightGBM, site et semaine | score réseau des 12 semaines précédentes, incidents, équipement | 8 dernières semaines : AUC 0,993, Brier 0,0153 contre 0,0222 en reconduisant l'état de la semaine | L'état d'un site est très stable d'une semaine à l'autre : une grande part de l'AUC vient de là. |
| **Score réseau à 4 semaines, contacts, réitération** | séries passées | erreurs mesurées et affichées dans l'application | Pour le score réseau et les contacts, aucune méthode testée ne bat la dernière valeur reconduite : c'est donc elle qui est affichée, et l'écran le dit. |
| **Motif du prochain contact** : règle, pas un modèle | motifs passés du client, sinon motif le plus fréquent de son segment | mesurée et affichée dans l'application | |

## Choix affichés dans l'interface

- **Hors service en octobre** : le fichier T3 donne 100 à ces clients, car ils ne peuvent plus partir. L'application les affiche « hors service, non évalué » et les retire des moyennes.
- **Signal d'alerte plutôt que « sous 65 »** : un client en service sans problème repéré garde 60 (mobile) ou 70 (Maxbox). Le seuil de 65 du cahier des charges, donné à titre indicatif, colorerait tous les mobiles et presque aucune Maxbox. La carte montre la part de clients sous le niveau sans signal de leur ligne, avec des repères à 5, 10 et 20 %.
- **Score réseau** : KPI journaliers classés bon, dégradé, mauvais selon le dictionnaire, puis pondérés par famille. Seuil de surveillance : 90.
- **Priorité client** : P = 100 × (0,40 gravité + 0,35 rang de churn + 0,25 rang de valeur). **Priorité site** : P = N × G × (1 + Rec).
- **Non évalué** : moins de 10 clients, usage non observé ou mesure absente. Jamais de valeur de remplacement.

## Assistant IA

Amazon Nova Lite (`amazon.nova-lite-v1:0`, Bedrock, eu-north-1, dans notre compte), avec appel d'outils sur les mêmes fonctions que l'interface. Le code vérifie que chaque nombre de la réponse existe dans un résultat d'outil ; sinon il relance une fois, puis retire la phrase. Les questions sur une identité ou un montant en dinars sont refusées avant tout appel au modèle. Les actions (filtrer, ouvrir, exporter, créer) attendent une confirmation. Limite : le contrôle porte sur la présence du nombre, pas sur le sens de la phrase.

## Limites

- Les données SmartCare couvrent peu de jours et certains sont absents ou partiels.
- Le streaming vidéo n'est pas évalué : l'attente initiale n'est presque jamais renseignée et le compteur de blocage est nul.
- Le délai de service 5G est écarté : son unité dans le fichier ne correspond pas au seuil du dictionnaire.
- Les montants sont masqués : la valeur est un rang. Pour la Maxbox, sans facturation, elle repose sur le volume data.
- La simulation curative porte sur le score réseau, pas sur le churn.
- Les associations affichées ne prouvent pas une cause.

## Crédits

Limites administratives : geoBoundaries gbOpen (OpenStreetMap, licence ODbL). Noms français des délégations : HDX COD-AB Tunisie, Institut National de la Statistique (CC BY-IGO). Police Archivo (SIL OFL). Icônes Lucide (ISC). Three.js, React, FastAPI, DuckDB, LightGBM. Fond de carte : OpenFreeMap, données © OpenStreetMap ; MapLibre GL et deck.gl. À l'exécution, deux services au plus sont appelés : Amazon Bedrock dans notre compte, et OpenFreeMap. Le fond de carte de la page Carte 3D vient d'OpenFreeMap : seules les coordonnées de la zone affichée sont demandées, aucune donnée client.
