import unittest
from tests.helpers import make


class WebsiteLaunch(unittest.TestCase):
    def setUp(self):
        self.a, self.mac, self.model, self.clock, self.voice = make()
        self.a.tools.apps = lambda: {'google chrome': 'Google Chrome'}
        self.google = ('open', 'https://www.google.com')
        self.phrase = 'just adding something open google please'

    def test_reported_followup(self):
        self.a.hear('Ultron hello')
        self.a.hear(self.phrase)
        self.assertEqual(self.mac.calls, [self.google])
        self.assertEqual(len(self.model.seen), 1)

    def test_typed_and_wake(self):
        self.a.type(self.phrase)
        self.a.hear('Ultron, open google.com please')
        self.a.type('Okay, could you open Google Chrome?')
        self.assertEqual(self.mac.calls,[self.google,self.google,('open','-a','Google Chrome')])
        self.assertFalse(self.model.seen)

    def test_permissions(self):
        self.a.config['permissions']['web'] = False
        self.a.type('Open Google')
        self.assertIn('off', self.voice.said[-1])
        self.assertFalse(self.a.tools.execute('open_app',{'name':'google'})['ok'])
        self.assertFalse(self.mac.calls)

    def test_no_ambient_or_negated_launch(self):
        self.a.hear('Ultron hi')
        self.a.hear("Don't open Google please")
        self.a.set_mode('ambient')
        self.a.hear('Ultron hello')
        self.a.hear(self.phrase)
        self.assertFalse(self.mac.calls)
        self.a.hear('Ultron open Google')
        self.assertEqual(self.mac.calls,[self.google])

    def test_failure(self):
        self.mac.broken=True
        self.a.type('Open Google')
        self.assertIn('refused',self.voice.said[-1])
