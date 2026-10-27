"""Isolated, opt-in simulation ledger. This module has no broker submission API."""
import hashlib,json,math,sqlite3,time
from contextlib import contextmanager

class PaperError(ValueError):pass

DEFAULTS={'enabled':False,'initial_balance':10000.,'currency':'USD','risk_fraction':.005,'max_daily_loss':.03,'max_drawdown':.1,'max_positions':3,'max_total_risk':.03,'max_correlated_risk':.02,'max_leverage':1.,'min_rr':1.5,'fee_bps':10.,'slippage_bps':5.,'spread_bps':5.,'max_spread_bps':100.,'trailing_atr_multiple':0.}

def number(value,name,positive=True):
    if isinstance(value,bool):raise PaperError('Invalid '+name)
    try:x=float(value)
    except (TypeError,ValueError):raise PaperError('Invalid '+name) from None
    if not math.isfinite(x) or (x<=0 if positive else x<0):raise PaperError('Invalid '+name)
    return x

class PaperEngine:
    def __init__(self,path):
        self.path=str(path)
        with self.db() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS final_paper_config(id INTEGER PRIMARY KEY CHECK(id=1),value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS final_paper_account(id INTEGER PRIMARY KEY CHECK(id=1),cash REAL NOT NULL,peak REAL NOT NULL,day TEXT NOT NULL,day_equity REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS final_paper_positions(id TEXT PRIMARY KEY,signal_id TEXT UNIQUE NOT NULL,state TEXT NOT NULL,order_json TEXT NOT NULL,entry REAL NOT NULL,units REAL NOT NULL,stop REAL NOT NULL,target REAL NOT NULL,entry_fee REAL NOT NULL,mark REAL NOT NULL,created REAL NOT NULL,closed REAL,exit REAL,exit_fee REAL,net_pnl REAL,reason TEXT);
            CREATE TABLE IF NOT EXISTS final_paper_journal(id INTEGER PRIMARY KEY AUTOINCREMENT,timestamp REAL NOT NULL,event TEXT NOT NULL,payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS final_paper_equity(id INTEGER PRIMARY KEY AUTOINCREMENT,timestamp REAL NOT NULL,equity REAL NOT NULL);''')
            db.execute('INSERT OR IGNORE INTO final_paper_config VALUES(1,?)',(json.dumps(DEFAULTS),))
            db.execute('INSERT OR IGNORE INTO final_paper_account VALUES(1,?,?,?,?)',(DEFAULTS['initial_balance'],DEFAULTS['initial_balance'],time.strftime('%Y-%m-%d',time.gmtime()),DEFAULTS['initial_balance']))
    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=15);db.row_factory=sqlite3.Row
        try:yield db;db.commit()
        except BaseException:db.rollback();raise
        finally:db.close()
    def config(self):
        with self.db() as db:return json.loads(db.execute('SELECT value FROM final_paper_config WHERE id=1').fetchone()[0])
    def configure(self,changes):
        if not isinstance(changes,dict) or set(changes)-set(DEFAULTS):raise PaperError('Unknown paper configuration')
        c=dict(self.config(),**changes)
        if not isinstance(c['enabled'],bool):raise PaperError('Paper enabled must be boolean')
        if c['currency']!='USD':raise PaperError('This paper ledger uses USD; convert provider economics explicitly before adding currencies')
        for k in DEFAULTS:
            if k not in ('enabled','currency'):c[k]=number(c[k],k,positive=k not in ('fee_bps','slippage_bps','spread_bps','trailing_atr_multiple'))
        if c['risk_fraction']>.02 or c['max_daily_loss']>.1 or c['max_drawdown']>.3 or c['max_leverage']>5 or c['max_total_risk']>.1 or c['max_correlated_risk']>.1:raise PaperError('Paper risk limits exceed hard ceilings')
        if c['max_positions']!=int(c['max_positions']) or not 1<=c['max_positions']<=20:raise PaperError('Invalid maximum positions')
        if max(c[k] for k in ('fee_bps','slippage_bps','spread_bps','max_spread_bps'))>1000:raise PaperError('Cost assumption exceeds 1000 bps')
        if c['trailing_atr_multiple']!=0:raise PaperError('ATR trailing stops require an additional verified ATR update feed; keep this value zero')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT count(*) FROM final_paper_positions').fetchone()[0] and c['initial_balance']!=self.config()['initial_balance']:raise PaperError('Initial balance cannot be changed after any paper trade')
            if not db.execute('SELECT count(*) FROM final_paper_positions').fetchone()[0]:db.execute('UPDATE final_paper_account SET cash=?,peak=?,day_equity=? WHERE id=1',(c['initial_balance'],)*3)
            db.execute('UPDATE final_paper_config SET value=? WHERE id=1',(json.dumps(c),))
            self._event(db,'configuration',c)
        return c
    def _event(self,db,event,value):db.execute('INSERT INTO final_paper_journal(timestamp,event,payload) VALUES(?,?,?)',(time.time(),event,json.dumps(value,allow_nan=False)))
    def _prices(self,quote,config):
        if not isinstance(quote,dict) or not quote.get('source'):raise PaperError('A sourced real market observation is required')
        ts=number(quote.get('timestamp') or quote.get('observed_at'),'observation timestamp')
        if not -2<=time.time()-ts<=30:raise PaperError('Paper market observation is stale')
        if quote.get('bid') is not None and quote.get('ask') is not None:
            bid=number(quote['bid'],'bid');ask=number(quote['ask'],'ask')
        else:
            price=number(quote.get('price'),'price');bid=price*(1-config['spread_bps']/20000);ask=price*(1+config['spread_bps']/20000)
        if ask<bid or (ask-bid)/((ask+bid)/2)*10000>config['max_spread_bps']:raise PaperError('Paper spread limit exceeded')
        return bid,ask
    def _equity(self,db):
        cash=db.execute('SELECT cash FROM final_paper_account WHERE id=1').fetchone()[0]
        unrealized=0.
        for p in db.execute("SELECT * FROM final_paper_positions WHERE state='open'"):
            o=json.loads(p['order_json']);direction=1 if o['side']=='buy' else -1
            unrealized+=direction*(p['mark']-p['entry'])*p['units']*o.get('unit_size',1)
        return cash+unrealized
    def prepare(self,strategy,quote,market,symbol,spec=None):
        c=self.config()
        if strategy.get('valid') is not True:raise PaperError('Strategy does not qualify')
        bid,ask=self._prices(quote,c);side=strategy.get('side')
        if side not in ('buy','sell'):raise PaperError('Invalid side')
        entry=(ask if side=='buy' else bid)*(1+c['slippage_bps']/10000*(1 if side=='buy' else -1))
        stop=number(strategy.get('stop_loss'),'stop');target=number(strategy.get('take_profit'),'target')
        if not (stop<entry<target if side=='buy' else target<entry<stop):raise PaperError('Stop and target must surround simulated entry')
        spec=spec or {};unit_size=number(spec.get('unit_size',1),'contract size')
        if spec.get('quote_currency','USD')!='USD':raise PaperError('Paper quote currency conversion unavailable')
        with self.db() as db:equity=self._equity(db)
        risk_per_unit=(abs(entry-stop)+(entry+stop)*(c['fee_bps']+c['slippage_bps'])/10000)*unit_size
        units=min(equity*c['risk_fraction']/risk_per_unit,equity*c['max_leverage']/(entry*unit_size))
        step=number(spec.get('unit_step',.000001),'unit step');units=math.floor(units/step)*step
        if units<number(spec.get('min_units',step),'minimum units'):raise PaperError('Paper size below instrument minimum')
        costs=(entry+target)*unit_size*c['fee_bps']/10000
        rr=(abs(target-entry)*unit_size-costs)/risk_per_unit
        if rr<c['min_rr']:raise PaperError('Net paper reward/risk below limit')
        return {'market':market,'symbol':symbol,'side':side,'entry':entry,'stop_loss':stop,'take_profit':target,'units':units,'unit_size':unit_size,'risk_amount':units*risk_per_unit,'net_rr':rr,'signal_id':str(strategy.get('setup_id') or strategy.get('timestamp')),'source':quote['source'],'simulated':True,'cost_assumptions':{k:c[k] for k in ('fee_bps','spread_bps','slippage_bps')},'strategy':'liquidity-sweep','created':time.time()}
    def submit(self,order,decisions,quote):
        c=self.config()
        if not c['enabled']:raise PaperError('Paper trading is disabled')
        if len(decisions)!=6 or {int(d.get('agent_id',0)) for d in decisions}!=set(range(1,7)) or not all(d.get('approved') is True and d.get('decision')=='approve' for d in decisions):raise PaperError('Six independent agent approvals required for paper order')
        bid,ask=self._prices(quote,c)
        identity=hashlib.sha256(json.dumps([order['market'],order['symbol'],order['side'],order['signal_id']]).encode()).hexdigest()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            c=json.loads(db.execute('SELECT value FROM final_paper_config WHERE id=1').fetchone()[0])
            if not c['enabled']:raise PaperError('Paper trading is disabled')
            existing=db.execute('SELECT id FROM final_paper_positions WHERE signal_id=?',(identity,)).fetchone()
            if existing:return {'id':existing[0],'duplicate':True,'simulated':True}
            current=list(db.execute("SELECT * FROM final_paper_positions WHERE state='open'"));equity=self._equity(db)
            account=db.execute('SELECT * FROM final_paper_account').fetchone();day=time.strftime('%Y-%m-%d',time.gmtime())
            start=account['day_equity'] if account['day']==day else equity
            peak=max(account['peak'],equity)
            if equity<start*(1-c['max_daily_loss']) or equity<peak*(1-c['max_drawdown']):raise PaperError('Paper loss/drawdown limit reached')
            open_orders=[json.loads(p['order_json']) for p in current]
            risk=number(order['risk_amount'],'risk')
            if risk>equity*c['risk_fraction'] or sum(o['risk_amount'] for o in open_orders)+risk>equity*c['max_total_risk']:raise PaperError('Paper exposure limit exceeded')
            if sum(o['risk_amount'] for o in open_orders if o['market']==order['market'])+risk>equity*c['max_correlated_risk']:raise PaperError('Paper same-market exposure limit exceeded')
            if len(current)>=c['max_positions']:raise PaperError('Paper position limit reached')
            entry=number(order['entry'],'entry');unit=number(order.get('unit_size',1),'unit size');size=number(order['units'],'units')
            stop=number(order['stop_loss'],'stop');target=number(order['take_profit'],'target')
            if order.get('side') not in ('buy','sell') or not (stop<entry<target if order['side']=='buy' else target<entry<stop):raise PaperError('Invalid paper order structure')
            actual_risk=(abs(entry-stop)+(entry+stop)*(c['fee_bps']+c['slippage_bps'])/10000)*size*unit
            if actual_risk>equity*c['risk_fraction']*1.00000001 or abs(actual_risk-risk)>max(.000001,actual_risk*.000001):raise PaperError('Paper risk arithmetic does not match approved size')
            if (abs(target-entry)*size*unit-(entry+target)*size*unit*c['fee_bps']/10000)/actual_risk<c['min_rr']:raise PaperError('Paper reward/risk limit failed')
            market_entry=ask if order['side']=='buy' else bid
            if abs(entry-market_entry)/entry*10000>max(20,c['slippage_bps']*2):raise PaperError('Paper entry moved beyond assumed slippage')
            if sum(o['entry']*o['units']*o.get('unit_size',1) for o in open_orders)+entry*size*unit>equity*c['max_leverage']*1.000001:raise PaperError('Paper notional leverage limit exceeded')
            fee=entry*size*unit*c['fee_bps']/10000;pid=identity[:24]
            db.execute('INSERT INTO final_paper_positions(id,signal_id,state,order_json,entry,units,stop,target,entry_fee,mark,created) VALUES(?,?,\'open\',?,?,?,?,?,?,?,?)',(pid,identity,json.dumps(order,allow_nan=False),entry,size,number(order['stop_loss'],'stop'),number(order['take_profit'],'target'),fee,market_entry,time.time()))
            db.execute('UPDATE final_paper_account SET cash=cash-?,peak=?,day=?,day_equity=? WHERE id=1',(fee,peak,day,start))
            self._event(db,'simulated_entry',{'id':pid,'order':order,'agents':decisions,'entry_fee':fee})
        return {'id':pid,'state':'open','simulated':True}
    def mark(self,market,symbol,quote,close_id=None):
        c=self.config();bid,ask=self._prices(quote,c);closed=[]
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            for p in list(db.execute("SELECT * FROM final_paper_positions WHERE state='open'")):
                o=json.loads(p['order_json'])
                if o['market']!=market or o['symbol']!=symbol:continue
                direction=1 if o['side']=='buy' else -1;mark=bid if direction==1 else ask
                reason='user_close' if close_id in (p['id'],'all') else 'stop_loss' if (mark-p['stop'])*direction<=0 else 'take_profit' if (mark-p['target'])*direction>=0 else None
                db.execute('UPDATE final_paper_positions SET mark=? WHERE id=?',(mark,p['id']))
                if not reason:continue
                assumptions=o.get('cost_assumptions',c)
                exit=mark*(1-assumptions['slippage_bps']/10000*direction);fee=exit*p['units']*o.get('unit_size',1)*assumptions['fee_bps']/10000
                gross=direction*(exit-p['entry'])*p['units']*o.get('unit_size',1);net=gross-p['entry_fee']-fee
                db.execute("UPDATE final_paper_positions SET state='closed',closed=?,exit=?,exit_fee=?,net_pnl=?,reason=? WHERE id=?",(time.time(),exit,fee,net,reason,p['id']))
                db.execute('UPDATE final_paper_account SET cash=cash+? WHERE id=1',(gross-fee,));self._event(db,'simulated_exit',{'id':p['id'],'net_pnl':net,'reason':reason});closed.append(p['id'])
            equity=self._equity(db);db.execute('UPDATE final_paper_account SET peak=max(peak,?) WHERE id=1',(equity,));db.execute('INSERT INTO final_paper_equity(timestamp,equity) VALUES(?,?)',(time.time(),equity))
        return closed
    def state(self):
        with self.db() as db:
            rows=[dict(p) for p in db.execute('SELECT * FROM final_paper_positions ORDER BY created DESC LIMIT 1000')]
            cash=db.execute('SELECT cash FROM final_paper_account').fetchone()[0];equity=self._equity(db)
            curve=[dict(r) for r in db.execute('SELECT timestamp,equity FROM final_paper_equity ORDER BY id DESC LIMIT 2000')][::-1]
        for r in rows:r['order']=json.loads(r.pop('order_json'))
        trades=[r for r in rows if r['state']=='closed'];pnl=[r['net_pnl'] for r in trades];wins=[x for x in pnl if x>0];loss=[x for x in pnl if x<0]
        return {'mode':'PAPER_SIMULATION','simulated':True,'config':self.config(),'balance':cash,'equity':equity,'positions':[r for r in rows if r['state']=='open'],'history':trades,'equity_curve':curve,'statistics':{'trades':len(trades),'realized_net_pnl':sum(pnl),'fees':sum(r['entry_fee']+(r['exit_fee'] or 0) for r in rows),'win_rate':len(wins)/len(pnl) if pnl else None,'average_win':sum(wins)/len(wins) if wins else None,'average_loss':sum(loss)/len(loss) if loss else None,'profit_factor':sum(wins)/-sum(loss) if loss else None,'expectancy':sum(pnl)/len(pnl) if pnl else None},'limitations':['Simulated fills use observed ticks and explicit cost assumptions, not actual transactions.','No partial fills, depth/impact or guaranteed stop execution is modeled.','Same-market risk grouping is a conservative cap, not a statistical correlation matrix.','No profitability or broker readiness is established.']}
