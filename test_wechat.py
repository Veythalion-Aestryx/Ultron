import unittest
from tests.helpers import make

class LaunchTests(unittest.TestCase):
    def setUp(self):
        self.a, self.mac, self.model, self.clock, self.voice = make()
        self.a.tools.apps = lambda: {'wechat':'WeChat','safari':'Safari'}

    def test_reported_sequence(self):
        self.a.type('hi')
        self.a.hear('hiiiii')
        self.a.hear('Please')
        self.a.hear('Open we chat.')
        self.assertEqual(self.mac.calls, [('open','-a','WeChat')])
        self.assertEqual(len(self.model.seen),3)
        self.a.hear('Open Safari')
        self.assertEqual(self.mac.calls[-1],('open','-a','Safari'))

    def test_typed_and_addressed(self):
        self.a.type('Open we chat.')
        self.a.hear('Ultron, open WeChat.')
        self.assertEqual(self.mac.calls, [('open','-a','WeChat')]*2)
        self.assertFalse(self.model.seen)

    def test_chinese_bundle(self):
        self.a.tools.apps=lambda:{'微信':'微信'}
        self.a.type('Open WeChat')
        self.assertEqual(self.mac.calls,[('open','-a','微信')])

    def test_ambient_and_timeout(self):
        self.a.hear('Ultron hi')
        self.clock.now += 13
        self.a.hear('Open we chat.')
        self.a.set_mode('ambient')
        self.a.hear('Ultron hi')
        self.a.hear('Open we chat.')
        self.assertFalse(self.mac.calls)
        self.assertEqual(self.model.seen[-1][1],[])

    def test_permission_and_failed_launch(self):
        self.a.config['permissions']['apps']=False
        self.a.type('Open WeChat')
        self.assertFalse(self.mac.calls)
        self.assertIn('off',self.voice.said[-1])
        self.a.config['permissions']['apps']=True
        self.mac.broken=True
        self.a.type('Open WeChat')
        self.assertIn('refused',self.voice.said[-1])
