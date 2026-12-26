"""macOS lifecycle, native menu and embedded WebKit dashboard."""
import os
import subprocess
import threading
from pathlib import Path

import AppKit as A
import WebKit
import objc
from Foundation import NSObject, NSTimer, NSURL, NSURLRequest

from .app import build
from . import eleven
from .credentials import keychain, SERVICE, ACCOUNT
from .places import greeting
from .server import start_server
from .voice import Listener, Speaker, Transcriber

ROOT = Path.home() / 'Library' / 'Application Support' / 'Ultron'


def ask_key(assistant, speech=False):
    prompt = A.NSAlert.alloc().init()
    prompt.setMessageText_('ElevenLabs API key' if speech else 'OpenAI API key')
    prompt.setInformativeText_('Use a dedicated key. Save in Keychain, use only until quit, or cancel to leave the current setting unchanged. API usage is billed separately.')
    entry = A.NSSecureTextField.alloc().initWithFrame_(((0, 0), (350, 26)))
    prompt.setAccessoryView_(entry)
    for title in ('Save in Keychain', 'This session only', 'Cancel'):
        prompt.addButtonWithTitle_(title)
    prompt.window().setInitialFirstResponder_(entry)
    choice = prompt.runModal() - A.NSAlertFirstButtonReturn
    key = str(entry.stringValue()).strip()
    entry.setStringValue_('')
    if not key or choice not in (0, 1):
        return
    if speech:
        assistant.speaker.eleven.key = key
        assistant.speaker.eleven.notice = 'Key updated. Click Load voices.'
    else:
        assistant.brain.model.key = key
        assistant.brain.model.name = 'OpenAI · ' + assistant.brain.model.model
    if choice == 0:
        try:
            keychain().set_password(eleven.SERVICE if speech else SERVICE, eleven.ACCOUNT if speech else ACCOUNT, key)
        except Exception:
            if speech:
                assistant.speaker.eleven.notice = 'Session only: Keychain unavailable. Click Load voices.'
            assistant.add('system', 'Keychain unavailable. Key active for this session only.')
            return
    assistant.add('system', 'API key updated. Send a message to test it.')


def item(menu, target, title, action, shortcut=''):
    row = menu.addItemWithTitle_action_keyEquivalent_(title, action, shortcut)
    row.setTarget_(target)
    return row


class Desktop(NSObject):
    def applicationDidFinishLaunching_(self, notification):
        self.assistant = a = build(ROOT, Speaker)
        a.mode = 'privacy'
        a.computer.desktop = True
        a.listener = Listener(a.config, a.speaker, a.on_phrase)
        self.stopping = threading.Event()
        self.initial_revision = a.revision
        url = start_server(a)
        a.tools.study.block_page = url + 'blocked'
        self.window = A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            ((0, 0), (1050, 710)), A.NSWindowStyleMaskTitled | A.NSWindowStyleMaskClosable |
            A.NSWindowStyleMaskMiniaturizable | A.NSWindowStyleMaskResizable, A.NSBackingStoreBuffered, False)
        self.window.setReleasedWhenClosed_(False)
        self.window.setMinSize_((830, 590))
        self.window.setTitle_('Ultron')
        self.window.setAppearance_(A.NSAppearance.appearanceNamed_(A.NSAppearanceNameDarkAqua))
        self.window.center()
        conf = WebKit.WKWebViewConfiguration.alloc().init()
        conf.setWebsiteDataStore_(WebKit.WKWebsiteDataStore.nonPersistentDataStore())
        self.view = WebKit.WKWebView.alloc().initWithFrame_configuration_(self.window.contentView().bounds(), conf)
        self.window.setContentView_(self.view)
        self.view.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(url)))
        self.installMenus()
        self.show_(None)
        self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            0.5, self, 'refresh:', None, True)
        a.add('system', 'Loading local speech recognition. The first launch may download a model. Type any time.')
        threading.Thread(target=self.runAssistant, daemon=True).start()
        threading.Thread(target=a.watch_study, daemon=True).start()
        if not a.brain.model.key:
            ask_key(a)
        threading.Thread(target=self.loadVoice, daemon=True).start()

    @objc.python_method
    def installMenus(self):
        bar = A.NSMenu.alloc().init()
        main = A.NSMenu.alloc().initWithTitle_('Ultron')
        edit = A.NSMenu.alloc().initWithTitle_('Edit')
        for menu in (main, edit):
            bar.addItemWithTitle_action_keyEquivalent_(menu.title(), None, '').setSubmenu_(menu)
        for title, action, key in [('Undo','undo:','z'), ('Cut','cut:','x'), ('Copy','copy:','c'),
                                   ('Paste','paste:','v'), ('Select All','selectAll:','a')]:
            item(edit, None, title, action, key)
        self.indicator = A.NSStatusBar.systemStatusBar().statusItemWithLength_(A.NSVariableStatusItemLength)
        self.indicator.button().setTitle_('U · OFF')
        quick = A.NSMenu.alloc().initWithTitle_('Ultron')
        for menu in (main, quick):
            item(menu, self, 'Show Ultron', 'show:')
            item(menu, self, 'Privacy — turn mic off', 'mute:')
            item(menu, self, 'Stop speaking', 'stop:')
            item(menu, self, 'Enable Computer Control…', 'enableControl:')
            item(menu, self, 'EMERGENCY OFF — control & study', 'endStudy:')
            menu.addItem_(A.NSMenuItem.separatorItem())
            item(menu, self, 'Set OpenAI key…', 'setKey:')
            item(menu, self, 'Set ElevenLabs key…', 'elevenKey:')
            item(menu, self, 'Open Login Items settings…', 'login:')
            if menu == main:
                item(menu, self, 'Minimize', 'minimize:', 'm')
                item(menu, self, 'Close window', 'closeWindow:', 'w')
            item(menu, None, 'Quit Ultron', 'terminate:', 'q' if menu == main else '')
        A.NSApplication.sharedApplication().setMainMenu_(bar)
        self.indicator.setMenu_(quick)

    @objc.python_method
    def runAssistant(self):
        while not self.stopping.is_set():
            self.assistant.step(0.4)

    @objc.python_method
    def loadVoice(self):
        a = self.assistant
        revision = self.initial_revision
        try:
            a.transcriber = Transcriber(a.config)
            if self.stopping.is_set() or a.revision != revision:
                return
            a.set_mode('wake')
            a.add('system', f'{greeting(a.tools.zone())}, Architect. Voice ready. Closing the window keeps the mic active; use Privacy or ⌘Q to stop.')
        except Exception:
            a.add('system', 'Voice unavailable. Check the model download and System Settings → Privacy & Security → Microphone. You can still type.')

    def refresh_(self, timer):
        a = self.assistant
        mode = a.mode.upper() if a.listener.is_open else 'OFF'
        self.indicator.button().setTitle_('U · ' + mode + (' · CTRL' if a.computer.enabled else ''))
        self.window.setTitle_('Ultron 3.3  —  Mic ' + mode)
        if getattr(a.speaker,'eleven',None) and a.speaker.eleven.prompt:
            self.elevenKey_(None)
        if a.computer.requested:
            self.enableControl_(None)

    def show_(self, sender):
        A.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        self.window.deminiaturize_(None)
        self.window.makeKeyAndOrderFront_(None)

    def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
        self.show_(None)
        return True

    def applicationShouldTerminateAfterLastWindowClosed_(self, app):
        return False

    def minimize_(self, sender):
        self.window.miniaturize_(None)

    def closeWindow_(self, sender):
        self.window.performClose_(None)

    def login_(self, sender):
        subprocess.Popen(['/usr/bin/open', 'x-apple.systempreferences:com.apple.LoginItems-Settings.extension'])

    def mute_(self, sender):
        self.assistant.set_mode('privacy')

    def stop_(self, sender):
        self.assistant.stop()

    def enableControl_(self, sender):
        control = self.assistant.computer
        control.requested = False
        epoch = control.epoch
        self.show_(None)
        prompt = A.NSAlert.alloc().init()
        prompt.setMessageText_('Enable Computer Control? / 开启电脑控制？')
        prompt.setInformativeText_('For this session, review and approve input plans in the dashboard. Clicks can change data. Screen selections are shared only after separate approval. Use Emergency Off to stop. Never enter secrets.')
        prompt.addButtonWithTitle_('Cancel')
        prompt.addButtonWithTitle_('Enable / 开启')
        result = prompt.runModal()
        with control.lock:
            control.requested = False
            if result != A.NSAlertSecondButtonReturn or epoch != control.epoch:
                return
            control.enable()
            self.assistant.add('system','Computer Control enabled. / 已开启电脑控制。')

    def endStudy_(self, sender):
        self.assistant.emergency_off()

    def elevenKey_(self, sender):
        self.assistant.speaker.eleven.prompt = False
        self.show_(None)
        ask_key(self.assistant, speech=True)

    def setKey_(self, sender):
        self.show_(None)
        ask_key(self.assistant)

    def applicationWillTerminate_(self, notification):
        self.stopping.set()
        self.assistant.set_mode('privacy')
        self.assistant.emergency_off()


def main():
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chdir(ROOT)
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyRegular)
    delegate = Desktop.alloc().init()
    app.setDelegate_(delegate)
    app.run()
