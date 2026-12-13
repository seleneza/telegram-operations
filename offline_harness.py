"""New offline adapters around unchanged source functions. No network dependencies."""
from pathlib import Path
import logging
import threading
from datetime import datetime, timedelta, timezone
import telegram_source as source

class Reply:
    def __init__(self, data): self.data=data
    def raise_for_status(self): pass
    def json(self): return self.data

class OfflineHTTP:
    def __init__(self, updates=None, outcome='ok'):
        self.updates=list(updates or []); self.outcome=outcome
        self.posts=[];self.polls=[]
    def post(self, url, **kwargs):
        self.posts.append(kwargs)
        if self.outcome=='timeout': raise TimeoutError('fictional timeout')
        return Reply({'ok': self.outcome=='ok'})
    def get(self,url,**kwargs):
        self.polls.append(kwargs)
        if self.updates:return Reply({'ok':True,'result':self.updates.pop(0)})
        source.state['stopped']=True
        return Reply({'ok':True,'result':[]})

class Clock:
    def sleep(self,seconds): pass

def setup(updates=None, outcome='ok', backlog=True):
    source.requests=OfflineHTTP(updates,outcome)
    source.log=logging.getLogger('offline-telegram')
    source.time=Clock();source.datetime=datetime;source.timedelta=timedelta;source.timezone=timezone
    source.TELEGRAM_TOKEN='OFFLINE_PLACEHOLDER'
    source.TELEGRAM_CHAT_ID='fictional-operator'
    source.TELEGRAM_PROCESS_BACKLOG=backlog
    fixed=datetime(2026,1,1,10,tzinfo=timezone.utc)
    source.utc_now=lambda:fixed
    source.state={'stopped':False,'lock':threading.Lock(),'pause_until':None,'drawdown_stop_time':None,'blocked_pairs':set(),
        'open_positions':{},'fear_greed_value':50,'ema_cross_ratio':0,'time_watches':{}}
    source._last_portfolio_report=fixed-timedelta(hours=2)
    source._last_time_watch_report=fixed-timedelta(hours=2)
    source.get_portfolio_value=lambda client:0
    source.get_balance=lambda client,asset:0
    source.update_portfolio_history=lambda value:None
    source.get_drawdown_24h=lambda value:0
    source.get_session_name=lambda:'FICTIONAL SESSION'
    source._market_mode_label=lambda *args:'FICTIONAL CONTEXT'
    source._age_hours=lambda dt:(fixed-dt).total_seconds()/3600
    source.TIME_WATCH_ENABLED=True;source.TIME_WATCH_TELEGRAM_HOURLY_ENABLED=True
    # Fictional dependencies for every original command; never call an exchange.
    import ast, os, csv
    source.os=os; source.csv=csv
    for node in ast.walk(ast.parse(Path(source.__file__).read_text())):
        if isinstance(node,ast.Name) and isinstance(node.ctx,ast.Load) and node.id.isupper():
            if not hasattr(source,node.id): setattr(source,node.id,1)
    source.state.update(greylist_positions={},fear_greed_source='fictional',fear_greed_timestamp=fixed,
        ema_cross_ratio=0,subregime='DEMO_REGIME',proposed_subregime='DEMO_REGIME',breadth_state='DEMO',
        ema_down_current=0,breadth_delta_1=0,breadth_delta_2=0)
    source._make_aware=lambda dt:dt
    source._regime_severity=lambda label:0
    source.get_regime_profile=lambda label:dict(score_min=1,g3_min=1,macd_max=1,rsi_max=1,rsi_min=None,gain24h_max=1,vol_min=1)
    source.get_effective_max_positions=lambda label:1
    source.get_price=lambda *args:100
    source.sync_manual_sells=lambda client:None
    source.execute_sell=lambda *args,**kwargs:False  # fail closed; no trade execution
    source.save_positions=lambda:None  # isolated in-memory demonstration only
    source.TG_SETTABLE_PARAMS={'COOLDOWN_POST_TRADE_SEC':(0,3600,int)}
    source.WHITELIST_SIZE=10; source.ANCHOR_PAIRS=[]
    source.build_whitelist=lambda client,size:['DEMO'+str(i)+'USDT' for i in range(size)]
    source._commit_whitelist=lambda values,*args:source.state.update(whitelist=values)
    source.TRADE_FILE=os.devnull
    return source.requests

def update(ident, text, chat='fictional-operator'):
    return {'update_id':ident,'message':{'chat':{'id':chat},'text':text}}
