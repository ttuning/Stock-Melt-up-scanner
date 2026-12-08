# [Melt-Up Lifecycle Scanner](https://ttuning.github.io/Stock-Melt-up-scanner/)

A Python stock scanner that looks for sustained price momentum and tracks what happens after a signal appears. It produces a color-coded HTML report showing developing trends, cooling momentum, and technical breakdowns.

The scanner follows the tickers in your watchlist and optional holdings file. It is a daily research tool, not a live trading system, and does not place trades.

## What it tracks

- Price changes over 1, 20, and 60 trading sessions.
- Distance above or below the 20-, 50-, and 200-day simple moving averages.
- 14-period RSI using Wilder-style exponential smoothing.
- Volatility relative to its historical baseline.
- Original alert date and price, highest stage reached, and peak price since detection.
- Gain since the alert, peak gain, current drawdown from that peak, and time in each stage.
- Consecutive sessions below the 20-day average or with RSI above 75.

**Vol Ratio measures price volatility, not trading volume.** It compares annualized 20-session volatility of log returns with the median of the previous 252 volatility readings.

## How momentum signals work

All four thresholds in a row must be exceeded:

| Signal level | 20-session gain | 60-session gain | Above 200-day average | Volatility ratio |
| --- | --- | --- | --- | --- |
| EARLY | >10% | >20% | >10% | >1.2× |
| DEVELOPING | >20% | >40% | >20% | >1.5× |
| CONFIRMED | >35% | >75% | >30% | >2.0× |

A level must qualify for three consecutive sessions before it is confirmed. These are momentum classifications; **EARLY does not necessarily mean cheap or close to a market bottom.**

The report then tracks the lifecycle of each detected move:

| Stage | Meaning |
| --- | --- |
| EARLY / DEVELOPING / CONFIRMED | An active move at its highest qualifying level so far, when no cooling or breakdown condition takes precedence. |
| COOLING | The move remains active, but its current signal level is below its highest level. |
| EXHAUSTION | An active move has closed below its 20-day average for one session, without a continuing breakdown taking precedence. |
| BREAKDOWN | An active move has closed below its 20-day average for at least two consecutive sessions, or an existing breakdown remains unresolved. |
| ENDED | The breakdown counter has exceeded 10 sessions and no positive confirmed momentum level remains. |
| NORMAL | No tracked move has started. |
| INSUFFICIENT | Not enough data to evaluate the complete momentum rules. |
| NO DATA | The ticker could not be analyzed. |

The full momentum calculation requires at least **273 daily closes**. Newly listed securities may therefore have insufficient history. Lifecycle stages preserve context from earlier signals, so they are not simply a fresh classification of today's indicators.

## Setup

Install Python and the required packages:

```bash
python -m pip install pandas numpy yfinance Jinja2
```

Use pandas 2.1 or newer for the report formatting methods used by this version.

Place these files in the same folder:

| File | Purpose |
| --- | --- |
| `Scanner_v8_2.py` | Scanner program. |
| `Watchlist.csv` | Required list of tickers to scan. |
| `Holdings.csv` | Optional tickers to include and display first in the report. |

Both ticker files use a column named `Ticker`. For example:

```csv
Ticker
AAPL
AMD
META
MU
NVDA
QQQ
```

Tickers are normalized to uppercase and duplicates are removed. Holdings are included even when they are absent from the watchlist. Other holdings columns, if present, are not used to calculate portfolio returns: gains in the report start at the scanner's alert price, not your purchase price.

## Run the scanner

```bash
python Scanner_v8_2.py
```

The scanner updates prices, generates the report, and opens it in your default browser.

Other options:

```bash
# Generate the report without opening a browser
python Scanner_v8_2.py --no-browser

# Use the saved price cache without downloading prices
python Scanner_v8_2.py --offline

# Request a fresh five-year download for current watchlist/holdings tickers
python Scanner_v8_2.py --refresh

# Recalculate using a prior scan-history CSV or single-CSV ZIP
python Scanner_v8_2.py --replay MeltUpHistory_v8.zip --no-browser

# Show available options
python Scanner_v8_2.py --help
```

Replay uses the supplied `Date`, `Ticker`, and `Price` columns. A trimmed replay file has less calculation and lifecycle history than the full price cache, so it may produce different results. Keep the full cache for normal operation.

## Generated files and storage

All files are read and written beside the scanner program.

| Output | Contents |
| --- | --- |
| `MeltUpScanner_v8.html` | Latest report; open this file in a browser. |
| `StockPriceHistory.zip` | Full retained price cache, with numeric precision preserved. Contains `StockPriceHistory.csv`. |
| `MeltUpHistory_v8.zip` | Latest **350 scan rows per ticker**, with floating-point values saved to four decimal places. Contains `MeltUpHistory_v8.csv`. |

The 350-row limit applies only to generated scan history. Calculations and lifecycle tracking still use the full price cache. Rounding happens when scan history is saved, after calculations.

On the first run, an existing `StockPriceHistory.csv` is automatically copied into ZIP storage. The original CSV is retained as a backup. Once the ZIP exists, it takes precedence and receives future updates. An old uncompressed scan-history CSV is also left untouched; new scan output goes to the ZIP.

The initial download requests five years of data. Normal updates request a recent overlap and merge it into the cache. Detected changes to overlapping raw or adjusted closing prices trigger a fresh five-year request for the affected ticker. Cached tickers removed from the watchlist remain in historical output but are not normally downloaded or shown in the current report.

## Data timing and limitations

Calculations use adjusted daily closes from Yahoo Finance through `yfinance`. **The program excludes the current New York calendar date, even when run after the market closes.** A morning run therefore uses the previous available trading session. Intraday movements are not included.

The report shows the latest available session and flags download failures, offline operation, missing data, and tickers dated earlier than the newest ticker in that report. Check the displayed dates: if every ticker is equally stale, the relative-date check alone will not identify it.

Signals describe historical price behavior. They do not predict returns, incorporate company fundamentals or event calendars, or enforce stop losses. Review the report alongside your own research and risk limits.

Current automated run:  https://ttuning.github.io/Stock-Melt-up-scanner/

## Running automatically

The `--no-browser` option supports unattended execution. Scheduling, keeping the updated cache between runs, and publishing the HTML report must be configured separately. This script does not itself create a GitHub Actions schedule or publish a GitHub Pages site.

