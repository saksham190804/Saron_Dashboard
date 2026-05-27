from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

from src.analytics import (
    TRADING_WINDOWS,
    best_lead_lag_table,
    changes,
    correlation_matrix,
    current_zscore_heatmap,
    event_study,
    filter_date_range,
    lead_lag_correlations,
    normalized_index,
    regime_filter,
    rolling_zscore,
    summary_stats_table,
)
from src.backtest import backtest_mean_reversion
from src.charts import (
    bar_chart,
    event_study_chart,
    heatmap,
    line_chart,
    pnl_chart,
    residual_chart,
    rolling_beta_chart,
    scatter_with_regression,
    styled_numeric_table,
    zscore_heatmap,
)
from src.data_cleaning import missing_value_table, to_csv_bytes
from src.data_loader import load_config, load_project_data, missing_tables
from src.instruments import split_by_type
from src.regressions import overfitting_warning, rolling_ols_one_factor, static_ols
from src.signals import DEFAULT_WEIGHTS, generate_trade_candidates


APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.yaml"


st.set_page_config(
    page_title="SARON / EURIBOR RV Dashboard",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_data(show_spinner="Loading and cleaning market data...")
def cached_load_project(config_path: str, data_dir: str, alignment_method: str):
    config = load_config(config_path)
    config.setdefault("data", {})["directory"] = data_dir
    return load_project_data(config, alignment_method=alignment_method), config


def dataframe_download_button(label: str, df: pd.DataFrame, filename: str, key: str):
    if df is not None and not df.empty:
        st.download_button(label, data=to_csv_bytes(df), file_name=filename, mime="text/csv", key=key)


def get_market_parts(project):
    saron_parts = split_by_type(project.saron.mapping, project.saron.data) if project.saron is not None else {}
    euribor_parts = split_by_type(project.euribor.mapping, project.euribor.data) if project.euribor is not None else {}
    return saron_parts, euribor_parts


def apply_main_date_filter(df: pd.DataFrame, start_date, end_date) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    return filter_date_range(df, start=start_date, end=end_date)


def market_monitor(md, market_label: str, z_window: int, start_date, end_date):
    if md is None:
        st.warning(f"{market_label} data was not loaded.")
        return
    parts = split_by_type(md.mapping, md.data)
    st.subheader(f"{market_label} Market Monitor")
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        inst_type = st.selectbox(
            f"{market_label} instrument type",
            ["Spreads + flies", "Outrights", "Spreads", "Flies"],
            key=f"{market_label}_inst_type",
        )
    source_key = {
        "Spreads + flies": "spread_fly",
        "Outrights": "outrights",
        "Spreads": "spreads",
        "Flies": "flies",
    }[inst_type]
    df = apply_main_date_filter(parts.get(source_key, pd.DataFrame()), start_date, end_date)
    if df.empty:
        st.info("No columns available for this instrument type.")
        return
    with c2:
        max_default = min(6, len(df.columns))
        default_cols = list(df.columns[:max_default])
        selected_cols = st.multiselect("Instruments", list(df.columns), default=default_cols, key=f"{market_label}_cols")
    with c3:
        normalize = st.checkbox("Show indexed chart", value=False, key=f"{market_label}_normalize")
    with c4:
        show_daily = st.checkbox("Show daily changes", value=True, key=f"{market_label}_daily")

    selected_cols = selected_cols or list(df.columns[:max_default])
    selected = df[selected_cols]
    y_title = "Price" if source_key == "outrights" else "bps"
    chart_df = normalized_index(selected) if normalize else selected
    st.plotly_chart(line_chart(chart_df, f"{market_label} {inst_type}", "Index = 100" if normalize else y_title), use_container_width=True)
    if show_daily:
        st.plotly_chart(line_chart(changes(selected), f"Daily changes: {market_label} {inst_type}", "Daily change (price/bps)"), use_container_width=True)

    st.markdown("#### Rolling z-scores and percentiles")
    z = rolling_zscore(selected, z_window)
    st.plotly_chart(line_chart(z, f"{z_window}d rolling z-scores", "z-score"), use_container_width=True)
    stats_table = summary_stats_table(selected, lookback_for_z=z_window)
    st.dataframe(styled_numeric_table(stats_table), use_container_width=True, hide_index=True)
    heat = current_zscore_heatmap(selected, window=z_window)
    st.plotly_chart(zscore_heatmap(heat, f"Current {market_label} z-score heatmap"), use_container_width=True)

    with st.expander(f"{market_label} data-quality details"):
        st.write("Warnings")
        for msg in md.warnings:
            st.warning(msg) if "warning" in msg.lower() or "No critical" not in msg else st.info(msg)
        st.write("Missing values")
        st.dataframe(styled_numeric_table(missing_value_table(md.data), 4), use_container_width=True, hide_index=True)


def overview_section(project, alignment_method: str):
    st.subheader("Data Overview and Quality Check")
    st.caption("The loader detects date columns, instrument groups and units, then builds a mapping table that can be overridden in config.yaml.")
    st.markdown(f"**Current alignment method:** `{alignment_method}`. Forward-fill, when selected, is applied to levels only; returns and changes are recomputed afterward.")
    st.dataframe(project.loaded_files, use_container_width=True, hide_index=True)

    c1, c2 = st.columns([2, 1])
    with c1:
        st.markdown("#### Column mapping and unit conversion")
        if project.mapping_table.empty:
            st.info("No classified mapping table was generated.")
        else:
            cols = ["market", "column", "instrument_type", "display_name", "source_unit", "display_unit", "multiplier_to_display", "unit_rationale", "unit_warning"]
            shown = [c for c in cols if c in project.mapping_table.columns]
            st.dataframe(styled_numeric_table(project.mapping_table[shown], 4), use_container_width=True, hide_index=True)
    with c2:
        st.markdown("#### Aligned dataset")
        st.metric("Aligned observations", len(project.aligned))
        st.metric("Aligned columns", project.aligned.shape[1] if not project.aligned.empty else 0)
        if not project.aligned.empty:
            st.write(f"Date range: {project.aligned.index.min().date()} to {project.aligned.index.max().date()}")
            dataframe_download_button("Download cleaned aligned dataset", project.aligned, "cleaned_aligned_saron_euribor.csv", "dl_aligned_overview")

    st.markdown("#### Warnings")
    for md in [project.saron, project.euribor]:
        if md is None:
            continue
        with st.expander(f"{md.market} warnings and audit trail", expanded=False):
            for msg in md.warnings:
                st.warning(msg) if "No critical" not in msg else st.info(msg)
            st.write("Audit trail")
            st.write(pd.DataFrame({"step": md.audit_trail}))

    st.markdown("#### Missing values by dataset")
    for name, table in missing_tables(project).items():
        with st.expander(name):
            st.dataframe(styled_numeric_table(table, 4), use_container_width=True, hide_index=True)

    if project.chf_metadata is not None and not project.chf_metadata.empty:
        with st.expander("Auxiliary CHF data sheets"):
            st.dataframe(project.chf_metadata, use_container_width=True, hide_index=True)


def impact_section(project, start_date, end_date, z_window: int, rolling_window: int, max_lag: int):
    st.subheader("EURIBOR Impact on SARON")
    saron_parts, euribor_parts = get_market_parts(project)
    saron_sf = apply_main_date_filter(saron_parts.get("spread_fly", pd.DataFrame()), start_date, end_date)
    euribor_sf = apply_main_date_filter(euribor_parts.get("spread_fly", pd.DataFrame()), start_date, end_date)
    if saron_sf.empty or euribor_sf.empty:
        st.warning("Need SARON and EURIBOR spread/fly data for impact analytics.")
        return

    with st.expander("Sign convention and lead-lag interpretation", expanded=True):
        st.markdown(
            "3-month spread = contract i minus contract i+1. 3-month fly = left leg minus 2×middle leg plus right leg. "
            "Positive lead-lag means EURIBOR moved first and SARON followed; negative lead-lag means SARON moved first."
        )

    c1, c2, c3 = st.columns(3)
    with c1:
        corr_type = st.selectbox("Correlation basis", ["Levels", "Daily changes", "Weekly changes", "Monthly changes"], index=1)
    period = {"Levels": 0, "Daily changes": 1, "Weekly changes": 5, "Monthly changes": 21}[corr_type]
    with c2:
        max_rows = st.slider("Max instruments in matrix", 5, 40, min(25, max(len(saron_sf.columns), len(euribor_sf.columns))))
    with c3:
        matrix_height = st.slider("Matrix height", 350, 900, 600)

    corr = correlation_matrix(saron_sf.iloc[:, :max_rows], euribor_sf.iloc[:, :max_rows], change_periods=period)
    st.plotly_chart(heatmap(corr, f"{corr_type} correlation: SARON vs EURIBOR", zmin=-1, zmax=1, height=matrix_height), use_container_width=True)

    st.markdown("#### Pair analysis")
    # Default to strongest daily-change pair in the displayed matrix.
    daily_corr = correlation_matrix(saron_sf, euribor_sf, change_periods=1)
    if daily_corr.notna().any().any():
        abs_corr = daily_corr.abs()
        default_saron = abs_corr.max(axis=1).idxmax()
        default_proxy = abs_corr.loc[default_saron].idxmax()
    else:
        default_saron = saron_sf.columns[0]
        default_proxy = euribor_sf.columns[0]
    c1, c2 = st.columns(2)
    with c1:
        target = st.selectbox("SARON spread/fly", list(saron_sf.columns), index=list(saron_sf.columns).index(default_saron), key="impact_target")
    with c2:
        proxy = st.selectbox("EURIBOR proxy", list(euribor_sf.columns), index=list(euribor_sf.columns).index(default_proxy), key="impact_proxy")

    y = saron_sf[target]
    x = euribor_sf[proxy]
    result = static_ols(y, x.rename(proxy), robust=st.checkbox("Use robust standard errors", value=False))
    if result.params.empty:
        st.warning("Not enough overlapping observations for regression.")
        return
    current_x = x.dropna().iloc[-1]
    alpha = float(result.params.get("const", np.nan))
    beta = float(result.params.get(proxy, np.nan))
    fair_value = alpha + beta * float(current_x)
    current_y = float(y.dropna().iloc[-1])
    residual = current_y - fair_value
    res_std = float(result.residuals.std(ddof=0)) if not result.residuals.empty else np.nan
    residual_z = residual / res_std if res_std and res_std > 0 else np.nan

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("OLS beta", f"{beta:.3f}" if pd.notna(beta) else "n/a")
    m2.metric("R-squared", f"{result.rsquared:.2%}" if pd.notna(result.rsquared) else "n/a")
    m3.metric("Fair value", f"{fair_value:.2f} bps" if pd.notna(fair_value) else "n/a")
    m4.metric("Residual z-score", f"{residual_z:.2f}" if pd.notna(residual_z) else "n/a")

    st.dataframe(styled_numeric_table(result.summary_table.reset_index().rename(columns={"index": "variable"})), use_container_width=True, hide_index=True)
    diag = pd.concat([result.fitted.rename("fitted"), result.residuals.rename("residual")], axis=1)
    diag["residual_z"] = rolling_zscore(diag["residual"], z_window)
    c1, c2 = st.columns(2)
    with c1:
        st.plotly_chart(scatter_with_regression(y, x, f"{target} vs {proxy}"), use_container_width=True)
    with c2:
        st.plotly_chart(residual_chart(diag, f"Residual: {target} vs {proxy}"), use_container_width=True)

    rolling = rolling_ols_one_factor(y, x, window=rolling_window)
    st.plotly_chart(rolling_beta_chart(rolling, f"{rolling_window}d rolling beta/R²: {target} vs {proxy}"), use_container_width=True)

    st.markdown("#### Lead-lag analysis")
    ll = lead_lag_correlations(saron_sf[[target]].diff(), euribor_sf.diff(), max_lag=max_lag)
    pivot = ll.pivot_table(index="euribor", columns="lag", values="correlation")
    st.plotly_chart(heatmap(pivot, f"Lead-lag correlations for {target}", zmin=-1, zmax=1, height=520), use_container_width=True)
    best = best_lead_lag_table(ll)
    st.dataframe(styled_numeric_table(best), use_container_width=True, hide_index=True)

    st.markdown("#### Multi-factor EURIBOR regression")
    default_multi = [proxy]
    factors = st.multiselect("EURIBOR explanatory variables", list(euribor_sf.columns), default=default_multi)
    if factors:
        multi = static_ols(y, euribor_sf[factors])
        st.info(overfitting_warning(multi.nobs, len(factors)))
        c1, c2 = st.columns([1, 2])
        with c1:
            st.metric("Multi-factor R²", f"{multi.rsquared:.2%}" if pd.notna(multi.rsquared) else "n/a")
            st.metric("Adjusted R²", f"{multi.adj_rsquared:.2%}" if pd.notna(multi.adj_rsquared) else "n/a")
            dataframe_download_button("Download regression summary", multi.summary_table, "regression_summary.csv", "dl_reg_summary")
        with c2:
            st.dataframe(styled_numeric_table(multi.summary_table.reset_index().rename(columns={"index": "variable"})), use_container_width=True, hide_index=True)
        multi_diag = pd.concat([multi.fitted.rename("fitted"), multi.residuals.rename("residual")], axis=1)
        multi_diag["residual_z"] = rolling_zscore(multi_diag["residual"], z_window)
        st.plotly_chart(residual_chart(multi_diag, "Multi-factor residual and z-score"), use_container_width=True)


def scanner_section(project, start_date, end_date, base_config):
    st.subheader("Relative Value and Trade Scanner")
    st.caption("Candidate trades are generated from historical relationships and dislocation metrics. They are not guaranteed recommendations.")
    saron_parts, euribor_parts = get_market_parts(project)
    saron_sf = apply_main_date_filter(saron_parts.get("spread_fly", pd.DataFrame()), start_date, end_date)
    euribor_sf = apply_main_date_filter(euribor_parts.get("spread_fly", pd.DataFrame()), start_date, end_date)
    if saron_sf.empty or euribor_sf.empty:
        st.warning("Need SARON and EURIBOR spread/fly data for scanner.")
        return pd.DataFrame()

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        regime = st.selectbox("Regime", ["Full history", "Last 1 year", "Last 6 months", "Custom date range"], key="scanner_regime")
    with c2:
        lookback = st.selectbox("Regression/z lookback", [60, 120, 250], index=1, key="scanner_lookback")
    with c3:
        entry_z = st.number_input("Entry residual z", value=float(base_config.get("signals", {}).get("entry_z", 2.0)), step=0.1, key="scanner_entry")
    with c4:
        include_all = st.checkbox("Show below-threshold candidates", value=True)

    c5, c6, c7 = st.columns(3)
    with c5:
        exit_z = st.number_input("Exit z", value=float(base_config.get("signals", {}).get("exit_z", 0.5)), step=0.1, key="scanner_exit")
    with c6:
        stop_z = st.number_input("Stop z", value=float(base_config.get("signals", {}).get("stop_z", 3.0)), step=0.1, key="scanner_stop")
    with c7:
        tc = st.number_input("Transaction cost (bps)", value=float(base_config.get("signals", {}).get("transaction_cost_bps", 0.0)), step=0.1, key="scanner_tc")

    if regime == "Custom date range":
        s_reg = saron_sf
        e_reg = euribor_sf
    else:
        s_reg = regime_filter(saron_sf, regime)
        e_reg = regime_filter(euribor_sf, regime)

    with st.expander("Confidence score weights"):
        weights = {}
        cols = st.columns(3)
        for i, (name, default) in enumerate(DEFAULT_WEIGHTS.items()):
            weights[name] = cols[i % 3].slider(name.replace("_", " "), 0.0, 1.0, float(base_config.get("score_weights", {}).get(name, default)), 0.01)
        st.caption("Weights are normalized internally, so they do not need to sum exactly to 1.")

    candidates = generate_trade_candidates(
        s_reg,
        e_reg,
        entry_z=entry_z,
        exit_z=exit_z,
        stop_z=stop_z,
        lookback=int(lookback),
        lead_lag_days=int(base_config.get("signals", {}).get("lead_lag_days", 10)),
        max_holding=int(base_config.get("signals", {}).get("max_holding_days", 30)),
        transaction_cost_bps=float(tc),
        weights=weights,
        include_below_threshold=include_all,
    )
    if candidates.empty:
        st.info("No scanner candidates found with the current filters.")
        return candidates

    cols = [
        "confidence_score",
        "relationship_status",
        "setup_type",
        "rich_cheap_label",
        "trade_type",
        "instrument",
        "suggested_direction",
        "current_level",
        "fair_value",
        "regression_residual",
        "residual_z",
        "z_score",
        "percentile_1y",
        "euribor_proxy",
        "euribor_beta",
        "rolling_correlation",
        "rolling_beta_stability",
        "best_lag",
        "lead_lag_interpretation",
        "catch_up_bps",
        "backtest_hit_ratio",
        "backtest_max_drawdown_bps",
        "backtest_avg_holding_days",
        "entry_level",
        "target_level",
        "stop_level",
        "main_rationale",
        "main_risks",
    ]
    shown = [c for c in cols if c in candidates.columns]
    st.dataframe(styled_numeric_table(candidates[shown], 3), use_container_width=True, hide_index=True)
    dataframe_download_button("Download current trade signals", candidates, "current_trade_signals.csv", "dl_trade_signals")

    top = candidates.iloc[0]
    st.markdown("#### Top candidate detail")
    c1, c2, c3 = st.columns(3)
    c1.metric("Candidate", f"{top['instrument']} vs {top['euribor_proxy']}")
    c2.metric("Confidence score", f"{top['confidence_score']:.0f}/100")
    c3.metric("Residual z-score", f"{top['residual_z']:.2f}" if pd.notna(top["residual_z"]) else "n/a")
    st.write(f"**Rationale:** {top['main_rationale']}")
    st.write(f"**Risks:** {top['main_risks']}")
    return candidates


def backtest_section(project, start_date, end_date, base_config):
    st.subheader("Backtesting")
    saron_parts, euribor_parts = get_market_parts(project)
    saron_sf = apply_main_date_filter(saron_parts.get("spread_fly", pd.DataFrame()), start_date, end_date)
    euribor_sf = apply_main_date_filter(euribor_parts.get("spread_fly", pd.DataFrame()), start_date, end_date)
    if saron_sf.empty or euribor_sf.empty:
        st.warning("Need SARON and EURIBOR spread/fly data for backtesting.")
        return
    c1, c2, c3 = st.columns(3)
    with c1:
        s_inst = st.selectbox("SARON instrument", list(saron_sf.columns), key="bt_saron")
    with c2:
        e_proxy = st.selectbox("EURIBOR proxy", list(euribor_sf.columns), key="bt_euribor")
    with c3:
        lookback = st.selectbox("Rolling regression lookback", [60, 120, 180, 250], index=1, key="bt_lookback")
    c4, c5, c6, c7 = st.columns(4)
    with c4:
        entry_z = st.number_input("Entry z-score", value=float(base_config.get("signals", {}).get("entry_z", 2.0)), step=0.1, key="bt_entry")
    with c5:
        exit_z = st.number_input("Exit z-score", value=float(base_config.get("signals", {}).get("exit_z", 0.5)), step=0.1, key="bt_exit")
    with c6:
        stop_z = st.number_input("Stop z-score", value=float(base_config.get("signals", {}).get("stop_z", 3.0)), step=0.1, key="bt_stop")
    with c7:
        max_holding = st.number_input("Max holding days", value=int(base_config.get("signals", {}).get("max_holding_days", 30)), min_value=1, step=1, key="bt_maxhold")
    tc = st.number_input("Transaction cost per trade side (bps)", value=float(base_config.get("signals", {}).get("transaction_cost_bps", 0.0)), step=0.1, key="bt_tc")

    res = backtest_mean_reversion(
        saron_sf[s_inst],
        euribor_sf[e_proxy],
        lookback=int(lookback),
        entry_z=float(entry_z),
        exit_z=float(exit_z),
        stop_z=float(stop_z),
        max_holding=int(max_holding),
        transaction_cost_bps=float(tc),
    )
    st.markdown("#### Backtest results")
    st.dataframe(styled_numeric_table(res.stats, 4), use_container_width=True, hide_index=True)
    st.info(f"Current open signal: {res.current_signal}")
    st.plotly_chart(pnl_chart(res.signal_data, f"Backtest P&L: {s_inst} vs {e_proxy}"), use_container_width=True)

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("##### Trade list")
        st.dataframe(styled_numeric_table(res.trades, 4), use_container_width=True, hide_index=True)
        dataframe_download_button("Download backtest trades", res.trades, "backtest_trades.csv", "dl_bt_trades")
    with c2:
        st.markdown("##### Signal data")
        st.dataframe(styled_numeric_table(res.signal_data.tail(50), 4), use_container_width=True)
        dataframe_download_button("Download backtest signal data", res.signal_data, "backtest_signal_data.csv", "dl_bt_signal")


def meeting_impact_section(project, start_date, end_date):
    st.subheader("Meeting Impact Analysis")
    st.caption("The uploaded PNGs are displayed as reference visuals. If meeting_dates.csv exists, the app builds an event study from the time series.")
    if project.meeting_images:
        for p in project.meeting_images:
            st.image(str(p), caption=p.name, use_container_width=True)
    else:
        st.info("No meeting-impact PNG files found in the data folder.")

    data_dir = Path(project.meeting_images[0].parent) if project.meeting_images else Path("data")
    event_file = data_dir / "meeting_dates.csv"
    saron_parts, euribor_parts = get_market_parts(project)
    combined = pd.concat(
        [
            saron_parts.get("spread_fly", pd.DataFrame()).add_prefix("SARON "),
            euribor_parts.get("spread_fly", pd.DataFrame()).add_prefix("EURIBOR "),
        ],
        axis=1,
        join="inner",
    ).sort_index()
    combined = apply_main_date_filter(combined, start_date, end_date)

    if event_file.exists() and not combined.empty:
        events = pd.read_csv(event_file)
        cols = st.multiselect("Event study instruments", list(combined.columns), default=list(combined.columns[: min(6, len(combined.columns))]))
        window = st.slider("Event window", 1, 15, 5)
        study = event_study(combined, events, cols, window=window)
        st.plotly_chart(event_study_chart(study["average"], "Average move around meetings"), use_container_width=True)
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("Average paths")
            st.dataframe(styled_numeric_table(study["average"], 4), use_container_width=True, hide_index=True)
        with c2:
            st.markdown("Meeting-day move distribution")
            st.dataframe(styled_numeric_table(study["distribution"], 4), use_container_width=True, hide_index=True)
    else:
        st.info("No meeting_dates.csv file was found. Add one to the data folder to enable event-study analytics.")
        sample = pd.DataFrame(
            {
                "date": ["2026-03-20"],
                "central_bank": ["SNB"],
                "event_name": ["Policy meeting"],
                "expected_move": [0.0],
                "actual_move": [0.0],
                "notes": ["Add your notes here"],
            }
        )
        st.dataframe(sample, use_container_width=True, hide_index=True)
        st.download_button("Download meeting_dates.csv template", data=sample.to_csv(index=False).encode("utf-8"), file_name="meeting_dates.csv", mime="text/csv")


def main():
    st.title("SARON 3M Spreads & Flies — EURIBOR Impact Dashboard")
    st.caption("Professional trading dashboard for SARON 3-month spreads/flies, EURIBOR impact, relative value scanning and backtesting.")

    base_config = load_config(CONFIG_PATH)
    default_data_dir = str((APP_DIR / base_config.get("data", {}).get("directory", "data")).resolve())
    st.sidebar.header("Controls")
    data_dir = st.sidebar.text_input("Data folder", value=default_data_dir)
    alignment_method = st.sidebar.selectbox("Date alignment", ["inner", "left", "forward_fill", "outer"], index=0)
    project, config = cached_load_project(str(CONFIG_PATH), data_dir, alignment_method)

    if project.aligned.empty:
        st.error("No aligned SARON/EURIBOR data could be loaded. Check data folder and config.yaml.")
        st.stop()

    min_date = project.aligned.index.min().date()
    max_date = project.aligned.index.max().date()
    date_range = st.sidebar.date_input("Date range", value=(min_date, max_date), min_value=min_date, max_value=max_date)
    if isinstance(date_range, tuple) and len(date_range) == 2:
        start_date, end_date = date_range
    else:
        start_date, end_date = min_date, max_date

    z_choice = st.sidebar.selectbox("Z-score window", [20, 60, 120, 250, "Custom"], index=1)
    z_window = st.sidebar.number_input("Custom z-score window", min_value=10, max_value=1000, value=60, step=5) if z_choice == "Custom" else int(z_choice)
    rolling_window = st.sidebar.selectbox("Rolling beta/correlation window", [60, 120, 180, 250], index=1)
    max_lag = st.sidebar.slider("Lead-lag max business days", min_value=1, max_value=30, value=int(config.get("signals", {}).get("lead_lag_days", 10)))

    tabs = st.tabs(
        [
            "1 Data Overview",
            "2 SARON Monitor",
            "3 EURIBOR Monitor",
            "4 EURIBOR Impact",
            "5 Trade Scanner",
            "6 Backtesting",
            "7 Meeting Impact",
        ]
    )

    with tabs[0]:
        overview_section(project, alignment_method)
    with tabs[1]:
        market_monitor(project.saron, "SARON", z_window, start_date, end_date)
    with tabs[2]:
        market_monitor(project.euribor, "EURIBOR", z_window, start_date, end_date)
    with tabs[3]:
        impact_section(project, start_date, end_date, z_window, int(rolling_window), int(max_lag))
    with tabs[4]:
        scanner_section(project, start_date, end_date, config)
    with tabs[5]:
        backtest_section(project, start_date, end_date, config)
    with tabs[6]:
        meeting_impact_section(project, start_date, end_date)


if __name__ == "__main__":
    main()
