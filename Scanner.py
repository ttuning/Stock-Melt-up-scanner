"""Persistent rule-based scanner with compact ZIP storage.

Run --help for options. Reads legacy StockPriceHistory.csv automatically and
writes StockPriceHistory.zip without deleting the original CSV. Once a ZIP
exists it takes precedence; ongoing updates are written only to the ZIP.
The full price cache retains full numeric precision for lifecycle calculations.
MeltUpHistory_v8.zip contains the latest 350 rows per ticker, saved to four
decimal places. HTML output and analysis rules are unchanged.
"""
import argparse
import time
from pathlib import Path
import webbrowser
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
HISTORY=ROOT/'MeltUpHistory_v8.zip'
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

def download_prices(tickers,args,today):
    import yfinance as yf
    old=read_price_cache()
    old=normalize_dates(old)
    groups={}
    for t in tickers:
        h=old[old.Ticker==t]
        start=None if args.refresh or h.empty else (h.Date.max()-pd.Timedelta(days=14)).strftime('%Y-%m-%d')
        groups.setdefault(start,[]).append(t)
    updates=[]; replace=set(); errors=set()
    def fetch(ts,start):
        kw={'period':PERIOD} if start is None else {'start':start}
        return yf.download(ts,**kw,interval='1d',auto_adjust=False,actions=True,group_by='ticker',threads=4,progress=False)
    def extract(data,t):
        h=data[t].copy() if isinstance(data.columns,pd.MultiIndex) else data.copy()
        #h=h.dropna(subset=['Close']); h.index=pd.DatetimeIndex(h.index).tz_localize(None).normalize(); h=h[h.index.date<today]
        h = h.dropna(subset=['Close'])
        h.index = pd.DatetimeIndex(h.index).tz_localize(None).normalize()
        now_et = pd.Timestamp.now(tz='America/New_York')

        if now_et.hour >= 17:
           h = h[h.index.date <= today]
        else:
           h = h[h.index.date < today]
        return h
    for start,ts in groups.items():
        for i in range(0,len(ts),25):
            batch=ts[i:i+25]
            print(f"Downloading {len(batch)} stocks ({i+1}-{i+len(batch)} of {len(ts)})", flush=True)
            try: data=fetch(batch,start)
            except Exception as e: print('Download failed:',e); errors.update(batch); continue
            for t in batch:
                try:
                    h=extract(data,t)
                    if h.empty: raise ValueError('no completed bars')
                    # Refresh full history if adjusted prices or raw prices changed in overlap.
                    prior=old[old.Ticker==t].set_index('Date')
                    overlap=prior.merge(h,left_index=True,right_index=True,suffixes=('_old','_new'),how='inner')
                    changed=False
                    for col in ['Close','Adj Close']:
                        if not overlap.empty and col+'_old' in overlap and col+'_new' in overlap:
                            a=overlap[col+'_old']; b=overlap[col+'_new']; changed |= bool(((a-b).abs()>b.abs()*0.0001).any())
                    if start is not None and changed:
                        h=extract(fetch([t],None),t)
                        if h.empty: raise ValueError('adjustment refresh failed')
                        replace.add(t)
                    elif start is None: replace.add(t)
                    h['Ticker']=t; updates.append(h.rename_axis('Date').reset_index())
                except Exception as e: print(t,'price update failed:',e); errors.add(t)
    if updates:
        old=pd.concat([old[~old.Ticker.isin(replace)],*updates],ignore_index=True).drop_duplicates(['Ticker','Date'],keep='last').sort_values(['Ticker','Date'])
        old=normalize_dates(old)
        atomic_csv(old,CACHE)
    return old,errors

def analyze(close):
    close = close.dropna().sort_index()
    close = close[~close.index.duplicated(keep='last')]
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
    valid = out[METRICS].notna().all(axis=1)
    raw = pd.Series(0,index=out.index)
    for stage, thresholds in RULES.items():
        passed = out[METRICS].gt(pd.Series(thresholds,index=METRICS)).all(axis=1)
        raw.loc[passed] = stage
    # Upgrade after three consecutive qualifying sessions; downgrade immediately.
    confirmed = raw.rolling(CONFIRM_DAYS,min_periods=CONFIRM_DAYS).min().fillna(0).astype(int)
    out['Raw Stage'] = raw.map(LABELS).where(valid,'INSUFFICIENT')
    out['Stage'] = confirmed.map(LABELS).where(valid,'INSUFFICIENT')
    out['Days in Stage'] = out.groupby(out['Stage'].ne(out['Stage'].shift()).cumsum()).cumcount()+1
    out['Breakdown'] = (confirmed < confirmed.shift(1)).map({True:'DOWNGRADE',False:''})
    out['Rank'] = confirmed.where(valid,-1)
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
    out['Entry Stage'] = out['Stage']
    records=[]
    active=False; ended=False; first=None; entry=peak=np.nan; age=0
    prior_stage=None; stage_days=0; previous_entry=0; highest=0
    breakdown_age=0; breakdown_date=None; breakdown_price=np.nan
    for date,r in out.iterrows():
        level=int(r['Rank']); price=r['Price']
        started=False; promoted=False
        if not active and level>0 and previous_entry<=0 and r['Below 20DMA Days']<2:
            active=True; ended=False; first=date; entry=peak=price; age=0
            highest=0; breakdown_age=0; breakdown_date=None; breakdown_price=np.nan; started=True
        if active:
            age+=1; peak=max(peak,price)
            promoted=level>highest; highest=max(highest,level)
            if r['Below 20DMA Days']>=2 or (breakdown_age and r['Below 20DMA Days']>0):
                if not breakdown_age:
                    breakdown_date=date; breakdown_price=price
                breakdown_age+=1; stage='BREAKDOWN'
                if breakdown_age>10 and level<=0:
                    active=False; ended=True; stage='ENDED'
            elif breakdown_age and level<=0:
                breakdown_age+=1; stage='BREAKDOWN'
                if breakdown_age>10:
                    active=False; ended=True; stage='ENDED'
            else:
                breakdown_age=0
                if r['Below 20DMA Days']==1:
                    stage='EXHAUSTION'
                elif started or promoted:
                    stage=LABELS[highest]
                elif level<highest:
                    stage='COOLING'
                else:
                    stage=LABELS[highest]
        elif ended:
            peak=max(peak,price)
            stage='ENDED'
        else:
            stage='NORMAL' if level>=0 else 'INSUFFICIENT'
        stage_days=stage_days+1 if stage==prior_stage else 1
        records.append({'Stage':stage,'Highest Stage':LABELS[highest], 'Days in Stage':stage_days,
            'Profit Given Back %': (peak-price)/(peak-entry)*100 if first is not None and peak>entry else np.nan,
            'Breakdown Date':breakdown_date.strftime('%Y-%m-%d') if breakdown_date is not None else '', 'Breakdown Price':breakdown_price,
            'First Detected':first.strftime('%Y-%m-%d') if first is not None else '',
            'Days Active':age if first is not None else np.nan,
            'Alert Price':entry,'Peak Price':peak,
            'Gain Since Alert %':(price/entry-1)*100 if first is not None else np.nan,
            'Peak Gain %':(peak/entry-1)*100 if first is not None else np.nan,
            'Drawdown %':(price/peak-1)*100 if first is not None else np.nan})
        prior_stage=stage; previous_entry=level
    lifecycle=pd.DataFrame(records,index=out.index)
    for col in lifecycle: out[col]=lifecycle[col]
    priority={'BREAKDOWN':8,'CONFIRMED':7,'DEVELOPING':6,'EARLY':5,'EXHAUSTION':4,'COOLING':3,'ENDED':1,'NORMAL':0,'INSUFFICIENT':-1}
    out['Rank']=out['Stage'].map(priority)
    return out

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--refresh',action='store_true',help='Full price history refresh for active stocks')
    parser.add_argument('--offline',action='store_true',help='Use local cache only')
    parser.add_argument('--replay', type=Path, help='Replay a prior history CSV using Date, Ticker, Price')
    parser.add_argument('--no-browser',action='store_true')
    args=parser.parse_args()
    import os
    os.chdir(ROOT)
    start=time.time()
    today=pd.Timestamp.now(tz='America/New_York').date()
    holdings_path = ROOT / 'Holdings.csv'
    holdings = list(dict.fromkeys(pd.read_csv(holdings_path)['Ticker'].dropna().astype(str).str.strip().str.upper())) if holdings_path.exists() else []
    holdings = [t for t in holdings if t]
    tickers = list(dict.fromkeys(load_watchlist()+holdings))
    if not tickers: raise RuntimeError('Watchlist is empty')
    if args.replay:
        prices=pd.read_csv(args.replay,usecols=['Date','Ticker','Price']).rename(columns={'Price':'Adj Close'}); errors=set()
        args.offline=True
    elif args.offline:
        prices=read_price_cache(); errors=set()
    else:
        prices,errors=download_prices(tickers,args,today)
    prices=normalize_dates(prices)
    print(f'Analyzing {len(prices):,} cached price rows', flush=True)
    rows,histories=[],[]
    for ticker in tickers:
        try:
            h=prices[prices.Ticker==ticker].set_index('Date').sort_index()
            close=h['Adj Close'].dropna(); close.index=pd.DatetimeIndex(close.index); close=close[close.index < pd.Timestamp(today)]
            if close.empty: raise ValueError('No adjusted close data')
            hist=analyze(close); hist['Ticker']=ticker
            histories.append(hist.rename_axis('Date').reset_index())
            row=hist.iloc[-1].to_dict()
            row.update(Ticker=ticker,Date=str(hist.index[-1].date()),Bars=len(hist),**{'Data Status':'OFFLINE' if args.offline else ('UPDATE FAILED' if ticker in errors else 'OK')})
            rows.append(row)
        except Exception as e:
            print(ticker,e); rows.append({'Ticker':ticker,'Stage':'NO DATA','Rank':-2})
    for ticker in sorted(set(prices.Ticker)-set(tickers)):
        h=prices[prices.Ticker==ticker].set_index('Date')['Adj Close'].dropna()
        if not h.empty:
            hist=analyze(h); hist['Ticker']=ticker; histories.append(hist.rename_axis('Date').reset_index())
    if not rows: raise RuntimeError('No active stocks')
    dashboard = pd.DataFrame(rows).set_index('Ticker').sort_values(['Rank','20D %'],ascending=False) if any('20D %' in r for r in rows) else pd.DataFrame(rows).set_index('Ticker')
    dashboard['Holding'] = ['YES' if t in holdings else '' for t in dashboard.index]
    dashboard = dashboard.reindex([t for t in holdings if t in dashboard.index]+[t for t in dashboard.index if t not in holdings])
    # Keep diagnostic fields in history, but show only actionable context here.
    dates = dashboard.get('Date', pd.Series(index=dashboard.index, dtype=object))
    latest = dates.dropna().max() if dates.notna().any() else 'unavailable'
    status = dashboard.get('Data Status', pd.Series(index=dashboard.index, dtype=object))
    dashboard['Data Warning'] = [
        '; '.join(x for x in [
            str(st) if pd.notna(st) and st != 'OK' else '',
            'NO DATA' if pd.isna(dt) else (f'Stale: {dt}' if dt != latest else '')
        ] if x) for dt, st in zip(dates, status)
    ]
    cols = ['Holding','Stage','Highest Stage','Price','Day %','Gain Since Alert %','Peak Gain %','Drawdown %','Above 20DMA %',
            'RSI','Above 50DMA %','Below 20DMA Days','RSI >75 Days',
            'Days in Stage','First Detected','Days Active','Alert Price',
            'Peak Price',*METRICS]
    if dashboard['Data Warning'].ne('').any():
        cols.append('Data Warning')
    dashboard = dashboard.reindex(columns=cols).rename_axis("Ticker").reset_index()
    if histories:
        save_scan_history(histories)
    colors = {'EXHAUSTION':'#ead5d5','BREAKDOWN':'#eedddd','EXTENDED':'#f4e5d5','COOLING':'#e0e7ff','ENDED':'#e5e7eb','NORMAL':'#f3f4f6','CONFIRMED':'#dcebe0','DEVELOPING':'#e1e9f2','EARLY':'#f4eedc','NONE':'#f3f4f6','INSUFFICIENT':'#e5e7eb','NO DATA':'#eedddd'}
    def stage_color(v):
        return f'background-color:{colors.get(v,"white")};color:#222;font-weight:bold'
    style = dashboard.style.hide(axis="index").format({'Price':'${:,.2f}','Alert Price':'${:,.2f}','Peak Price':'${:,.2f}','Gain Since Alert %':'{:+.1f}%','Peak Gain %':'{:+.1f}%','Drawdown %':'{:+.1f}%','Above 20DMA %':'{:+.1f}%','Above 50DMA %':'{:+.1f}%','RSI':'{:.1f}','Days Active':'{:.0f}','RSI >75 Days':'{:.0f}','Below 20DMA Days':'{:.0f}','Day %':'{:+.1f}%','20D %':'{:+.1f}%','60D %':'{:+.1f}%','Above 200DMA %':'{:+.1f}%','Vol Ratio':'{:.2f}x','Days in Stage':'{:.0f}','Bars':'{:.0f}'},na_rep='—').map(stage_color,subset=['Stage']).set_properties(**{'text-align':'center','padding':'8px','font-size':'13px'}).set_table_styles([{'selector':'th','props':[('background-color','#263548'),('color','white'),('padding','10px')]},{'selector':'tbody tr:nth-child(even)','props':[('background-color','#f2f4f7')]}]).set_caption(f'MELT-UP LIFECYCLE TRACKER V8.3 — Latest available completed session: {latest}')
    style = style.set_properties(subset=['Gain Since Alert %','Peak Gain %','Drawdown %','Above 20DMA %','RSI','Above 50DMA %','Below 20DMA Days'], **{'background-color':'#e8edf3','font-weight':'600'})
    style = style.set_properties(subset=['Ticker'], **{'background-color':'#263548','color':'white','font-weight':'bold'})
    output = Path('MeltUpScanner_v8.html').resolve()
    from scanner_dashboard import enhance_dashboard
    output.write_text(enhance_dashboard(style, dashboard, holdings, ROOT), encoding='utf-8')
    print(f'Report saved to {output} ({time.time()-start:.1f}s)')
    if not args.no_browser:
        webbrowser.open(output.as_uri())

if __name__ == '__main__':
    main()
