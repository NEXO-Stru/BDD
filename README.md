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

Les calculs financiers sont principalement implémentés dans `financial_core.py`, `monte_carlo_engine.py`, `backtest_engine.py` et `basket_put_engine.py`. Sauf mention contraire, les pourcentages sont stockés en points de pourcentage, les rendements quotidiens sont simples, les dates sont alignées sur les séances disponibles et les simulations utilisent 252 pas calendaires annuels.

### Notations communes

| Symbole | Signification |
| --- | --- |
| $P_t$ | Dernier cours disponible à la date $t$, strictement positif |
| $r_t$ | Rendement simple entre deux observations consécutives |
| $\sigma_{\text{jour}}$ | Écart-type estimé des rendements quotidiens |
| $\sigma_a$ | Volatilité historique annualisée |
| $S_0$ | Niveau initial du sous-jacent |
| $N_{\text{scénarios}}$ | Nombre de trajectoires Monte Carlo |
| $\Delta t$ | Pas journalier, égal à $1/252$ |
| $Z_t$ | Tirage gaussien standard indépendant |
| $q$ | Rendement de dividende ou rendement du dividende estimé |
| $r_f$ | Taux sans risque |
| $r_d$ | Taux d'actualisation des flux |

On note $\mathbf{1}_{\{A\}}$ l'indicatrice qui vaut 1 si la condition $A$ est vraie, et 0 sinon.

Les rendements simples sont calculés sans modification des écarts :

```math
r_t=\frac{P_t-P_{t-1}}{P_{t-1}}=\frac{P_t}{P_{t-1}}-1
```

### Analyse des cours, performances et risque

Pour une date de référence $t_0$, la performance simple sur la période est :

```math
\text{Perf}(t_0,t)=
\left(\frac{P_t}{P_{t_0}}-1\right)\times 100
```

L’application calcule les performances sur 1 semaine, 1 mois, 3 mois, YTD, 1 an et 2 ans. Pour YTD, $t_0$ est le dernier jour disponible du 31 décembre précédent. La performance annualisée sur $H$ années est :

```math
\text{CAGR}=
\left[
\left(\frac{P_t}{P_0}\right)^{1/H}-1
\right]\times 100
```

Dans `series_perf_ann`, $H=D/365$ pour une fenêtre de $D$ jours ; sur les fonctions de détail actifs, $H=D/365.25$. Pour une période inférieure ou égale à un an, certaines fonctions retournent directement la performance totale lorsque $H\leq 1$.

La volatilité annualisée utilise l’échantillon des rendements quotidiens, avec $\bar r$ sa moyenne arithmétique :

```math
\sigma_{\text{jour}}=
\sqrt{\frac{1}{m-1}\sum_{t=1}^{m}(r_t-\bar r)^2}
\qquad
\sigma_a=\sigma_{\text{jour}}\sqrt{252}\times 100
```

Une volatilité glissante utilise une fenêtre mobile de 252 rendements et exige 252 observations dans la fenêtre. La volatilité 3 mois et 1 an est calculée sur les rendements disponibles après les dates de coupure respectives.

Le maximum drawdown sur une série $P_t$ est :

```math
MDD_t=\frac{P_t}{\max_{u\leq t}P_u}-1
\qquad
\text{Max Drawdown}
=\min_t MDD_t\times 100
```

Le drawdown sur 52 semaines utilise seulement la sous-série des 365 derniers jours. Les moyennes mobiles simples sont :

```math
SMA_k(t)=\frac{1}{k}\sum_{j=0}^{k-1}P_{t-j}
```

avec minimum 5 observations pour la MM50 et 20 observations pour la MM200 dans le screener. L’écart au cours est :

```math
\text{Écart}_{SMA_k}
=\left(\frac{P_t}{SMA_k(t)}-1\right)\times 100
```

Un signal de croisement MM50 exige que $P_t > SMA_{50}(t)$, que l’actif était sous la MM50 à la séance précédente, que 50 observations minimum soient disponibles et que le croisement reste actif à la date courante.

### Bêta, corrélation et ratios

Pour un actif $A$ et un benchmark $B$, les séries sont alignées sur leurs dates communes puis les rendements sont recalculés :

```math
\beta_{A/B}=
\frac{\mathrm{Cov}(r_A,r_B)}
{\mathrm{Var}(r_B)}
```

La corrélation de Pearson vaut :

```math
\rho_{A,B}
=
\frac{
\sum_t (r_{A,t}-\bar r_A)(r_{B,t}-\bar r_B)
}{
\sqrt{
\left[\sum_t (r_{A,t}-\bar r_A)^2\right]
\left[\sum_t (r_{B,t}-\bar r_B)^2\right]
}
}
\times 100
```

Le calcul historique affiche $\rho$ en pourcentage. La version par panache utilise les fenêtres communes du panier et du benchmark.

Le ratio Sharpe simplifié implémenté par l’application est :

```math
\text{Sharpe}_{\text{simplifié}}=
\frac{\text{CAGR ou performance sur la période}}
{\sigma_a}
```

La numération reste cohérente en pourcentage : le ratio est un indicateur adimensionnel sans taux sans risque déduit.

Les paniers comparatifs sont normalisés à une base commune :

```math
B_t=\frac{1}{N}\sum_{i=1}^{N}
\left(\frac{P_{i,t}}{P_{i,t_0}}\times 100\right)
```

avec $t_0$ égal à la première date commune au périmètre sélectionné.

### Score NEXO des indices à décrément

Pour un décrément en pourcentage $d\%$, le décrément annuel est $d/100$. Pour un décrément exprimé en points $D$, le rendement effectif au spot courant vaut :

```math
d_{\text{eff}}=\frac{D}{P_t}
\qquad
d_{\text{eff},\%}=d_{\text{eff}}\times 100
```

Le score volatilité est calibré par seuils puis par exponentielle :

```math
s_v =
1\mathbf{1}_{\{v\leq15\}}
+5\mathbf{1}_{\{v\geq40\}}
+\mathrm{clamp}_{[1,5]}\left(7.944-11.624e^{-0.0343v}\right)\mathbf{1}_{\{15 < v < 40\}}
```

Le score rendement du décrément $y$ est :

```math
s_y =
1\mathbf{1}_{\{y\leq4\}}
+5\mathbf{1}_{\{y\geq6.90\}}
+\mathrm{clamp}_{[1,5]}\left(0.448+0.0296e^{0.73y}\right)\mathbf{1}_{\{4 < y < 6.90\}}
```

Le score d’écart entre rendement du dividende $q$ et décrément $d_{\text{eff}}$ est calculé sur $x=(q-d_{\text{eff}})\times100$ :

```math
s_x =
1\mathbf{1}_{\{x\geq1\}}
+5\mathbf{1}_{\{x\leq-4.5\}}
+\mathrm{clamp}_{[1,5]}\left(-0.256+1.632e^{-0.26x}\right)\mathbf{1}_{\{-4.5 < x < 1\}}
```

Les classes d’affichage utilisent $s\leq1.8$, $1.8 < s\leq2.6$, $2.6 < s\leq3.4$, $3.4 < s\leq4.2$ et $s > 4.2$, respectivement vert, vert clair, jaune, orange et rouge.

### Optimisation du panier par primes de put

Les actions éligibles disposent d’une prime de put 5 ans à 60 % exprimée en pourcentage. Pour un panier équipondéré de $N$ actions, soit $p_i$ les primes et $\Omega_{ij}=\rho_{ij}p_ip_j$, le score indicatif est :

```math
\boxed{
S(\mathcal B)=
\frac{1}{N}
\sqrt{
\sum_{i\in\mathcal B}p_i^2+
2\sum_{i < j,\;i,j\in\mathcal B}
\rho_{ij}p_ip_j
}
=
\frac{\sqrt{\mathbf{1}^\top\Omega_{\mathcal B}\mathbf{1}}}{N}
}
```

La borne haute utilisée pour le taux de diversification est :

```math
\bar p_{\mathcal B}=\frac{1}{N}\sum_{i\in\mathcal B}p_i
\qquad
\text{TauxDiversification}
=\frac{S(\mathcal B)}{\bar p_{\mathcal B}}
```

La corrélation moyenne du panier est calculée sur les éléments hors diagonale :

```math
\bar\rho=
\frac{2}{N(N-1)}
\sum_{i < j}\rho_{ij}
```

La fenêtre de corrélation est la plus grande fenêtre commune aux actifs, limitée à cinq années. Les rendements utilisés sont les rendements quotidiens sur les seules dates où tous les actifs cotent. Le nombre est considéré court si moins de 252 jours communs sont disponibles.

Si la matrice empirique n’est pas semi-définie positive, l’application applique une réparation de corrélation de Higham. À chaque itération :

```math
R_k=Y_k-\Delta S_k,\qquad
X_k=\arg\min_{X\succeq0}\|X-R_k\|_F
```

$X_k$ est obtenu par décomposition spectrale et clipping des valeurs propres négatives :

```math
X_k=V\mathrm{diag}(\max(\lambda_i,0))V^\top
```

Puis $Y_{k+1}$ est projetée sur les matrices à diagonale unité. Une projection finale de congruence normalise aussi la diagonale :

```math
Y_{\text{final}}
=D^{-1/2}XD^{-1/2},
\qquad D=\mathrm{diag}(X)
```

L’algorithme est exécuté sur 100 itérations maximum avec une tolérance $10^{-9}$. Les paniers sont recherchés par combinaison exhaustive lorsque $C(n,k)$ ne dépasse pas le seuil défini par `MAX_EXHAUSTIVE_COMBINATIONS`; sinon, une heuristique multi-départs, avec démarrage sur la plus grosse prime puis échanges locaux 1 contre 1, est utilisée. Le repli est initialisé avec la graine NumPy `42`.

### Simulation géométrique de marché

Les scénarios sont divisés en régimes, chacun portant une dérive Price Return $r_{\text{perf},j}$, une durée $H_j$, une volatilité $\sigma_j$ et éventuellement un rendement dividende $q_j$.

Dans les stress tests historiques dynamiques, les trajectoires sont calculées en discrétisation quotidienne :

```math
S_{t+\Delta t}^{PR}
=S_t^{PR}
\exp\left[
\left(r_{\text{perf},t}-\frac{\sigma_t^2}{2}\right)\Delta t
+
\sigma_t\sqrt{\Delta t}\,Z_t
\right]
```

et pour un indice Total Return :

```math
S_{t+\Delta t}^{TR}
=S_t^{TR}
\exp\left[
\left(r_{\text{perf},t}+q_t-\frac{\sigma_t^2}{2}\right)\Delta t
+\sigma_t\sqrt{\Delta t}\,Z_t
\right]
```

Les trajectoires commencent toutes à $S_0$. La matrice $Z$ est régénérée par `np.random.seed` avec la graine configurable et les indices multi-actifs utilisent strictement les mêmes chocs appariés.

Pour un décrément annuel en pourcentage $d$, le niveau décrémenté vérifie :

```math
S^{Dec}_{t+\Delta t}
=S^{Dec}_t
\exp\left[
\left(r_{\text{perf},t}+q_t-d-\frac{\sigma_t^2}{2}\right)\Delta t
+\sigma_t\sqrt{\Delta t}\,Z_t
\right]
```

Pour un décrément fixe de $D$ points par an :

```math
S^{Dec}_{t+\Delta t}
=
\max\left(
0,
S^{Dec}_t
e^{(r_{\text{perf},t}+q_t-\sigma_t^2/2)\Delta t
+\sigma_t\sqrt{\Delta t}Z_t}
-D\Delta t
\right)
```

Dans le pricer risque-neutre, les trajectoires sont simulées avec un drift constant $r_f$. Selon le type d’indice :

```math
S_T^{Dec,\%}
=S_0\exp\left[
(r_f-d-\sigma^2/2)T+\sigma W_T
\right]
```

```math
S_T^{PR}
=S_0\exp\left[
(r_f-q-\sigma^2/2)T+\sigma W_T
\right]
```

```math
S_T^{TR}
=S_0\exp\left[
(r_f-\sigma^2/2)T+\sigma W_T
\right]
```

Pour un décrément en points, la mise à jour quotidienne reste :

```math
S_{t+\Delta t}
=
\max\left(
0,
S_t e^{(r_f-\sigma^2/2)\Delta t+\sigma\sqrt{\Delta t}Z_t}
-D\Delta t
\right)
```

### Barrières et produits structurés Athéna / Phoenix

Le calendrier d’observation est construit toutes les $m$ périodes, avec $m=\text{fréquence en mois}$, soit environ $252m/12$ jours. La maturité finale est toujours ajoutée.

La barrière de rappel dégressive pour l’observation $k$ est :

```math
B_k=
\max\left(
B_{\text{floor}},
B_{\text{initial}}-
k\,\Delta B
\right)
\mathbf{1}_{\{k > \text{non-call}\}}
```

Le pas $\Delta B$ est dégressif selon le profil configuré : linéaire, annuel, trimestriel ou par liste de barrières personnalisée. La trajectoire est rappelée dès :

```math
S_{t_k}\geq B_k
```

pour la première observation après la période de non-call satisfaisant cette condition.

#### Athéna

La durée effective $T_k$ est la fraction d’année jusqu’à l’observation de rappel. Pour une trajectoire rappelée à l’observation $k$ :

```math
\text{CF}^{\text{nominal}}_k=1+k\,c
```

où $c$ est le coupon périodique. Les coupons ne sont détachés qu’au rappel ; le nombre $k\,c$ représente la mémoire automatique. La durée de la trajectoire non rappelée vaut $T=T_{\text{maturité}}$.

Si le niveau final reste au-dessus de la barrière PDI :

```math
R_T=1
```

sinon :

```math
R_T=\max\left(0,\frac{S_T}{S_0}\right)
```

Le payoff actualisé est :

```math
V_0=
\exp(-r_dT)R_T
```

pour les trajectoires non rappelées, et :

```math
V_0=
(1+k\,c)\exp(-r_dT_k)
```

pour les rappels.

#### Phoenix

À chaque observation $k$, tant que la trajectoire est en vie :

```math
\text{Coupon}_k=
(c+c_{\text{mémoire}})\mathbf{1}_{\{S_{t_k}\geq B_{\text{coupon}}\}}
+c_{\text{mémoire}}\mathbf{1}_{\{S_{t_k} < B_{\text{coupon}}\}}
```

Dans la variante avec mémoire, $c_{\text{mémoire}}$ accumule les coupons d’observations précédentes sous la barrière. Dès que la barrière est franchie, tous les coupons mémorisés sont versés. Dans la variante sans mémoire, seul $c$ est versé lors d’une observation valide.

Si le produit est rappelé à cette observation, le nominal $1$ est ajouté au même flux et la trajectoire quitte le produit :

```math
\text{CF}_k=\text{Coupon}_k+1
```

À maturité, les trajectoires non rappelées valent $1$ au-dessus de la PDI et $S_T/S_0$ en dessous :

```math
R_T=
\mathbf{1}_{\{S_T\geq B_{\text{PDI}}\}}
+\max(0,S_T/S_0)\mathbf{1}_{\{S_T < B_{\text{PDI}}\}}
```

Chaque coupon est actualisé à sa propre date :

```math
V_0=
\sum_k \text{CF}_k e^{-r_dt_k}
```

### TRI / IRR des flux structurés

Pour chaque trajectoire, le TRI annualisé $r$ résout :

```math
\mathrm{NPV}(r)=-1+\sum_{k:t_k\leq T}\frac{\mathrm{CF}_k}{(1+r)^{t_k}}+\frac{R_T}{(1+r)^T}=0
```

Pour Athéna, la formule directe compose le cash flow sur la durée effective :

```math
r=
\left(\text{CF}_{\text{nominal}}\right)^{1/T}-1
```

pour les trajectoires rappelées. Pour les pertes de capital :

```math
r=
\left(R_T\right)^{1/T}-1
```

avec $r=-100\%$ lorsque $R_T=0$.

Pour Phoenix, le TRI est résolu simultanément pour toutes les trajectoires par Newton-Raphson vectorisé :

```math
r^{(n+1)}=
r^{(n)}-
\frac{N(r^{(n)})}{N'(r^{(n)})}
```

avec :

```math
N(r)=-1+
\sum_k
\mathbf{1}_{\{t_k\leq T\}}
\frac{\text{CF}_k}{(1+r)^{t_k}}
+
\frac{R_T}{(1+r)^T}
```

```math
N'(r)=-
\sum_k
\mathbf{1}_{\{t_k\leq T\}}
\frac{t_k\text{CF}_k}{(1+r)^{t_k+1}}
-
\frac{T R_T}{(1+r)^{T+1}}
```

L’initialisation est $r_0=\text{CF}_{\text{total}}^{1/T}-1$, avec clipping dans $[-99\%,150\%]$ ; 15 itérations maximum sont effectuées, avec correction et pas Newton bornés.

Les statistiques Monte Carlo du pricer comprennent :

```math
\mathbb{P}(\text{rappel})=
\frac{1}{N}\sum_{n=1}^N
\mathbf{1}_{\{\text{rappel}_n\}}
\times100
```

```math
\text{Duration}=
\frac{1}{N}\sum_{n=1}^NT_n
```

```math
FV=
\frac{1}{N}\sum_{n=1}^N V_{0,n}\times100
```

ainsi que les percentiles empiriques P10, P50, P90, la perte conditionnelle sous PDI, le nombre moyen de coupons et le taux de coupons encaissés.

### Backtest historique glissant

Pour chaque date de lancement $j$, le strike initial est :

- standard : $K_j=P_j$ ;
- lookback minimum : $K_j=\min(P_{j-d_1},\ldots,P_j)$ sur les dates du lookback ;
- lookback moyen : $K_j=\frac{1}{m}\sum P_{j-d_\ell}$.

Pour chaque sous-jacent $i$ et observation future $k$, la performance est :

```math
\Pi_{i,j,k}
=
\left(\frac{P_{i,t_{j,k}}}{K_{i,j}}-1\right)\times100
```

Selon le profil du produit :

```math
\Pi^{\text{Worst}}_{j,k}=\min_i\Pi_{i,j,k}
```

```math
\Pi^{\text{Médiane}}_{j,k}=\mathrm{median}_i\Pi_{i,j,k}
```

```math
\Pi^{\text{Panier}}_{j,k}=\frac{1}{N}\sum_i\Pi_{i,j,k}
```

Les observations sont placées aux dates boursières les plus proches des échéances calendaires trimestrielles ou mensuelles configurées.

Un rappel anticipé est déclenché lorsque :

```math
\Pi^{\text{profil}}_{j,k}
\geq
B_{\text{rappel},k}-100
```

avec dégressivité linéaire, annuelle, trimestrielle, par palier ou par profil personnalisé.

Le coupon est payé lorsque :

```math
\Pi^{\text{profil}}_{j,k}
\geq
B_{\text{coupon}}-100-\Delta_{\text{coupon}}k
```

selon les variantes garantie, mémoire ou non-mémoire. Dans le mode mémoire, les coupons manqués s’accumulent puis sont payés lors de la prochaine observation qualifiée.

À maturité, si la barrière PDI n’est pas franchie :

```math
R_j=100+\Pi^{\text{maturité}}_j
```

entre 0 et 100 selon le niveau relatif du pire sous-jacent. Au-dessus de la PDI :

```math
R_j=
(100+c_{\text{oxygène}}\times n)
\mathbf{1}_{\{\Pi^{\text{maturité}}_j\geq B_{\text{oxygène}}-100\}}
+\max\left[
\lvert R_{\text{nominal}}(C-1)\rvert,
100+
\frac{C}{100}R_{\text{nominal}}
\min(\text{Cap}-100,\Pi^{\text{maturité}}_j),
R_{\text{nominal}}
\right]
\mathbf{1}_{\{\Pi^{\text{maturité}}_j < B_{\text{oxygène}}-100\}}
```

avec participation $C$, plafond `cap` et mécanisme d’oxygène.

Pour la distribution des lancements, l’application calcule min, max, médiane, moyenne arithmétique et écart-type échantillon des rendements. Elle calcule aussi :

```math
\text{PropSansPerte}
=
\frac{\#\{R_j\geq100\}}{\#\{R_j\neq\varnothing\}}\times100
```

```math
\text{AverageLife}
=
\frac{
\sum_k (\%\,\text{rappels}_k)\times k
}{
\sum_k (\%\,\text{rappels}_k)
}\times\text{freq}_{\text{obs}}
```

ainsi que la part des produits encore en vie à la fin de la fenêtre récente.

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
 