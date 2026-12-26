import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from types import SimpleNamespace
from tests.helpers import make
from ultron.control import validate, MacInput
from ultron.config import Config
from ultron.voice import Transcriber


class Bilingual(unittest.TestCase):
    def test_migration(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'config.json'
            path.write_text('{"language":"en","voice":"Daniel"}')
            config=Config(path)
            self.assertEqual(config['language'],'auto')
            config.update_from_ui({'language':'en'})
            self.assertEqual(Config(path)['language'],'en')

    def test_multilingual_model(self):
        f=Mock()
        with patch.dict(sys.modules,{'faster_whisper':f}):
            t=Transcriber(make()[0].config)
            f.WhisperModel.assert_called_once_with('base',device='cpu',compute_type='int8')
            t.model.transcribe.return_value=([],None)
            t([])
            self.assertIsNone(t.model.transcribe.call_args.kwargs['language'])

    def test_launch(self):
        a,mac,model,_,speaker=make()
        a.tools.apps=lambda:{'wechat':'WeChat','notes':'Notes','safari':'Safari'}
        a.hear('奥创，打开微信。')
        a.hear('奧創，打開谷歌！')
        a.hear('Ultron，打开备忘录')
        a.hear('Ultron, open Safari.')
        self.assertEqual(mac.calls,[('open','-a','WeChat'),('open','https://www.google.com'),('open','-a','Notes'),('open','-a','Safari')])
        self.assertFalse(model.seen)
        self.assertIn('已打开微信',speaker.said[0])
        a.hear('奥创，隐私模式')
        self.assertEqual(a.mode,'privacy')


class ComputerTests(unittest.TestCase):
    def setUp(self):
        self.a,self.mac,self.model,self.clock,self.voice=make()
        self.c=self.a.computer
        self.driver=self.c.driver=Mock()
        self.driver.region.return_value='data:image/png;base64,test'
        thread=patch('ultron.control.threading.Thread').start()
        self.addCleanup(patch.stopall)
        thread.side_effect=lambda target,args,daemon:SimpleNamespace(start=lambda:target(*args))

    def test_off_by_default(self):
        self.a.type('Computer, type hello in Notes')
        self.assertIsNone(self.c.pending)
        with self.assertRaises(ValueError):self.c.capture('test')
        self.assertFalse(self.model.seen)

    def test_bilingual_approval(self):
        self.c.enable()
        self.a.hear('奥创，电脑控制，在备忘录输入你好')
        review=self.c.state()['review']
        self.assertIn('你好',review['label'])
        self.a.hear('Ultron confirm')
        self.driver.run.assert_not_called()
        self.c.decide(review['id'],True)
        self.driver.run.assert_called_once()
        with self.assertRaises(ValueError):self.c.decide(review['id'],True)

    def test_expired_cancelled_or_replaced(self):
        self.c.enable()
        self.c.propose('type A in Notes')
        first=self.c.pending['id']
        self.c.propose('type B in Notes')
        with self.assertRaises(ValueError):self.c.decide(first,True)
        self.c.decide(self.c.pending['id'],False)
        self.c.propose('type C in Notes')
        self.clock.now+=61
        with self.assertRaises(ValueError):self.c.decide(self.c.pending['id'],True)
        self.driver.run.assert_not_called()

    def test_ambient_no_plan(self):
        self.a.set_mode('ambient')
        self.c.enable()
        self.a.hear('computer, type hello in Notes')
        self.assertIsNone(self.c.pending)
        self.assertFalse(self.mac.calls)

    def test_approval_separate_from_capture(self):
        self.c.enable()
        sel=self.c.capture('这是什么错误？')
        self.assertFalse(self.model.seen)
        self.assertNotIn('base64',str(self.c.state()))
        self.c.decide(sel['id'],True)
        messages,tools=self.model.seen[0]
        self.assertFalse(tools)
        self.assertEqual(messages[-1]['content'][1]['image_url'],sel['image'])
        self.assertFalse(self.a.brain.turns)

    def test_stopping(self):
        self.c.enable()
        self.c.propose('type hello in TextEdit')
        self.a.emergency_off()
        self.assertFalse(self.c.enabled)
        self.assertIsNone(self.c.pending)
        self.c.enable()
        self.c.capture('explain')
        self.a.set_mode('privacy')
        self.assertIsNone(self.c.pending)
        self.assertFalse(self.c.enabled)
        self.assertFalse(self.model.seen)

    def test_multistep_plan(self):
        self.c.enable()
        plan={'app':'Safari','steps':[{'action':'move','value':[400,210]},{'action':'scroll','value':'down'}]}
        self.model.replies=[json.dumps(plan)]
        self.a.type('Computer, move to 400 210 in Safari and scroll down')
        self.assertEqual(self.c.pending['plan'],plan)
        self.assertFalse(self.driver.run.called)
        self.c.decide(self.c.pending['id'],True)
        self.assertTrue(self.driver.run.called)

    def test_invalid_actions(self):
        for app,action,value in [('Terminal','type','hello'),('Notes','type','abc\n'),('Safari','type','text'),('Notes','key','enter'),('Notes','shell','open'),('Notes','click',[-1,4])]:
            with self.assertRaises(ValueError):validate({'app':app,'steps':[{'action':action,'value':value}]})

    def test_quartz_input_and_focus(self):
        q,a=Mock(),Mock()
        q.CGEventSourceKeyState.return_value=False
        app=Mock()
        app.isTerminated.return_value=False
        app.processIdentifier.return_value=222
        a.NSRunningApplication.runningApplicationsWithBundleIdentifier_.return_value=[app]
        front=a.NSWorkspace.sharedWorkspace.return_value.frontmostApplication
        front.return_value=app
        with patch.dict(sys.modules,{'Quartz':q,'AppKit':a}), patch('time.sleep'):
            plan={'app':'Notes','steps':[{'action':'type','value':'你好'}]}
            MacInput().run(plan,lambda:True)
            self.assertEqual(q.CGEventPostToPid.call_count,4)
            front.return_value=Mock()
            with self.assertRaises(ValueError):MacInput().run(plan,lambda:True)
            self.assertEqual(q.CGEventPostToPid.call_count,4)
