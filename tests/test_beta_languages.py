#!/usr/bin/env python3
"""Public beta languages: switching across every shipped language and English fallback."""
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
for name in ("pyperclip", "keyboard"):
    if name not in sys.modules:
        m = types.ModuleType(name)
        m.paste = lambda: ""
        m.copy = lambda value: None
        m.send = lambda key: None
        m.add_hotkey = lambda *a, **kw: 1
        m.remove_hotkey = lambda *a, **kw: None
        m.is_pressed = lambda key: False
        sys.modules[name] = m

_TMP = tempfile.TemporaryDirectory()
import poe2_features as pf
pf.DATA_DIR = _TMP.name
pf.PRICE_HISTORY_FILE = os.path.join(_TMP.name, "price_history.json")
import poe2_overlay as ov

HELD_BACK = set("am az bn ceb cy et eu ga gl gu ha hy ig ilo is jv ka kk km kn lo lt lv mg mi ml mn mr my ne pa si sl sm so sr su ta te ur uz xh yo zu".split())


def walk(widget, out=None):
    if out is None:
        out = []
    try:
        for child in widget.winfo_children():
            walk(child, out)
        if "text" in widget.keys():
            text = str(widget.cget("text") or "")
            if text:
                out.append(text)
    except Exception:
        pass
    return out


class TestBetaLanguages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.saved = dict(ov.SETTINGS)
        ov.SETTINGS["language"] = "en"
        ov.apply_settings_globals()
        cls.thread_patch = mock.patch.object(ov.threading.Thread, "start", lambda self: None)
        cls.thread_patch.start()
        cls.save_patch = mock.patch.object(ov, "save_settings", lambda: None)
        cls.save_patch.start()
        cls.app = ov.App()
        cls.errors = []
        cls.app.r.report_callback_exception = lambda *args: cls.errors.append(args)
        cls.app.open_settings()
        cls.app.open_ledger()
        cls.app.r.update_idletasks()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.app.r.destroy()
        finally:
            ov.SETTINGS.clear()
            ov.SETTINGS.update(cls.saved)
            ov.apply_settings_globals()
            cls.save_patch.stop()
            cls.thread_patch.stop()

    def set_language(self, code):
        ov.SETTINGS["language"] = code
        ov.apply_settings_globals()
        self.app.apply_live_settings()
        self.app.r.update_idletasks()

    def picker(self):
        sw = self.app.settings_win
        sw.show_tab("Look")
        sw.win.update_idletasks()
        return sw.language_picker

    def test_shipped_files_match_index_and_picker(self):
        index = json.loads((ROOT / "lang" / "index.json").read_text(encoding="utf-8"))
        codes = [m["code"] for m in index["languages"]]
        self.assertEqual(len(codes), 38)
        self.assertEqual(len(set(codes)), len(codes))
        self.assertFalse(set(codes) & HELD_BACK)
        self.assertEqual({p.stem for p in (ROOT / "lang").glob("*.json") if p.name != "index.json"}, set(codes))
        items = {p.stem for p in (ROOT / "lang" / "items").glob("*.json")}
        self.assertTrue(items <= set(codes))
        self.assertEqual(len(items), 15)
        self.set_language("en")
        shown = [row[1] for row in self.picker()["rows"] if row[0] == "lang"]
        self.assertEqual(sorted(shown), sorted(codes))
        self.assertEqual([c for c, _ in ov.LANGUAGES], codes)

    def test_switch_through_every_shipped_language(self):
        english = json.loads((ROOT / "lang" / "en.json").read_text(encoding="utf-8"))
        self.set_language("en")
        baseline = set(walk(self.app._main_root())) | set(walk(self.app.settings_win.win))
        for meta in ov.LANGUAGE_META + [ov.LANGUAGE_BY_CODE["en"]]:
            code = meta["code"]
            with self.subTest(language=code):
                self.set_language(code)
                self.assertEqual(ov.CURRENT_LANG, code)
                self.assertEqual(ov.SETTINGS["language"], code)
                self.assertEqual(ov.is_rtl(), bool(meta.get("rtl")))
                p = self.picker()
                lb = p["list"]
                selected = [row[1] for i, row in enumerate(p["rows"])
                            if row[0] == "lang" and lb.itemcget(i, "fg") == "#5aff82"]
                self.assertEqual(selected, [code])
                settings_text = walk(self.app.settings_win.win)
                label = f"{meta['native']} ({meta['english']})"
                # Right-to-left languages are drawn in visual order, so accept the shaped label too.
                shown_labels = {label, ov.rtl_shape(label, code)}
                self.assertTrue(shown_labels & set(settings_text),
                                f"Language label missing for {code}: {label!r}")
                click = ov.tr("Click a language to switch.")
                allowed = {click, ov.rtl_shape(click, code)}
                self.assertTrue(allowed & set(settings_text), f"Language picker hint missing for {code}")
                if code != "en":
                    table = json.loads((ROOT / "lang" / (code + ".json")).read_text(encoding="utf-8"))
                    for key in ("Language", "Settings", "Search"):
                        self.assertEqual(ov.tr(key), table[key])
                    translated = set()
                    for key, value in table.items():
                        if value != key and value not in english.values() and len(value.strip()) >= 4:
                            translated.update((value, ov.rtl_shape(value, code)))
                    current = set(walk(self.app._main_root())) | set(settings_text)
                    if self.app.ledger_win is not None:
                        current |= set(walk(self.app.ledger_win))
                    self.assertTrue(current & translated, f"No translated UI text for {code}")
                item = pf.translate_item_view({"name": "Exalted Orb", "mods": []}, "", code)
                self.assertEqual(item["lang"], code)
                self.assertEqual(self.errors, [])

                # Return to English to catch text left over from each language.
                self.set_language("en")
                self.assertEqual(ov.CURRENT_LANG, "en")
                if code != "en":
                    back = set(walk(self.app._main_root())) | set(walk(self.app.settings_win.win))
                    if self.app.ledger_win is not None:
                        back |= set(walk(self.app.ledger_win))
                    leftovers = {t for t in (back & translated) - baseline if " — " not in t}
                    self.assertEqual(leftovers, set(), f"Text from {code} remained in English")
        self.assertEqual(self.errors, [])

    def test_saved_unavailable_language_falls_back_to_english(self):
        settings_path = Path(_TMP.name) / "fallback_settings.json"
        original = dict(ov.SETTINGS)
        try:
            with mock.patch.object(ov, "SETTINGS_FILE", str(settings_path)):
                for code in sorted(HELD_BACK) + ["not-a-language", "", None, 123]:
                    with self.subTest(saved=code):
                        data = dict(ov.SETTINGS_DEFAULTS)
                        data.update({"language": code, "undercut_percent": 17, "display_mode_version": 1})
                        settings_path.write_text(json.dumps(data), encoding="utf-8")
                        loaded = ov.load_settings()
                        ov.SETTINGS.clear()
                        ov.SETTINGS.update(loaded)
                        ov.apply_settings_globals()
                        self.assertEqual(ov.CURRENT_LANG, "en")
                        self.assertEqual(ov.SETTINGS["language"], "en")
                        self.assertFalse(ov.is_rtl())
                        self.assertEqual(ov.tr("Settings"), "Settings")
                        self.assertEqual(ov.SETTINGS["undercut_percent"], 17)

                # A supported saved language must be preserved.
                data = dict(ov.SETTINGS_DEFAULTS)
                data["language"] = "fr"
                settings_path.write_text(json.dumps(data), encoding="utf-8")
                ov.SETTINGS.clear()
                ov.SETTINGS.update(ov.load_settings())
                ov.apply_settings_globals()
                self.assertEqual(ov.CURRENT_LANG, "fr")
                self.assertEqual(ov.SETTINGS["language"], "fr")
        finally:
            ov.SETTINGS.clear()
            ov.SETTINGS.update(original)
            ov.apply_settings_globals()

        self.set_language("ar")
        self.set_language("ur")
        self.assertEqual(ov.CURRENT_LANG, "en")
        p = self.picker()
        selected = [row[1] for i, row in enumerate(p["rows"])
                    if row[0] == "lang" and p["list"].itemcget(i, "fg") == "#5aff82"]
        self.assertEqual(selected, ["en"])
        self.assertIn("English (English)", walk(self.app.settings_win.win))
        self.assertEqual(ov.script_fonts_for("am")[0], "Fontin")
        self.assertEqual(self.errors, [])

    def test_startup_with_saved_unavailable_language(self):
        script = r"""
import json, os, sys, tempfile, types
root = sys.argv[1]
sys.path.insert(0, root)
for name in ("pyperclip", "keyboard"):
    m = types.ModuleType(name)
    sys.modules[name] = m
import poe2_features as pf
with tempfile.TemporaryDirectory() as tmp:
    pf.DATA_DIR = tmp
    pf.PRICE_HISTORY_FILE = os.path.join(tmp, "price_history.json")
    with open(os.path.join(tmp, "shop_overlay_settings.json"), "w", encoding="utf-8") as f:
        json.dump({"language": sys.argv[2], "display_mode_version": 1,
                   "popup_font_scale": 1.0, "menu_font_scale": 1.0}, f)
    import poe2_overlay as ov
    assert ov.CURRENT_LANG == "en", ov.CURRENT_LANG
    assert ov.SETTINGS["language"] == "en", ov.SETTINGS["language"]
    assert not ov.is_rtl()
print("startup fallback ok")
"""
        for code in ("ur", "ta"):
            with self.subTest(language=code):
                # The class patches Thread.start so the app stays quiet. On Windows,
                # subprocess uses threads to read the child output, so pause that patch.
                self.thread_patch.stop()
                try:
                    result = subprocess.run([sys.executable, "-c", script, str(ROOT), code],
                                            capture_output=True, text=True, encoding="utf-8",
                                            errors="replace", timeout=60)
                finally:
                    self.thread_patch.start()
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("startup fallback ok", result.stdout)

    def test_loader_hides_missing_or_broken_language_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            meta = [dict(ov.LANGUAGE_BY_CODE[c]) for c in ("en", "fr", "de", "es")]
            (d / "index.json").write_text(json.dumps({"languages": meta}), encoding="utf-8")
            (d / "fr.json").write_text(json.dumps({"Settings": "Paramètres"}), encoding="utf-8")
            (d / "de.json").write_text("{broken", encoding="utf-8")
            with mock.patch.object(ov, "LANG_DIR", tmp), mock.patch("builtins.print"):
                loaded, trans = ov._load_external_translations()
            self.assertEqual([m["code"] for m in loaded], ["en", "fr"])
            self.assertEqual(set(trans), {"fr"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
