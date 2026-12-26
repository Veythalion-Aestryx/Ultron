from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

import certifi

files = [(certifi.where(), 'trust'), ('ultron/web/index.html', 'ultron/web')]
files += collect_data_files('faster_whisper') + collect_data_files('certifi')
for package in ('keyring', 'huggingface_hub', 'faster-whisper', 'sounddevice', 'onnxruntime'):
    files += copy_metadata(package)
libs = []
for name in ('onnxruntime','ctranslate2','_sounddevice_data','av'):
    libs += collect_dynamic_libs(name)
a = Analysis(['desktop.py'], pathex=[], binaries=libs, datas=files,
    hiddenimports=['keyring.backends.macOS', 'keyring.backends.macOS.api',
                   '_sounddevice', 'huggingface_hub._snapshot_download', 'av.audio.resampler'],
    excludes=['tkinter', 'pytest', 'torch', 'tensorflow'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Ultron', console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name='Ultron', upx=False)
app = BUNDLE(coll, name='Ultron.app', icon='Ultron.icns', bundle_identifier='local.ultron.macassistant',
    info_plist={'CFBundleDisplayName':'Ultron', 'CFBundleShortVersionString':'3.3.0',
    'CFBundleVersion':'33', 'NSHighResolutionCapable':True,
    'NSMicrophoneUsageDescription':'Ultron uses the microphone for local speech recognition in Wake and Ambient modes. Privacy turns it off.',
    'NSAppleEventsUsageDescription':'Ultron uses Apple Events for requested app controls and optional Study Protocol.',
    'NSAppTransportSecurity':{'NSAllowsLocalNetworking':True}})
