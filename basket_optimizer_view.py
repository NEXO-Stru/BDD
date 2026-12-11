"""
basket_optimizer_view.py
========================
Vue Streamlit dédiée à l'Optimisateur de Basket : classement des paniers
équipondérés par prime de put panier indicative (score de coupon vendable).

Deux modes de constitution du pool :
- filtre d'univers (pays / secteur / devise / recherche), restreint aux actions
  disposant d'une prime de put 5Y 60% ;
- sélection manuelle des actions, l'optimisateur travaillant uniquement
  sur les actions choisies (celles sans prime sont ignorées et signalées).

Le calcul (fenêtre de corrélation, énumération) est délégué à
BasketPutOptimizer (basket_put_engine.py) — aucun calcul ne vit ici.
"""

import pandas as pd
import streamlit as st

from basket_put_engine import (
    BasketPutOptimizer,
    MAX_EXHAUSTIVE_COMBINATIONS,
)
from financial_core import render_classic_corr_table


def render_basket_optimizer_view(repo, assets_df, prices_pivot):
    st.markdown("<h1 class='main-header'>Optimisateur de Basket</h1>", unsafe_allow_html=True)
    st.markdown(
        "Classement des paniers équipondérés par **prime de put panier indicative** : "
        "le score combine les primes de put 5A 60% des actions (données de marché) avec la "
        "structure de corrélation historique de leurs rendements quotidiens. "
        "**Plus le score est élevé, plus le coupon vendable sur un produit structuré est élevé.**"
    )

    optimizer = BasketPutOptimizer(assets_df, prices_pivot)
    eligible = optimizer.get_eligible_actions()

    if eligible.empty:
        st.warning("Aucune action de l'univers ne dispose d'une prime de put 5A 60% en base. "
                   "L'optimisateur ne peut pas fonctionner.")
        st.stop()
        return

    if 'display_name' in eligible.columns:
        disp = eligible['display_name'].astype(str)
    else:
        disp = eligible['name'].fillna('Inconnu').astype(str) + " (" + eligible['ticker_bloomberg'].fillna('').astype(str) + ")"
    id_to_disp = dict(zip(eligible['asset_id'], disp))
    disp_to_id = dict(zip(disp, eligible['asset_id']))

    # --------------------------------------------------------------------------
    # 1. CONSTITUTION DU POOL (filtre ou sélection manuelle)
    # --------------------------------------------------------------------------
    mode = st.radio(
        "Mode de sélection du pool",
        ["Filtre d'univers", "Sélection manuelle"],
        horizontal=True,
        key="basket_opt_mode"
    )

    pool_df = pd.DataFrame()
    excluded_ids = []

    if mode == "Filtre d'univers":
        sectors_list = sorted([str(x) for x in eligible['sector'].dropna().unique() if str(x).strip()])
        countries_list = sorted([str(x) for x in eligible['country'].dropna().unique() if str(x).strip()])
        currencies_list = sorted([str(x) for x in eligible['currency'].dropna().unique() if str(x).strip()])

        search_query = st.text_input(
            "Recherche rapide (Nom, Ticker Bloomberg, ISIN) :",
            "",
            key="basket_opt_search"
        ).strip().lower()

        col_f1, col_f2, col_f3 = st.columns(3)
        with col_f1:
            sel_sectors = st.multiselect("Secteur", options=sectors_list, key="basket_opt_sectors")
        with col_f2:
            sel_countries = st.multiselect("Pays", options=countries_list, key="basket_opt_countries")
        with col_f3:
            sel_currencies = st.multiselect("Devise", options=currencies_list, key="basket_opt_currencies")

        pool_df = optimizer.build_pool_from_filters(
            repo,
            base_df=assets_df,
            search_query=search_query,
            sel_sectors=sel_sectors,
            sel_countries=sel_countries,
            sel_currencies=sel_currencies
        )
    else:
        selected_names = st.multiselect(
            f"Actions du pool ({len(disp_to_id)} disponibles avec prime de put) :",
            options=sorted(disp_to_id.keys()),
            key="basket_opt_manual_select"
        )
        chosen_ids = [disp_to_id[n] for n in selected_names]
        pool_df, excluded_ids = optimizer.build_pool_from_selection(chosen_ids)
        if excluded_ids:
            st.warning(f"{len(excluded_ids)} action(s) sélectionnée(s) ignorée(s) : aucune prime de put disponible.")

    if pool_df.empty:
        st.info("Aucune action dans le pool : ajustez les filtres ou sélectionnez des actions manuellement.")
        st.stop()
        return

    pool_ids = pool_df['asset_id'].tolist()
    st.markdown(
        f"<span class='status-badge'><b>{len(pool_ids)}</b> action(s) dans le pool — "
        f"{len(eligible)} actions éligibles au total (avec prime de put)</span>",
        unsafe_allow_html=True
    )

    # --------------------------------------------------------------------------
    # 2. PARAMÈTRES
    # --------------------------------------------------------------------------
    max_n = min(len(pool_ids), 15)
    col_n, col_k = st.columns(2)
    with col_n:
        n_assets = st.slider(
            "Taille du panier (N)",
            min_value=2,
            max_value=max(2, max_n),
            value=min(8, max(2, max_n)),
            key="basket_opt_n"
        )
    with col_k:
        top_k = st.slider(
            "Nombre de paniers affichés (top-K)",
            min_value=1,
            max_value=50,
            value=10,
            key="basket_opt_topk"
        )

    nb_comb = BasketPutOptimizer.count_baskets(len(pool_ids), n_assets)
    if nb_comb <= MAX_EXHAUSTIVE_COMBINATIONS:
        st.caption(f"**{nb_comb:,}** paniers possibles — énumération exhaustive du classement.".replace(",", " "))
    else:
        st.caption(
            f"**{nb_comb:,}** paniers possibles — au-delà du seuil d'énumération, "
            f"repli sur une heuristique gloutonne améliorée par échanges locaux.".replace(",", " ")
        )

    if len(pool_ids) < n_assets:
        st.warning(f"Le pool ({len(pool_ids)} actions) est plus petit que la taille de panier demandée ({n_assets}).")
        st.stop()
        return

    # --------------------------------------------------------------------------
    # 3. LANCEMENT
    # --------------------------------------------------------------------------
    if st.button("Optimiser", type="primary", key="basket_opt_run"):
        progress = st.progress(0.0, text="Calcul de la matrice de corrélation...")

        def _progress_cb(frac):
            progress.progress(min(1.0, frac), text="Énumération des paniers...")

        try:
            corr, info = optimizer.compute_correlation_matrix(pool_ids)
            progress.progress(0.02, text="Énumération des paniers...")
            results, method = optimizer.enumerate_baskets(
                pool_ids, corr, n_assets, top_k=top_k, progress_callback=_progress_cb
            )
        except ValueError as e:
            progress.empty()
            st.error(str(e))
            st.stop()
            return
        progress.empty()

        st.session_state['basket_opt_results'] = {
            'results': results,
            'corr': corr,
            'info': info,
            'method': method,
            'pool_df': pool_df,
            'n_assets': n_assets,
            'id_to_disp': id_to_disp,
        }

    # --------------------------------------------------------------------------
    # 4. RÉSULTATS
    # --------------------------------------------------------------------------
    if 'basket_opt_results' not in st.session_state:
        st.info("Réglez le pool et les paramètres, puis lancez **Optimiser**.")
        return

    res = st.session_state['basket_opt_results']
    results = res['results']
    corr = res['corr']
    info = res['info']
    id_to_disp = res['id_to_disp']

    if results.empty:
        st.warning("Aucun panier résultat.")
        return

    # Informations sur la fenêtre de corrélation
    st.markdown("<div class='section-title'>Fenêtre de corrélation</div>", unsafe_allow_html=True)
    st.markdown(
        f"Historique commun : **{info['start'].strftime('%d/%m/%Y')} → {info['end'].strftime('%d/%m/%Y')}** "
        f"({info['n_days']} séances, {info['n_returns']} rendements quotidiens)"
    )
    if info['short_history']:
        st.warning(
            "⚠️ Historique commun disponible inférieur à 1 an : les corrélations estimées sont "
            "moins fiables statistiquement. Le classement reste calculé avec les données disponibles."
        )
    if info['psd_repaired']:
        st.caption("Matrice de corrélation légèrement réparée pour garantir sa cohérence mathématique (PSD).")

    # Classement
    st.markdown("<div class='section-title'>Classement des paniers (score décroissant)</div>", unsafe_allow_html=True)
    display_cols = ['rang', 'score_put_panier', 'borne_haute_somme_primes',
                    'taux_diversification', 'corr_moyenne_panier', 'n_actifs', 'composantes']
    st.dataframe(
        results[display_cols].style.format({
            'score_put_panier': "{:.3f} %",
            'borne_haute_somme_primes': "{:.3f} %",
            'taux_diversification': "{:.3f}",
            'corr_moyenne_panier': "{:.3f}",
        }, na_rep="N/A"),
        use_container_width=True,
        hide_index=True,
        height=min(35 + 35 * len(results), 420)
    )
    st.caption(
        "**Score** = prime de put panier indicative (1/N · sqrt(Σputᵢ² + 2Σρᵢⱼ·putᵢ·putⱼ)) · "
        "**Borne haute** = moyenne des primes (atteinte si toutes corrélations = 1) · "
        "**Taux de diversification** = Score / Borne haute."
    )

    # --------------------------------------------------------------------------
    # 5. FICHE DÉTAIL D'UN PANIER
    # --------------------------------------------------------------------------
    st.markdown("<div class='section-title'>Détail d'un panier</div>", unsafe_allow_html=True)
    options = [
        f"N°{int(r['rang'])} — score {r['score_put_panier']:.3f}% — {r['composantes'][:80]}"
        for _, r in results.iterrows()
    ]
    choice = st.selectbox("Panier :", options=options, key="basket_opt_detail_choice")
    chosen_rank = options.index(choice) + 1
    row = results[results['rang'] == chosen_rank].iloc[0]
    chosen_ids = row['asset_ids']

    col_d1, col_d2, col_d3, col_d4 = st.columns(4)
    col_d1.metric("Score put panier", f"{row['score_put_panier']:.3f} %")
    col_d2.metric("Borne haute (somme des primes / N)", f"{row['borne_haute_somme_primes']:.3f} %")
    col_d3.metric("Taux de diversification", f"{row['taux_diversification']:.3f}")
    col_d4.metric("Corrélation moyenne", f"{row['corr_moyenne_panier']:.3f}")

    detail_df = pd.DataFrame({
        'Action': [id_to_disp.get(a, str(a)) for a in chosen_ids],
        'Prime put 5A 60% (%)': row['primes'],
    })
    st.dataframe(detail_df.style.format({'Prime put 5A 60% (%)': "{:.2f}"}), hide_index=True,
                 use_container_width=True)

    # Matrice de corrélation du panier (composantes seules)
    corr_named = corr.loc[chosen_ids, chosen_ids].rename(index=id_to_disp, columns=id_to_disp)
    st.markdown("Matrice de corrélation des composantes (rendements quotidiens, fenêtre commune) :")
    st.markdown(render_classic_corr_table(corr_named, assets_df=assets_df), unsafe_allow_html=True)
