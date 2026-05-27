# Data inspection summary

## Files and formats

| File | Format | Rows / sheets | Main contents |
|---|---:|---:|---|
| `Saron_Data.csv` | CSV | 615 rows, 45 columns | SARON futures outrights, 3m spreads, 3m flies |
| `Euribor_Data.csv` | CSV | 616 rows, 60 columns | EURIBOR futures outrights, 3m spreads, 3m flies |
| `CHF_DATA.xlsx` | Excel | 1 sheet: `QH Charts (1)` | Auxiliary CHF OHLC series |
| `Saron 3month fly meeting impact.png` | PNG | 1988 x 315 px | Reference meeting-impact chart |
| `Saron 3month spread meeting impact.png` | PNG | 2004 x 309 px | Reference meeting-impact chart |
| `Saron 6month fly meeting impact.png` | PNG | 2005 x 308 px | Reference meeting-impact chart |
| `Saron 6month spread meeting impact.png` | PNG | 1985 x 319 px | Reference meeting-impact chart |

## SARON data

- File: `Saron_Data.csv`
- Date column: `Timestamp`
- Date range: `2024-01-02` to `2026-05-22`
- Observations: 615 unique dates
- Duplicate dates: 0
- Frequency: daily/business-daily with weekend gaps
- SARON outrights detected: `FSR1` to `FSR15`
- SARON 3m spreads detected: `3MS_1` to `3MS_14`
- SARON 3m flies detected: `3MF_1` to `3MF_13`
- Main missing-value issue: longer-dated SARON series have limited early history and some spreadsheet `#VALUE!` entries, converted to `NaN` by the dashboard.

## EURIBOR data

- File: `Euribor_Data.csv`
- Date column: `Timestamp`
- Date range: `2024-01-02` to `2026-05-22`
- Observations: 616 unique dates
- Duplicate dates: 0
- Frequency: daily/business-daily with weekend gaps
- EURIBOR outrights detected: `ER1` to `ER20`
- EURIBOR 3m spreads detected: `3MS_1` to `3MS_19`
- EURIBOR 3m flies detected: `3MF_1` to `3MF_18`
- Main missing-value issue: first row/one observation is missing for many outright and derived columns.

## CHF auxiliary data

- File: `CHF_DATA.xlsx`
- Sheet: `QH Charts (1)`
- Date column: `Date`
- Date range: `2024-01-02` to `2026-05-25`
- Observations: 626
- Columns: `Open`, `High`, `Low`, `Close`
- Assumption: used as auxiliary CHF context only, not as the main SARON spread/fly source.

## Unit assumptions

- SARON/EURIBOR outright columns look like STIR futures prices because levels are around 97-100.
- SARON/EURIBOR spread/fly columns look like futures price/rate-point differences because typical values are around `0.01` to `0.50`.
- The dashboard displays spread/fly columns in basis points using `display_bps = source_value * 100`.
- If any source file already stores spread/fly columns in bps, override the multiplier in `config.yaml`.

## Important assumptions

- Sign convention is consistent across SARON and EURIBOR: `Spread_i = Contract_i - Contract_{i+1}`, `Fly_i = Contract_i - 2 * Contract_{i+1} + Contract_{i+2}`.
- Default analytics use an inner join by date.
- Forward-fill alignment, if selected, is applied only to levels; returns/changes are recalculated after alignment.
- Trade scanner rows are candidate trades only, not guaranteed profitable recommendations.
