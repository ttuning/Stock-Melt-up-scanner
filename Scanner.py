"""Persistent rule-based scanner with compact ZIP storage.

Run --help for options. Reads legacy StockPriceHistory.csv automatically and
writes StockPriceHistory.zip without deleting the original CSV. Once a ZIP
exists it takes precedence; ongoing updates are written only to the ZIP.
The full price cache retains full numeric precision for lifecycle calculations.
MeltUpHistory_v9.zip contains the latest 350 rows per ticker, saved to four
decimal places. Experimental 50-DMA lifecycle with volume diagnostics.
"""
from html import escape
import argparse
import time
from pathlib import Path
import webbrowser
from datetime import datetime, timedelta
from functools import lru_cache
import tempfile
import pandas as pd
import numpy as np


SEED = list(dict.fromkeys("""AAPL MSFT NVDA AMZN META AVGO TSLA GOOGL GOOG AMD MU LLY NFLX PLTR CRWD ADBE PANW LIN MELI ABNB MAR ADSK ISRG MSTR CDNS REGN ARM SNPS KLAC LRCX ASML ADI MRVL CSX WDAY TEAM PAYX ROP FTNT AMAT DXCM IDXX GFS FAST CTAS VRSK EXC TTWO BIIB ON KHC BKR CEG DDOG ZS MRNA ALNY APP ODFL ANSS WBD ILMN SIRI EA DLTR XEL LULU CDW CHKP SMCI COIN RBLX INSM NTES PDD JD BILI SHOP UBER DASH XYZ HOOD SOFI AFRM CVNA RDDT HIMS DKNG U PINS SNAP LYFT RIVN LCID OPEN BMBL MTCH Z W ETSY EBAY WIX FIVN FVRR UPWK PATH AI SOUN BBAI PL ASTS RKLB LUNR IONQ QBTS RGTI QUBT ARQQ SERV SYM ACHR JOBY SPCE DNA SANA CRSP EDIT BEAM NTLA VRTX VKTX ALT KYMR SMMT BNTX NET OKTA CYBR TENB S QLYS VRNS RPD GTLB WDC STX SNDK DELL HPE ANET TSM VST NRG ETN VRT OKLO SMR CCJ LEU UUUU NNE TLN KTOS HWM LMT RTX NOC GD AXON RCAT ABVX TGTX MSTR MARA RIOT GLXY CRCL IBIT""".split()))
PERIOD='5y'
CONFIRM_DAYS=3
RULES={1:(10,20,10,1.2),2:(20,40,20,1.5),3:(35,75,30,2.0)}
LABELS={0:'NONE',1:'EARLY',2:'DEVELOPING',3:'CONFIRMED'}
METRICS=['20D %','60D %','Above 200DMA %','Vol Ratio']
ROOT=Path(__file__).resolve().parent
CACHE=ROOT/'StockPriceHistory.zip'
LEGACY_CACHE=ROOT/'StockPriceHistory.csv'
HISTORY=ROOT/'MeltUpHistory_v9.zip'
HISTORY_ROWS=350
EXEMPT={'IBIT'} # ETF, not a company

def atomic_csv(df, path, *, float_format=None):
    """Write a plain CSV or single-member ZIP, replacing only after success."""
    path = Path(path)
    tmp = path.with_name(path.name + '.tmp')
    compression = ({'method': 'zip', 'archive_name': path.with_suffix('.csv').name,
                    'compresslevel': 6} if path.suffix.lower() == '.zip' else None)
    try:
        df.to_csv(tmp, index=False, float_format=float_format,
                  compression=compression)
        tmp.replace(path)
    finally:
        if tmp.exists():
            tmp.unlink()


def read_price_cache():
    if CACHE.exists():
        return pd.read_csv(CACHE, parse_dates=['Date'], float_precision='round_trip')
    if LEGACY_CACHE.exists():
        old = pd.read_csv(LEGACY_CACHE, parse_dates=['Date'],
                          float_precision='round_trip')
        atomic_csv(old, CACHE)
        print(f'Migrated price cache to {CACHE.name}; original CSV retained.', flush=True)
        return old
    return pd.DataFrame(columns=['Ticker','Date','Open','High','Low','Close',
                                 'Adj Close','Volume','Dividends','Stock Splits'])


def save_scan_history(histories):
    history = pd.concat(histories, ignore_index=True)
    history = (history.sort_values(['Ticker', 'Date'])
               .drop_duplicates(['Ticker', 'Date'], keep='last')
               .groupby('Ticker', sort=False).tail(HISTORY_ROWS))
    # Format only at the output boundary; calculations use unrounded values.
    atomic_csv(history, HISTORY, float_format='%.4f')


def load_watchlist():
    path = ROOT / 'Watchlist.csv'
    if not path.exists():
        raise FileNotFoundError(f'Missing {path}; place Watchlist.csv beside the scanner')
    tickers = pd.read_csv(path)['Ticker'].dropna().astype(str).str.strip().str.upper()
    return list(dict.fromkeys(t for t in tickers if t))

def normalize_dates(df):
    df = df.copy()
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce").astype("datetime64[ns]")
    return df.dropna(subset=["Date"])

def expected_session(now=None):
    """Latest NYSE session closed at least one hour ago, including holidays."""
    import exchange_calendars as xcals
    now = pd.Timestamp(now) if now is not None else pd.Timestamp.now(tz='UTC')
    if now.tzinfo is None:
        raise ValueError('Expected a timezone-aware run time')
    local = now.tz_convert('America/New_York')
    first = (local.date() - timedelta(days=40)).isoformat()
    last = local.date().isoformat()
    calendar = xcals.get_calendar('XNYS', start=first, end=last)
    schedule = calendar.schedule.loc[first:last]
    # The exchange calendar handles early closes as well as full holidays.
    ready = schedule[pd.to_datetime(schedule['close'], utc=True)
                     <= now.tz_convert('UTC') - pd.Timedelta(hours=1)]
    if ready.empty:
        raise RuntimeError('Could not determine the latest completed US session')
    return pd.Timestamp(ready.index[-1].date())


@lru_cache(maxsize=1)
def completed_cutoff():
    # Freeze the session boundary for the entire run, even if it spans a close.
    return pd.Timestamp(expected_session().date() + timedelta(days=1))


def check_freshness(prices, tickers, expected):
    """Report freshness without blocking usable completed-session data."""
    valid = prices.copy()
    usable = pd.to_numeric(valid['Adj Close'], errors='coerce')
    valid = valid[usable.gt(0) & np.isfinite(usable)]
    latest = valid.groupby('Ticker')['Date'].max()
    fresh = [t for t in tickers if t in latest and latest[t] == expected]
    stale = set(tickers) - set(fresh)
    print(f'Freshness: expected {expected.date()}, '
          f'{len(fresh)}/{len(tickers)} current tickers', flush=True)
    for t in sorted(stale):
        print(f'  STALE {t}: latest {latest.get(t, "no usable data")}', flush=True)
    if len(fresh) / max(1, len(tickers)) < 0.90:
        print(
            f'WARNING: fewer than 90% of requested tickers have '
            f'{expected.date()} data. Continuing with the latest available '
            'completed-session data; the report shows its actual date.', flush=True)
    return stale


def download_prices(tickers, args, today):
    import yfinance as yf
    # Each run gets its own Yahoo cookie/timezone cache. Serial requests also
    # avoid the SQLite contention reported in the uploaded GitHub log.
    with tempfile.TemporaryDirectory(prefix='scanner-yf-',
                                     ignore_cleanup_errors=True) as cache_dir:
        yf.set_tz_cache_location(cache_dir)
        return _download_prices(yf, tickers, args)


def _download_prices(yf, tickers, args):
    old = normalize_dates(read_price_cache())
    cutoff = completed_cutoff()
    expected = pd.Timestamp(cutoff.date() - timedelta(days=1))
    end_date = cutoff.date().isoformat()  # Yahoo end is exclusive.
    first_date = (cutoff - pd.DateOffset(years=5)).date().isoformat()
    print(f'Run time: {datetime.now().astimezone().isoformat()}', flush=True)
    print(f'Expected completed session: {expected.date()}; '
          f'Yahoo exclusive end: {end_date}', flush=True)
    groups = {}
    for t in tickers:
        h = old[old.Ticker == t]
        start = None if args.refresh or h.empty else (
            h.Date.max().date() - timedelta(days=14)).isoformat()
        groups.setdefault(start, []).append(t)
    updates, replace, errors = [], set(), set()

    def fetch(ts, start):
        return yf.download(ts, start=start or first_date, end=end_date,
                           interval='1d', auto_adjust=False, actions=True,
                           prepost=False, group_by='ticker', threads=False,
                           progress=False, timeout=20)

    def extract(data, t):
        h = data[t].copy() if isinstance(data.columns, pd.MultiIndex) else data.copy()
        if 'Close' not in h:
            raise ValueError('No Close column returned')
        h = h.dropna(subset=['Close'])
        h.index = pd.DatetimeIndex(h.index).tz_localize(None).normalize()
        raw_last = h.index.max() if not h.empty else 'empty'
        h = h[h.index < cutoff]
        last = h.index.max() if not h.empty else 'empty'
        print(f'{t}: Yahoo latest={raw_last}; kept latest={last}', flush=True)
        if h.empty:
            raise ValueError('No completed bars returned')
        if 'Adj Close' not in h or pd.isna(h['Adj Close'].iloc[-1]):
            raise ValueError('Missing adjusted close for latest returned session')
        if h.index[-1] != expected:
            print(f'WARNING {t}: expected {expected.date()}, received '
                  f'{h.index[-1].date()}; using available completed data', flush=True)
        return h

    for start, ts in groups.items():
        for i in range(0, len(ts), 25):
            batch = ts[i:i+25]
            print(f'Downloading {len(batch)} stocks '
                  f'({i+1}-{i+len(batch)} of {len(ts)})', flush=True)
            try:
                data = fetch(batch, start)
            except Exception as e:
                print(f'Batch download failed: {e}', flush=True)
                data = None
            for t in batch:
                accepted = False
                for attempt in range(2):
                    try:
                        if attempt == 0:
                            if data is None:
                                raise ValueError('Batch request failed')
                            h = extract(data, t)
                        else:
                            print(f'Retrying {t} individually with a fresh history request', flush=True)
                            # Ticker.history is a separate path from bulk download;
                            # refresh the full requested history to keep adjustments consistent.
                            h = extract(yf.Ticker(t).history(
                                start=first_date, end=end_date, interval='1d',
                                auto_adjust=False, actions=True, prepost=False,
                                timeout=20, raise_errors=True), t)
                        prior = old[old.Ticker == t].set_index('Date')
                        overlap = prior.merge(h, left_index=True, right_index=True,
                                              suffixes=('_old', '_new'), how='inner')
                        changed = False
                        for col in ['Close', 'Adj Close']:
                            if not overlap.empty and col+'_old' in overlap and col+'_new' in overlap:
                                a, b = overlap[col+'_old'], overlap[col+'_new']
                                changed |= bool(((a-b).abs() > b.abs()*0.0001).any())
                        full_history = attempt == 1 or start is None
                        if changed and not full_history:
                            h = extract(fetch([t], None), t)
                            full_history = True
                        if full_history:
                            replace.add(t)
                        h['Ticker'] = t
                        updates.append(h.rename_axis('Date').reset_index())
                        accepted = True
                        break
                    except Exception as e:
                        print(f'{t} attempt {attempt+1} failed: {e}', flush=True)
                if not accepted:
                    errors.add(t)
    if updates:
        result = pd.concat([old[~old.Ticker.isin(replace)], *updates], ignore_index=True)
        result = result.drop_duplicates(['Ticker', 'Date'], keep='last').sort_values(['Ticker', 'Date'])
        result = normalize_dates(result)
    else:
        result = old
    result = result[result.Date < cutoff]
    errors.update(check_freshness(result, tickers, expected))
    atomic_csv(result, CACHE)
    return result, errors

# Experimental thresholds, in completed trading sessions.
EARLY_DAYS, DEVELOPING_DAYS, CONFIRMED_DAYS = 5, 10, 20
END_DAYS = 3
DIAGNOSTICS = ['Above 50DMA Days','Above 50DMA Days 20D','Below 50DMA Days',
    'Below 20DMA Days','Red Days in Row','Green Days in Row','Red Days 10D',
    'Green Days 10D','Red Days 7D','Volume','Up/Down Volume 10D',
    'Up/Down Volume 20D','Largest Up Volume 10D','Largest Down Volume 10D',
    'Positive Volume Near Cross','50DMA Slope %','20DMA Slope %','OBV','OBV Change 10D','Volume Status']

def streak(mask):
    return mask.astype(int).groupby((~mask).cumsum()).cumsum()

def analyze(h):
    h = h.sort_index(); h = h[~h.index.duplicated(keep='last')]
    close = pd.to_numeric(h['Adj Close'], errors='coerce').dropna()
    h = h.reindex(close.index)
    out = pd.DataFrame(index=close.index)
    out['Price'] = close
    out['Day %'] = close.pct_change()*100
    out['20D %'] = close.pct_change(20)*100
    out['60D %'] = close.pct_change(60)*100
    out['Above 200DMA %'] = (close/close.rolling(200).mean()-1)*100
    vol = np.log(close/close.shift(1)).rolling(20).std()*np.sqrt(252)
    baseline = vol.shift(1).rolling(252).median()
    out['Vol Ratio'] = vol/baseline.replace(0,np.nan)
    out = out.replace([np.inf,-np.inf],np.nan)
    # Wilder RSI and consecutive completed-session conditions.
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    out['RSI'] = 100 - 100/(1+gain/loss)
    out.loc[(gain==0)&(loss==0),'RSI'] = 50
    out['Above 50DMA %'] = (close/close.rolling(50).mean()-1)*100
    out['Above 20DMA %'] = (close/close.rolling(20).mean()-1)*100
    below = close < close.rolling(20).mean()
    hot = out['RSI'] > 75
    out['Below 20DMA Days'] = below.astype(int).groupby((~below).cumsum()).cumsum()
    out['RSI >75 Days'] = hot.astype(int).groupby((~hot).cumsum()).cumsum()
    ma50=close.rolling(50).mean(); ma20=close.rolling(20).mean()
    above=close>ma50; below50=close<ma50
    out['Above 50DMA Days']=streak(above)
    out['Above 50DMA Days 20D']=above.rolling(20).sum().where(ma50.shift(19).notna())
    out['Below 50DMA Days']=streak(below50)
    out['50DMA Slope %']=ma50.pct_change(10)*100
    out['20DMA Slope %']=ma20.pct_change(10)*100
    red=close.diff()<0; green=close.diff()>0
    volume=pd.to_numeric(h.get('Volume',pd.Series(np.nan,index=h.index)),errors='coerce').where(lambda x:x>0)
    out['Volume']=volume
    out['Volume Status']=np.where(volume.notna(),'OK','MISSING')
    out['Red Days in Row']=streak(red); out['Green Days in Row']=streak(green)
    out['Red Days 10D']=red.rolling(10).sum(); out['Green Days 10D']=green.rolling(10).sum()
    out['Red Days 7D']=red.rolling(7).sum()
    up=volume.where(green,0).where(volume.notna()); down=volume.where(red,0).where(volume.notna())
    for n in (10,20):
        out[f'Up/Down Volume {n}D']=up.rolling(n).sum()/down.rolling(n).sum().replace(0,np.nan)
    out['Largest Up Volume 10D']=up.rolling(10).max()
    out['Largest Down Volume 10D']=down.rolling(10).max()
    signed=up-down; out['OBV']=signed.cumsum(); out['OBV Change 10D']=signed.rolling(10).sum()
    # A spike ranks in the top 10% of the preceding 60 sessions, no averaging.
    spike=green & (volume>=volume.shift(1).rolling(60).quantile(.9))
    records=[]; active=False; ended=False; first=None; entry=peak=np.nan
    age=0; highest=0; prior=None; stage_days=0; cross_i=None; near=False
    labels={0:'NORMAL',1:'WATCH',2:'EARLY',3:'DEVELOPING',4:'CONFIRMED'}
    for i,(date,r) in enumerate(out.iterrows()):
        price=r['Price']; n=int(r['Above 50DMA Days']); b=int(r['Below 50DMA Days'])
        base=4 if n>=CONFIRMED_DAYS else 3 if n>=DEVELOPING_DAYS else 2 if n>=EARLY_DAYS else 1 if n else 0
        raw=labels[base]; reason=''; stage=raw
        if pd.isna(ma50.iloc[i]): stage=raw='INSUFFICIENT'; reason='Need 50 sessions'
        else:
            if n==1:
                cross_i=i; near=bool(spike.iloc[max(0,i-10):i+1].any())
            if cross_i is not None and i-cross_i<=10: near=near or bool(spike.iloc[i])
            if not active and n>0:
                active=True; ended=False; first=date; entry=peak=price; age=0; highest=0
            if active:
                age+=1; peak=max(peak,price); highest=max(highest,base)
                selling=r['Red Days in Row']>=3 or r['Red Days 7D']>=5
                weak=r['Below 20DMA Days']>0
                if b>=END_DAYS:
                    stage='ENDED'; active=False; ended=True; reason=f'{b} closes below 50-DMA'
                elif b>0: stage='BREAKDOWN'; reason='Close below 50-DMA'
                elif n==0: stage='COOLING'; reason='Close equals 50-DMA'
                elif weak and selling: stage='EXHAUSTION'; reason='Below 20-DMA with repeated red days'
                elif r['Below 20DMA Days']>=3: stage='COOLING'; reason='3 or more closes below 20-DMA'
                elif weak or selling:
                    stage=labels[max(1,base-1)] if base>1 else 'COOLING'
                    reason='Below 20-DMA' if weak else 'Repeated red days'
                else: reason=f'{n} consecutive closes above 50-DMA'
            elif ended: stage='ENDED'; reason='Awaiting new 50-DMA crossover'
            else: stage='NORMAL'; reason='Not above 50-DMA'
        stage_days=stage_days+1 if stage==prior else 1
        records.append({'Raw Stage':raw,'Entry Stage':raw,'Stage':stage,'Highest Stage':labels[highest],
            'Days in Stage':stage_days,'Stage Change Reason':reason,'Breakdown':'DOWNGRADE' if stage in ('COOLING','EXHAUSTION','BREAKDOWN') else '',
            'First Detected':first.strftime('%Y-%m-%d') if first is not None else '',
            'Days Active':age if first is not None else np.nan,'Alert Price':entry,'Peak Price':peak,
            'Gain Since Alert %':(price/entry-1)*100 if first is not None else np.nan,
            'Peak Gain %':(peak/entry-1)*100 if first is not None else np.nan,
            'Drawdown %':(price/peak-1)*100 if first is not None else np.nan,
            'Days Since 50DMA Cross':i-cross_i if cross_i is not None else np.nan,
            'Positive Volume Near Cross':'YES' if near else ''})
        prior=stage
    lifecycle=pd.DataFrame(records,index=out.index)
    for col in lifecycle: out[col]=lifecycle[col]
    priority={'BREAKDOWN':9,'EXHAUSTION':8,'COOLING':7,'CONFIRMED':6,'DEVELOPING':5,'EARLY':4,'WATCH':3,'ENDED':1,'NORMAL':0,'INSUFFICIENT':-1}
    out['Rank']=out['Stage'].map(priority)
    return out

def signal_icon(stage, previous):
    if stage == previous or stage in ('NORMAL','INSUFFICIENT','NO DATA'): return '—'
    special = {'ENDED':'✕','BREAKDOWN':'↓↓','EXHAUSTION':'⚠','COOLING':'↓'}
    if stage in special: return special[stage]
    levels = {'WATCH':1,'EARLY':2,'DEVELOPING':3,'CONFIRMED':4}
    if previous in ('COOLING','EXHAUSTION','BREAKDOWN'): return '↻'
    return '↓' if levels.get(stage,0)<levels.get(previous,0) else '↑'


def signal_html(icon, reason):
    color = {'↑':'#23834b','↻':'#23834b','↓':'#a36b00','↓↓':'#b42318','⚠':'#b42318','✕':'#777','—':'#777'}.get(icon,'#777')
    tip = escape(str(reason), quote=True)
    return f'<span title="{tip}" style="color:{color};font-weight:bold;white-space:nowrap;cursor:help">{icon}</span>'


def historical_replay(args):
    # Read only: do not migrate or modify the production cache.
    source = args.replay or (CACHE if CACHE.exists() else LEGACY_CACHE)
    if not source.exists():
        raise FileNotFoundError(f'Missing replay source: {source}')
    prices = normalize_dates(pd.read_csv(source, float_precision='round_trip'))
    column = 'Adj Close' if 'Adj Close' in prices else 'Price'
    ticker = args.ticker.strip().upper()
    start = pd.Timestamp(args.replay_start).normalize()
    end = pd.Timestamp(args.replay_end).normalize() if args.replay_end else completed_cutoff()-pd.Timedelta(days=1)
    if end < start:
        raise ValueError('Replay end precedes start')
    h = prices[(prices.Ticker == ticker) & (prices.Date <= end) & (prices.Date < completed_cutoff())]
    close = h.set_index('Date')[column].dropna().sort_index()
    if close.empty:
        raise ValueError(f'No price history for {ticker}')
    hist = analyze(h.set_index('Date').rename(columns={column:'Adj Close'}) if column != 'Adj Close' else h.set_index('Date'))
    hist['Stage Change'] = hist['Stage'].where(hist['Stage'].ne(hist['Stage'].shift()), '')
    hist['Entry Change'] = hist['Entry Stage'].where(hist['Entry Stage'].ne(hist['Entry Stage'].shift()), '')
    report = hist.loc[hist.index >= start].copy()
    if report.empty:
        raise ValueError('No sessions in requested replay window')
    report.insert(0, 'Ticker', ticker)
    cols = ['Ticker','Price','Day %','Raw Stage','Entry Stage','Stage','Stage Change','Entry Change','RSI','Days in Stage','First Detected','Alert Price','Gain Since Alert %','Peak Gain %','Drawdown %','Above 20DMA %','Above 50DMA %',*METRICS,'Stage Change Reason','Days Since 50DMA Cross',*DIAGNOSTICS]
    report = report[cols].rename_axis('Date').reset_index()
    output = ROOT / f'Replay_v9_{ticker}_{start:%Y%m%d}_{end:%Y%m%d}'
    report.to_csv(output.with_suffix('.csv'), index=False, float_format='%.4f')
    display = report.copy()
    display['Date'] = display.Date.dt.strftime('%Y-%m-%d')
    html = display.to_html(index=False, float_format=lambda x: f'{x:.2f}', na_rep='—')
    output.with_suffix('.html').write_text('<meta charset="utf-8"><style>body{font:14px Arial;margin:24px}table{border-collapse:collapse}td,th{padding:8px;border:1px solid #ddd}th{background:#263548;color:white;position:sticky;top:0}tr:nth-child(even){background:#f2f4f7}</style><h2>Historical lifecycle replay</h2><p>Signals as of each session close; adjusted historical prices may reflect later corporate actions.</p>'+html, encoding='utf-8')
    print(display[['Date','Price','Raw Stage','Entry Stage','Stage','RSI']].to_string(index=False))
    print(f'Replay saved to {output}.csv and .html')
    if not args.no_browser:
        webbrowser.open(output.with_suffix('.html').as_uri())

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--refresh',action='store_true',help='Full price history refresh for active stocks')
    parser.add_argument('--offline',action='store_true',help='Use local cache only')
    parser.add_argument('--replay', type=Path, help='Replay a prior history CSV using Date, Ticker, Price')
    parser.add_argument('--no-browser',action='store_true')
    parser.add_argument('--ticker', help='Single ticker for historical replay')
    parser.add_argument('--replay-start', help='First displayed replay date (YYYY-MM-DD)')
    parser.add_argument('--replay-end', help='Last displayed replay date (YYYY-MM-DD)')
    args=parser.parse_args()
    if args.ticker or args.replay_start or args.replay_end:
        if not args.ticker or not args.replay_start:
            parser.error('--ticker and --replay-start are required together')
        historical_replay(args)
        return
    import os
    os.chdir(ROOT)
    start=time.time()
    completed_cutoff.cache_clear()
    today=pd.Timestamp.now(tz='America/New_York').date()
    holdings_path = ROOT / 'Holdings.csv'
    holdings = list(dict.fromkeys(pd.read_csv(holdings_path)['Ticker'].dropna().astype(str).str.strip().str.upper())) if holdings_path.exists() else []
    holdings = [t for t in holdings if t]
    tickers = list(dict.fromkeys(load_watchlist()+holdings))
    if not tickers: raise RuntimeError('Watchlist is empty')
    if args.replay:
        prices=pd.read_csv(args.replay); prices=prices.rename(columns={'Price':'Adj Close'}) if 'Adj Close' not in prices else prices; errors=set()
        args.offline=True
    elif args.offline:
        prices=read_price_cache(); errors=set()
    else:
        prices,errors=download_prices(tickers,args,today)
    prices=normalize_dates(prices)
    prices=prices[prices.Date < completed_cutoff()]
    print(f'Analyzing {len(prices):,} cached price rows', flush=True)
    rows,histories=[],[]
    for ticker in tickers:
        try:
            h=prices[prices.Ticker==ticker].set_index('Date').sort_index()
            close=h['Adj Close'].dropna(); close.index=pd.DatetimeIndex(close.index); close=close[close.index < completed_cutoff()]
            if close.empty: raise ValueError('No adjusted close data')
            hist=analyze(h); hist['Ticker']=ticker
            histories.append(hist.rename_axis('Date').reset_index())
            row=hist.iloc[-1].to_dict()
            row['Signal']=signal_icon(row['Stage'], hist['Stage'].iloc[-2] if len(hist)>1 else None)
            row.update(Ticker=ticker,Date=str(hist.index[-1].date()),Bars=len(hist),**{'Data Status':'OFFLINE' if args.offline else ('STALE / UPDATE UNAVAILABLE' if ticker in errors else 'OK')})
            rows.append(row)
        except Exception as e:
            print(ticker,e); rows.append({'Ticker':ticker,'Stage':'NO DATA','Rank':-2})
    for ticker in sorted(set(prices.Ticker)-set(tickers)):
        h=prices[prices.Ticker==ticker].set_index('Date').dropna(subset=['Adj Close'])
        if not h.empty:
            hist=analyze(h); hist['Ticker']=ticker; histories.append(hist.rename_axis('Date').reset_index())
    if not rows: raise RuntimeError('No active stocks')
    dashboard = pd.DataFrame(rows).set_index('Ticker').sort_values(['Rank','20D %'],ascending=False) if any('20D %' in r for r in rows) else pd.DataFrame(rows).set_index('Ticker')
    dashboard['Holding'] = ['YES' if t in holdings else '' for t in dashboard.index]
    dashboard = dashboard.reindex([t for t in holdings if t in dashboard.index]+[t for t in dashboard.index if t not in holdings])
    # Keep diagnostic fields in history, but show only actionable context here.
    dates = dashboard.get('Date', pd.Series(index=dashboard.index, dtype=object))
    latest = dates.dropna().max() if dates.notna().any() else 'unavailable'
    expected = (completed_cutoff().date() - timedelta(days=1)).isoformat()
    print(f'Report session: {latest}; expected completed session: {expected}', flush=True)
    status = dashboard.get('Data Status', pd.Series(index=dashboard.index, dtype=object))
    dashboard['Data Warning'] = [
        '; '.join(x for x in [
            str(st) if pd.notna(st) and st != 'OK' else '',
            'NO DATA' if pd.isna(dt) else (f'Stale: {dt}' if dt != expected else '')
        ] if x) for dt, st in zip(dates, status)
    ]
    cols = ['Holding','Stage','Highest Stage','Price','Day %','Gain Since Alert %','Peak Gain %','Drawdown %','Above 20DMA %',
            'RSI','Above 50DMA %','Below 20DMA Days','RSI >75 Days',
            'Days in Stage','First Detected','Days Active','Alert Price',
            'Peak Price','Raw Stage','Signal','Above 50DMA Days','Below 50DMA Days','Red Days in Row','Red Days 10D','Green Days 10D','Up/Down Volume 10D','Positive Volume Near Cross','Volume Status',*METRICS]
    if dashboard['Data Warning'].ne('').any():
        cols.append('Data Warning')
    reasons = dashboard.get('Stage Change Reason', pd.Series('', index=dashboard.index)).fillna('').reset_index(drop=True)
    dashboard = dashboard.reindex(columns=cols).rename_axis("Ticker").reset_index()
    dashboard['Signal'] = dashboard['Signal'].fillna('—')
    if histories:
        save_scan_history(histories)
    colors = {'EXHAUSTION':'#ead5d5','BREAKDOWN':'#eedddd','EXTENDED':'#f4e5d5','COOLING':'#e0e7ff','ENDED':'#e5e7eb','NORMAL':'#f3f4f6','CONFIRMED':'#dcebe0','DEVELOPING':'#e1e9f2','WATCH':'#f3f4f6','EARLY':'#f4eedc','NONE':'#f3f4f6','INSUFFICIENT':'#e5e7eb','NO DATA':'#eedddd'}
    def stage_color(v):
        return f'background-color:{colors.get(v,"white")};color:#222;font-weight:bold'
    style = dashboard.style.hide(axis="index").format({'Price':'${:,.2f}','Alert Price':'${:,.2f}','Peak Price':'${:,.2f}','Gain Since Alert %':'{:+.1f}%','Peak Gain %':'{:+.1f}%','Drawdown %':'{:+.1f}%','Above 20DMA %':'{:+.1f}%','Above 50DMA %':'{:+.1f}%','RSI':'{:.1f}','Days Active':'{:.0f}','RSI >75 Days':'{:.0f}','Below 20DMA Days':'{:.0f}','Day %':'{:+.1f}%','20D %':'{:+.1f}%','60D %':'{:+.1f}%','Above 200DMA %':'{:+.1f}%','Vol Ratio':'{:.2f}x','Up/Down Volume 10D':'{:.2f}x','Above 50DMA Days':'{:.0f}','Below 50DMA Days':'{:.0f}','Red Days in Row':'{:.0f}','Red Days 10D':'{:.0f}','Green Days 10D':'{:.0f}','Days in Stage':'{:.0f}','Bars':'{:.0f}'},na_rep='—').map(stage_color,subset=['Stage']).set_properties(**{'text-align':'center','padding':'8px','font-size':'13px'}).set_table_styles([{'selector':'th','props':[('background-color','#263548'),('color','white'),('padding','10px')]},{'selector':'tbody tr:nth-child(even)','props':[('background-color','#f2f4f7')]}]).set_caption(f'MELT-UP LIFECYCLE TRACKER V9 — Latest available completed session: {latest}')
    style = style.set_properties(subset=['Gain Since Alert %','Peak Gain %','Drawdown %','Above 20DMA %','RSI','Above 50DMA %','Below 20DMA Days'], **{'background-color':'#e8edf3','font-weight':'600'})
    style = style.set_properties(subset=['Ticker'], **{'background-color':'#263548','color':'white','font-weight':'bold'})
    # Use per-row formatters to retain plain sortable icon values in dashboard.
    for i, reason in reasons.items():
        style = style.format(lambda icon, reason=reason: signal_html(icon, reason), subset=pd.IndexSlice[[i], ['Signal']])
    output = Path('MeltUpScanner_v9.html').resolve()
    from scanner_dashboard import enhance_dashboard
    html = enhance_dashboard(style, dashboard, holdings, ROOT)
    stamp = (f'<p style="font:13px Arial;color:#555">Generated: '
             f'{pd.Timestamp.now(tz="America/New_York").isoformat()} | '
             f'Expected completed session: {expected}</p>')
    # Keep the existing dashboard layout while making report freshness visible.
    pos = html.lower().find('<body')
    if pos >= 0:
        pos = html.find('>', pos) + 1
        html = html[:pos] + stamp + html[pos:]
    else:
        html = stamp + html
    output.write_text(html, encoding="utf-8")
    print(f'Report saved to {output} ({time.time()-start:.1f}s)')
    if not args.no_browser:
        webbrowser.open(output.as_uri())

if __name__ == '__main__':
    main()
