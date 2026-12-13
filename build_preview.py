"""Generate replay data from original Telegram functions using offline adapters."""
import json,re
from pathlib import Path
from datetime import timedelta
import telegram_source as s
from offline_harness import setup,update

def build():
    http=setup([[update(1,'/pause 30m'),update(2,'/resume'),update(3,'/block DEMO'),update(4,'/unblock DEMO'),update(5,'/unknown')]])
    s.telegram_listener(None)
    commands=[p['json']['text'] for p in http.posts]
    http=setup();s.tg_portfolio_report(None)
    report=http.posts[0]['json']['text']
    # Deliberate presentation redaction: original formatter executed with zero stubs.
    report='\n'.join(re.sub(r'<code>.*?</code>','<code>[omitted for portfolio]</code>',line) if any(k in line for k in ['Portfolio','Libre','Perf 24h']) else line for line in report.splitlines())
    http=setup();s.state['time_watches']={'DEMO':{'entry_time':s.utc_now()-timedelta(hours=3),'scalp_hit':False,'stagnating_120m':True}}
    s.tg_time_watch_hourly_report();watch=http.posts[0]['json']['text']
    data={'commands':commands,'report':report,'watch':watch,'command_names':json.loads(Path('CATALOGUE.json').read_text())['commands']}
    Path('preview-data.js').write_text('window.PREVIEW='+json.dumps(data,ensure_ascii=False)+';\n')
if __name__=='__main__':build()
