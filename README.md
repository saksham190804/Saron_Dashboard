# SARON / EURIBOR Relative-Value Dashboard

This project is a local Streamlit + Plotly dashboard for trading and monitoring SARON 3-month spreads and 3-month flies versus EURIBOR 3-month spreads and flies.

The dashboard is designed to answer:

1. Which EURIBOR 3-month spread or fly has the strongest historical relationship with each SARON 3-month spread or fly?
2. Does EURIBOR lead SARON, and by how many days?
3. What is the current beta-adjusted fair value of each SARON spread/fly versus EURIBOR?
4. Is SARON currently rich or cheap versus EURIBOR?
5. Which SARON spreads or flies are most dislocated versus their own history?
6. Which SARON spreads or flies are most dislocated versus EURIBOR?
7. Which trades have the best historical backtest profile?
8. Which trades are supported by both z-score and EURIBOR impact analysis?
9. Which trades should be avoided because the relationship is unstable?
10. What are the main risks around meeting dates?

## File structure

```text
saron_dashboard_project/
  app.py
  requirements.txt
  README.md
  config.yaml
  src/
    __init__.py
    data_loader.py
    data_cleaning.py
    instruments.py
    analytics.py
    regressions.py
    signals.py
    backtest.py
    charts.py
  data/
    CHF_DATA.xlsx
    Euribor_Data.csv
    Saron_Data.csv
    Saron 3month fly meeting impact.png
    Saron 3month spread meeting impact.png
    Saron 6month fly meeting impact.png
    Saron 6month spread meeting impact.png
```

## Installation

From the project folder:

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Run the dashboard

```bash
streamlit run app.py
```

The app expects the market files in the `data/` folder by default. You can also use the sidebar **Data folder** field to point the app at another local folder.

## Data files expected

The included `config.yaml` maps the uploaded files as follows:

| Dataset | File | Date column | Main columns detected |
|---|---|---|---|
| SARON | `Saron_Data.csv` | `Timestamp` | `FSR1`-`FSR15`, `3MS_1`-`3MS_14`, `3MF_1`-`3MF_13` |
| EURIBOR | `Euribor_Data.csv` | `Timestamp` | `ER1`-`ER20`, `3MS_1`-`3MS_19`, `3MF_1`-`3MF_18` |
| CHF auxiliary | `CHF_DATA.xlsx` | `Date` | `Open`, `High`, `Low`, `Close` |
| Meeting visuals | PNG files | n/a | Displayed in the Meeting Impact tab |

The loader also supports CSV and Excel input. It inspects sheets, headers, date columns and numeric columns, then builds a mapping table in the Data Overview tab.

## How to edit `config.yaml` if mapping is wrong

The app auto-detects columns, but explicit config values take priority. Edit these blocks:

```yaml
markets:
  saron:
    date_column: Timestamp
    columns:
      outrights: [FSR1, FSR2, FSR3]
      spreads: [3MS_1, 3MS_2]
      flies: [3MF_1]
  euribor:
    date_column: Timestamp
    columns:
      outrights: [ER1, ER2, ER3]
      spreads: [3MS_1, 3MS_2]
      flies: [3MF_1]
```

If a column is already in basis points, override its unit conversion:

```yaml
markets:
  saron:
    unit_overrides:
      3MS_1:
        input_unit: bps
        display_unit: bps
        multiplier_to_display: 1
```

If spreads/flies are not in the source files, the app can build them from outrights:

```yaml
build_from_outrights:
  enabled: true
  spread_multiplier_to_bps: 100
  fly_multiplier_to_bps: 100
```

For STIR futures, a 0.01 price-point move equals 1 bp, so price-point spreads/flies are displayed as `value * 100` bps by default.

## Dashboard sections

### 1. Data Overview and Quality Check

Shows loaded files, detected sheets, date ranges, observation counts, missing values, unit detection, column classifications and warning panels for stale data, duplicate dates, missing dates and suspicious jumps.

Date alignment choices:

- `inner`: dates common to SARON and EURIBOR.
- `left`: keep SARON dates and join EURIBOR.
- `outer`: keep all dates.
- `forward_fill`: outer join, forward-fill levels only. Returns are always recomputed after alignment.

### 2. SARON Market Monitor

Charts and tables for SARON outrights, 3-month spreads, 3-month flies, daily changes, rolling z-scores, current levels, changes, percentiles and current z-score heatmaps.

### 3. EURIBOR Market Monitor

Same monitor for EURIBOR outrights, spreads and flies.

### 4. EURIBOR Impact on SARON

Includes:

- Level, daily-change, weekly-change and monthly-change correlation matrices.
- Lead-lag heatmaps from -10 to +10 business days by default.
- Static OLS regression: `SARON = alpha + beta * EURIBOR + residual`.
- Rolling beta and rolling R-squared.
- Regression residual and residual z-score.
- Multi-factor regression with coefficients, t-stats, p-values, R-squared and adjusted R-squared.
- Scatter plot with regression line and current point.

Lead-lag interpretation:

- Positive lag: EURIBOR moved first and SARON followed.
- Negative lag: SARON moved first.
- Zero lag: same-day relationship.

### 5. Relative Value and Trade Scanner

Generates candidate trades. These are not guaranteed recommendations.

Candidate types include:

- SARON spread steepener/flattener.
- SARON fly long/short.
- SARON vs EURIBOR beta-adjusted relative-value trade.
- EURIBOR-led SARON catch-up setup.

The scanner shows current level, historical mean, standalone z-score, percentile, EURIBOR proxy, beta, regression residual, residual z-score, rolling correlation, rolling beta stability, lead-lag signal, suggested direction, entry, target, stop, historical hit ratio, max drawdown, average holding period, confidence score, rationale and risks.

Confidence score formula:

```text
Confidence score =
  25% absolute residual z-score strength
+ 20% rolling correlation strength
+ 20% rolling beta stability
+ 15% lead-lag confirmation
+ 10% historical backtest hit rate
+ 10% current percentile extremity
```

The dashboard sidebar/section controls let you change thresholds and weights.

### 6. Backtesting

Simple mean-reversion residual backtest with out-of-sample-style rolling regression:

- Fit rolling regression using only prior observations.
- Enter long SARON when residual z-score is below `-entry_z`.
- Enter short SARON when residual z-score is above `+entry_z`.
- Exit when residual z-score mean-reverts inside the exit threshold.
- Stop when residual z-score breaches stop threshold.
- Also exit at maximum holding period.
- P&L is close-to-close SARON level change times position minus transaction costs.

Backtest output includes cumulative P&L, trade list, win rate, average win, average loss, Sharpe ratio, max drawdown, average holding period, number of trades and current open signal.

### 7. Meeting Impact Analysis

Displays the uploaded SARON meeting-impact PNG reference charts.

To enable event-study analytics, add a `meeting_dates.csv` file to `data/` with this format:

```csv
date,central_bank,event_name,expected_move,actual_move,notes
2026-03-20,SNB,Policy meeting,0,0,Add notes here
```

The dashboard will then build T-minus/T-plus event studies, average pre/post moves and meeting-day move distributions for selected SARON/EURIBOR spread/fly instruments.

## Key formulas

### 3-month spread

```text
Spread_i = Contract_i - Contract_{i+1}
```

### 3-month fly

```text
Fly_i = Contract_i - 2 * Contract_{i+1} + Contract_{i+2}
```

### Rolling z-score

```text
z_t = (x_t - rolling_mean_t) / rolling_std_t
```

For backtests, the rolling mean/std are shifted so the signal uses only past information.

### Static fair value

```text
SARON_t = alpha + beta * EURIBOR_t + residual_t
fair_value_t = alpha + beta * EURIBOR_t
residual_t = SARON_t - fair_value_t
residual_z_t = residual_t / stdev(residual)
```

### Catch-up signal

```text
EURIBOR_move = EURIBOR_t - EURIBOR_{t-3}
expected_SARON_move = beta * EURIBOR_move
actual_SARON_move = SARON_t - SARON_{t-3}
catch_up = expected_SARON_move - actual_SARON_move
```

If lead-lag analysis indicates EURIBOR leads SARON and catch-up is large, the scanner flags a potential SARON catch-up setup.

## Notes and assumptions to review

- Uploaded SARON/EURIBOR outrights look like futures prices.
- Uploaded `3MS_*` and `3MF_*` values look like price/rate points and are converted to bps with `* 100`.
- Some longer-dated SARON columns contain missing values or spreadsheet `#VALUE!` strings in early history; these are converted to `NaN` and surfaced in Data Overview.
- The CHF Excel file is treated as auxiliary OHLC data because it does not contain SARON/EURIBOR spread/fly columns.
- The scanner ranks opportunities with transparent historical evidence, but it does not guarantee profitability.
