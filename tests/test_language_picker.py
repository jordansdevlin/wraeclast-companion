#!/usr/bin/env python3
"""Language picker: one click applies, Enter applies the top match, filtering never fakes a selection."""
import os
import sys
import types
import unittest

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


class TestLanguagePicker(unittest.TestCase):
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

    def setUp(self):
        ov.SETTINGS["language"] = "en"
        ov.set_language("en")
        self.app.open_settings()
        self.sw = self.app.settings_win
        self.sw.show_tab("Look")
        self.sw.win.update()
        self.p = self.sw.language_picker

    def tearDown(self):
        try:
            self.sw.close()
        except Exception:
            pass
        ov.SETTINGS["language"] = "en"
        ov.set_language("en")

    def _lang_rows(self):
        return [row for row in self.p["rows"] if row[0] == "lang"]

    def _green_codes(self):
        lb = self.p["list"]
        out = []
        for i, row in enumerate(self.p["rows"]):
            if row[0] == "lang" and lb.itemcget(i, "fg") == "#5aff82":
                out.append(row[1])
        return out

    def test_search_shows_placeholder_and_list_replaces_combobox(self):
        self.assertNotIn("combo", self.p)
        self.assertEqual(self.p["entry"].get(), self.p["placeholder"])
        self.assertGreaterEqual(int(self.p["list"].cget("height")), 8)
        self.assertEqual(self._green_codes(), ["en"])

    def test_click_applies_language(self):
        lb = self.p["list"]
        idx = next(i for i, row in enumerate(self.p["rows"]) if row[0] == "lang" and row[1] == "de")
        lb.see(idx)
        self.sw.win.update()
        box = lb.bbox(idx)
        self.assertIsNotNone(box)
        lb.event_generate("<ButtonRelease-1>", x=24, y=box[1] + 2)
        self.sw.win.update()
        self.assertEqual(ov.SETTINGS.get("language"), "de")
        self.assertEqual(ov.CURRENT_LANG, "de")

    def test_enter_applies_top_match(self):
        entry = self.p["entry"]
        entry.focus_force()
        self.sw.win.update()
        self.p["search"].set("deutsch")
        self.sw.win.update()
        langs = self._lang_rows()
        self.assertTrue(langs)
        self.assertEqual(langs[0][1], "de")
        entry.event_generate("<Return>")
        self.sw.win.update()
        self.assertEqual(ov.SETTINGS.get("language"), "de")

    def test_filter_does_not_mark_inactive_language_as_selected(self):
        entry = self.p["entry"]
        entry.focus_force()
        self.sw.win.update()
        self.p["search"].set("arab")
        self.sw.win.update()
        langs = self._lang_rows()
        self.assertEqual([row[1] for row in langs], ["ar"])
        self.assertNotIn("ar", self._green_codes())
        self.assertEqual(ov.SETTINGS.get("language"), "en")
        # The only match is highlighted, but not with the active-language green.
        idx = next(i for i, row in enumerate(self.p["rows"]) if row[0] == "lang")
        self.assertEqual(self.p["list"].itemcget(idx, "fg"), "#ffe08a")
        self.assertEqual(self.p["list"].curselection(), ())


if __name__ == "__main__":
    unittest.main()
