"""
financial_core.py
=================
Cœur financier et moteur quantitatif du projet Database.
Contient toutes les classes métiers :
- UniverseRepository : Accès base de données, référentiel des sous-jacents et séries de prix.
- ScreenerEngine : Calculs vectorisés haute performance sur l'ensemble de l'univers.
- AssetAnalytics : Analyse financière individuelle d'un sous-jacent (performances, volatilité, bêta, drawdown).
- DecrementAnalytics : Sous-classe dédiée aux indices décrément (scoring NEXO™ calibré, extraction du décrément).
- BasketAnalytics : Analyse comparative multi-actifs, panier équipondéré et corrélations croisées.
- SignalsEngine : Détection vectorisée de signaux techniques et fondamentaux sur l'univers.
- NexoPptxGenerator : Génération du slide institutionnel client One-Pager NEXO sur template natif.
- ExcelReportGenerator & PptxReportGenerator : Génération des rapports bureautiques multi-onglets.

Aucun code Streamlit n'est présent dans ce module.
"""

import os
import io
import re
import math
import itertools
import datetime
import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text
from pptx import Presentation
from pptx.util import Inches
from pptx.dml.color import RGBColor
from dotenv import load_dotenv


def resolve_db_url(secrets=None) -> str | None:
    """Résout l'URL de connexion Supabase : secrets Streamlit d'abord, puis .env / variables
    d'environnement. Normalise le schéma postgres:// en postgresql://."""
    db_url = None
    if secrets is not None:
        try:
            db_url = secrets.get("SUPABASE_DB_URL")
        except Exception:
            pass

    if not db_url:
        load_dotenv()
        db_url = os.getenv("SUPABASE_DB_URL")

    if db_url and db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql://", 1)

    return db_url


def make_display_name(assets_df: pd.DataFrame) -> pd.Series:
    """Construit la colonne display_name utilisée pour la recherche (Nom + Ticker)."""
    return assets_df['name'].fillna('Inconnu') + " (" + assets_df['ticker_bloomberg'].fillna('') + ")"


# ==============================================================================
# 1. COUCHE DONNÉES : UniverseRepository
# ==============================================================================

class UniverseRepository:
    """Gère la connexion à la base de données Supabase, le chargement, le nettoyage
    et la distribution du référentiel et de l'historique des cours.
    """

    BENCHMARK_MAPPING = {
        'FRANCE': 'CAC Index',
        'GERMANY': 'DAX Index', 'ALLEMAGNE': 'DAX Index',
        'US': 'SPX Index', 'USA': 'SPX Index', 'UNITED STATES': 'SPX Index', 'AMÉRIQUE DU NORD': 'SPX Index',
        'ÉTATS-UNIS': 'SPX Index', 'ÉTATS UNIS': 'SPX Index', 'ETATS-UNIS': 'SPX Index', 'ETATS UNIS': 'SPX Index',
        'BRITAIN': 'UKX Index', 'ROYAUME-UNI': 'UKX Index',
        'SWITZERLAND': 'SMI Index', 'SUISSE': 'SMI Index',
        'JAPAN': 'NKY Index', 'JAPON': 'NKY Index',
        'CHINE': 'SHSZ300 INDEX', 'CHINA': 'SHSZ300 INDEX',
        'HONG KONG': 'HSI Index', 'MACAU': 'HSI Index',
        'EUROPE': 'SX5E Index', 'EURO ZONE': 'SX5E Index', 'ZONE EURO': 'SX5E Index',
        'ITALY': 'SX5E Index', 'ITALIE': 'SX5E Index',
        'SPAIN': 'SX5E Index', 'ESPAGNE': 'SX5E Index',
        'PORTUGAL': 'SX5E Index', 'MALTA': 'SX5E Index',
        'BELGIQUE': 'SX5E Index', 'BELGIUM': 'SX5E Index',
        'NETHERLANDS': 'SX5E Index', 'PAYS-BAS': 'SX5E Index',
        'LUXEMBOURG': 'SX5E Index',
        'SWEDEN': 'SX5E Index', 'SUÈDE': 'SX5E Index', 'SUEDE': 'SX5E Index',
        'DENMARK': 'SX5E Index', 'DANEMARK': 'SX5E Index',
        'NORWAY': 'SX5E Index', 'NORVÈGE': 'SX5E Index', 'NORVEGE': 'SX5E Index',
        'FINLAND': 'SX5E Index', 'FINLANDE': 'SX5E Index',
        'FAROE ISLANDS': 'SX5E Index', 'ÎLES FÉROÉ': 'SX5E Index', 'ILES FEROE': 'SX5E Index',
        'AUSTRIA': 'SX5E Index', 'AUTRICHE': 'SX5E Index',
        'CZECH': 'SX5E Index', 'RÉPUBLIQUE TCHÈQUE': 'SX5E Index', 'REPUBLIQUE TCHEQUE': 'SX5E Index',
        'POLAND': 'SX5E Index', 'POLOGNE': 'SX5E Index',
        'HUNGARY': 'SX5E Index', 'HONGRIE': 'SX5E Index',
        'IRELAND': 'SX5E Index', 'IRLANDE': 'SX5E Index',
        'MONDE': 'MSCI WORLD Index', 
        'WORLD': 'MSCI WORLD Index', 
        'MONDE - MARCHÉS ÉMERGENTS': 'MSCI WORLD Index',
        'BERMUDA': 'MSCI WORLD Index', 
        'TRANSATLANTIC': 'MSCI WORLD Index', 
        'TRANSATLANTIQUE': 'MSCI WORLD Index',
        'EUROPE - US - JAPON': 'MSCI WORLD Index', 'EUROPE - ÉTATS-UNIS - JAPON': 'MSCI WORLD Index', 'EUROPE - ETATS-UNIS - JAPON': 'MSCI WORLD Index',
        'ASIE - US': 'MSCI WORLD Index', 'ASIE - ÉTATS-UNIS': 'MSCI WORLD Index', 'ASIE - ETATS-UNIS': 'MSCI WORLD Index',
        'EURASIE': 'MSCI WORLD Index',
        'EURO-ASIE': 'MSCI WORLD Index',
        'EUROPE - ASIE': 'MSCI WORLD Index',
        'CHINE - EUROPE': 'MSCI WORLD Index',
        'ASIE': 'MSCI AC ASIA PACIFIC Index', 
        'AUSTRALIA': 'MSCI AC ASIA PACIFIC Index',
        'MARCHÉS ÉMERGENTS': 'MSCI EM Index', 'MARCHES EMERGENTS': 'MSCI EM Index',
        'BRAZIL': 'MSCI EM Index', 'BRÉSIL': 'MSCI EM Index', 'BRESIL': 'MSCI EM Index',
        'CHILE': 'MSCI EM Index', 'CHILI': 'MSCI EM Index',
        'JORDAN': 'MSCI EM Index', 
        'KAZAKHSTAN': 'MSCI EM Index', 
        'RUSSIA': 'MSCI EM Index', 'RUSSIE': 'MSCI EM Index'
    }

    def __init__(self, db_url: str = None, engine=None, secrets=None):
        if engine is not None:
            self.engine = engine
            self.db_url = str(engine.url) if hasattr(engine, 'url') else None
        else:
            if not db_url:
                db_url = resolve_db_url(secrets)
            self.db_url = db_url
            self.engine = create_engine(self.db_url) if self.db_url else None

        self.assets_df = pd.DataFrame()
        self.prices_pivot = pd.DataFrame()

    def fetch_assets_from_db(self) -> pd.DataFrame:
        """Charge la table asset depuis Supabase et nettoie les secteurs."""
        if self.engine is None:
            raise ValueError("Moteur de base de données non initialisé (SUPABASE_DB_URL manquante).")
        with self.engine.connect() as conn:
            df = pd.read_sql("SELECT * FROM asset", conn)
            df['sector'] = df['sector'].astype(str).str.strip()
            df.loc[df['sector'].str.contains('multi', case=False, na=False), 'sector'] = 'Multi-secteurs'
            df.loc[df['sector'].str.contains('diversifi', case=False, na=False), 'sector'] = 'Multi-secteurs'

            # Récupération automatique des derniers prix de put (5Y 60%) si la table existe
            try:
                query_opt = """
                    SELECT DISTINCT ON (asset_id) 
                        asset_id, 
                        put_price AS put_price_5y_60, 
                        date AS put_price_date
                    FROM option_price
                    ORDER BY asset_id, date DESC
                """
                df_opts = pd.read_sql(query_opt, conn)
                if not df_opts.empty:
                    df = df.merge(df_opts, on='asset_id', how='left')
                    df['put_price_date'] = pd.to_datetime(df['put_price_date']).dt.strftime('%d/%m/%Y')
            except Exception:
                pass

            # Récupération automatique des dividendes estimés Reuters (2027, 2028, 2029)
            try:
                query_div = """
                    SELECT asset_id, fiscal_year, amount
                    FROM dividend
                    WHERE period = 'FY'
                      AND status = 'ESTIMATED'
                      AND data_source = 'reuters_consensus'
                      AND fiscal_year IN (2027, 2028, 2029)
                """
                df_divs = pd.read_sql(query_div, conn)
                if not df_divs.empty:
                    df_divs['amount'] = pd.to_numeric(df_divs['amount'], errors='coerce')
                    df_divs_pivot = (
                        df_divs.pivot_table(
                            index='asset_id',
                            columns='fiscal_year',
                            values='amount',
                            aggfunc='last'
                        )
                        .rename(columns={
                            2027: 'div_2027_amount',
                            2028: 'div_2028_amount',
                            2029: 'div_2029_amount',
                        })
                        .reset_index()
                    )
                    df = df.merge(df_divs_pivot, on='asset_id', how='left')
            except Exception:
                pass

            self.assets_df = df
            return df

    def fetch_prices_from_db(self) -> pd.DataFrame:
        """Charge historical_price depuis Supabase, pivote et ffill."""
        if self.engine is None:
            raise ValueError("Moteur de base de données non initialisé.")
        with self.engine.connect() as conn:
            df = pd.read_sql("SELECT asset_id, date, close FROM historical_price", conn)
            df['date'] = pd.to_datetime(df['date'])
            pivot = df.pivot(index='date', columns='asset_id', values='close')
            pivot = pivot.sort_index().ffill()
            self.prices_pivot = pivot
            return pivot

    def load_all(self, assets_df: pd.DataFrame = None, prices_pivot: pd.DataFrame = None):
        """Initialise ou injecte les DataFrames assets et prices."""
        if assets_df is not None:
            self.assets_df = assets_df.copy()
        else:
            self.assets_df = self.fetch_assets_from_db()

        if prices_pivot is not None:
            self.prices_pivot = prices_pivot.copy()
        else:
            self.prices_pivot = self.fetch_prices_from_db()

        if 'display_name' not in self.assets_df.columns:
            self.assets_df['display_name'] = make_display_name(self.assets_df)

    def get_asset_info(self, asset_id, assets_df: pd.DataFrame = None) -> dict:
        target_df = assets_df if assets_df is not None else self.assets_df
        if target_df is None or target_df.empty or 'asset_id' not in target_df.columns:
            return {}
        matched = target_df[target_df['asset_id'] == asset_id]
        if matched.empty:
            return {}
        return matched.iloc[0].to_dict()

    def get_price_series(self, asset_id, prices_pivot: pd.DataFrame = None) -> pd.Series:
        target_prices = prices_pivot if prices_pivot is not None else self.prices_pivot
        if target_prices is None or target_prices.empty or asset_id not in target_prices.columns:
            return pd.Series(dtype=float)
        s = target_prices[asset_id].dropna()
        return s[s > 0]

    def get_benchmark_for_asset(self, asset_info: dict, assets_df: pd.DataFrame = None, prices_pivot: pd.DataFrame = None) -> tuple:
        """Retourne (benchmark_asset_id, benchmark_ticker, benchmark_prices)."""
        country = str(asset_info.get('country', '')).strip().upper()
        ticker_bench = self.BENCHMARK_MAPPING.get(country)
        if not ticker_bench:
            return None, None, None

        target_df = assets_df if assets_df is not None else self.assets_df
        if target_df is None or target_df.empty or 'ticker_bloomberg' not in target_df.columns:
            return None, ticker_bench, None

        matched = target_df[target_df['ticker_bloomberg'] == ticker_bench]
        if matched.empty:
            return None, ticker_bench, None
        bench_id = matched.iloc[0]['asset_id']

        target_prices = prices_pivot if prices_pivot is not None else self.prices_pivot
        if target_prices is not None and not target_prices.empty and bench_id in target_prices.columns:
            bench_prices = target_prices[bench_id].dropna()
            bench_prices = bench_prices[bench_prices > 0]
        else:
            bench_prices = self.get_price_series(bench_id, prices_pivot=target_prices)

        return bench_id, ticker_bench, bench_prices

    def filter_universe(self, search_query: str = "", sel_types=None, sel_subtypes=None,
                        sel_sectors=None, sel_countries=None, sel_currencies=None,
                        filter_only_priced: bool = True, base_df: pd.DataFrame = None) -> pd.DataFrame:
        target = base_df if base_df is not None else self.assets_df
        if target is None or target.empty:
            return pd.DataFrame()
        df = target.copy()

        if search_query:
            q = search_query.strip().lower()
            mask_search = (
                df['name'].astype(str).str.lower().str.contains(q, na=False) |
                df['ticker_bloomberg'].astype(str).str.lower().str.contains(q, na=False) |
                df['isin'].astype(str).str.lower().str.contains(q, na=False)
            )
            df = df[mask_search]

        if sel_types:
            df = df[df['asset_type'].isin(sel_types)]
        if sel_subtypes:
            df = df[df['asset_subtype'].isin(sel_subtypes)]
        if sel_sectors:
            df = df[df['sector'].isin(sel_sectors)]
        if sel_countries:
            df = df[df['country'].isin(sel_countries)]
        if sel_currencies:
            df = df[df['currency'].isin(sel_currencies)]

        if filter_only_priced and 'last_price' in df.columns:
            df = df[df['last_price'].notna() & (df['last_price'] > 0)]

        return df

    def get_put_price_history(self, asset_id: int) -> pd.DataFrame:
        """Récupère l'historique temporel des prix de put 5Y 60% pour un actif donné."""
        if self.engine is None or not asset_id:
            return pd.DataFrame()
        try:
            with self.engine.connect() as conn:
                query = f"""
                    SELECT date, put_price 
                    FROM option_price 
                    WHERE asset_id = {int(asset_id)} 
                    ORDER BY date ASC
                """
                df = pd.read_sql(query, conn)
                if not df.empty:
                    df['date'] = pd.to_datetime(df['date'])
                return df
        except Exception:
            return pd.DataFrame()


# ==============================================================================
# 2. COUCHE QUANTITATIVE : ScreenerEngine
# ==============================================================================

class ScreenerEngine:
    """Exécute les calculs vectorisés sur la matrice 2D des prix pour enrichir l'univers."""

    COLUMNS_MAPPING = {
        'name': 'Nom',
        'ticker_bloomberg': 'Ticker Bloomberg',
        'isin': 'ISIN',
        'sector': 'Secteur',
        'currency': 'Devise',
        'last_price': 'Dernier Cours',
        'perf_1m': 'Perf 1M (%)',
        'perf_ytd': 'Perf YTD (%)',
        'perf_1y': 'Perf 1A (%)',
        'perf_2y': 'Perf 2A (%)',
        'vol_3m': 'Vol 3M (%)',
        'vol_1y': 'Vol 1A (%)',
        'put_price_5y_60': 'Put 5A 60% (%)',
        'div_2027_yield': 'Div. Est. 2027 (%)',
        'max_dd_1y': 'Max DD 1A (%)',
        'dist_sma50': 'Écart SMA 50 (%)',
        'dist_sma200': 'Écart SMA 200 (%)'
    }

    @staticmethod
    def _perf_since(prices_pivot: pd.DataFrame, last_prices: pd.Series, cutoff_date: pd.Timestamp) -> pd.Series:
        """Calcule la performance (%) entre la dernière cotation <= cutoff_date et le dernier cours."""
        dates_ref = prices_pivot.index[prices_pivot.index <= cutoff_date]
        if len(dates_ref) == 0:
            return pd.Series(np.nan, index=prices_pivot.columns)
        p_ref = prices_pivot.loc[dates_ref[-1]]
        valid = p_ref.notna() & (p_ref > 0) & last_prices.notna()
        res = pd.Series(np.nan, index=prices_pivot.columns, dtype=float)
        res[valid] = ((last_prices[valid] / p_ref[valid]) - 1.0) * 100.0
        return res

    @staticmethod
    def _compute_sma_cross_days(prices_pivot: pd.DataFrame, sma_df: pd.DataFrame,
                                obs_count: pd.Series, max_lookback: int = None, min_obs: int = 50) -> tuple:
        """Retourne (jours_depuis_croisement, date_croisement) pour les actifs repassés > SMA."""
        n_cols = len(prices_pivot.columns)
        cross_days = pd.Series(np.nan, index=prices_pivot.columns, dtype=float)
        cross_dates = pd.Series(pd.NaT, index=prices_pivot.columns, dtype="datetime64[ns]")
        if len(prices_pivot) < 2 or n_cols == 0:
            return cross_days, cross_dates

        if max_lookback is not None:
            tail_len = min(len(prices_pivot), int(max_lookback) + 2)
            p_src = prices_pivot.iloc[-tail_len:]
            s_src = sma_df.iloc[-tail_len:]
            cum_obs = prices_pivot.notna().cumsum().iloc[-tail_len:].to_numpy()
        else:
            p_src = prices_pivot
            s_src = sma_df
            cum_obs = prices_pivot.notna().cumsum().to_numpy()

        above_arr = (p_src.gt(s_src) & s_src.gt(0)).to_numpy(dtype=bool)
        prev_valid = (
            (p_src.iloc[:-1].notna() & s_src.iloc[:-1].gt(0)).to_numpy(dtype=bool)
            & (cum_obs[:-1] >= int(min_obs))
        )
        cross_vals_all = above_arr[1:] & (~above_arr[:-1]) & prev_valid
        if cross_vals_all.shape[0] == 0:
            return cross_days, cross_dates

        window_len = cross_vals_all.shape[0] if max_lookback is None else min(cross_vals_all.shape[0], int(max_lookback))
        cross_vals = cross_vals_all[-window_len:]
        win_index = p_src.index[-window_len:]

        currently_above = above_arr[-1]
        enough_history = (obs_count >= min_obs).to_numpy(dtype=bool)
        has_cross = cross_vals.any(axis=0) & currently_above & enough_history
        if not np.any(has_cross):
            return cross_days, cross_dates

        # Recherche vectorisée du croisement haussier le plus récent (0 = séance du jour)
        days_ago = np.argmax(cross_vals[::-1], axis=0)
        matched_cols = np.where(has_cross)[0]
        cross_days.iloc[matched_cols] = days_ago[matched_cols].astype(float)
        cross_dates.iloc[matched_cols] = win_index[-1 - days_ago[matched_cols]]
        return cross_days, cross_dates

    @staticmethod
    def compute_metrics(assets_df: pd.DataFrame, prices_pivot: pd.DataFrame) -> pd.DataFrame:
        if prices_pivot.empty:
            return assets_df

        date_now = prices_pivot.index[-1]
        last_prices = prices_pivot.iloc[-1]

        # Performances
        perf_1w = ScreenerEngine._perf_since(prices_pivot, last_prices, date_now - pd.Timedelta(days=7))
        perf_1m = ScreenerEngine._perf_since(prices_pivot, last_prices, date_now - pd.Timedelta(days=30))
        perf_3m = ScreenerEngine._perf_since(prices_pivot, last_prices, date_now - pd.Timedelta(days=90))
        perf_ytd = ScreenerEngine._perf_since(prices_pivot, last_prices, pd.Timestamp(year=date_now.year - 1, month=12, day=31))
        perf_1y = ScreenerEngine._perf_since(prices_pivot, last_prices, date_now - pd.Timedelta(days=365))

        dates_2y = prices_pivot.index[prices_pivot.index <= date_now - pd.Timedelta(days=365*2)]
        p_2y = prices_pivot.loc[dates_2y[-1]] if len(dates_2y) > 0 else pd.Series(np.nan, index=prices_pivot.columns)
        perf_2y = pd.Series(np.nan, index=prices_pivot.columns)
        valid_mask = (p_2y > 0) & p_2y.notna() & last_prices.notna()
        perf_2y[valid_mask] = ((last_prices[valid_mask] / p_2y[valid_mask]) ** (1/2) - 1) * 100

        # Volatilités annualisées
        daily_returns = prices_pivot.pct_change(fill_method=None)
        returns_3m = daily_returns.loc[daily_returns.index >= date_now - pd.Timedelta(days=90)]
        vol_3m = returns_3m.std() * np.sqrt(252) * 100

        returns_1y = daily_returns.loc[daily_returns.index >= date_now - pd.Timedelta(days=365)]
        vol_1y = returns_1y.std() * np.sqrt(252) * 100

        # Drawdown 1 An (pire creux historique 1A & drawdown actuel depuis le plus haut 52 semaines)
        prices_1y = prices_pivot.loc[prices_pivot.index >= date_now - pd.Timedelta(days=365)]
        cummax_1y = prices_1y.cummax()
        drawdown_1y = (prices_1y - cummax_1y) / cummax_1y.replace(0, np.nan)
        max_dd_1y = drawdown_1y.min() * 100
        high_52w = prices_1y.max()
        dd_52w = drawdown_1y.iloc[-1] * 100

        # Écartement & Croisement Moyennes Mobiles (SMA 50 et 200)
        obs_count = prices_pivot.notna().sum()
        sma50_df = prices_pivot.rolling(50, min_periods=5).mean()
        sma200_df = prices_pivot.rolling(200, min_periods=20).mean()
        sma50 = sma50_df.iloc[-1]
        sma200 = sma200_df.iloc[-1]
        dist_sma50 = ((last_prices / sma50.replace(0, np.nan)) - 1) * 100
        dist_sma200 = ((last_prices / sma200.replace(0, np.nan)) - 1) * 100
        sma50_cross_days, sma50_cross_date = ScreenerEngine._compute_sma_cross_days(
            prices_pivot, sma50_df, obs_count, max_lookback=None, min_obs=50
        )

        metrics_df = pd.DataFrame({
            'asset_id': prices_pivot.columns,
            'last_price': last_prices.values,
            'obs_count': obs_count.values,
            'perf_1w': perf_1w.values,
            'perf_1m': perf_1m.values,
            'perf_3m': perf_3m.values,
            'perf_ytd': perf_ytd.values,
            'perf_1y': perf_1y.values,
            'perf_2y': perf_2y.values,
            'vol_3m': vol_3m.values,
            'vol_1y': vol_1y.values,
            'max_dd_1y': max_dd_1y.values,
            'high_52w': high_52w.values,
            'dd_52w': dd_52w.values,
            'sma50': sma50.values,
            'sma200': sma200.values,
            'dist_sma50': dist_sma50.values,
            'dist_sma200': dist_sma200.values,
            'sma50_cross_days': sma50_cross_days.values,
            'sma50_cross_date': sma50_cross_date.values,
        })

        merged = pd.merge(assets_df, metrics_df, on='asset_id', how='left')

        # Rendements de dividendes estimés (2027, 2028, 2029) à partir du dernier cours réel
        px = pd.to_numeric(merged['last_price'], errors='coerce')
        for yr in (2027, 2028, 2029):
            amt_col = f'div_{yr}_amount'
            yld_col = f'div_{yr}_yield'
            if amt_col in merged.columns:
                div_amt = pd.to_numeric(merged[amt_col], errors='coerce')
                valid_div = div_amt.notna() & (div_amt >= 0) & px.notna() & (px > 0)
                merged[yld_col] = np.where(valid_div, (div_amt / px) * 100.0, np.nan)
            else:
                merged[yld_col] = np.nan

        # Taux de dividende de référence (%) : div_2027_yield prioritaire, sinon dividend_yield normalisé
        div_ref = pd.to_numeric(merged['div_2027_yield'], errors='coerce').copy()
        if 'dividend_yield' in merged.columns:
            raw_div = pd.to_numeric(merged['dividend_yield'], errors='coerce')
            fallback_pct = np.where(raw_div <= 1.0, raw_div * 100.0, raw_div)
            valid_fallback = div_ref.isna() & raw_div.notna() & (raw_div > 0)
            div_ref = np.where(valid_fallback, fallback_pct, div_ref)
        merged['div_ref_yield'] = div_ref

        return merged


# ==============================================================================
# 3. COUCHE QUANTITATIVE : AssetAnalytics & DecrementAnalytics
# ==============================================================================

class AssetAnalytics:
    """Modélise le comportement financier d'un actif individuel."""

    def __init__(self, asset_id, info: dict, prices: pd.Series, benchmark_id=None,
                 benchmark_ticker: str = None, benchmark_prices: pd.Series = None):
        self.asset_id = asset_id
        self.info = info or {}
        self.prices = prices.dropna()[prices > 0] if prices is not None else pd.Series(dtype=float)
        self.daily_returns = self.prices.pct_change(fill_method=None).dropna() if len(self.prices) > 1 else pd.Series(dtype=float)
        self.current_date = self.prices.index.max() if len(self.prices) > 0 else None
        self.current_price = float(self.prices.iloc[-1]) if len(self.prices) > 0 else np.nan

        self.benchmark_id = benchmark_id
        self.benchmark_ticker = benchmark_ticker
        self.benchmark_prices = benchmark_prices.dropna()[benchmark_prices > 0] if benchmark_prices is not None else None

    def get_price_at(self, date_target) -> float:
        if len(self.prices) == 0:
            return np.nan
        avail = self.prices[self.prices.index <= date_target]
        if len(avail) == 0:
            return np.nan
        return float(avail.iloc[-1])

    def perf(self, days: int = None, ytd: bool = False) -> float:
        if len(self.prices) < 2 or pd.isna(self.current_price):
            return np.nan
        if ytd:
            end_prev_year = pd.Timestamp(year=self.current_date.year - 1, month=12, day=31)
            old_p = self.get_price_at(end_prev_year)
        else:
            old_p = self.get_price_at(self.current_date - pd.Timedelta(days=days))
        if pd.isna(old_p) or old_p <= 0:
            return np.nan
        return ((self.current_price / old_p) - 1.0) * 100.0

    def perf_ann(self, days: int) -> float:
        if len(self.prices) == 0 or pd.isna(self.current_price):
            return np.nan
        start_date = self.current_date - pd.Timedelta(days=days)
        sub = self.prices[self.prices.index >= start_date]
        if len(sub) == 0:
            return np.nan
        old_price = sub.iloc[0]
        years = days / 365.25
        if old_price <= 0:
            return np.nan
        return ((self.current_price / old_price) ** (1 / years) - 1.0) * 100.0

    def vol(self, days: int = None, ytd: bool = False) -> float:
        if len(self.daily_returns) < 2:
            return np.nan
        if ytd:
            end_prev_year = pd.Timestamp(year=self.current_date.year - 1, month=12, day=31)
            sub_rets = self.daily_returns[self.daily_returns.index > end_prev_year]
        elif days == 252:
            sub_rets = self.daily_returns.tail(252)
        else:
            sub_rets = self.daily_returns[self.daily_returns.index >= (self.current_date - pd.Timedelta(days=days))]
        if len(sub_rets) < 2:
            return np.nan
        return float(sub_rets.std() * np.sqrt(252) * 100.0)

    def rolling_vol(self, window_days: int = 252) -> pd.Series:
        if len(self.daily_returns) < window_days:
            return pd.Series(dtype=float)
        return self.daily_returns.rolling(window=window_days, min_periods=window_days).std() * np.sqrt(252) * 100.0

    def beta(self, days: int = 365) -> float:
        if self.benchmark_prices is None or len(self.benchmark_prices) < 20 or len(self.daily_returns) < 20:
            return np.nan
        bench_rets = self.benchmark_prices.pct_change(fill_method=None).dropna()
        cutoff = self.current_date - pd.Timedelta(days=days)
        sub_a = self.daily_returns[self.daily_returns.index >= cutoff]
        sub_b = bench_rets[bench_rets.index >= cutoff]
        common = sub_a.index.intersection(sub_b.index)
        if len(common) < 20:
            return np.nan
        cov = sub_a.loc[common].cov(sub_b.loc[common])
        var_b = sub_b.loc[common].var()
        if var_b == 0 or pd.isna(var_b):
            return np.nan
        return float(cov / var_b)

    def correlation_with_benchmark(self, days: int = 365) -> float:
        if self.benchmark_prices is None or len(self.benchmark_prices) < 2:
            return np.nan
        common = self.prices.index.intersection(self.benchmark_prices.index)
        cutoff = common.max() - pd.Timedelta(days=days)
        common = common[common >= cutoff]
        if len(common) < 2:
            return np.nan
        ret_a = self.prices.loc[common].pct_change().dropna()
        ret_b = self.benchmark_prices.loc[common].pct_change().dropna()
        if len(ret_a) < 2:
            return np.nan
        return float(ret_a.corr(ret_b) * 100.0)

    def max_drawdown(self, days: int) -> float:
        start_date = self.current_date - pd.Timedelta(days=days)
        sub = self.prices[self.prices.index >= start_date]
        if len(sub) == 0:
            return np.nan
        roll_max = sub.cummax()
        dd = (sub / roll_max) - 1.0
        return float(dd.min() * 100.0)

    def sharpe_ratio(self, days: int) -> float:
        perf = self.perf_ann(days) if days > 365 else self.perf(days=days)
        vol = self.vol(days)
        if pd.isna(perf) or pd.isna(vol) or vol == 0:
            return np.nan
        return float(perf / vol)

    def sma(self, window: int = 50) -> pd.Series:
        return self.prices.rolling(window=window, min_periods=1).mean()


class DecrementAnalytics(AssetAnalytics):
    """Sous-classe pour les indices à décrément fixe avec moteur de notation NEXO™ calibré."""

    def __init__(self, asset_id, info: dict, prices: pd.Series, benchmark_id=None,
                 benchmark_ticker: str = None, benchmark_prices: pd.Series = None):
        super().__init__(asset_id, info, prices, benchmark_id, benchmark_ticker, benchmark_prices)

        self.asset_name = str(self.info.get('name', ''))
        self.dec_val, self.dec_type = self.extract_decrement(self.asset_name)
        self.dividend_yield = self.info.get('dividend_yield')

        # Calcul du rendement effectif du décrément sur le spot
        self.dec_yield = None
        self.dec_yield_pct = "N/A"
        if self.dec_val is not None:
            if self.dec_type == 'PERCENT':
                self.dec_yield = float(self.dec_val) / 100.0
                self.dec_yield_pct = float(self.dec_val)
            elif pd.notna(self.current_price) and self.current_price > 0:
                self.dec_yield = float(self.dec_val) / float(self.current_price)
                self.dec_yield_pct = self.dec_yield * 100.0
            elif self.info.get('last_price') and float(self.info.get('last_price')) > 0:
                self.dec_yield = float(self.dec_val) / float(self.info.get('last_price'))
                self.dec_yield_pct = self.dec_yield * 100.0

    @staticmethod
    def extract_decrement(name: str, *args, **kwargs):
        """Parse le nom d'un actif pour identifier un décrément en points ou %."""
        if not name or not isinstance(name, str):
            return None, None

        # 1. Décrément explicite en points (ex: "50 Points Decrement", "Decrement 50 pts", "D50P")
        m1 = re.search(r'(?i)(\d+(?:[.,]\d+)?)\s*(?:points?|pts?|pt)\s*(?:decrement|decr?\.?)', name)
        if m1:
            return float(m1.group(1).replace(',', '.')), 'POINTS'
        m2 = re.search(r'(?i)(?:decrement|decr?\.?)\s*(\d+(?:[.,]\d+)?)\s*(?:points?|pts?|pt)', name)
        if m2:
            return float(m2.group(1).replace(',', '.')), 'POINTS'
        m3 = re.search(r'(?i)\bd\s*(\d+(?:[.,]\d+)?)\s*p\b', name)
        if m3:
            return float(m3.group(1).replace(',', '.')), 'POINTS'

        # 2. Décrément explicite en pourcentage (ex: "Decrement 5%", "5% Decrement", "Dec 5%")
        m4 = re.search(r'(?i)(?:decrement|decr?\.?)\s*(\d+(?:[.,]\d+)?)\s*%', name)
        if m4:
            return float(m4.group(1).replace(',', '.')), 'PERCENT'
        m5 = re.search(r'(?i)(\d+(?:[.,]\d+)?)\s*%\s*(?:decrement|decr?\.?)', name)
        if m5:
            return float(m5.group(1).replace(',', '.')), 'PERCENT'

        # 3. Mention de decrement avec nombre (ex: "Decrement 50", "50 Decrement")
        m6 = re.search(r'(?i)(?:decrement|decr?\.?)\s*(\d+(?:[.,]\d+)?)', name)
        if m6:
            return float(m6.group(1).replace(',', '.')), 'POINTS'
        m7 = re.search(r'(?i)(\d+(?:[.,]\d+)?)\s*(?:points?|pts?|pt|point\(s\))?\s*decr?', name)
        if m7:
            return float(m7.group(1).replace(',', '.')), 'POINTS'

        return None, None

    @staticmethod
    def score_volatilite(vol_pct) -> float:
        """Calcule la note de risque Volatilité 1 An (1 à 5) - Recalibrée sur [1, 5]."""
        if vol_pct == "N/A" or pd.isna(vol_pct) or vol_pct is None:
            return "N/A"
        try:
            x_vol = float(vol_pct)
            if x_vol <= 15.0:
                return 1.0
            elif x_vol >= 40.0:
                return 5.0
            else:
                val = 7.944 - 11.624 * math.exp(-0.0343 * x_vol)
                return max(1.0, min(5.0, val))
        except Exception:
            return "N/A"

    @staticmethod
    def score_yield(yield_pct) -> float:
        """Calcule la note de risque Yield du décrément (1 à 5) - Recalibrée sur [1, 5]."""
        if yield_pct == "N/A" or pd.isna(yield_pct) or yield_pct is None:
            return "N/A"
        try:
            x_yield = float(yield_pct)
            if x_yield <= 4.0:
                return 1.0
            elif x_yield >= 6.90:
                return 5.0
            else:
                val = 0.448 + 0.0296 * math.exp(0.73 * x_yield)
                return max(1.0, min(5.0, val))
        except Exception:
            return "N/A"

    @staticmethod
    def score_ecart(ecart_pct) -> float:
        """Calcule la note de risque Écart Dividende - Décrément (1 à 5) - Recalibrée sur [1, 5]."""
        if ecart_pct == "N/A" or pd.isna(ecart_pct) or ecart_pct is None:
            return "N/A"
        try:
            x_ecart = float(ecart_pct)
            if x_ecart >= 1.0:
                return 1.0
            elif x_ecart <= -4.5:
                return 5.0
            else:
                val = -0.256 + 1.632 * math.exp(-0.26 * x_ecart)
                return max(1.0, min(5.0, val))
        except Exception:
            return "N/A"

    @staticmethod
    def color_score(score) -> str:
        if score == "N/A" or pd.isna(score):
            return "gray"
        if score <= 1.8:
            return "#28a745"   # Risque très faible (Vert)
        if score <= 2.6:
            return "#85c13f"   # Risque faible (Vert clair)
        if score <= 3.4:
            return "#ffc107"   # Risque modéré (Jaune)
        if score <= 4.2:
            return "#fd7e14"   # Risque élevé (Orange)
        return "#dc3545"       # Risque très élevé (Rouge)

    def compute_nexo_scores(self) -> dict:
        """Calcule les 3 notes de risque NEXO™ (échelle calibrée de 1 à 5)."""
        # 1. Note Volatilité (1 An)
        vol_1y = self.vol(days=365)
        if pd.isna(vol_1y) or vol_1y == "N/A":
            vol_1y = self.info.get('volatility') or self.info.get('vol_1y') or self.info.get('vol_3m')
        note_vol = self.score_volatilite(vol_1y)

        # 2. Note Yield & Note Écart (si décrément)
        note_yield = "N/A"
        note_ecart = "N/A"
        if self.dec_val is not None and self.dec_yield_pct != "N/A":
            note_yield = self.score_yield(self.dec_yield_pct)

            if pd.notna(self.dividend_yield) and self.dividend_yield is not None:
                x_ecart = (float(self.dividend_yield) - self.dec_yield) * 100.0
                note_ecart = self.score_ecart(x_ecart)

        return {
            'vol': note_vol,
            'yield': note_yield,
            'ecart': note_ecart,
            'color_vol': self.color_score(note_vol),
            'color_yield': self.color_score(note_yield),
            'color_ecart': self.color_score(note_ecart)
        }


# ==============================================================================
# 4. COUCHE QUANTITATIVE : BasketAnalytics
# ==============================================================================

class BasketAnalytics:
    """Modélise l'analyse comparative multi-actifs, le panier équipondéré et les corrélations."""

    def __init__(self, selected_ids: list, asset_options: dict, prices_pivot: pd.DataFrame,
                 cutoff_start: pd.Timestamp, cutoff_end: pd.Timestamp):
        self.selected_ids = [aid for aid in selected_ids if aid in prices_pivot.columns]
        self.asset_options = asset_options
        self.id_to_name = {v: k for k, v in asset_options.items()}

        raw_sub = prices_pivot[self.selected_ids].dropna(how='all')
        self.compare_prices = raw_sub[(raw_sub.index >= cutoff_start) & (raw_sub.index <= cutoff_end)]

        start_dates = self.compare_prices.apply(lambda x: x.first_valid_index()) if not self.compare_prices.empty else pd.Series()
        self.common_start_date = start_dates.max() if not start_dates.empty else pd.NaT

        if pd.notna(self.common_start_date):
            self.compare_prices_common = self.compare_prices[self.compare_prices.index >= self.common_start_date]
            first_prices = self.compare_prices_common.iloc[0]
            self.base_100_prices = (self.compare_prices_common / first_prices) * 100.0
            self.basket_prices = self.base_100_prices.mean(axis=1) if len(self.selected_ids) > 1 else self.base_100_prices.iloc[:, 0]
        else:
            self.compare_prices_common = pd.DataFrame()
            self.base_100_prices = pd.DataFrame()
            self.basket_prices = pd.Series(dtype=float)

    def compute_performance_table(self) -> pd.DataFrame:
        if self.base_100_prices.empty:
            return pd.DataFrame(columns=['Actif', 'Performance'])
        perf_series = (self.base_100_prices.iloc[-1] - 100.0)
        perf_df = perf_series.reset_index()
        perf_df.columns = ['asset_id', 'Performance']
        perf_df['Actif'] = perf_df['asset_id'].map(self.id_to_name)
        return perf_df[['Actif', 'Performance']].sort_values(by='Performance', ascending=False)

    def compute_basket_comparison(self, bench_id, bench_name, prices_pivot: pd.DataFrame) -> tuple:
        """Calcule la comparaison détaillée entre le Panier et le Benchmark sélectionné."""
        if bench_id is None or bench_id not in prices_pivot.columns or self.basket_prices.empty:
            return None, None, None, None

        bench_raw = prices_pivot[bench_id].dropna()
        bench_sub = bench_raw[(bench_raw.index >= self.common_start_date) & (bench_raw.index <= self.compare_prices_common.index.max())]
        if len(bench_sub) < 2:
            return None, None, None, None

        bench_base_100 = (bench_sub / bench_sub.iloc[0]) * 100.0
        basket_perf = float(self.basket_prices.iloc[-1] - 100.0)
        bench_perf = float((bench_sub.iloc[-1] / bench_sub.iloc[0] - 1.0) * 100.0)
        spread_perf = basket_perf - bench_perf

        basket_ret = self.basket_prices.pct_change(fill_method=None).dropna()
        bench_ret = bench_sub.pct_change(fill_method=None).dropna()
        comb_ret = pd.DataFrame({'Panier': basket_ret, 'Benchmark': bench_ret}).dropna()

        # Bêta
        if len(comb_ret) >= 5 and comb_ret['Benchmark'].var() > 0:
            basket_beta = float(comb_ret['Panier'].cov(comb_ret['Benchmark']) / comb_ret['Benchmark'].var())
            beta_disp = f"{basket_beta:.2f}"
        else:
            beta_disp = "N/A"

        # Volatilités
        basket_vol = float(basket_ret.std(ddof=1) * np.sqrt(252) * 100.0) if len(basket_ret) > 1 else np.nan
        bench_vol = float(bench_ret.std(ddof=1) * np.sqrt(252) * 100.0) if len(bench_ret) > 1 else np.nan
        spread_vol = basket_vol - bench_vol if pd.notna(basket_vol) and pd.notna(bench_vol) else np.nan

        # Max Drawdown
        cummax_basket = self.basket_prices.cummax()
        basket_mdd = float(((self.basket_prices - cummax_basket) / cummax_basket).min() * 100.0)
        cummax_bench = bench_sub.cummax()
        bench_mdd = float(((bench_sub - cummax_bench) / cummax_bench).min() * 100.0)
        spread_mdd = basket_mdd - bench_mdd

        bench_col_title = f"Benchmark ({bench_name})"
        comp_df = pd.DataFrame({
            "Métrique": ["Performance Globale", "Volatilité Historique (ann.)", "Max Drawdown"],
            "Panier Équipondéré": [
                f"{basket_perf:+.2f} %",
                f"{basket_vol:.2f} %" if pd.notna(basket_vol) else "N/A",
                f"{basket_mdd:.2f} %" if pd.notna(basket_mdd) else "N/A"
            ],
            bench_col_title: [
                f"{bench_perf:+.2f} %",
                f"{bench_vol:.2f} %" if pd.notna(bench_vol) else "N/A",
                f"{bench_mdd:.2f} %" if pd.notna(bench_mdd) else "N/A"
            ],
            "Écart": [
                f"{spread_perf:+.2f} %",
                f"{spread_vol:+.2f} %" if pd.notna(spread_vol) else "N/A",
                f"{spread_mdd:+.2f} %" if pd.notna(spread_mdd) else "N/A"
            ]
        })

        return comp_df, bench_base_100, beta_disp, comb_ret

    @staticmethod
    def _rolling_ann_vol(price_series: pd.Series, window_days: int) -> pd.Series:
        """Calcule la volatilité historique glissante annualisée (%) d'une série de prix."""
        if price_series is None or price_series.empty:
            return pd.Series(dtype=float)
        rets = price_series.replace(0, np.nan).dropna().pct_change(fill_method=None).dropna()
        if len(rets) < window_days:
            return pd.Series(dtype=float)
        return (rets.rolling(window=window_days, min_periods=window_days).std(ddof=1) * np.sqrt(252) * 100.0).dropna()

    def compute_rolling_volatility(self, window_days: int = 252, bench_base_100: pd.Series = None) -> tuple:
        """Calcule la volatilité historique glissante annualisée du panier et du benchmark optionnel."""
        basket_vol_series = self._rolling_ann_vol(self.basket_prices, window_days)
        bench_vol_series = self._rolling_ann_vol(bench_base_100, window_days) if bench_base_100 is not None else None
        return basket_vol_series, bench_vol_series


# ==============================================================================
# 4b. COUCHE QUANTITATIVE : SignalsEngine
# ==============================================================================

class SignalsEngine:
    """Détecte les signaux de marché et d'origination sur les métriques calculées par ScreenerEngine."""

    @staticmethod
    def filter_universe_scope(screener_df: pd.DataFrame, only_stocks: bool = True,
                              countries=None, sectors=None) -> pd.DataFrame:
        """Filtre l'univers sur les actifs cotés, optionnellement limité aux actions pures, pays et secteurs."""
        if screener_df is None or screener_df.empty or 'last_price' not in screener_df.columns:
            return pd.DataFrame()

        px = pd.to_numeric(screener_df['last_price'], errors='coerce')
        mask = px.notna() & (px > 0)

        if only_stocks:
            if 'asset_subtype' in screener_df.columns:
                sub = screener_df['asset_subtype'].fillna('').astype(str).str.strip().str.lower()
                typ = screener_df['asset_type'].fillna('').astype(str).str.strip().str.lower() if 'asset_type' in screener_df.columns else pd.Series('', index=screener_df.index)
                mask = mask & ((sub == 'action') | ((sub == '') & (typ == 'action')))
            elif 'asset_type' in screener_df.columns:
                typ = screener_df['asset_type'].fillna('').astype(str).str.strip().str.lower()
                mask = mask & (typ == 'action')

        if countries and 'country' in screener_df.columns:
            mask = mask & screener_df['country'].isin(countries)
        if sectors and 'sector' in screener_df.columns:
            mask = mask & screener_df['sector'].isin(sectors)

        return screener_df[mask].copy()

    @staticmethod
    def _filter_and_sort(df: pd.DataFrame, mask: pd.Series, sort_by, ascending) -> pd.DataFrame:
        """Applique un masque booléen et trie le résultat proprement."""
        if df is None or df.empty or mask is None or not bool(mask.any()):
            return df.iloc[0:0].copy() if df is not None else pd.DataFrame()
        out = df[mask].copy()
        return out.sort_values(by=sort_by, ascending=ascending, na_position='last').reset_index(drop=True)

    @classmethod
    def get_rebond_signals(cls, df: pd.DataFrame, max_perf_3m: float = -15.0,
                           min_perf_1w: float = 0.0) -> pd.DataFrame:
        """Signal 1 — Rebond : actions avec Perf 3M < -15 % et Perf 1S > 0 %, triées par Perf 3M."""
        if df is None or df.empty or not {'perf_3m', 'perf_1w'}.issubset(df.columns):
            return pd.DataFrame()
        p3m = pd.to_numeric(df['perf_3m'], errors='coerce')
        p1w = pd.to_numeric(df['perf_1w'], errors='coerce')
        mask = p3m.notna() & p1w.notna() & (p3m < float(max_perf_3m)) & (p1w > float(min_perf_1w))
        return cls._filter_and_sort(df, mask, sort_by='perf_3m', ascending=True)

    @classmethod
    def get_mm200_discount_signals(cls, df: pd.DataFrame, max_dist_sma200: float = -10.0,
                                   min_obs: int = 200) -> pd.DataFrame:
        """Signal 7 — Décote sur MM200 : cours / MM200 - 1 < -10 %, triées par décote croissante."""
        if df is None or df.empty or 'dist_sma200' not in df.columns:
            return pd.DataFrame()
        dist200 = pd.to_numeric(df['dist_sma200'], errors='coerce')
        mask = dist200.notna() & (dist200 < float(max_dist_sma200))
        if 'obs_count' in df.columns:
            mask = mask & (pd.to_numeric(df['obs_count'], errors='coerce').fillna(0) >= int(min_obs))
        return cls._filter_and_sort(df, mask, sort_by='dist_sma200', ascending=True)

    @classmethod
    def get_mm50_crossover_signals(cls, df: pd.DataFrame, lookback_sessions: int = None,
                                   min_obs: int = 50) -> pd.DataFrame:
        """Signal 8 — Croisement MM50 : cours au-dessus de la MM50, triés du croisement le plus récent au plus ancien."""
        if df is None or df.empty or not {'sma50_cross_days', 'dist_sma50'}.issubset(df.columns):
            return pd.DataFrame()
        cross_days = pd.to_numeric(df['sma50_cross_days'], errors='coerce')
        dist50 = pd.to_numeric(df['dist_sma50'], errors='coerce')
        mask = cross_days.notna() & (cross_days >= 0) & dist50.notna() & (dist50 > 0)
        if lookback_sessions is not None:
            max_days_ago = max(0, int(lookback_sessions) - 1)
            mask = mask & (cross_days <= max_days_ago)
        if 'obs_count' in df.columns:
            mask = mask & (pd.to_numeric(df['obs_count'], errors='coerce').fillna(0) >= int(min_obs))
        sort_cols = ['sma50_cross_days', 'perf_1w'] if 'perf_1w' in df.columns else ['sma50_cross_days']
        sort_asc = [True, False] if 'perf_1w' in df.columns else [True]
        out = cls._filter_and_sort(df, mask, sort_by=sort_cols, ascending=sort_asc)
        if not out.empty and 'sma50_cross_days' in out.columns:
            out['sma50_cross_days'] = pd.to_numeric(out['sma50_cross_days'], errors='coerce').round(0).astype('Int64')
        return out

    @classmethod
    def get_drawdown_52w_signals(cls, df: pd.DataFrame, max_dd_52w: float = -25.0) -> pd.DataFrame:
        """Signal 9 — Drawdown 52 semaines : recul actuel < -25 % depuis le plus haut 52S."""
        if df is None or df.empty or 'dd_52w' not in df.columns:
            return pd.DataFrame()
        dd = pd.to_numeric(df['dd_52w'], errors='coerce')
        mask = dd.notna() & (dd < float(max_dd_52w))
        return cls._filter_and_sort(df, mask, sort_by='dd_52w', ascending=True)

    @classmethod
    def get_high_dividend_signals(cls, df: pd.DataFrame, min_div_yield: float = 5.0) -> pd.DataFrame:
        """Signal 10 — Dividende > 5 % : rendement estimé > 5 % (forward plus bas -> coupon plus élevé)."""
        if df is None or df.empty:
            return pd.DataFrame()
        col_yld = 'div_ref_yield' if 'div_ref_yield' in df.columns else 'div_2027_yield'
        if col_yld not in df.columns:
            return pd.DataFrame()
        yld = pd.to_numeric(df[col_yld], errors='coerce')
        mask = yld.notna() & (yld > float(min_div_yield))
        return cls._filter_and_sort(df, mask, sort_by=col_yld, ascending=False)

    @classmethod
    def compute_all_signals(cls, screener_df: pd.DataFrame, only_stocks: bool = True,
                            countries=None, sectors=None, mm50_lookback_sessions: int = None) -> dict:
        """Calcule et retourne tous les tableaux de signaux actifs sur le périmètre choisi."""
        base_df = cls.filter_universe_scope(
            screener_df, only_stocks=only_stocks, countries=countries, sectors=sectors
        )
        return {
            'universe': base_df,
            'rebond': cls.get_rebond_signals(base_df),
            'mm200_discount': cls.get_mm200_discount_signals(base_df),
            'mm50_crossover': cls.get_mm50_crossover_signals(base_df, lookback_sessions=mm50_lookback_sessions),
            'drawdown_52w': cls.get_drawdown_52w_signals(base_df),
            'high_dividend': cls.get_high_dividend_signals(base_df),
        }


# ==============================================================================
# 5. COUCHE REPORTING : NexoPptxGenerator & ExcelReportGenerator
# ==============================================================================

class NexoPptxGenerator:
    """Générateur de la présentation client PowerPoint native NEXO."""

    @staticmethod
    def hex_to_rgb(hex_str: str) -> RGBColor:
        hex_str = hex_str.lstrip('#')
        if hex_str == "gray":
            return RGBColor(128, 128, 128)
        return RGBColor(*tuple(int(hex_str[i:i+2], 16) for i in (0, 2, 4)))

    @staticmethod
    def set_text(obj, text: str):
        tf = getattr(obj, 'text_frame', None)
        if tf is None or not tf.paragraphs:
            return
        p = tf.paragraphs[0]
        if p.runs:
            p.runs[0].text = str(text)
            for r in p.runs[1:]:
                r.text = ''
        else:
            p.text = str(text)

    @classmethod
    def create_presentation(cls, asset_name: str, desc: str, left_data: list,
                            nexo_data: list, right_df: pd.DataFrame, fig,
                            template_name: str = "template_nexo.pptx") -> io.BytesIO:
        template_path = os.path.join(os.path.dirname(__file__), template_name)
        if not os.path.exists(template_path):
            prs = Presentation()
            prs.slides.add_slide(prs.slide_layouts[6])
            buf = io.BytesIO()
            prs.save(buf)
            buf.seek(0)
            return buf

        prs = Presentation(template_path)
        slide = prs.slides[0]

        try:
            cls.set_text(slide.shapes[1].shapes[0], asset_name)
        except Exception:
            pass

        try:
            cls.set_text(slide.shapes[2], desc)
        except Exception:
            pass

        table_left, table_nexo, table_right, chart_shape = None, None, None, None
        for shape in slide.shapes:
            if shape.has_table:
                cols = len(shape.table.columns)
                if cols == 2:
                    table_left = shape.table
                elif cols == 3:
                    table_nexo = shape.table
                elif cols >= 4:
                    table_right = shape.table
            elif shape.shape_type == 3:
                chart_shape = shape

        # Table gauche (Spot, décrément, dividende)
        try:
            if table_left:
                for r in range(len(table_left.rows)):
                    if r < len(left_data):
                        row_data = left_data[r]
                        for c, val in enumerate(row_data):
                            if c < len(table_left.columns):
                                cls.set_text(table_left.cell(r, c), val)
                    else:
                        for c in range(len(table_left.columns)):
                            cls.set_text(table_left.cell(r, c), "")
        except Exception:
            pass

        # Table centrale (Score NEXO™)
        if nexo_data and table_nexo:
            try:
                if len(table_nexo.rows) > 1 and len(table_nexo.columns) >= 2:
                    cls.set_text(table_nexo.cell(1, 1), "Poids du Décrément")
                for c, item in enumerate(nexo_data):
                    val, color_hex = item
                    if c < len(table_nexo.columns):
                        cell = table_nexo.cell(2, c)
                        cls.set_text(cell, val)
                        if cell.text_frame.paragraphs and cell.text_frame.paragraphs[0].runs:
                            cell.text_frame.paragraphs[0].runs[0].font.color.rgb = cls.hex_to_rgb(color_hex)
            except Exception:
                pass

        # Table droite (Performance / Volatilité / Sharpe / Drawdown)
        try:
            if table_right:
                rows, cols = right_df.shape
                for r in range(rows):
                    for c in range(cols):
                        if r + 1 < len(table_right.rows) and c < len(table_right.columns):
                            val = right_df.iloc[r, c]
                            if val != "MERGE":
                                cls.set_text(table_right.cell(r + 1, c), val)
        except Exception:
            pass

        # Graphique Base 100
        try:
            if chart_shape and fig is not None:
                left, top, width, height = chart_shape.left, chart_shape.top, chart_shape.width, chart_shape.height
                img_bytes = fig.to_image(format="png", width=600, height=350)
                img_buffer = io.BytesIO(img_bytes)

                sp = chart_shape._element
                sp.getparent().remove(sp)
                slide.shapes.add_picture(img_buffer, left, top, width, height)
        except Exception:
            pass

        buf = io.BytesIO()
        prs.save(buf)
        buf.seek(0)
        return buf


class ExcelReportGenerator:
    """Générateur de classeurs Excel multi-onglets structurés."""

    @staticmethod
    def create_report(dfs_dict: dict, figs_dict: dict = None) -> io.BytesIO:
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine='xlsxwriter') as writer:
            workbook = writer.book
            worksheet = workbook.add_worksheet('Rapport')
            row = 0
            for title, df in dfs_dict.items():
                worksheet.write(row, 0, title)
                row += 1
                df.to_excel(writer, sheet_name='Rapport', startrow=row, index=False)
                row += len(df) + 2

            if figs_dict:
                for title, fig in figs_dict.items():
                    try:
                        img_bytes = fig.to_image(format="png", width=800, height=500)
                        img_buffer = io.BytesIO(img_bytes)
                        worksheet.write(row, 0, title)
                        row += 1
                        worksheet.insert_image(row, 0, title, {'image_data': img_buffer})
                        row += 26
                    except Exception as e:
                        worksheet.write(row, 0, f"Erreur export image {title}: {e}")
                        row += 2
        buffer.seek(0)
        return buffer


class PptxReportGenerator:
    """Générateur de rapports PowerPoint multi-slides standards."""

    @staticmethod
    def create_report(dfs_dict: dict, figs_dict: dict, title: str = "Rapport") -> io.BytesIO:
        prs = Presentation()
        title_slide = prs.slides.add_slide(prs.slide_layouts[0])
        title_slide.shapes.title.text = title

        for df_title, df in dfs_dict.items():
            slide = prs.slides.add_slide(prs.slide_layouts[5])
            slide.shapes.title.text = df_title
            rows, cols = df.shape
            table_shape = slide.shapes.add_table(rows + 1, cols, Inches(1), Inches(2), Inches(8), Inches(0.4 * (rows + 1))).table
            for c, col_name in enumerate(df.columns):
                table_shape.cell(0, c).text = str(col_name)
            for r in range(rows):
                for c in range(cols):
                    val = df.iloc[r, c]
                    if pd.isna(val):
                        val = "N/A"
                    elif isinstance(val, float):
                        val = f"{val:.4f}"
                    table_shape.cell(r + 1, c).text = str(val)

        for fig_title, fig in figs_dict.items():
            slide = prs.slides.add_slide(prs.slide_layouts[5])
            slide.shapes.title.text = fig_title
            try:
                img_bytes = fig.to_image(format="png", width=800, height=500)
                img_buffer = io.BytesIO(img_bytes)
                slide.shapes.add_picture(img_buffer, Inches(1), Inches(1.5), width=Inches(8))
            except Exception as e:
                txBox = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(1))
                txBox.text_frame.text = f"Erreur export image: {e}"

        buf = io.BytesIO()
        prs.save(buf)
        buf.seek(0)
        return buf


# ==============================================================================
# ALIASES DE RÉTRO-COMPATIBILITÉ DIRECTE
# ==============================================================================

create_excel_report = ExcelReportGenerator.create_report
create_pptx_report = PptxReportGenerator.create_report
create_nexo_presentation_pptx = NexoPptxGenerator.create_presentation
extract_decrement = DecrementAnalytics.extract_decrement
color_score = DecrementAnalytics.color_score


# ==============================================================================
# 6. AFFICHAGE INSTITUTIONNEL : Matrice de Corrélation Tabulaire Classique
# ==============================================================================

def render_classic_corr_table(corr_df: pd.DataFrame, assets_df: pd.DataFrame = None) -> str:
    """Génère une table HTML classique et institutionnelle pour la matrice de corrélation."""
    cols = list(corr_df.columns)

    ticker_map = {}
    if assets_df is not None and 'ticker_bloomberg' in assets_df.columns:
        for _, row in assets_df.iterrows():
            name = str(row.get('name', ''))
            disp = str(row.get('display_name', name))
            tb = str(row.get('ticker_bloomberg', ''))
            if tb and tb != 'nan' and tb != 'None':
                ticker_map[disp] = tb
                ticker_map[name] = tb

    html = ['<div style="overflow-x: auto; max-width: 100%; margin-top: 15px; margin-bottom: 25px;">']
    html.append('<table style="width:100%; border-collapse: collapse; font-family: -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, Helvetica, Arial, sans-serif; font-size: 13px; text-align: center; border: 1px solid #cbd5e1;">')

    # En-têtes strictement en HAUT
    html.append('<thead><tr style="background-color: #143F6A; color: white;">')
    html.append('<th style="padding: 10px 12px; border: 1px solid #22578A; text-align: left; min-width: 180px; font-weight: 600;">Actifs</th>')
    for c in cols:
        tb = ticker_map.get(c, '')
        header_text = tb if tb else ((c[:18] + '...') if len(c) > 18 else c)
        html.append(f'<th style="padding: 10px 8px; border: 1px solid #22578A; font-weight: 600; min-width: 100px;" title="{c}">{header_text}</th>')
    html.append('</tr></thead><tbody>')

    for r in cols:
        html.append('<tr>')
        short_r = (r[:26] + '...') if len(r) > 26 else r
        tb_r = ticker_map.get(r, '')
        label_r = f"{short_r} ({tb_r})" if tb_r and tb_r not in short_r else short_r
        html.append(f'<td style="padding: 9px 12px; border: 1px solid #e2e8f0; font-weight: 600; text-align: left; background-color: #f8fafc; color: #143F6A;" title="{r}">{label_r}</td>')

        for c in cols:
            val = corr_df.loc[r, c]
            if r == c or pd.isna(val) or val >= 0.9999:
                bg = "#f1f5f9"
                txt_color = "#475569"
                weight = "600"
                val_str = "1.00"
            else:
                weight = "600"
                val_str = f"{val:+.2f}"
                if val >= 0:
                    alpha = min(0.35, float(val) * 0.35)
                    bg = f"rgba(20, 63, 106, {alpha:.2f})"
                    txt_color = "#143F6A"
                else:
                    alpha = min(0.35, abs(float(val)) * 0.35)
                    bg = f"rgba(220, 53, 69, {alpha:.2f})"
                    txt_color = "#991b1b"
            tooltip = f"Corrélation ({r} / {c}) : {val_str}"
            html.append(f'<td style="padding: 9px 8px; border: 1px solid #e2e8f0; background-color: {bg}; color: {txt_color}; font-weight: {weight}; font-variant-numeric: tabular-nums;" title="{tooltip}">{val_str}</td>')
        html.append('</tr>')

    html.append('</tbody></table>')
    html.append('<div style="font-size: 11px; color: #64748b; margin-top: 8px; text-align: right;">Matrice des corrélations de Pearson (-1.00 à +1.00) calculées sur la base des rendements quotidiens communs.</div>')
    html.append('</div>')
    return ''.join(html)


# ==============================================================================
# 7. MÉTRIQUES SUR SÉRIES BRUTES (déplacées depuis app.py — code strictement identique)
# ==============================================================================

def series_perf_ann(prices: pd.Series, days: int):
    if prices is None or prices.empty: return np.nan
    cutoff = prices.index.max() - pd.Timedelta(days=days)
    p = prices[prices.index >= cutoff]
    if len(p) < 2: return np.nan
    tot = (p.iloc[-1] / p.iloc[0]) - 1
    years = days/365
    if years <= 1: return tot * 100
    return ((1 + tot)**(1/years) - 1) * 100

def series_vol(prices: pd.Series, days: int):
    if prices is None or prices.empty: return np.nan
    cutoff = prices.index.max() - pd.Timedelta(days=days)
    p = prices[prices.index >= cutoff]
    if len(p) < 2: return np.nan
    rets = p.pct_change().dropna()
    return rets.std() * np.sqrt(252) * 100

def series_max_drawdown(prices: pd.Series, days: int):
    if prices is None or prices.empty: return np.nan
    cutoff = prices.index.max() - pd.Timedelta(days=days)
    p = prices[prices.index >= cutoff]
    if len(p) < 2: return np.nan
    roll_max = p.cummax()
    dd = (p - roll_max) / roll_max
    return dd.min() * 100

def series_sharpe(prices: pd.Series, days: int):
    if prices is None or prices.empty: return np.nan
    ret = series_perf_ann(prices, days)
    v = series_vol(prices, days)
    if pd.isna(ret) or pd.isna(v) or v == 0: return np.nan
    return ret / v

def series_corr(asset_prices: pd.Series, benchmark_prices: pd.Series, days: int):
    if benchmark_prices is None or benchmark_prices.empty: return np.nan
    common = asset_prices.index.intersection(benchmark_prices.index)
    cutoff = common.max() - pd.Timedelta(days=days)
    common = common[common >= cutoff]
    if len(common) < 2: return np.nan
    ret_a = asset_prices.loc[common].pct_change().dropna()
    ret_b = benchmark_prices.loc[common].pct_change().dropna()
    if len(ret_a) < 2: return np.nan
    return ret_a.corr(ret_b) * 100

def period_vol(p_series: pd.Series) -> float:
    rets = p_series.pct_change().dropna()
    return float(rets.std() * np.sqrt(252) * 100.0) if len(rets) > 1 else np.nan

def period_drawdown(p_series: pd.Series) -> float:
    cummax = p_series.cummax()
    return float(((p_series - cummax) / cummax).min() * 100.0) if len(p_series) > 0 else np.nan

def rolling_vol_series(p_series: pd.Series, window: int = 252) -> pd.Series:
    asset_returns = p_series.pct_change()
    return asset_returns.rolling(window=window, min_periods=window).std() * np.sqrt(252) * 100
