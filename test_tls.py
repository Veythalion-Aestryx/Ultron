import os
from pathlib import Path
import shutil
import ssl
import tempfile
import unittest
from unittest.mock import patch
import certifi
import requests
from ultron.tls import configure, startup
from tests.helpers import make


class CertificateTests(unittest.TestCase):
    def test_missing_frameworks_and_stale_env(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'REQUESTS_CA_BUNDLE':'/missing','SSL_CERT_FILE':'/missing'}):
            root=Path(tmp)/'Ultron 3.3.app/Contents'
            pem=root/'Resources/trust/cacert.pem'
            pem.parent.mkdir(parents=True)
            shutil.copyfile(certifi.where(),pem)
            with patch('sys.frozen',True,create=True), patch('sys.executable',str(root/'MacOS/Ultron')),patch('sys.argv',['Ultron','--check-certificates']):
                with self.assertRaises(SystemExit) as exitcode:
                    startup()
                self.assertEqual(exitcode.exception.code,0)
            self.assertEqual(Path(os.environ['REQUESTS_CA_BUNDLE']),pem.resolve())
            self.assertTrue(ssl.create_default_context().check_hostname)
            with requests.Session() as s:
                verify=s.merge_environment_settings('https://api.openai.com/',{},None,None,None)['verify']
                self.assertEqual(Path(verify),pem.resolve())

    def test_bad_bundle_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            pem=root/'Resources/trust/cacert.pem'
            pem.parent.mkdir(parents=True)
            pem.write_text('invalid')
            with self.assertRaises(RuntimeError):configure(root)
            fallback=root/'Resources/certifi/cacert.pem'
            fallback.parent.mkdir()
            shutil.copyfile(certifi.where(),fallback)
            with patch.dict(os.environ):self.assertEqual(configure(root),fallback)

    def test_zoom_does_not_need_gpt(self):
        a,mac,model,_,_=make()
        a.type('Open zoom')
        a.hear('Ultron open Zoom')
        a.hear('奥创，打开Zoom')
        self.assertEqual(mac.calls,[('open','-b','us.zoom.xos')]*3)
        self.assertFalse(model.seen)
        a.config['permissions']['apps']=False
        a.type('open zoom')
        self.assertEqual(len(mac.calls),3)
