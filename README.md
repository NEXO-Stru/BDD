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
