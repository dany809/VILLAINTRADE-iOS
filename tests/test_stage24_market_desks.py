"""Stage24 three-market workspace invariants: offline only, no wallet/backend changes."""
from pathlib import Path
from html.parser import HTMLParser
import subprocess

ROOT=Path(__file__).resolve().parents[1]


def test_exact_three_new_market_desks_and_assets():
    html=(ROOT/'index.html').read_text(encoding='utf-8')
    assert html.count('data-vt24-market=')==3
    for section,kind in [('markets','crypto'),('forex','forex'),('gold','gold')]:
        assert f'id="page-{section}"' in html
        assert f'data-vt24-market="{kind}"' in html
        assert f'data-page="{section}"' in html
    assert 'id="vt-warroom"' in html
    assert 'id="wr21-lab"' in html
    assert 'id="searchForm"' in html
    assert 'id="tradingForm"' in html or 'id="tradeForm"' in html or 'id="page-trading"' in html
    for ext in ('css','js'):
        name=f'stage24-market-desks.{ext}'
        assert f'assets/{name}' in html
        assert (ROOT/'assets'/name).read_bytes()==(ROOT/'public/assets'/name).read_bytes()
    assert (ROOT/'public/index.html').read_bytes()==(ROOT/'index.html').read_bytes()


def test_offline_research_module_never_calls_wallet_or_remote_provider():
    js=(ROOT/'assets/stage24-market-desks.js').read_text()
    for phrase in ('fetch(', 'localStorage.', 'sendTransaction(', 'privateKey', 'eth_sendTransaction'):
        assert phrase not in js
    assert 'not a live signal' in js.lower() or 'no live signal' in js.lower()
    assert 'holdout' in js
    assert 'parseCsv' in js
    assert 'six' in js.lower()


def test_node_market_engine_sanity():
    script=r'''
const assert=require('assert');
const core=require('./assets/stage24-market-desks.js');
for(const market of ['crypto','forex','gold']){
 const data=core.parseCsv(core.synthetic('1h',market));
 assert.strictEqual(data.candles.length,420);
 assert.strictEqual(data.interval,'1h');
 const out=core.analyze(data,market,'1h',10);
 assert.strictEqual(out.lenses.length,6);
 assert(out.holdout.test.count>100 && out.holdout.train.count>150);
 assert(out.holdout.test.accuracy>=0 && out.holdout.test.accuracy<=100);
 assert(out.htfBars>=60);
 assert.strictEqual(out.rows.length,420);
 assert.throws(()=>core.analyze(data,market,'15m'));
}
const v=core.synthetic('1h','forex');
const rows=v.trim().split('\n');
assert.throws(()=>core.parseCsv(rows.slice(0,60).join('\n')),/At least/);
assert.throws(()=>core.parseCsv([...rows,rows[rows.length-1]].join('\n')),/duplicate|sorted/i);
let invalid=rows.slice();invalid[5]=invalid[5].replace(/,(\d+\.\d+),/,',0,');
assert.throws(()=>core.parseCsv(invalid.join('\n')),/Invalid candle/);
let missing=rows.slice();missing[0]='timestamp,open,high,low,volume';
assert.throws(()=>core.parseCsv(missing.join('\n')),/CSV column missing: close/);
const data=core.parseCsv(v);
const cheap=core.analyze(data,'forex','1h',2).holdout.test;
const expensive=core.analyze(data,'forex','1h',75).holdout.test;
assert.equal(cheap.accuracy,expensive.accuracy);
assert(expensive.netBps<cheap.netBps);
console.log('stage24 node offline research engine PASS');
'''
    out=subprocess.run(['node','-e',script],cwd=ROOT,capture_output=True,text=True,timeout=30)
    assert out.returncode==0,out.stderr
    assert 'PASS' in out.stdout
