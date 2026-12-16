# Base de données — Nexo Capital

Application Streamlit d’analyse d’un univers d’actifs financiers alimenté par Supabase. Elle combine un référentiel d’actifs et leurs historiques de cours avec des outils de screening, d’analyse quantitative, de simulation et de génération de rapports.

## Démarrer l’application

Prérequis : Python 3.10 ou supérieur et un accès à la base Supabase.

Dans PowerShell, depuis le dossier du projet :

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run app.py
```

L’application a besoin de `SUPABASE_DB_URL` pour lire les données. Elle cherche cette valeur dans les secrets Streamlit (`.streamlit/secrets.toml` en local ou les paramètres Secrets de Streamlit Cloud), puis dans l’environnement / un fichier `.env`.

Exemple de configuration locale — ne pas versionner ce fichier ni y mettre de vrais secrets :

```dotenv
SUPABASE_DB_URL=postgresql://...
APP_PASSWORD=choisir-un-mot-de-passe
```

Ou dans `.streamlit/secrets.toml` :

```toml
SUPABASE_DB_URL = "postgresql://..."
APP_PASSWORD = "choisir-un-mot-de-passe"
```

`SUPABASE_DB_URL` est une URL de connexion PostgreSQL ; le code convertit aussi le préfixe historique `postgres://` en `postgresql://`.

## Ce que contient l’application

La navigation de `app.py` propose les écrans suivants :

| Écran | Fonction |
| --- | --- |
| Univers d’Investissement | Recherche et filtres de l’univers, indicateurs et classement des actifs. |
| Signaux | Repérage d’opportunités à partir de signaux de marché et de filtres d’univers. |
| Fiche Détaillée Actif | Analyse individuelle d’un actif, de ses cours et de ses caractéristiques. |
| Comparaison Multi-Actifs | Comparaison des performances, risques, corrélations et paniers ; export Excel / PowerPoint. |
| Stress Tests & Pricing | Scénarios Monte Carlo et pricing de produits structurés Athéna / Phoenix. |
| Backtest Historique | Backtest glissant de produits structurés sur les historiques réels. |
| Optimisateur de Basket | Classement de paniers d’actions selon une prime de put indicative et leurs corrélations. |

Les rapports Excel et PowerPoint sont généralement créés en mémoire et proposés au téléchargement dans l’interface. Les présentations NEXO utilisent les modèles `template_nexo.pptx` et `template_nexo_benchmark.pptx`.

## Méthodes mathématiques et quantitatives

Les calculs financiers sont principalement regroupés dans `financial_core.py`, `monte_carlo_engine.py`, `backtest_engine.py` et `basket_put_engine.py`.

| Domaine | Méthodes implémentées |
| --- | --- |
| Performances historiques | Performances simples sur 1 semaine, 1 mois, 3 mois, YTD, 1 an et 2 ans ; performance annualisée \( ((P_t/P_0)^{1/annees}-1) \times 100 \). |
| Volatilité et risque | Rendements quotidiens simples, volatilité annualisée \( \sigma_jour \times \sqrt{252} \times 100 \), volatilité glissante sur 252 séances, maximum drawdown sur une fenêtre ou sur l’historique complet. |
| Exposition au marché | Bêta par covariance des rendements actifs / benchmark divisée par la variance du benchmark ; corrélation de Pearson des rendements ; corrélation mesurée sur les dates communes. |
| Ratios et indicateurs | Sharpe simplifié \( performance\ annualisee / volatilite\ annualisee \), moyennes mobiles 50 et 200 séances, écart relatif au cours, croisement haussier de la MM50 et date du dernier croisement. |
| Signals sur l’univers | Rebond 3M / 1S, décote sur MM200, croisement MM50, drawdown sous -25 % sur 52 semaines, rendement dividende estimé supérieur à 5 %. |
| Basket de paires / corrélations | Normalisation base 100 à la date commune, panier équipondéré, performance, volatilité annualisée, bêta, drawdown et matrice de corrélation historique. |
| Optimisation de paniers | Prime de put panier indicatrice \( 1/N \times \sqrt{\sum_i p_i^2 + 2\sum_{i<j}\rho_{ij}p_ip_j} \), énumération exhaustive ou repli glouton, score décroissant, corrélation moyenne et contrôle PSD. |
| Matrices de corrélation | Réparation de Higham par projections alternées pour obtenir la matrice de corrélation semi-définie positive la plus proche au sens de la norme de Frobenius. |
| Monte Carlo | Génération de trajectoires normales standard, mouvements géométriques browniens avec dérive, volatilité et dividende, régimes de marché dynamiques, tirages appariés et seed reproductible. |
| Indices à décrément | Simulation continue en pourcentage du décrément, décrément fixe en points avec plancher à zéro, ainsi que variantes Price Return et Total Return. |
| Produits Athéna | Barrières de rappel programmées, période de non-call, dégressivité et barrière de protection finale. Le coupon est versé en totalité au rappel avec effet mémoire automatique. |
| Produits Phoenix | Barrières de rappel et de coupon distinctes, coupons périodiques, mémoire optionnelle des coupons, remboursement du capital à maturité et barrières PDI. |
| Flux et valorisation | Actualisation des flux à un taux choisi, TRI / IRR par trajectoire résolu exactement par Newton-Raphson vectorisé, fair value moyenne et distribution des remboursements. |
| Résultats Monte Carlo | Probabilité de rappel, duration moyenne, taux de coupons encaissés, efficacité de la mémoire, PDI, perte en capital moyenne/min/max/médiane, TRI moyen/médian/min/max/P10/P90 et quantiles du spot final. |
| Backtest historique roulant | Conversion des cours en performances depuis un strike standard, minimum ou moyen ; Worst-of, médiane ou moyenne du panier ; observations mensuelles/trimestrielles. |
| Règlements du backtest | Rappels anticipés avec barrières dégressives, coupons garantis/mémoire/sans mémoire, protection finale PDI, échéance Worst-of, oxygène, participation, cap et perte en capital proportionnelle. |
| Statistiques de backtest | Minimum, maximum, médiane et moyenne des rendements, écart-type, proportion sans perte de capital, remboursement moyen en cas de perte, average life et proportion de produits encore en vie. |

Dans les simulations, les paramètres numériques sont exprimés en pourcentage du nominal ou en niveaux selon le produit. Les trajectoires sous-jacentes sont calculées sur une base annuelle de 252 séances. Les valeurs moyennes, médianes, P10/P90 et les probabilités présentées sont des statistiques empiriques sur les trajectoires simulées ou sur les lancements historiques testés.

## Organisation du code

| Fichier | Responsabilité |
| --- | --- |
| `app.py` | Point d’entrée Streamlit : configuration de l’interface, chargement des données, navigation et principaux écrans. |
| `financial_core.py` | Accès SQL à Supabase (`UniverseRepository`), calculs d’analyse et de screening, signaux, exports Excel / PowerPoint. |
| `stress_tests.py` | Interface Streamlit des stress tests et du pricing. |
| `monte_carlo_engine.py` | Modèles de marché, indices à décrément, produits Athéna / Phoenix et moteur de simulation. |
| `backtest_view.py` | Interface du backtest. |
| `backtest_engine.py` | Calculs du backtest historique des produits structurés. |
| `basket_optimizer_view.py` | Interface de l’optimisateur de paniers. |
| `basket_put_engine.py` | Calcul et classement des paniers, corrélations et prime de put indicative. |
| `real_update.py` | Script d’import / mise à jour de données via l’API REST Supabase. |
| `stress_tests_view.py` | Autre fichier de vue de stress tests ; le menu de `app.py` importe actuellement `stress_tests.py`. Vérifier les différences avant de modifier ou supprimer l’un des deux. |
| `requirements.txt` | Dépendances Python de l’application et des scripts. |
| `packages.txt` | Dépendances système Linux utilisées notamment pour le déploiement Streamlit Cloud. |

Les calculs métiers sont principalement séparés des vues dans `financial_core.py`, `monte_carlo_engine.py`, `backtest_engine.py` et `basket_put_engine.py`. En revanche, `app.py` reste un module d’interface volumineux qui contient directement plusieurs écrans.

## Données et dépendances Supabase

L’application lit la base avec SQLAlchemy et utilise notamment les tables suivantes :

- `asset` : référentiel des actifs (identifiant, nom, ticker, type, pays, secteur, devise et caractéristiques utilisées par les écrans).
- `historical_price` : cours historiques, avec les colonnes `asset_id`, `date` et `close`.
- `option_price` : prix de put utilisés notamment pour l’optimisateur de paniers.
- `dividend` : estimations de dividendes utilisées dans certaines analyses et simulations.
- `implied_volatility` : volatilités implicites alimentées par le script de mise à jour.

Le dépôt ne contient pas de migrations ni de définition complète du schéma : les tables, colonnes, contraintes et clés d’upsert doivent donc être vérifiées dans le projet Supabase associé avant toute évolution de base.

Les données d’actifs et de cours sont mises en cache par Streamlit pendant 24 heures. Après une mise à jour de la base, il peut être nécessaire de vider le cache ou de relancer l’application pour voir les changements.

## Mettre à jour les données

`real_update.py` est un script séparé de l’application. Il écrit dans Supabase via l’API REST et exécute, dans l’ordre :

1. Ajout des nouveaux actifs trouvés dans `Univers ssjac New.xlsm` (onglet `export`) ou, à défaut, `referentiel_sj_new.csv`.
2. Upsert des cours de `cours.csv`.
3. Upsert facultatif des volatilités de `vol_impli.csv` si ce fichier existe.

Placez les fichiers attendus dans le répertoire courant avant de lancer le script :

```powershell
python real_update.py
```

Le script lit `SUPABASE_URL` et `SUPABASE_KEY` depuis l’environnement ou un fichier `.env` (il accepte aussi `ATT33429.env`). Pour les mises à jour de marché, `cours.csv` est séparé par `;`, doit contenir une colonne `Date` au format jour/mois/année et des colonnes portant les tickers Bloomberg. `vol_impli.csv` est également séparé par `;` ; ses colonnes de ticker, de volatilité, date et maturité sont détectées en partie automatiquement. Les noms de colonnes de l’export de référentiel sont traduits par le script (`Type`, `SousType`, `ISIN`, `Ticker`, `Nom`, `Pays`, `Secteur`, `Bourse`, `Devise`).

Ce script modifie les données distantes : vérifiez les fichiers d’entrée, les identifiants et le projet Supabase ciblé avant toute exécution. La variable `SSL_VERIFY` contrôle la vérification TLS du client REST ; le code la désactive par défaut (`false`). Préférez `SSL_VERIFY=true` lorsque la configuration réseau et les certificats le permettent.

## Points de vigilance pour la reprise

- **Accès par mot de passe :** `app.py` contient un mot de passe de secours codé en dur, accepté même si `APP_PASSWORD` est configuré. Le contrôle actuel ne doit pas être considéré comme une protection sûre pour un déploiement exposé ; corriger ce comportement avant toute mise en production ou partage public.
- **Identifiants :** ne pas committer `.env`, les fichiers d’export ou des secrets Streamlit. Vérifier également les droits de la clé `SUPABASE_KEY` avant d’utiliser le script d’update.
- **Mise à jour des données :** le chargement de cours et les imports dépendent de noms de tables et de clés de conflit précis. Toute modification du schéma Supabase doit être coordonnée avec `financial_core.py` et `real_update.py`.
- **Vérifications :** aucun fichier de tests automatisés dédié n’est présent dans le dépôt. Après une modification, lancer l’application et vérifier les écrans concernés avec un accès de test à Supabase.
