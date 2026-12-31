#!/usr/bin/env python3
"""Switching language must not leave text from the previous language on screen."""
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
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



def _walk(widget, out):
    try:
        children = widget.winfo_children()
    except Exception:
        children = []
    for child in children:
        _walk(child, out)
    try:
        if "text" in widget.keys():
            text = str(widget.cget("text") or "")
            if text:
                out.append(text)
    except Exception:
        pass
    if isinstance(widget, ov.tk.Canvas):
        try:
            for item in widget.find_all():
                if widget.type(item) == "text":
                    text = widget.itemcget(item, "text")
                    if text:
                        out.append(text)
        except Exception:
            pass
    if isinstance(widget, ov.tk.Listbox):
        try:
            for i in range(widget.size()):
                text = widget.get(i)
                if text:
                    out.append(text)
        except Exception:
            pass


def _has_arabic(text):
    ranges = ((0x0590, 0x06FF), (0x0750, 0x077F), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))
    return any(lo <= ord(ch) <= hi for ch in text for lo, hi in ranges)


class TestLanguageSwitch(unittest.TestCase):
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

    def _set_language(self, code):
        ov.SETTINGS["language"] = code
        ov.apply_settings_globals()
        self.app.apply_live_settings()
        self.app.r.update_idletasks()

    def _open_all(self):
        app = self.app
        app.open_settings()
        app.open_ledger()
        app.open_skill_guide("gems")
        app.open_currency_exchange()
        app.open_map_tracker()
        if getattr(app, "help_win", None) is None or not app.help_win.winfo_exists():
            app.open_help_overlay()
        try:
            app.open_hotkey_strip()
        except Exception:
            pass
        app.nl.config(text="Shop note copied: ~price 5 exalted")
        app.footer()
        app.apply_live_settings()
        app.r.update_idletasks()

    def _all_text(self):
        texts = []
        _walk(self.app._main_root(), texts)
        return texts

    def _foreign_hits(self, texts, codes):
        hits = []
        english = ov.TRANSLATIONS.get("en") or {}
        english_values = set(english.values()) | set(english.keys())
        for code in codes:
            table = ov.TRANSLATIONS.get(code) or {}
            translated = set()
            for src, dst in table.items():
                if not isinstance(dst, str) or dst == src or dst in english_values or dst.casefold() == src.casefold():
                    continue
                if len(dst.strip()) < 4:
                    continue
                translated.add(dst)
                try:
                    shaped = ov.rtl_shape(dst, code)
                except Exception:
                    shaped = dst
                if shaped != dst:
                    translated.add(shaped)
            for text in texts:
                # The language list always shows each language in its own script.
                if " — " in text or text.strip() in {"العربية", "עברית", "فارسی", "اردو"}:
                    continue
                if text in translated:
                    hits.append((code, text))
                elif code == "ar" and ov.CURRENT_LANG != "ar" and _has_arabic(text):
                    hits.append((code, text))
        return hits

    def test_cycle_languages_leaves_no_old_text(self):
        sequence = ["ar", "fr", "ja", "tl", "en"]
        self._set_language("en")
        self._open_all()
        previous = []
        for code in sequence:
            self._set_language(code)
            self.app.nl.config(text="Added to shop ledger: ~price 2 divine   [F6 opens the shop]")
            self.app.footer()
            self.app.apply_live_settings()
            self.app.r.update_idletasks()
            if code != "en":
                previous.append(code)
                continue
            texts = self._all_text()
            hits = self._foreign_hits(texts, previous)
            self.assertEqual(hits, [], "old language text remained: " + repr(hits[:8]))
            self.assertFalse(any(_has_arabic(t) and " — " not in t for t in texts), "Arabic script remained after switching to English")
            self.assertIn("Added to shop ledger:", self.app.nl.cget("text"))

        # Also check an intermediate switch back to English after Arabic shaping.
        self._set_language("ar")
        self.app.nl.config(text="Shop note copied: ~price 5 exalted")
        self.app.footer()
        self.app.apply_live_settings()
        self._set_language("fr")
        texts = self._all_text()
        self.assertFalse(any(_has_arabic(t) and " — " not in t for t in texts), "Arabic remained after switching to French")
        self._set_language("en")
        texts = self._all_text()
        hits = self._foreign_hits(texts, ["ar", "fr", "ja", "tl"])
        self.assertEqual(hits, [], "old language text remained: " + repr(hits[:8]))
        self.assertIn("Shop note copied:", self.app.nl.cget("text"))


if __name__ == "__main__":
    unittest.main()
