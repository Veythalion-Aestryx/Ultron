import unittest
from unittest.mock import patch,Mock
from pathlib import Path
from tests.helpers import make
from ultron.voice import Speaker
from ultron.eleven import Eleven, EXAMPLES
from ultron.config import Config

class SpeechTests(unittest.TestCase):
    def setUp(self):
        self.a=make()[0]
        self.a.speaker=self.s=Speaker(self.a.config)
        self.s.eleven.key='dummy'
        self.req=patch('ultron.eleven.requests.request').start()
        self.audio=patch('ultron.voice.subprocess.Popen').start()
        self.addCleanup(patch.stopall)
        self.audio.return_value.wait.return_value=0
        self.audio.return_value.returncode=0
        self.req.return_value=Mock(status_code=200,content=b'test',headers={'Content-Type':'audio/mpeg'})

    def test_default_local(self):
        self.s.say('你好')
        self.req.assert_not_called()
        self.assertIn('Tingting',self.audio.call_args.args[0])

    def test_preview_no_persistence(self):
        self.s.say(EXAMPLES['zh'],preview='voice1')
        self.assertEqual(self.req.call_args.kwargs['json']['text'],EXAMPLES['zh'])
        self.assertEqual(self.a.config['eleven_voice'],'')
        player,path=self.audio.call_args.args[0]
        self.assertEqual(player,'/usr/bin/afplay')
        self.assertFalse(Path(path).exists())

    def test_fallback(self):
        self.a.config['eleven_voice']='voice1'
        self.req.return_value.status_code=401
        self.s.say('hi')
        self.assertEqual(self.audio.call_args.args[0][0],'say')
        self.assertIn('401',self.s.eleven.notice)

    def test_privacy(self):
        self.a.set_mode('privacy')
        self.a.jobs.put(('preview',(self.a.revision,self.s.generation,'voice1','test')))
        self.a.step(0)
        self.req.assert_not_called()

    def test_paging(self):
        self.req.side_effect=[Mock(status_code=200,json=lambda:{'voices':[{'voice_id':'v1','name':'Z'}],'has_more':True,'next_page_token':'next'}),Mock(status_code=200,json=lambda:{'voices':[{'voice_id':'v2','name':'A'}]})]
        self.assertEqual([x['name'] for x in self.s.eleven.voices()],['A','Z'])
        self.assertEqual(self.req.call_args.kwargs['params']['next_page_token'],'next')

    def test_interruption(self):
        self.a.config['eleven_voice']='voice1'
        self.req.side_effect=lambda *args,**kw: (self.s.stop(),self.req.return_value)[1]
        self.s.say('hello')
        self.audio.assert_not_called()

    def test_picker_consent_and_restart(self):
        from ultron.server import start_server
        import http.client,json
        port=int(start_server(self.a, [0]).split(':')[-1].strip('/'))
        def call(path, body=None):
            conn=http.client.HTTPConnection('127.0.0.1',port,timeout=4)
            if body is None: conn.request('GET',path)
            else: conn.request('POST',path,json.dumps(body),headers={'X-Ultron-Token':token})
            res=conn.getresponse()
            return res.status,res.read().decode()
        page=call('/')[1]
        token=page.split('const token = "')[1].split('"')[0]
        self.assertIn('id="voiceOpen"',page)
        self.assertEqual(call('/api/voice/select',{'id':'voice1'})[0],400)
        self.assertEqual(call('/api/voice/select',{'id':'voice1','consent':True})[0],200)
        self.assertEqual(Config(self.a.config.path)['eleven_voice'],'voice1')
        self.assertNotIn('dummy',self.a.config.path.read_text())
        self.assertEqual(call('/api/voice/select',{'id':''})[0],200)
        self.assertFalse(Config(self.a.config.path)['eleven_voice'])
