"""
basket_put_engine.py
====================
Moteur pur d'optimisation de paniers équipondérés d'actions "au sens du put".

Objectif métier : classer des paniers équipondérés par la valeur indicative du put
5 ans strike 60% sur le panier, construite à partir des primes de put individuelles
des actions (données de marché, contenant vol, dividendes et repo implicites) et de
la structure de corrélation historique des rendements quotidiens. Un panier au put
indicatif élevé est un panier dont la protection baissière cédée est chère, donc un
panier qui permet de vendre un coupon plus élevé sur un produit structuré (Phoenix).

Modèle mathématique
-------------------
Pour un panier équipondéré de N actions (w_i = 1/N), avec put_i la prime de put
5Y 60% de l'action i (en % du nominal) et rho_ij la corrélation historique des
rendements quotidiens des actions i et j :

    Score(panier) = sqrt( w' * Omega * w )
                  = 1/N * sqrt( sum_i put_i^2 + 2 * sum_{i<j} rho_ij * put_i * put_j )

Propriétés :
- borne haute exacte (sous-additivité du payoff) : Score <= (1/N) * sum_i put_i,
  atteinte quand toutes les corrélations valent 1 ;
- le taux de diversification = Score / borne_haute <= 1 mesure l'écart à la borne ;
- la formule est la structure de variance d'un portefeuille (w'Σw) appliquée aux
  primes : elle capte la concentration du risque, pas seulement le niveau des primes.

La matrice de corrélation est estimée sur la plus grande fenêtre commune aux actifs
du pool (bornée à max_years, défaut 5 ans), sur les jours où TOUS les actifs cotent
(jours communs complets) — elle est alors semi-définie positive (PSD) par
construction. Un contrôle PSD reste effectué ; si la matrice n'est pas PSD (cas
pathologiques d'estimations par paires), la réparation de Higham (alternating
projections avec correction de Dykstra) trouve la matrice de corrélation PSD la
plus proche.

Optimisation : énumération exhaustive de tous les C(P, N) paniers du pool (batchs
vectorisés numpy), classement par score décroissant, top-K. Au-delà d'un seuil de
combinatoire, repli sur une heuristique gloutonne multi-départs améliorée par
échanges locaux (swap 1-1).

Aucun code Streamlit n'est présent dans ce module.
"""

import heapq
import itertools
import math

import numpy as np
import pandas as pd

# Au-delà de ce nombre de combinaisons, l'énumération exhaustive est remplacée
# par l'heuristique gloutonne + échanges locaux (cas de très gros pools).
MAX_EXHAUSTIVE_COMBINATIONS = 50_000_000
ENUM_BATCH_SIZE = 200_000
GREEDY_N_STARTS = 24
GREEDY_MAX_SWAPS = 200


class BasketPutOptimizer:
    """Constitue des pools d'actions éligibles, estime la matrice de corrélation du pool
    et classe tous les paniers équipondérés de N actions par prime de put panier indicative.
    """

    def __init__(self, assets_df: pd.DataFrame, prices_pivot: pd.DataFrame):
        self.assets_df = assets_df if assets_df is not None else pd.DataFrame()
        self.prices_pivot = prices_pivot if prices_pivot is not None else pd.DataFrame()
        self._primes: dict = {}
        if (
            not self.assets_df.empty
            and 'asset_id' in self.assets_df.columns
            and 'put_price_5y_60' in self.assets_df.columns
        ):
            sub = self.assets_df[['asset_id', 'put_price_5y_60']].dropna(subset=['put_price_5y_60'])
            self._primes = {
                int(aid): float(pv)
                for aid, pv in zip(sub['asset_id'], sub['put_price_5y_60'])
                if pd.notna(pv)
            }

    # ==========================================================================
    # 1. CONSTITUTION DU POOL
    # ==========================================================================

    def get_eligible_actions(self, base_df: pd.DataFrame = None) -> pd.DataFrame:
        """Actions de l'univers (type Action) disposant d'une prime de put 5Y 60%.

        La prime retenue est la dernière disponible en base (délivrée par
        UniverseRepository.fetch_assets_from_db), sans filtre d'ancienneté :
        seules les actions sans aucune prime sont exclues.
        """
        df = base_df if base_df is not None else self.assets_df
        if df is None or df.empty:
            return pd.DataFrame()
        out = df[df['asset_type'].astype(str).str.strip().str.lower().str.contains('action', na=False)].copy()
        out = out[out['asset_id'].map(self._primes).notna()]
        return out

    def build_pool_from_filters(self, repo, base_df: pd.DataFrame = None,
                                search_query: str = "", sel_sectors=None,
                                sel_countries=None, sel_currencies=None) -> pd.DataFrame:
        """Pool via les filtres d'univers (réutilise UniverseRepository.filter_universe),
        restreint aux actions disposant d'une prime de put."""
        df = repo.filter_universe(
            search_query=search_query,
            sel_sectors=sel_sectors,
            sel_countries=sel_countries,
            sel_currencies=sel_currencies,
            filter_only_priced=False,
            base_df=base_df
        )
        return self.get_eligible_actions(df)

    def build_pool_from_selection(self, asset_ids: list) -> tuple:
        """Pool manuel : uniquement les actions choisies.

        Retourne (pool_df, excluded_ids) où excluded_ids liste les actions
        choisies mais sans prime de put (ignorées, à signaler dans l'UI).
        """
        ids = [int(a) for a in asset_ids]
        base = self.assets_df[self.assets_df['asset_id'].isin(ids)]
        has_prime = base['asset_id'].map(self._primes).notna()
        excluded = base.loc[~has_prime, 'asset_id'].tolist()
        pool = self.get_eligible_actions(base)
        return pool, excluded

    # ==========================================================================
    # 2. MATRICE DE CORRÉLATION (fenêtre commune, contrôle PSD, réparation Higham)
    # ==========================================================================

    def compute_correlation_matrix(self, asset_ids: list, max_years: float = 5.0) -> tuple:
        """Matrice de corrélation des rendements quotidiens sur la plus grande fenêtre
        commune aux actifs du pool (bornée à max_years années), calculée sur les jours
        où tous les actifs cotent.

        Retourne (corr_df, info) :
        - corr_df : matrice de corrélation (index/colonnes = asset_id), PSD ;
        - info : dict(start, end, n_days, n_returns, short_history, psd_repaired)
          avec short_history=True si la fenêtre commune fait moins d'un an
          (~252 séances) de jours.
        """
        ids = [int(a) for a in asset_ids]
        if len(ids) < 2:
            raise ValueError("Au moins deux actions sont nécessaires pour calculer des corrélations.")
        if self.prices_pivot is None or self.prices_pivot.empty:
            raise ValueError("Aucune donnée de cours disponible.")

        sub = self.prices_pivot[ids].dropna()
        if len(sub) < 3:
            raise ValueError("Historique commun insuffisant : les actions sélectionnées n'ont "
                             "presque aucun jour de cotation en commun.")

        end = sub.index.max()
        start_cutoff = end - pd.Timedelta(days=365.25 * float(max_years))
        sub = sub[sub.index >= start_cutoff]
        if len(sub) < 3:
            raise ValueError("Historique commun insuffisant après limitation de la fenêtre.")

        rets = sub.pct_change(fill_method=None).dropna()
        corr = rets.corr()

        repaired = False
        C = corr.values
        if not self._is_psd(C):
            C = self._nearest_correlation(C)
            corr = pd.DataFrame(C, index=corr.index, columns=corr.columns)
            repaired = True

        info = {
            'start': sub.index.min(),
            'end': end,
            'n_days': int(len(sub)),
            'n_returns': int(len(rets)),
            'short_history': bool(len(sub) < 252),
            'psd_repaired': repaired,
        }
        return corr, info

    @staticmethod
    def _is_psd(C: np.ndarray, tol: float = 1e-10) -> bool:
        """Vrai si la matrice symétrique est semi-définie positive (tolérance numérique).
        Une matrice de corrélation valide doit satisfaire w'Ωw >= 0 pour tout w :
        sinon le score sqrt(w'Ωw) n'existerait pas pour certains paniers."""
        if C is None or C.size == 0:
            return True
        sym = 0.5 * (np.asarray(C, dtype=float) + np.asarray(C, dtype=float).T)
        return bool(np.linalg.eigvalsh(sym).min() >= -tol)

    @staticmethod
    def _nearest_correlation(C: np.ndarray, max_iter: int = 100, tol: float = 1e-9) -> np.ndarray:
        """Réparation de Higham (2002) : la matrice de corrélation PSD la plus proche
        au sens de la norme de Frobenius, par projections alternées avec correction
        de Dykstra :
        1. projeter sur l'ensemble des matrices PSD (clip des valeurs propres < 0) ;
        2. projeter sur l'ensemble à diagonale unitaire (diagonale remise à 1) ;
        3. itérer jusqu'à convergence.
        """
        A = np.asarray(C, dtype=float).copy()
        A = 0.5 * (A + A.T)
        np.fill_diagonal(A, 1.0)

        Y = A.copy()
        dS = np.zeros_like(Y)
        for _ in range(max_iter):
            R = Y - dS
            vals, vecs = np.linalg.eigh(R)
            Xp = (vecs * np.clip(vals, 0.0, None)) @ vecs.T
            dS = Xp - R
            Y_new = Xp.copy()
            np.fill_diagonal(Y_new, 1.0)
            if np.max(np.abs(Y_new - Y)) < tol:
                Y = Y_new
                break
            Y = Y_new

        # Passe finale de sécurité : eig-clip puis normalisation de la diagonale par
        # congruence (Y = D^-1/2 X D^-1/2) — la congruence préserve la PSD et force
        # diag = 1 exactement ; par Cauchy-Schwarz les entrées restent dans [-1, 1].
        Y = 0.5 * (Y + Y.T)
        vals, vecs = np.linalg.eigh(Y)
        X = (vecs * np.clip(vals, 0.0, None)) @ vecs.T
        d = np.sqrt(np.maximum(np.diag(X), 1e-12))
        Y = X / np.outer(d, d)
        np.fill_diagonal(Y, 1.0)
        Y = np.clip(Y, -1.0, 1.0)
        np.fill_diagonal(Y, 1.0)
        return Y

    # ==========================================================================
    # 3. SCORE D'UN PANIER
    # ==========================================================================

    @staticmethod
    def basket_put_score(primes: list, corr: pd.DataFrame, asset_ids: list) -> float:
        """Formule développée (non matricielle) :

            Score = 1/N * sqrt( sum_i put_i^2 + 2 * sum_{i<j} rho_ij * put_i * put_j )
        """
        p = np.asarray([float(x) for x in primes])
        n = len(p)
        if n == 0:
            return float('nan')
        C = corr.loc[asset_ids, asset_ids].values
        val = float((p ** 2).sum())
        for i in range(n):
            for j in range(i + 1, n):
                val += 2.0 * C[i, j] * p[i] * p[j]
        return float(np.sqrt(val)) / n

    @staticmethod
    def count_baskets(pool_size: int, n_assets: int) -> int:
        """Nombre de paniers équipondérés distincts : C(pool_size, n_assets)."""
        if n_assets > pool_size:
            return 0
        return int(math.comb(int(pool_size), int(n_assets)))

    # ==========================================================================
    # 4. OPTIMISATION : énumération exhaustive (+ repli glouton)
    # ==========================================================================

    def enumerate_baskets(self, pool_ids: list, corr: pd.DataFrame,
                          n_assets: int, top_k: int = 10,
                          progress_callback=None) -> tuple:
        """Classe TOUS les paniers de n_assets pris dans pool_ids par score décroissant
        et retourne les top_k.

        Retourne (results_df, method) avec method in {'exhaustif', 'glouton'}.
        results_df : une ligne par panier — rang, score_put_panier (%),
        borne_haute_somme_primes (%), taux_diversification, corr_moyenne_panier,
        n_actifs, composantes (string lisible), asset_ids (list), primes (list).
        """
        ids = [int(a) for a in pool_ids]
        pool_size = len(ids)
        k = int(n_assets)
        if pool_size < 2:
            raise ValueError("Le pool doit contenir au moins deux actions.")
        if k < 2 or k > pool_size:
            raise ValueError(f"La taille du panier ({k}) doit être comprise entre 2 et la taille du pool ({pool_size}).")

        primes = np.array([self._primes[i] for i in ids], dtype=float)
        C = corr.loc[ids, ids].values.astype(float)
        M = C * np.outer(primes, primes)  # Omega_ij = rho_ij * put_i * put_j

        total = self.count_baskets(pool_size, k)
        if total <= MAX_EXHAUSTIVE_COMBINATIONS:
            top = self._enumerate_exhaustive(M, primes, pool_size, k, top_k, progress_callback)
            method = 'exhaustif'
        else:
            top = self._greedy_swap(M, primes, pool_size, k, top_k)
            method = 'glouton'

        top = sorted(top, key=lambda x: x[0], reverse=True)[:top_k]

        rows = []
        for rank, (score, combo) in enumerate(top, start=1):
            chosen_ids = [ids[i] for i in combo]
            chosen_primes = [self._primes[i] for i in chosen_ids]
            borne = float(np.mean(chosen_primes))
            sub = corr.loc[chosen_ids, chosen_ids].values
            iu = np.triu_indices(len(chosen_ids), k=1)
            corr_moy = float(sub[iu].mean()) if iu[0].size > 0 else float('nan')
            composantes = " + ".join(
                f"{self._display_for(aid)} ({self._primes[aid]:.2f}%)" for aid in chosen_ids
            )
            rows.append({
                'rang': rank,
                'score_put_panier': float(score),
                'borne_haute_somme_primes': borne,
                'taux_diversification': float(score) / borne if borne > 0 else float('nan'),
                'corr_moyenne_panier': corr_moy,
                'n_actifs': len(chosen_ids),
                'composantes': composantes,
                'asset_ids': chosen_ids,
                'primes': chosen_primes,
            })
        results = pd.DataFrame(rows)
        return results, method

    def _display_for(self, asset_id) -> str:
        """Nom d'affichage (display_name) d'un actif du référentiel, ticker en secours."""
        if self.assets_df is not None and not self.assets_df.empty:
            row = self.assets_df[self.assets_df['asset_id'] == asset_id]
            if not row.empty:
                if 'display_name' in row.columns and pd.notna(row.iloc[0].get('display_name')):
                    return str(row.iloc[0]['display_name'])
                nm = row.iloc[0].get('name')
                if pd.notna(nm):
                    return str(nm)
        return str(asset_id)

    def _score_batch(self, M: np.ndarray, primes: np.ndarray, combos: np.ndarray) -> np.ndarray:
        """Scores vectorisés d'un batch de combinaisons (shape (B, K))."""
        B, K = combos.shape
        diag = (primes[combos] ** 2).sum(axis=1)
        cross = np.zeros(B)
        for a in range(K):
            for b in range(a + 1, K):
                cross += M[combos[:, a], combos[:, b]]
        return np.sqrt(diag + 2.0 * cross) / K

    def _enumerate_exhaustive(self, M, primes, pool_size, k, top_k, progress_callback=None):
        """Énumère toutes les combinaisons par batchs et garde le top-K global.
        Le top-K global est inclus dans l'union des top-K de chaque batch."""
        top = []
        combo_iter = itertools.combinations(range(pool_size), k)
        n_batches = max(1, self.count_baskets(pool_size, k) // ENUM_BATCH_SIZE + 1)
        batch_idx = 0
        while True:
            batch = list(itertools.islice(combo_iter, ENUM_BATCH_SIZE))
            if not batch:
                break
            combos = np.array(batch, dtype=int)
            scores = self._score_batch(M, primes, combos)
            order = np.argsort(-scores)[:top_k]
            for idx in order:
                top.append((float(scores[idx]), tuple(int(x) for x in combos[idx])))
            if len(top) > 8 * top_k:
                top = heapq.nlargest(4 * top_k, top, key=lambda x: x[0])
            batch_idx += 1
            if progress_callback is not None:
                progress_callback(min(1.0, batch_idx / n_batches))
        return top

    def _score_one(self, M, primes, combo) -> float:
        arr = np.asarray([combo], dtype=int)
        return float(self._score_batch(M, primes, arr)[0])

    def _greedy_swap(self, M, primes, pool_size, k, top_k):
        """Repli pour très gros pools : glouton multi-départs (démarrages aléatoires
        seedés + départ depuis la plus grosse prime), chacun amélioré par échanges
        locaux 1-1 jusqu'à stabilité."""
        rng = np.random.default_rng(42)
        candidates = {}

        starts = [int(np.argmax(primes))]
        for _ in range(GREEDY_N_STARTS - 1):
            starts.append(int(rng.integers(0, pool_size)))

        for start in starts:
            current = [start]
            remaining = set(range(pool_size)) - {start}
            while len(current) < k:
                best_add, best_score = None, -np.inf
                for cand in remaining:
                    trial = tuple(sorted(current + [cand]))
                    s = self._score_one(M, primes, np.array(trial, dtype=int))
                    if s > best_score:
                        best_add, best_score = cand, s
                current.append(best_add)
                remaining.discard(best_add)

            improved = True
            n_swaps = 0
            while improved and n_swaps < GREEDY_MAX_SWAPS:
                improved = False
                base_score = self._score_one(M, primes, np.array(sorted(current), dtype=int))
                for pos in range(len(current)):
                    for cand in range(pool_size):
                        if cand in current:
                            continue
                        trial = sorted(current[:pos] + current[pos + 1:] + [cand])
                        s = self._score_one(M, primes, np.array(trial, dtype=int))
                        if s > base_score + 1e-12:
                            current = trial
                            base_score = s
                            improved = True
                            n_swaps += 1
                            break
                    if improved:
                        break
            key = tuple(sorted(current))
            candidates[key] = self._score_one(M, primes, np.array(key, dtype=int))

        top = [(s, combo) for combo, s in candidates.items()]
        return top
