"""Isolated, opt-in simulation ledger. This module has no broker submission API."""
import hashlib,json,math,re,sqlite3,time
from contextlib import contextmanager

class PaperError(ValueError):pass

DEFAULTS={'enabled':False,'initial_balance':10000.,'currency':'USD','risk_fraction':.005,'max_daily_loss':.03,'max_drawdown':.1,'max_positions':3,'max_total_risk':.03,'max_correlated_risk':.02,'max_leverage':1.,'min_rr':1.5,'fee_bps':10.,'slippage_bps':5.,'spread_bps':5.,'max_spread_bps':100.,'trailing_atr_multiple':0.}

def number(value,name,positive=True):
    if isinstance(value,bool):raise PaperError('Invalid '+name)
    try:x=float(value)
    except (TypeError,ValueError,OverflowError):raise PaperError('Invalid '+name) from None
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
            db.execute('INSERT OR IGNORE INTO final_paper_account VALUES(1,?,?,?,?)',(DEFAULTS['initial_balance'],DEFAULTS['initial_balance'],time.strftime('%Y-%m-%d',time.gmtime(time.time())),DEFAULTS['initial_balance']))
    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=15);db.row_factory=sqlite3.Row
        try:yield db;db.commit()
        except BaseException:db.rollback();raise
        finally:db.close()
    def config(self):
        with self.db() as db:return json.loads(db.execute('SELECT value FROM final_paper_config WHERE id=1').fetchone()[0])
    @staticmethod
    def _configuration(current, changes):
        if not isinstance(changes,dict) or set(changes)-set(DEFAULTS):raise PaperError('Unknown paper configuration')
        c=dict(current,**changes)
        if not isinstance(c['enabled'],bool):raise PaperError('Paper enabled must be boolean')
        if c['currency']!='USD':raise PaperError('This paper ledger uses USD; convert provider economics explicitly before adding currencies')
        for k in DEFAULTS:
            if k not in ('enabled','currency'):c[k]=number(c[k],k,positive=k not in ('fee_bps','slippage_bps','spread_bps','trailing_atr_multiple'))
        if c['risk_fraction']>.02 or c['max_daily_loss']>.1 or c['max_drawdown']>.3 or c['max_leverage']>5 or c['max_total_risk']>.1 or c['max_correlated_risk']>.1:raise PaperError('Paper risk limits exceed hard ceilings')
        if c['max_positions']!=int(c['max_positions']) or not 1<=c['max_positions']<=20:raise PaperError('Invalid maximum positions')
        if max(c[k] for k in ('fee_bps','slippage_bps','spread_bps','max_spread_bps'))>1000:raise PaperError('Cost assumption exceeds 1000 bps')
        if c['trailing_atr_multiple']!=0:raise PaperError('ATR trailing stops require an additional verified ATR update feed; keep this value zero')
        return c

    def configure(self,changes):
        # Read/merge/write under the same reservation. Independent desktop and
        # phone edits must not silently overwrite the other client's fields.
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            current=json.loads(db.execute('SELECT value FROM final_paper_config WHERE id=1').fetchone()[0])
            c=self._configuration(current,changes)
            has_trades=bool(db.execute('SELECT count(*) FROM final_paper_positions').fetchone()[0])
            if has_trades and c['initial_balance']!=current['initial_balance']:raise PaperError('Initial balance cannot be changed after any paper trade')
            if not has_trades:db.execute('UPDATE final_paper_account SET cash=?,peak=?,day_equity=? WHERE id=1',(c['initial_balance'],)*3)
            db.execute('UPDATE final_paper_config SET value=? WHERE id=1',(json.dumps(c),))
            self._event(db,'configuration',c)
        return c

    @staticmethod
    def _symbol_identity(value):
        # Separator/case aliases only; never guess broker suffixes or
        # case-fold Solana base58 addresses.
        if isinstance(value,str) and len(value.strip())<=20 and re.fullmatch(r'[A-Za-z0-9/_-]+',value.strip()):
            return re.sub(r'[/_-]','',value.strip()).upper()
        return value

    @classmethod
    def _signal_key(cls,order):
        return hashlib.sha256(json.dumps([order['market'],cls._symbol_identity(order['symbol']),order.get('side'),order.get('signal_id')]).encode()).hexdigest()

    @classmethod
    def _existing_signal(cls,db,order):
        existing=db.execute('SELECT id FROM final_paper_positions WHERE signal_id=?',(cls._signal_key(order),)).fetchone()
        if existing:return existing[0]
        # Older releases hashed the raw alias. Preserve their consumed setup
        # history instead of reopening it under a canonical symbol after upgrade.
        rows=db.execute("SELECT id,order_json FROM final_paper_positions WHERE json_extract(order_json,'$.signal_id')=? AND json_extract(order_json,'$.market')=?",(order.get('signal_id'),order.get('market')))
        for row in rows:
            if cls._signal_key(json.loads(row['order_json']))==cls._signal_key(order):return row['id']
        return None

    def recorded_signal(self,order):
        with self.db() as db:return self._existing_signal(db,order)

    @staticmethod
    def _valuation_state(order):
        observation=order.get('last_observation')
        if not observation:return 'unverified'
        return 'current' if -2<=time.time()-observation['timestamp']<=30 else 'stale'

    @staticmethod
    def timestamp_policy(observation):
        """Legacy observations used strict UTC; never reinterpret their dates."""
        basis=observation.get('timestamp_basis','utc')
        policy=observation.get('timestamp_policy','utc_v1' if basis=='utc' else None)
        if (basis,policy) not in (('utc','utc_v1'),('hfm_server','hfm_server_calendar_v1'),('hfm_server_eu','hfm_server_eu_legacy_v1')):
            raise PaperError('Unknown paper observation timestamp policy')
        return basis,policy

    @staticmethod
    def _observation(quote, market, symbol):
        if market not in ('crypto','forex','gold','stocks') or not isinstance(symbol,str) or not symbol.strip():
            raise PaperError('Invalid paper instrument')
        if not isinstance(quote,dict) or not isinstance(quote.get('source'),str) or not quote['source'].strip():
            raise PaperError('A sourced real market observation is required')
        # Feed services normalize aliases before this boundary. The explicit
        # requested symbol is retained when a provider omits a symbol field.
        if quote.get('symbol') is not None and PaperEngine._symbol_identity(quote['symbol'])!=PaperEngine._symbol_identity(symbol):
            raise PaperError('Paper observation belongs to another instrument')
        if quote.get('market') is not None and quote['market']!=market:
            raise PaperError('Paper observation belongs to another market')
        event=quote.get('timestamp')
        stamp=number(event if event is not None else quote.get('observed_at'),'observation timestamp')
        basis,policy=PaperEngine.timestamp_policy(quote)
        provenance={'timestamp_basis':basis,'timestamp_policy':policy}
        if basis!='utc' or 'provider_timestamp_raw' in quote or 'timestamp_offset_seconds' in quote:
            from .mt5_time import MT5MarketClock, MT5TimeError
            try:
                provenance=MT5MarketClock(basis).metadata(quote.get('provider_timestamp_raw'),stamp)
            except MT5TimeError:
                raise PaperError('Paper observation timestamp provenance is inconsistent') from None
            if event is None or isinstance(quote.get('timestamp_offset_seconds'),bool) or quote.get('timestamp_offset_seconds')!=provenance['timestamp_offset_seconds']:
                raise PaperError('Paper observation timestamp provenance is inconsistent')
        if 'paper_feed_scope' in quote:
            scope = quote['paper_feed_scope']
            if scope != 'public-market-data' and (not isinstance(scope, str) or not re.fullmatch(r'[a-f0-9]{64}', scope)):
                raise PaperError('Invalid paper feed ownership evidence')
            if scope != 'public-market-data':
                provenance['paper_feed_scope'] = scope
        return {'timestamp':stamp,'timestamp_kind':'provider_event' if event is not None else 'retrieval',
                'source':quote['source'],'market':market,'symbol':symbol,**provenance}

    @staticmethod
    def _advance_day(db, equity):
        day=time.strftime('%Y-%m-%d',time.gmtime(time.time()))
        account=db.execute('SELECT * FROM final_paper_account WHERE id=1').fetchone()
        if account['day']!=day:
            # First observed UTC-day boundary, using the last persisted
            # valuation. Never manufacture an unobserved midnight quote.
            db.execute('UPDATE final_paper_account SET day=?,day_equity=? WHERE id=1',(day,equity))
            return equity
        return account['day_equity']

    def _event(self,db,event,value):db.execute('INSERT INTO final_paper_journal(timestamp,event,payload) VALUES(?,?,?)',(time.time(),event,json.dumps(value,allow_nan=False)))
    def _prices(self,quote,config):
        if not isinstance(quote,dict) or not quote.get('source'):raise PaperError('A sourced real market observation is required')
        event=quote.get('timestamp')
        ts=number(event if event is not None else quote.get('observed_at'),'observation timestamp')
        if not -2<=time.time()-ts<=30:raise PaperError('Paper market observation is stale')
        if (quote.get('bid') is None)!=(quote.get('ask') is None):raise PaperError('A bid/ask observation must contain both sides')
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
    @staticmethod
    def _economics(entry,stop,target,side,unit,assumptions):
        direction=1 if side=='buy' else -1
        slip=assumptions['slippage_bps']/10000
        fee=assumptions['fee_bps']/10000
        stopped=stop*(1-slip*direction)
        exited=target*(1-slip*direction)
        risk=(direction*(entry-stopped)+(entry+stopped)*fee)*unit
        reward=(direction*(exited-entry)-(entry+exited)*fee)*unit
        return risk,reward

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
        observation=self._observation(quote,market,symbol)
        if market!='crypto' and not {'unit_size','quote_currency','unit_step','min_units'}<=set(spec):
            raise PaperError('Verified contract economics required for forex and gold simulation')
        with self.db() as db:equity=self._equity(db)
        risk_per_unit,reward_per_unit=self._economics(entry,stop,target,side,unit_size,c)
        units=min(equity*c['risk_fraction']/risk_per_unit,equity*c['max_leverage']/(entry*unit_size))
        step=number(spec.get('unit_step',.000001),'unit step')
        minimum=number(spec.get('min_units',step),'minimum units')
        maximum=number(spec['max_units'],'maximum units') if spec.get('max_units') is not None else None
        if maximum is not None:
            if maximum<minimum:raise PaperError('Invalid instrument size range')
            units=min(units,maximum)
        units=math.floor(units/step)*step
        if units<minimum:raise PaperError('Paper size below instrument minimum')
        rr=reward_per_unit/risk_per_unit
        if rr<c['min_rr']:raise PaperError('Net paper reward/risk below limit')
        return {'market':market,'symbol':symbol,'side':side,'entry':entry,'stop_loss':stop,'take_profit':target,'units':units,'unit_size':unit_size,'instrument_limits':{'unit_step':step,'min_units':minimum,'max_units':maximum},'risk_amount':units*risk_per_unit,'net_rr':rr,'signal_id':str(strategy.get('setup_id') or strategy.get('timestamp')),'source':quote['source'],'simulated':True,'cost_assumptions':{k:c[k] for k in ('fee_bps','spread_bps','slippage_bps')},'strategy':'liquidity-sweep','created':time.time(),'prepared_observation':observation}
    def submit(self,order,decisions,quote):
        if (not isinstance(decisions,list) or len(decisions)!=6 or
                any(not isinstance(d,dict) or type(d.get('agent_id')) is not int for d in decisions) or
                {d['agent_id'] for d in decisions}!=set(range(1,7)) or
                not all(d.get('approved') is True and d.get('decision')=='approve' for d in decisions)):
            raise PaperError('Six validated role approvals required for paper order')
        if not isinstance(order,dict):raise PaperError('Invalid paper order')
        observation=self._observation(quote,order.get('market'),order.get('symbol'))
        identity=self._signal_key(order)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            c=json.loads(db.execute('SELECT value FROM final_paper_config WHERE id=1').fetchone()[0])
            if not c['enabled']:raise PaperError('Paper trading is disabled')
            existing=self._existing_signal(db,order)
            if existing:return {'id':existing,'duplicate':True,'simulated':True}
            # Revalidate freshness after acquiring the write reservation: a
            # congested ledger cannot turn an old quote into a current fill.
            bid,ask=self._prices(quote,c)
            assumptions={k:c[k] for k in ('fee_bps','spread_bps','slippage_bps')}
            if order.get('cost_assumptions')!=assumptions:
                raise PaperError('Paper cost assumptions changed; obtain new assessments')
            prepared=order.get('prepared_observation')
            if observation['source']!=order.get('source'):
                raise PaperError('Paper observation source changed; obtain new assessments')
            if (prepared or {}).get('paper_feed_scope') != observation.get('paper_feed_scope'):
                raise PaperError('Paper account ownership changed; obtain new assessments')
            if self.timestamp_policy(prepared or {})!=self.timestamp_policy(observation):
                raise PaperError('Paper observation timestamp policy changed; obtain new assessments')
            if prepared and observation['timestamp']<prepared['timestamp']:
                raise PaperError('Paper submission observation precedes preparation')
            current=list(db.execute("SELECT * FROM final_paper_positions WHERE state='open'"));equity=self._equity(db)
            start=self._advance_day(db,equity)
            account=db.execute('SELECT * FROM final_paper_account WHERE id=1').fetchone()
            peak=max(account['peak'],equity)
            if equity<=start*(1-c['max_daily_loss']) or equity<=peak*(1-c['max_drawdown']):raise PaperError('Paper loss/drawdown limit reached')
            if len(current)>=c['max_positions']:raise PaperError('Paper position limit reached')
            approved_entry=number(order.get('entry'),'entry');unit=number(order.get('unit_size',1),'unit size');size=number(order.get('units'),'units')
            limits=order.get('instrument_limits')
            if limits is not None:
                if not isinstance(limits,dict):raise PaperError('Invalid paper instrument limits')
                step=number(limits.get('unit_step'),'unit step');minimum=number(limits.get('min_units'),'minimum units')
                maximum=number(limits['max_units'],'maximum units') if limits.get('max_units') is not None else None
                if size<minimum or (maximum is not None and size>maximum+step*1e-8) or abs(size/step-round(size/step))>1e-7:raise PaperError('Paper quantity outside instrument limits')
            stop=number(order.get('stop_loss'),'stop');target=number(order.get('take_profit'),'target')
            if order.get('side') not in ('buy','sell'):raise PaperError('Invalid paper order structure')
            direction=1 if order['side']=='buy' else -1
            if not (stop<approved_entry<target if direction==1 else target<approved_entry<stop):raise PaperError('Invalid paper order structure')
            approved_risk=self._economics(approved_entry,stop,target,order['side'],unit,c)[0]*size
            if abs(approved_risk-number(order.get('risk_amount'),'risk'))>max(.000001,approved_risk*.000001):
                raise PaperError('Paper risk arithmetic does not match approved size')
            market_entry=ask if direction==1 else bid
            if abs(approved_entry-market_entry)/approved_entry*10000>max(20,c['slippage_bps']*2):raise PaperError('Paper entry moved beyond assumed slippage')
            # Model the fill at the fresh observed side plus declared adverse
            # slippage, never at an obsolete pre-council price.
            entry=market_entry*(1+c['slippage_bps']/10000*direction)
            if not (stop<entry<target if direction==1 else target<entry<stop):raise PaperError('Invalid paper order structure at current quote')
            unit_risk,unit_reward=self._economics(entry,stop,target,order['side'],unit,c)
            risk=unit_risk*size
            rr=unit_reward/unit_risk
            if rr<c['min_rr']:raise PaperError('Paper reward/risk limit failed')
            open_orders=[json.loads(p['order_json']) for p in current]
            if any(o['market']==order['market'] and self._symbol_identity(o['symbol'])==self._symbol_identity(order['symbol']) and o.get('source')!=observation['source'] for o in open_orders):
                raise PaperError('An open paper position for this instrument uses another source')
            if any(o['market']==order['market'] and self._symbol_identity(o['symbol'])==self._symbol_identity(order['symbol']) and self.timestamp_policy(o.get('fill_observation') or o.get('prepared_observation') or {})!=self.timestamp_policy(observation) for o in open_orders):
                raise PaperError('An open paper position for this instrument uses another timestamp policy')
            if any(self._valuation_state(o)!='current' for o in open_orders):
                raise PaperError('Existing paper position valuation is stale or unverified')
            if risk>equity*c['risk_fraction']*1.00000001 or sum(o['risk_amount'] for o in open_orders)+risk>equity*c['max_total_risk']:raise PaperError('Paper exposure limit exceeded')
            if sum(o['risk_amount'] for o in open_orders if o['market']==order['market'])+risk>equity*c['max_correlated_risk']:raise PaperError('Paper same-market exposure limit exceeded')
            if sum(p['mark']*p['units']*o.get('unit_size',1) for p,o in zip(current,open_orders))+entry*size*unit>equity*c['max_leverage']*1.000001:raise PaperError('Paper notional leverage limit exceeded')
            fee=entry*size*unit*c['fee_bps']/10000;pid=identity[:24]
            liquidation_mark=bid if direction==1 else ask
            accepted=dict(order,entry=entry,risk_amount=risk,net_rr=rr,
                          approved_entry=approved_entry,fill_observation=observation,
                          last_observation={**observation,'bid':bid,'ask':ask})
            db.execute("INSERT INTO final_paper_positions(id,signal_id,state,order_json,entry,units,stop,target,entry_fee,mark,created) VALUES(?,?,'open',?,?,?,?,?,?,?,?)",(pid,identity,json.dumps(accepted,allow_nan=False),entry,size,stop,target,fee,liquidation_mark,time.time()))
            db.execute('UPDATE final_paper_account SET cash=cash-?,peak=? WHERE id=1',(fee,peak))
            self._event(db,'simulated_entry',{'id':pid,'order':accepted,'agents':decisions,'entry_fee':fee})
        return {'id':pid,'state':'open','simulated':True}

    def mark(self,market,symbol,quote,close_id=None):
        observation=self._observation(quote,market,symbol);closed=[]
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            c=json.loads(db.execute('SELECT value FROM final_paper_config WHERE id=1').fetchone()[0])
            self._prices(quote,c)  # Keep unavailable/stale/malformed ticks explicit.
            rows=list(db.execute("SELECT * FROM final_paper_positions WHERE state='open'"))
            relevant=[(p,json.loads(p['order_json'])) for p in rows]
            relevant=[(p,o) for p,o in relevant if o['market']==market and self._symbol_identity(o['symbol'])==self._symbol_identity(symbol)]
            matching=[(p,o) for p,o in relevant if o.get('source')==observation['source']]
            if relevant and not matching or any(p['id']==close_id and o.get('source')!=observation['source'] for p,o in relevant):
                raise PaperError('Paper mark source differs from the position feed')
            if any((o.get('fill_observation') or o.get('prepared_observation') or {}).get('paper_feed_scope') != observation.get('paper_feed_scope') for p,o in matching):
                raise PaperError('Paper account ownership differs or is unverified in this legacy position; original records are preserved')
            if any(self.timestamp_policy(o.get('fill_observation') or o.get('prepared_observation') or {})!=self.timestamp_policy(observation) for p,o in matching):
                raise PaperError('Paper mark timestamp policy differs from the position feed; reconnect using its original policy')
            changed=False
            for p,o in matching:
                assumptions=o.get('cost_assumptions',c)
                bid,ask=self._prices(quote,{**c,**assumptions})
                previous=o.get('last_observation')
                if previous:
                    if observation['timestamp']<previous['timestamp']:
                        raise PaperError('Paper mark observation is out of order')
                    if observation['timestamp']==previous['timestamp']:
                        if (bid,ask)!=(previous['bid'],previous['ask']):
                            raise PaperError('Paper quote changed at an already processed timestamp')
                        if close_id not in (p['id'],'all'):continue
                if not changed:self._advance_day(db,self._equity(db))
                changed=True
                direction=1 if o['side']=='buy' else -1;mark=bid if direction==1 else ask
                reason='user_close' if close_id in (p['id'],'all') else 'stop_loss' if (mark-p['stop'])*direction<=0 else 'take_profit' if (mark-p['target'])*direction>=0 else None
                o['last_observation']={**observation,'bid':bid,'ask':ask}
                db.execute('UPDATE final_paper_positions SET mark=?,order_json=? WHERE id=?',(mark,json.dumps(o,allow_nan=False),p['id']))
                if not reason:continue
                exit=mark*(1-assumptions['slippage_bps']/10000*direction);fee=exit*p['units']*o.get('unit_size',1)*assumptions['fee_bps']/10000
                gross=direction*(exit-p['entry'])*p['units']*o.get('unit_size',1);net=gross-p['entry_fee']-fee
                db.execute("UPDATE final_paper_positions SET state='closed',closed=?,exit=?,exit_fee=?,net_pnl=?,reason=? WHERE id=?",(time.time(),exit,fee,net,reason,p['id']))
                db.execute('UPDATE final_paper_account SET cash=cash+? WHERE id=1',(gross-fee,));self._event(db,'simulated_exit',{'id':p['id'],'net_pnl':net,'gross_pnl':gross,'entry_fee':p['entry_fee'],'exit_fee':fee,'exit_price':exit,'observation':observation,'cost_assumptions':assumptions,'reason':reason});closed.append(p['id'])
            if changed:
                equity=self._equity(db);db.execute('UPDATE final_paper_account SET peak=max(peak,?) WHERE id=1',(equity,));db.execute('INSERT INTO final_paper_equity(timestamp,equity) VALUES(?,?)',(time.time(),equity))
        return closed

    def state(self):
        with self.db() as db:
            db.execute('BEGIN')
            config=json.loads(db.execute('SELECT value FROM final_paper_config WHERE id=1').fetchone()[0])
            # The bounded display window must never truncate live simulation
            # positions or the all-history performance aggregates. Otherwise an
            # old open position can disappear from the runtime monitoring loop.
            positions=[dict(p) for p in db.execute("SELECT * FROM final_paper_positions WHERE state='open' ORDER BY created DESC")]
            trades=[dict(p) for p in db.execute("SELECT * FROM final_paper_positions WHERE state='closed' ORDER BY created DESC LIMIT 1000")]
            account=db.execute('SELECT * FROM final_paper_account WHERE id=1').fetchone()
            cash=account['cash'];equity=self._equity(db)
            curve=[dict(r) for r in db.execute('SELECT timestamp,equity FROM final_paper_equity ORDER BY id DESC LIMIT 2000')][::-1]
            totals=db.execute("""SELECT count(*) AS trades,coalesce(sum(net_pnl),0) AS pnl,
                coalesce(sum(CASE WHEN net_pnl>0 THEN 1 ELSE 0 END),0) AS wins,
                coalesce(sum(CASE WHEN net_pnl<0 THEN 1 ELSE 0 END),0) AS losses,
                coalesce(sum(CASE WHEN net_pnl>0 THEN net_pnl ELSE 0 END),0) AS gross_wins,
                coalesce(sum(CASE WHEN net_pnl<0 THEN net_pnl ELSE 0 END),0) AS gross_losses
                FROM final_paper_positions WHERE state='closed'""").fetchone()
            fees=db.execute('SELECT coalesce(sum(entry_fee+coalesce(exit_fee,0)),0) FROM final_paper_positions').fetchone()[0]
        for r in positions+trades:r['order']=json.loads(r.pop('order_json'))
        for position in positions:
            order=position['order'];direction=1 if order['side']=='buy' else -1
            gross=direction*(position['mark']-position['entry'])*position['units']*order.get('unit_size',1)
            position['unrealized_gross_pnl']=gross
            position['unrealized_net_pnl']=gross-position['entry_fee']
            position['valuation_state']=self._valuation_state(order)
        valuation='current' if all(p['valuation_state']=='current' for p in positions) else 'stale_or_unverified'
        count=totals['trades'];wins=totals['wins'];losses=totals['losses']
        return {'mode':'PAPER_SIMULATION','simulated':True,'config':config,'balance':cash,'equity':equity,'valuation_state':valuation,'positions':positions,'history':trades,'history_window':{'limit':1000,'returned':len(trades),'total':count,'truncated':count>len(trades)},'equity_curve':curve,'statistics':{'unrealized_gross_pnl':equity-cash,'drawdown_fraction':max(0.,(account['peak']-equity)/account['peak']) if account['peak']>0 else None,'trades':count,'realized_net_pnl':totals['pnl'],'fees':fees,'win_rate':wins/count if count else None,'average_win':totals['gross_wins']/wins if wins else None,'average_loss':totals['gross_losses']/losses if losses else None,'profit_factor':totals['gross_wins']/-totals['gross_losses'] if losses else None,'expectancy':totals['pnl']/count if count else None},'limitations':['Simulated fills use observed ticks and explicit cost assumptions, not actual transactions.','No partial fills, depth/impact or guaranteed stop execution is modeled.','Open net PnL includes the charged simulated entry fee; an unincurred future exit fee is not represented as realized.','Same-market risk grouping is a conservative cap, not a statistical correlation matrix.','UTC daily loss uses the last persisted valuation at the first observed day boundary, not an invented midnight price.','History display is limited to the latest 1000 closed trades; statistics cover the complete ledger.','No profitability or broker readiness is established.']}
