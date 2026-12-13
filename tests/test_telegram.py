import unittest
from datetime import timedelta
import telegram_source as s
from offline_harness import setup,update

class TelegramTests(unittest.TestCase):
    def test_help_routes_to_original_menu(self):
        http=setup([[update(1,"/help")]]);s.telegram_listener(None)
        self.assertEqual(http.posts[0]["json"]["text"],s.tg_cmd_help())
        self.assertIn("/status",http.posts[0]["json"]["text"])
        self.assertIn("/help",http.posts[0]["json"]["text"])

    def test_preview_covers_every_help_command(self):
        import json
        from pathlib import Path
        from build_preview import build
        build()
        data=json.loads(Path('preview-data.js').read_text().removeprefix('window.PREVIEW=').strip().removesuffix(';'))
        expected=set(json.loads(Path('CATALOGUE.json').read_text())['commands'])
        self.assertEqual({e['command'].split()[0] for e in data['entries']},expected)
        for e in data['entries']:
            self.assertTrue(e['reply'])
            self.assertNotIn('Erreur',e['reply'],e['command'])
        self.assertIn('/sell all',[e['command'] for e in data['entries']])

    def test_api_acceptance_is_true(self):
        http=setup();self.assertTrue(s.send_telegram('FICTIONAL',silent=True))
        self.assertEqual(http.posts[0]['timeout'],5)
        self.assertTrue(http.posts[0]['json']['disable_notification'])
        self.assertEqual(http.posts[0]['json']['parse_mode'],'HTML')
    def test_api_rejection_is_false(self):
        setup(outcome='reject')
        with self.assertLogs('offline-telegram',level='ERROR'):self.assertFalse(s.send_telegram('FICTIONAL'))
    def test_timeout_is_false(self):
        setup(outcome='timeout')
        with self.assertLogs('offline-telegram',level='ERROR'):self.assertFalse(s.send_telegram('FICTIONAL'))
    def test_missing_credentials_do_not_post(self):
        http=setup();s.TELEGRAM_TOKEN=''
        with self.assertLogs('offline-telegram',level='ERROR'):self.assertFalse(s.send_telegram('FICTIONAL'))
        self.assertEqual(http.posts,[])
    def test_chat_filter_and_command_only(self):
        http=setup([[update(1,'/pause 30m','other-fictional-chat'),update(2,'hello'),update(3,'/pause 30m')]])
        s.telegram_listener(None)
        self.assertEqual(len(http.posts),1)
        self.assertEqual(s.state['pause_until'],s.utc_now()+timedelta(minutes=30))
        self.assertEqual(http.polls[1]['params']['offset'],4)
    def test_backlog_skipped_at_start(self):
        http=setup([[update(8,'/pause 2h')],[update(9,'/resume')]],backlog=False)
        s.telegram_listener(None)
        self.assertEqual(http.polls[1]['params']['offset'],9)
        self.assertEqual(len(http.posts),1)
        self.assertIsNone(s.state['pause_until'])
    def test_unknown_command_replies(self):
        http=setup([[update(1,'/unknown')]]);s.telegram_listener(None)
        self.assertIn('Commande inconnue',http.posts[0]['json']['text'])
    def test_stop_exits_listener(self):
        http=setup([[update(1,'/stop')]]);s.telegram_listener(None)
        self.assertTrue(s.state['stopped']);self.assertEqual(len(http.polls),1)
    def test_hourly_report_throttled(self):
        http=setup();s.tg_portfolio_report(None);s.tg_portfolio_report(None)
        self.assertEqual(len(http.posts),1);self.assertTrue(http.posts[0]['json']['disable_notification'])
    def test_time_watch_feature_flag_and_throttle(self):
        http=setup();s.state['time_watches']={'DEMO':{'entry_time':s.utc_now()-timedelta(hours=3),'scalp_hit':False,'stagnating_120m':True}}
        s.TIME_WATCH_TELEGRAM_HOURLY_ENABLED=False;s.tg_time_watch_hourly_report();self.assertEqual(http.posts,[])
        s.TIME_WATCH_TELEGRAM_HOURLY_ENABLED=True;s.tg_time_watch_hourly_report();s.tg_time_watch_hourly_report()
        self.assertEqual(len(http.posts),1);self.assertIn('TIME WATCH',http.posts[0]['json']['text'])

if __name__=='__main__':unittest.main()
