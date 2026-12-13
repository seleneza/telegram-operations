"""Generate replay data from original Telegram functions using offline adapters."""
import json,re
from pathlib import Path
from datetime import timedelta
import telegram_source as s
from offline_harness import setup,update
from preview_translation import english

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
    help_text=s.tg_cmd_help().split('<b>── Scoring')[0].rstrip()
    command_inputs=['/help','/status','/positions','/config','/perf','/regime','/weakness',
        '/sync','/sell DEMO','/sell all','/sl DEMO 90','/block DEMO','/unblock DEMO',
        '/pause 30m','/pause 2h','/resume','/set COOLDOWN_POST_TRADE_SEC 900','/whitelist 10','/stop']
    entries=[]
    for text in command_inputs:
        http=setup([[update(1,text)]])
        s.telegram_listener(None)
        reply=http.posts[0]['json']['text']
        if text=='/help':reply=help_text
        if text in ['/status','/sync']:
            reply='\n'.join(re.sub(r'<code>.*?</code>','<code>[omitted for portfolio]</code>',line) if any(k in line for k in ['Portfolio','Libre','Perf 24h','Capital réel','Peak réinitialisé']) else line for line in reply.splitlines())
        note='Original command handler; isolated fictional state. No live connection.'
        if text in ['/positions','/weakness','/perf','/sell DEMO','/sell all','/sl DEMO 90']:
            note='Original empty-state response: the fictional account contains no positions or trades. No sale or stop change occurs.'
        if text in ['/config','/regime']:
            note='Original formatter with fictional parameter values. These are not the live bot settings.'
        if text=='/sync':note='Original reply with a no-op sync adapter and fictional account state; no real synchronisation.'
        if text.startswith('/whitelist'):note='Original handler with a fictional list provider; no market scan.'
        if text.startswith('/set'):note='Changes only the isolated test module; no live configuration change.'
        if text=='/help':note='Original help menu; strategy appendix omitted from this Telegram-focused preview.'
        entries.append({'command':text,'reply':reply,'note':note})
    data={'entries':entries,'help':help_text,'commands':commands,'report':report,'watch':watch,'command_names':json.loads(Path('CATALOGUE.json').read_text())['commands']}
    data=english(data)
    data['presentation_language']='en'
    data['translation_note']='English presentation of original French replies; original function bodies are unchanged.'
    Path('preview-data.js').write_text('window.PREVIEW='+json.dumps(data,ensure_ascii=False)+';\n')
if __name__=='__main__':build()
