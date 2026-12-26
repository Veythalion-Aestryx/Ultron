import unittest
from unittest.mock import patch, Mock
from tests.helpers import make
from ultron.brain import GPT


def response(item):
    result = Mock(status_code=200)
    result.json.return_value = {'status':'completed', 'output':[item]}
    return result


class GPTTests(unittest.TestCase):
    def setUp(self):
        self.a, self.mac, _, self.clock, self.speaker = make()
        self.a.brain.model = GPT(self.a.config['model'], object().__class__.__name__)
        self.text = response({'type':'message','content':[{'type':'output_text','text':'Here, Architect.'}]})
        self.call = response({'type':'function_call','name':'open_app','arguments':'{"name":"Safari"}', 'call_id':'test-call'})

    @patch('requests.post')
    def test_response_round_trip(self, post):
        post.side_effect = [self.call, self.text, self.text]
        self.a.hear('Ultron bring up my browser')
        self.assertIn(('open','-a','Safari'),self.mac.calls)
        first, second = [x.kwargs['json'] for x in post.call_args_list]
        self.assertFalse(first['store'])
        self.assertIn('open_app',[t['name'] for t in first['tools']])
        self.assertEqual(second['input'][-1]['call_id'],'test-call')
        self.assertEqual(second['input'][-1]['type'],'function_call_output')
        self.a.hear('What else?')
        follow = post.call_args.kwargs['json']
        self.assertNotIn('tools',follow)
        self.assertEqual(follow['input'][-2]['content'],'Here, Architect.')

    @patch('requests.post')
    def test_ambient_isolated(self, post):
        post.side_effect = [self.call,self.text]
        self.a.hear('unaddressed sentence')
        post.assert_not_called()
        self.a.set_mode('ambient')
        self.a.hear('ambient-only phrase')
        self.assertNotIn('tools',post.call_args.kwargs['json'])
        self.assertFalse(self.mac.calls)
        self.a.set_mode('wake')
        self.a.hear('Ultron hello')
        self.assertNotIn('ambient-only',str(post.call_args.kwargs['json']))

    @patch('requests.post')
    def test_privacy_during_request(self, post):
        def interrupt(*args,**kwargs):
            self.a.set_mode('privacy')
            return self.call
        post.side_effect = interrupt
        self.a.hear('Ultron bring up my browser')
        self.a.hear('Ultron open Notes')
        self.assertFalse(self.mac.calls)
        self.assertFalse(self.speaker.said)
        self.assertEqual(post.call_count,1)

    @patch('requests.post')
    def test_offline(self, post):
        self.a.brain.model.key = ''
        self.a.hear('Ultron open Safari')
        post.assert_not_called()
        self.assertIn(('open','-a','Safari'), self.mac.calls)

    @patch('requests.post')
    def test_api_failure_after_action_does_not_repeat(self, post):
        post.side_effect = [self.call,Mock(status_code=429)]
        self.a.hear('Ultron bring up my browser')
        self.assertEqual(len(self.mac.calls),1)
