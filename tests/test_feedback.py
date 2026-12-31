#!/usr/bin/env python3
"""Send feedback opens the GitHub issue chooser and does not send overlay data."""
import os
import sys
import types
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _m in ("pyperclip", "keyboard"):
    if _m not in sys.modules:
        _mod = types.ModuleType(_m)
        _mod.paste = lambda: ""
        _mod.copy = lambda s: None
        _mod.send = lambda k: None
        _mod.add_hotkey = lambda *a, **kw: 1
        _mod.remove_hotkey = lambda *a, **kw: None
        _mod.is_pressed = lambda k: False
        sys.modules[_m] = _mod

try:
    import poe2_overlay as ov
except ImportError:
    import poe2_shop_overlay_skillguide as ov


class TestFeedbackButton(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ov.SETTINGS["language"] = "en"
        ov.set_language("en")
        cls.app = ov.App()
        cls.app.r.update_idletasks()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.app.r.destroy()
        except Exception:
            pass

    def test_feedback_url_prefills_version_and_language(self):
        url = ov.feedback_issue_url("0.9.0-beta", "ar")
        parsed = urlparse(url)
        self.assertTrue(url.startswith(ov.REPO_URL.rstrip("/") + "/issues/new/choose?"))
        qs = parse_qs(parsed.query)
        self.assertEqual(qs["version"], ["0.9.0-beta"])
        self.assertEqual(qs["language"], ["ar"])

    def test_about_and_help_buttons_open_browser_only(self):
        ov.SETTINGS["language"] = "de"
        ov.set_language("de")
        self.app.open_settings()
        sw = self.app.settings_win
        sw.show_tab("About")
        sw.win.update()
        self.assertTrue(hasattr(sw, "about_feedback_button"))
        self.assertEqual(sw.about_feedback_button.cget("text"), ov.tr("Send feedback"))

        opened = []
        with mock.patch.object(ov.webbrowser, "open", side_effect=lambda u: opened.append(u)):
            sw.about_feedback_button.invoke()
            self.app.open_help_overlay()
            self.app.help_win.update()
            self.assertTrue(hasattr(self.app, "help_feedback_button"))
            self.app.help_feedback_button.invoke()
        self.assertEqual(len(opened), 2)
        for url in opened:
            self.assertIn("/issues/new/choose?", url)
            qs = parse_qs(urlparse(url).query)
            self.assertEqual(qs["version"], [ov.APP_VERSION])
            self.assertEqual(qs["language"], ["de"])
        sw.close()
        if getattr(self.app, "help_win", None) is not None:
            try:
                self.app.help_win.destroy()
            except Exception:
                pass
        ov.SETTINGS["language"] = "en"
        ov.set_language("en")

    def test_issue_forms_are_yaml_with_area_dropdown(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        folder = os.path.join(root, ".github", "ISSUE_TEMPLATE")
        if not os.path.isdir(folder):
            self.skipTest("issue templates live in the release tree")
        for name in ("bug_report.yml", "feedback.yml", "translation_fix.yml", "price_wrong.yml"):
            text = open(os.path.join(folder, name), encoding="utf-8").read()
            self.assertIn("id: area", text)
            self.assertIn("id: version", text)
            self.assertIn("id: language", text)
            self.assertIn("id: steps", text)
            self.assertIn("Prices/F5", text)
            self.assertIn("Loot filter add-on", text)
        self.assertFalse(os.path.exists(os.path.join(folder, "bug_report.md")))
        self.assertFalse(os.path.exists(os.path.join(folder, "translation_fix.md")))
        cfg = open(os.path.join(folder, "config.yml"), encoding="utf-8").read()
        self.assertIn("discussions", cfg)


if __name__ == "__main__":
    unittest.main()
