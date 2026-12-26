import importlib
import sys
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
from tests.helpers import make


class DesktopLifecycle(unittest.TestCase):
    def setUp(self):
        replacements = {k:Mock() for k in ('AppKit', 'WebKit','objc','Foundation')}
        replacements['Foundation'].NSObject = object
        replacements['objc'].python_method = lambda f:f
        with patch.dict(sys.modules,replacements):
            mod=importlib.import_module('ultron.desktop')
        self.d = mod.Desktop()
        self.d.assistant = make()[0]
        self.d.assistant.listener = Mock()
        self.d.window = Mock()
        self.d.stopping = Mock()

    def test_close_and_reopen(self):
        self.d.closeWindow_(None)
        self.assertFalse(self.d.applicationShouldTerminateAfterLastWindowClosed_(None))
        self.d.assistant.listener.close.assert_not_called()
        self.assertTrue(self.d.applicationShouldHandleReopen_hasVisibleWindows_(None,False))
        self.d.window.makeKeyAndOrderFront_.assert_called_once()

    def test_privacy(self):
        self.d.mute_(None)
        self.assertEqual(self.d.assistant.mode,'privacy')
        self.d.assistant.listener.close.assert_called_once()

    def test_quit(self):
        self.d.applicationWillTerminate_(None)
        self.d.stopping.set.assert_called_once()
        self.d.assistant.listener.close.assert_called_once()
        self.assertEqual(self.d.assistant.tools.study.state,'off')

    def test_panel_requests_native_approval(self):
        c = self.d.assistant.computer
        with self.assertRaises(ValueError):
            c.request_prompt()
        c.desktop = True
        self.d.indicator = Mock()
        kit = self.d.enableControl_.__globals__['A']
        kit.NSAlertSecondButtonReturn = 1001
        prompt = kit.NSAlert.alloc().init().runModal
        for result in (1000, 1001):
            prompt.return_value = result
            c.request_prompt()
            self.assertFalse(c.enabled)
            self.d.refresh_(None)
            self.assertEqual(c.enabled, result == 1001)
            self.assertFalse(c.requested)

    def test_stop_cancels_native_approval(self):
        c = self.d.assistant.computer
        kit = self.d.enableControl_.__globals__['A']
        kit.NSAlertSecondButtonReturn = 1001
        kit.NSAlert.alloc().init().runModal.side_effect = lambda: (c.stop(),1001)[1]
        self.d.enableControl_(None)
        self.assertFalse(c.enabled)
