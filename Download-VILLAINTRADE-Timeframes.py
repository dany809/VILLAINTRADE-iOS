#!/usr/bin/env python3
"""Export matching public SOL-USD 1h + 15m OHLCV CSVs from Coinbase Exchange.

Read-only historical data; not independently authenticated trade ticks; no API keys,
wallets, transactions, order submission or predictions. Fail on missing bars.
"""
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import urlopen, Request
from pathlib import Path
from math import isfinite
import csv
import json
import time

PAIR = 'SOL-USD'
HOURS = 200
HEADERS = {'User-Agent':'VILLAINTRADE-historical-replay-research/1.0','Accept':'application/json'}


def request_batch(start: int, stop: int, seconds: int):
    args = urlencode({'start':datetime.fromtimestamp(start,timezone.utc).isoformat(),
                      'end':datetime.fromtimestamp(stop,timezone.utc).isoformat(),
                      'granularity':seconds})
    url = f'https://api.exchange.coinbase.com/products/{PAIR}/candles?{args}'
    with urlopen(Request(url,headers=HEADERS),timeout=25) as response:
        value=json.load(response)
    if not isinstance(value,list):raise ValueError('Provider returned unexpected response (may be rate limited).')
    return value


def build_rows(seconds: int, start: int, stop: int):
    candles={}
    for offset in range(start,stop,200*seconds):
        last=min(stop,offset+200*seconds)
        for raw in request_batch(offset,last,seconds):
            if not isinstance(raw,list) or len(raw)<6:raise ValueError('Malformed provider candle.')
            t=int(raw[0]);low,high,opened,closed,volume=(float(v) for v in raw[1:6])
            if not (start<=t<stop):continue
            if t%seconds!=0:raise ValueError('Unaligned provider candle timestamp.')
            if not all(map(isfinite,(opened,high,low,closed,volume))):raise ValueError('Nonfinite candle.')
            if min(opened,high,low,closed)<=0 or volume<0 or low>min(opened,closed,high) or high<max(opened,closed,low):
                raise ValueError('Impossible OHLCV range.')
            row=(opened,high,low,closed,volume)
            if t in candles and candles[t]!=row:raise ValueError('Conflicting duplicate candle.')
            candles[t]=row
        time.sleep(0.16)
    expected=list(range(start,stop,seconds))
    if sorted(candles)!=expected:
        missing=sorted(set(expected)-set(candles))
        raise ValueError(f'Missing / irregular data: {len(missing)} candles absent for {seconds}-second timeframe. No interpolation.')
    return [(datetime.fromtimestamp(t,timezone.utc).isoformat().replace('+00:00','Z'),*candles[t]) for t in expected]


def write_csv(path,rows):
    with open(path,'x',newline='',encoding='utf-8') as file:
        writer=csv.writer(file);writer.writerow(['timestamp','open','high','low','close','volume']);writer.writerows(rows)


def main():
    end=int(time.time())//3600*3600 # closed 1h bars; both datasets share the same terminal boundary
    start=end-HOURS*3600
    print('Downloading matching historical SOL/USD candles — 200×1h and 800×15m. Read-only.')
    try:
        higher=build_rows(3600,start,end)
        lower=build_rows(900,start,end)
        suffix=datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
        first=Path(f'VILLAINTRADE_SOL_USD_1h_{suffix}.csv')
        second=Path(f'VILLAINTRADE_SOL_USD_15m_{suffix}.csv')
        write_csv(first,higher);write_csv(second,lower)
        print(f'OK: {len(higher)} one-hour candles: {first.resolve()}')
        print(f'OK: {len(lower)} fifteen-minute candles: {second.resolve()}')
        print('Historical Replay: higher CSV = 1h; lower CSV = 15m. No real-money execution.')
        return 0
    except Exception as exc:
        print('Data export stopped:',str(exc))
        return 1

if __name__=='__main__':
    raise SystemExit(main())
