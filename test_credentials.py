import os
import unittest
from unittest.mock import patch, Mock
from ultron.credentials import load_key


class KeychainTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch.dict(os.environ, clear=True).start()
        self.vault = patch('ultron.credentials.keychain').start().return_value
        self.vault.get_password.return_value = None
        patch('sys.stdin.isatty', return_value=True).start()
        self.prompt = patch('getpass.getpass', return_value='dummy').start()
        self.choice = patch('builtins.input', return_value='y').start()
        self.output = patch('builtins.print').start()

    def test_save_and_reuse(self):
        self.assertEqual(load_key(),'dummy')
        self.vault.set_password.assert_called_once()
        self.vault.get_password.return_value = 'dummy'
        self.assertEqual(load_key(),'dummy')
        self.prompt.assert_called_once()
        self.assertNotIn('dummy',str(self.output.mock_calls))

    def test_session_only(self):
        self.choice.return_value = 'n'
        self.assertEqual(load_key(),'dummy')
        self.vault.set_password.assert_not_called()

    def test_offline(self):
        self.prompt.return_value = ''
        self.assertEqual(load_key(),'')
        self.choice.assert_not_called()

    def test_locked(self):
        self.vault.get_password.side_effect = RuntimeError
        self.assertEqual(load_key(),'dummy')
        self.vault.set_password.assert_not_called()

    def test_write_failure(self):
        self.vault.set_password.side_effect = RuntimeError('dummy')
        self.assertEqual(load_key(),'dummy')
        self.assertNotIn('dummy',str(self.output.mock_calls))
