#!/usr/bin/env python3
"""Popup text size and menu text size are separate, and menu body text is readable."""
import json
import os
import sys
import tempfile
import types
import unittest
import tkinter.font as tkfont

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


def widget_sizes(root, skip_other_toplevels=True):
    out = []
    def walk(w):
        for c in w.winfo_children():
            if skip_other_toplevels and isinstance(c, ov.tk.Toplevel) and c is not root:
                continue
            walk(c)
        try:
            if "font" in w.keys():
                shown = str(w.cget("font"))
                size = None
                parts = shown.replace("{", " ").replace("}", " ").split()
                for tok in reversed(parts):
                    if tok.lstrip("-").isdigit():
                        size = abs(int(tok))
                        break
                if size is None:
                    f = tkfont.Font(root=w, font=w.cget("font"))
                    size = abs(int(f.actual("size")))
                out.append(size)
        except Exception:
            pass
    walk(root)
    return out


class TestFontSizes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ov.SETTINGS["popup_font_scale"] = 1.0
        ov.SETTINGS["menu_font_scale"] = 1.0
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

    def test_menu_body_matches_popup_body_and_minimum(self):
        self.app.open_settings()
        sw = self.app.settings_win
        sw.show_tab("Look")
        sw.win.update()
        ov.apply_fonts(sw.win)
        ov.apply_fonts(self.app.r)
        menu = widget_sizes(sw.win)
        popup = widget_sizes(self.app.r)
        self.assertTrue(menu)
        self.assertGreaterEqual(min(menu), 10)
        self.assertGreaterEqual(min(popup), 10)
        self.assertIn(10, menu)
        self.assertIn(10, popup)
        sw.close()

    def test_sliders_affect_only_their_scope(self):
        self.app.open_settings()
        sw = self.app.settings_win
        sw.show_tab("Look")
        sw.win.update()
        ov.SETTINGS["popup_font_scale"] = 1.0
        ov.SETTINGS["menu_font_scale"] = 1.0
        self.app.apply_live_settings()
        sw.win.update()
        menu_before = sorted(widget_sizes(sw.win))
        popup_before = sorted(widget_sizes(self.app.r))

        ov.SETTINGS["menu_font_scale"] = 1.3
        self.app.apply_live_settings()
        sw.win.update()
        menu_after = sorted(widget_sizes(sw.win))
        popup_after = sorted(widget_sizes(self.app.r))
        self.assertNotEqual(menu_before, menu_after)
        self.assertEqual(popup_before, popup_after)
        self.assertGreater(max(menu_after), max(menu_before))

        ov.SETTINGS["popup_font_scale"] = 1.3
        ov.SETTINGS["menu_font_scale"] = 1.0
        self.app.apply_live_settings()
        sw.win.update()
        self.assertEqual(sorted(widget_sizes(sw.win)), menu_before)
        self.assertNotEqual(sorted(widget_sizes(self.app.r)), popup_before)

        ov.SETTINGS["popup_font_scale"] = 1.0
        ov.SETTINGS["menu_font_scale"] = 1.0
        self.app.apply_live_settings()
        sw.close()

    def test_old_font_scale_migrates_to_both(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "shop_overlay_settings.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"font_scale": 1.25}, f)
            old = ov.SETTINGS_FILE
            try:
                ov.SETTINGS_FILE = path
                loaded = ov.load_settings()
            finally:
                ov.SETTINGS_FILE = old
        self.assertEqual(loaded["popup_font_scale"], 1.25)
        self.assertEqual(loaded["menu_font_scale"], 1.25)


if __name__ == "__main__":
    unittest.main()
