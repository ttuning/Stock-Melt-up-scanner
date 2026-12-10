# [Melt-Up Lifecycle Scanner](https://ttuning.github.io/Stock-Melt-up-scanner/)

A Python stock scanner that discovers emerging uptrends across a broad watchlist and tracks their lifecycle from initial trend formation through deterioration and breakdown. It generates an interactive, color-coded HTML dashboard for daily research.

The objective is not to pick bottoms or predict the next market move. It is to identify stocks already establishing an uptrend, monitor them consistently, and recognize when the trend weakens. The scanner does not place trades or calculate actual portfolio returns.

## What's new in V9.2

- Replaces the original percentage-gain and volatility entry thresholds with a 50-day moving average (50-DMA) lifecycle.
- Introduces WATCH and consecutive-session trend confirmation.
- Uses repeated red days and the 20-DMA to identify deterioration before a 50-DMA breakdown.
- Adds trading-volume diagnostics and positive volume spikes near a crossover.
- Supports single-ticker historical replay with date ranges.
- Restores interactive sorting, filtering, grouping and holdings-first display through `scanner_dashboard.py`.
- Displays compact signal icons with hover explanations instead of a wide reason column.
- Includes the current daily bar after 5 PM Eastern, when available.

## Lifecycle rules

The raw stage is determined by consecutive completed sessions closing strictly above the 50-DMA.

| Raw stage | Consecutive closes above 50-DMA |
| --- | ---: |
| NORMAL | 0 |
| WATCH | 1–4 |
| EARLY | 5–9 |
| DEVELOPING | 10–19 |
| CONFIRMED | 20 or more |

At least 50 daily adjusted closes are required to evaluate the lifecycle. Longer-window indicators may remain blank until enough history exists.

The displayed **Stage** incorporates deterioration and lifecycle history. During an active lifecycle, the following rules are evaluated in priority order:

| Condition | Result |
| --- | --- |
| Three or more consecutive closes below 50-DMA | ENDED |
| One or two consecutive closes below 50-DMA | BREAKDOWN |
| Close exactly equal to 50-DMA | COOLING |
| Below 20-DMA with repeated red days | EXHAUSTION |
| Three or more consecutive closes below 20-DMA | COOLING |
| Below 20-DMA or repeated red days | Downgrade raw stage by one level; WATCH becomes COOLING |
| None of the above | Raw stage |

Repeated red days means **three consecutive red sessions or five red sessions in the last seven**. A red session is a decline in adjusted close relative to the preceding session, not necessarily a red intraday candle.

After ENDED, a new close above the 50-DMA starts a new lifecycle. Before a lifecycle has started, stocks not above the 50-DMA are NORMAL. INSUFFICIENT indicates fewer than 50 usable closes; NO DATA indicates an analysis failure.

Recovery is possible without ending a lifecycle. The current stage can improve immediately when deterioration conditions clear. A crossover or CONFIRMED stage does not guarantee strong returns: even a flat or declining stock can remain above its 50-DMA.

### Understanding the stage columns

- **Raw Stage:** uninterrupted 50-DMA streak classification before deterioration rules.
- **Stage:** current lifecycle classification after deterioration rules; the primary dashboard status.
- **Highest Stage:** highest raw level reached during the tracked lifecycle.
- **Entry Stage:** currently identical to Raw Stage; retained in history and replay for compatibility.
- **Days in Stage:** consecutive sessions in the current displayed stage.

### Signal icons

| Icon | Meaning |
| --- | --- |
| ↑ | New or upgraded trend stage |
| ↓ | Downgrade or transition to COOLING |
| ↻ | Recovery from COOLING, EXHAUSTION or BREAKDOWN |
| ⚠ | Transition to EXHAUSTION |
| ↓↓ | Transition to BREAKDOWN |
| ✕ | Transition to ENDED |
| — | No displayed stage change, or inactive/unavailable status |

Hover over the icon for the current stage explanation. The full Stage Change Reason is retained in scan history and historical replay. Icons compare the latest session with the previous session, not the previous time the scanner ran.

## Indicators and diagnostics

| Metric | Meaning |
| --- | --- |
| Day %, 20D %, 60D % | Adjusted-close price returns over 1, 20 and 60 sessions |
| Above 20/50/200DMA % | Percentage distance from each simple moving average |
| RSI | 14-period Wilder-style exponentially smoothed relative strength index |
| RSI >75 Days | Consecutive sessions with RSI strictly above 75 |
| Vol Ratio | Annualized 20-session log-return volatility divided by the median of the preceding 252 volatility readings |
| Above/Below 50DMA Days | Consecutive closes strictly above/below the 50-DMA |
| Above 50DMA Days 20D | Number of closes above the 50-DMA in the last 20 sessions |
| Below 20DMA Days | Consecutive closes below the 20-DMA |
| 20DMA / 50DMA Slope % | Percentage change in the moving average over 10 sessions |
| Red/Green Days | Consecutive and recent declining/rising adjusted-close sessions |
| Up/Down Volume 10D / 20D | Total volume on rising sessions divided by total volume on declining sessions |
| Largest Up/Down Volume 10D | Largest daily volume on rising/declining sessions within the last 10 sessions |
| Positive Volume Near Cross | Positive-price session with volume at or above the 90th percentile of the preceding 60 sessions, within 10 sessions before or after a 50-DMA crossover |
| OBV / OBV Change 10D | Cumulative signed volume and 10-session signed-volume sum |
| Volume Status | OK or MISSING for the current session's volume |

**Vol Ratio is price volatility, not trading volume.** Volume diagnostics, RSI, moving-average slopes, 200-DMA distance and return percentages provide context; they do not independently determine the V9.2 lifecycle stage. MACD is not part of the lifecycle algorithm.

The positive-volume flag remains associated with the most recent crossover until another crossover resets it. Missing volume or a zero down-volume denominator can produce blank ratios. A blank value does not necessarily mean zero.

### Lifecycle performance

- First Detected and Alert Price: date and adjusted close of the initial WATCH session.
- Gain Since Alert %: current adjusted close relative to alert price.
- Peak Price and Peak Gain %: highest adjusted close and associated gain during the active lifecycle.
- Drawdown %: current adjusted close relative to the tracked peak.
- Days Active: number of sessions tracked during the lifecycle, including its ending session.

The alert and peak remain available after ENDED until a new lifecycle begins; the active-session count and peak stop updating while inactive. These are research measurements, not realized trading returns or gains relative to your actual purchase price.

## Setup

Install Python and dependencies:

```powershell
python -m pip install pandas numpy yfinance Jinja2
```

Use pandas 2.1 or newer for the report formatting methods. Newer pandas versions may warn that `float_precision` is deprecated; V9.2 still uses that argument when reading certain cached files.

Place the following files in the same folder:

| File | Purpose |
| --- | --- |
| `Scanner_v9_2.py` | Main scanner |
| `scanner_dashboard.py` | Required interactive dashboard enhancement module |
| `Watchlist.csv` | Required ticker universe |
| `Holdings.csv` | Optional holdings, included and pinned first |
| `StockGroups.csv` | Optional sector, industry group and theme classifications |
| `StockPriceHistory.zip` | Existing price cache, if available; generated on download otherwise |

Watchlist and holdings files require a `Ticker` column:

```csv
Ticker
AAPL
AMD
GOOG
MU
NVDA
QQQ
SPY
```

Tickers are normalized to uppercase and deduplicated. Holdings are included even if absent from the watchlist. Other holdings columns are not used for portfolio return calculations.

Example `StockGroups.csv`:

```csv
Ticker,Sector,Group,Theme
NVDA,Technology,Semiconductors,AI Infrastructure
MU,Technology,Semiconductors,Memory
QQQ,ETF,Index ETF,Nasdaq 100
SPY,ETF,Index ETF,S&P 500
```

These classifications are user-maintained labels, not automatic sector assignments. Missing classifications appear as Unclassified. Add or remove stocks and ETFs through the watchlist rather than editing the scanner's internal seed list.

## Daily operation

```powershell
# Update prices, generate dashboard and open browser
python Scanner_v9_2.py

# Run unattended without opening a browser
python Scanner_v9_2.py --no-browser

# Recalculate using existing cached prices
python Scanner_v9_2.py --offline

# Request fresh five-year history for active tickers
python Scanner_v9_2.py --refresh

# Display available options
python Scanner_v9_2.py --help
```

## Interactive dashboard

Open `MeltUpScanner_v9.html` in a browser. The dashboard supports:

- Ticker search and stage filtering.
- Clickable column headings for ascending/descending sorting.
- Grouping by theme, industry group or sector, with an optional group filter.
- Holdings pinned above the remaining stocks.
- Expandable group stage summary and visible-stock count.
- Compact signal icons with hover explanations.
- Clickable ticker symbols opening Yahoo Finance in a new tab. With the latest dashboard URL edit, these open the chart page directly (`/quote/TICKER/chart/`).

The supplied dashboard enhancement originally used a V8.3 HTML title and a fixed stage-summary list that omitted WATCH. Update that list to include WATCH if you want its own summary column; the dynamic stage filter already includes stages present in the data.

## Historical replay

Replay the lifecycle of one ticker using cached historical prices, without downloading data or modifying the production cache:

```powershell
python Scanner_v9_2.py --ticker ZS --replay-start 2026-06-01

python Scanner_v9_2.py --ticker GOOG --replay-start 2026-04-01 --replay-end 2026-10-31

python Scanner_v9_2.py --ticker RPD --replay-start 2026-01-01 --no-browser
```

Both `--ticker` and `--replay-start` are required for single-ticker replay. The end date is inclusive and defaults to the latest eligible calendar date. Calculations use available history before the requested start date for indicator warm-up and lifecycle context; only the requested interval is displayed.

Replay produces CSV and HTML files and prints a compact session-by-session table. It includes raw and displayed stages, stage changes, explanations and volume diagnostics.

An alternative CSV or single-CSV ZIP source can be supplied with `--replay`:

```powershell
python Scanner_v9_2.py --ticker ZS --replay-start 2026-06-01 --replay StockPriceHistory.zip
```

The source needs Date, Ticker and Adj Close (or Price). Volume is needed for volume diagnostics. A trimmed scan-history file is not equivalent to the full price cache and may produce different lifecycle results.

The older full-watchlist replay mode also remains available:

```powershell
python Scanner_v9_2.py --replay MeltUpHistory_v9.zip --no-browser
```

Unlike single-ticker replay, this mode regenerates the normal dashboard and scan-history ZIP, so use a separate working folder if you need to preserve those outputs.

## Generated files and storage

| Output | Contents |
| --- | --- |
| `MeltUpScanner_v9.html` | Latest interactive dashboard |
| `StockPriceHistory.zip` | Full retained price cache, containing `StockPriceHistory.csv` |
| `MeltUpHistory_v9.zip` | Latest 350 scan rows per ticker, containing `MeltUpHistory_v9.csv` |
| `Replay_v9_<TICKER>_<START>_<END>.csv` | Single-ticker replay data |
| `Replay_v9_<TICKER>_<START>_<END>.html` | Single-ticker replay report |

The price cache retains OHLC, adjusted close, volume, dividends and splits when supplied by Yahoo Finance. Calculations use unrounded prices; scan-history and replay CSV output uses four decimal places. The 350-row limit applies to scan history only, not the full price cache.

An existing uncompressed `StockPriceHistory.csv` is migrated automatically on normal cache reads if no ZIP exists; the original is retained. The ZIP takes precedence thereafter. Existing V8 scan-history files are not needed for V9.2 and are not overwritten.

Initial downloads request five years of history. Normal updates request a 14-calendar-day overlap before the latest cached date. Material changes to overlapping raw or adjusted closes trigger a fresh five-year download for that ticker. Cached tickers removed from the watchlist remain in historical output but are not normally downloaded or displayed in the current dashboard.

## Data timing and limitations

Data comes from Yahoo Finance through `yfinance`. Calculations use adjusted daily closes; premarket and after-hours bars are not requested. Before 5 PM New York time, the current calendar date is excluded. At or after 5 PM it becomes eligible if Yahoo has supplied a bar. This cutoff is a timing convention, not a guarantee that Yahoo has finalized its data.

The report identifies offline operation, update failures, missing data and tickers older than the newest available ticker in the report. Check the displayed session date: a relative-date warning cannot detect when every ticker is equally stale.

## Running automatically

For GitHub Actions, Windows Task Scheduler or another scheduler, use:

```powershell
python Scanner_v9_2.py --no-browser
```

Schedule after 5 PM Eastern to include the latest session when available. Install dependencies, make the input CSVs and dashboard module available, preserve the updated price cache between runs, and publish or retain `MeltUpScanner_v9.html` as appropriate. Scheduling, cache persistence and GitHub Pages publishing are configured externally; the scanner does not create those workflows itself.

## Validation and known limitations

V9.2 is an experimental trend-following research tool, not a validated trading strategy. Historical replay helps inspect behavior but is not a portfolio backtest.

- False crossovers and repeated stage changes can occur in sideways markets.
- A large one-day decline may leave a stock CONFIRMED if the current deterioration rules are not triggered.
- Recovery can occur immediately after warning conditions clear; no separate recovery confirmation period is enforced.
- Adjusted historical prices may reflect subsequent corporate actions. A current watchlist can introduce survivorship bias into historical analysis.
- The scanner does not incorporate fundamentals, acquisition news, macroeconomic events, market-wide regime filters, execution costs or automatic position sizing and stop losses.

Potential future work includes a broad-market regime indicator, market breadth, stronger large-decline warnings, and a portfolio backtest with realistic execution, costs and drawdown comparisons. These are not implemented V9.2 features.

The goal is consistent monitoring and better-informed decisions, not a guarantee of returns.
