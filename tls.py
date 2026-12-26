"""Choose a verified CA file before loading HTTP clients in the Mac bundle."""
import os
from pathlib import Path
import ssl
import sys


def configure(contents):
    candidates = [contents / 'Resources/trust/cacert.pem',
                  contents / 'Resources/certifi/cacert.pem',
                  contents / 'Frameworks/certifi/cacert.pem',
                  contents / 'Frameworks/trust/cacert.pem']
    for candidate in candidates:
        try:
            context = ssl.create_default_context(cafile=str(candidate))
            if not context.cert_store_stats()['x509_ca']:
                continue
        except (OSError, ValueError):
            continue
        for name in ('REQUESTS_CA_BUNDLE', 'SSL_CERT_FILE'):
            os.environ[name] = str(candidate)
        return candidate
    raise RuntimeError('Ultron could not load its bundled CA certificates. Reinstall from a fresh build.')


def startup():
    if getattr(sys, 'frozen', False):
        configure(Path(sys.executable).resolve().parents[1])
    if '--check-certificates' in sys.argv:
        import requests
        with requests.Session() as session:
            verify = session.merge_environment_settings('https://api.openai.com/', {}, None, None, None)['verify']
            if not isinstance(verify, str) or not ssl.create_default_context(cafile=verify).cert_store_stats()['x509_ca']:
                raise RuntimeError('Requests cannot read the installed CA bundle.')
        raise SystemExit(0)
