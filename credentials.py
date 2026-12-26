"""Use only the macOS Keychain backend; never fall back to file storage."""
import getpass
import os
import sys
import warnings

SERVICE = 'Ultron Mac · OpenAI'
ACCOUNT = 'OPENAI_API_KEY'


def keychain():
    from keyring.backends.macOS import Keyring
    return Keyring()


def load_key():
    override = os.environ.pop(ACCOUNT, '').strip()
    if override:
        return override
    try:
        vault = keychain()
        saved = vault.get_password(SERVICE, ACCOUNT)
        if saved:
            return saved
    except Exception:
        vault = None
        print('Cannot access Keychain. Any key entered will be session-only.')
    if not sys.stdin.isatty():
        return ''
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            key = getpass.getpass('OpenAI API key (hidden; Return for offline commands): ').strip()
        if key and vault and input('Save this key in macOS Keychain? [y/N] ').strip().lower() in ('y','yes'):
            try:
                vault.set_password(SERVICE, ACCOUNT, key)
                print('Saved in macOS Keychain.')
            except Exception:
                print('Keychain could not save the key. Using it for this session only.')
        return key
    except (getpass.GetPassWarning, EOFError, OSError):
        print('Secure input unavailable. Starting offline.')
        return ''
