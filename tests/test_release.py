#!/usr/bin/env python3
"""Release-gate verification tests for the public GitHub repository."""
import json
import os
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

for mod_name in ("pyperclip", "keyboard"):
    if mod_name not in sys.modules:
        m = types.ModuleType(mod_name)
        m.paste = lambda: ""
        m.copy = lambda value: None
        m.send = lambda key: None
        m.add_hotkey = lambda *a, **kw: 1
        m.remove_hotkey = lambda *a, **kw: None
        m.on_release = lambda *a, **kw: None
        m.is_pressed = lambda key: False
        sys.modules[mod_name] = m

import tempfile
_TMP_RUN = tempfile.TemporaryDirectory()
# Prevent import-time load_settings() from writing shop_overlay_settings.json into the repo root
import poe2_features as pf
pf.DATA_DIR = _TMP_RUN.name
pf.PRICE_HISTORY_FILE = os.path.join(_TMP_RUN.name, "price_history.json")
import poe2_overlay as ov


class TestReleaseHygiene(unittest.TestCase):
    def test_no_personal_data_or_runtime_caches_in_release(self):
        forbidden = [
            "shop_overlay_settings.json",
            "shop_ledger.json",
            "daily_prices.json",
            "price_history.json",
            "trade_stats_cache.json",
        ]
        for name in forbidden:
            self.assertFalse((ROOT / name).exists(), f"Personal/runtime file must not be in release: {name}")

        # Scan source & docs for personal identifiers or local user paths
        patterns = [
            re.compile(r"\bjordan\b", re.I),
            re.compile(r"\bdevlin\b", re.I),
            re.compile(r"C:\\Users\\jorda", re.I),
        ]
        for path in [
            ROOT / "poe2_overlay.py",
            ROOT / "poe2_features.py",
            ROOT / "skill_guide_data.json",
            ROOT / "README.md",
            ROOT / "TRANSPARENCY.md",
            ROOT / "DISCLAIMER.md",
            ROOT / "THIRD_PARTY_NOTICES.md",
            ROOT / "CONTRIBUTING.md",
            ROOT / "CHANGELOG.md",
            ROOT / "LICENSE",
        ]:
            text = path.read_text(encoding="utf-8")
            # The chosen MIT copyright holder is allowed only in LICENSE and THIRD_PARTY_NOTICES.md.
            if path.name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
                text = text.replace("Jordan Devlin and contributors", "")
            for pat in patterns:
                self.assertIsNone(pat.search(text), f"Personal identifier matched {pat.pattern!r} in {path.name}")

    def test_no_fontin_or_ggg_font_binaries_bundled(self):
        for ext in ("*.ttf", "*.otf", "*.woff", "*.woff2"):
            found = list(ROOT.rglob(ext))
            self.assertEqual(found, [], f"Font binary must not be bundled: {found}")

    def test_required_files_and_readme_links_exist(self):
        required = [
            "poe2_overlay.py",
            "poe2_features.py",
            "skill_guide_data.json",
            "requirements.txt",
            "README.md",
            "DISCLAIMER.md",
            "TRANSPARENCY.md",
            "THIRD_PARTY_NOTICES.md",
            "CHANGELOG.md",
            "CONTRIBUTING.md",
            "LICENSE",
            ".gitignore",
            "assets/app_icon.ico",
            "assets/app_icon.png",
            "build/Wraeclast-Companion.spec",
            "build/version_info.txt",
            "build/build_exe.bat",
            "filter-addon/value-tiers-addon.filter",
            "filter-addon/README.md",
            ".github/workflows/release-build.yml",
            ".github/ISSUE_TEMPLATE/bug_report.yml",
            ".github/ISSUE_TEMPLATE/translation_fix.yml",
            ".github/ISSUE_TEMPLATE/feedback.yml",
            ".github/ISSUE_TEMPLATE/price_wrong.yml",
            ".github/ISSUE_TEMPLATE/config.yml",
        ]
        for rel_path in required:
            self.assertTrue((ROOT / rel_path).is_file(), f"Missing required release file: {rel_path}")

        # Every local image/file referenced in README.md must exist
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for target in re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", readme):
            if target.startswith(("http://", "https://", "#", "../../")):
                continue
            self.assertTrue((ROOT / target).exists(), f"Broken README link: {target}")

        # Unused pillow must not be in requirements.txt
        reqs = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
        self.assertNotIn("pillow", reqs)

    def test_all_38_languages_key_and_placeholder_parity(self):
        lang_dir = ROOT / "lang"
        idx = json.loads((lang_dir / "index.json").read_text(encoding="utf-8"))
        langs = idx["languages"]
        self.assertEqual(len(langs), 38)
        en = json.loads((lang_dir / "en.json").read_text(encoding="utf-8"))
        en_keys = set(en.keys())
        ph_re = re.compile(r"\{[^{}]+\}")

        about_required = [
            "About",
            "DISCLAIMER",
            "This product isn't affiliated with or endorsed by Grinding Gear Games in any way.",
            "HOW IT WORKS & PRIVACY",
            "CREDITS & DATA SOURCES",
            "Built with Grok Bot",
        ]
        for key in about_required:
            self.assertIn(key, en_keys, f"Missing About key in en.json: {key}")

        for entry in langs:
            code = entry["code"]
            p = lang_dir / f"{code}.json"
            self.assertTrue(p.is_file(), f"Missing lang file: {p}")
            d = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(set(d.keys()), en_keys, f"Key parity mismatch in {code}")
            for k, v in d.items():
                self.assertTrue(isinstance(v, str) and v.strip(), f"Empty value in {code} for {k!r}")
                self.assertEqual(sorted(ph_re.findall(k)), sorted(ph_re.findall(v)),
                                 f"Placeholder mismatch in {code} for {k!r}")

    def test_about_tab_renders_and_frozen_paths_work(self):
        with mock.patch.object(ov.threading.Thread, "start", lambda self: None):
            app = ov.App()
        try:
            sw = ov.SettingsWindow(app)
            app.settings_win = sw
            sw.open()
            sw.show_tab("About")
            app.r.update_idletasks()
            texts = []
            stack = [sw.content]
            while stack:
                w = stack.pop()
                stack.extend(w.winfo_children())
                if "text" in w.keys():
                    texts.append(str(w.cget("text")))
            joined = "\n".join(texts)
            self.assertIn("Grinding Gear Games", joined)
            self.assertIn("Built with Grok Bot", joined)
            self.assertIn(ov.APP_VERSION, joined)
            sw.close()
        finally:
            app.r.destroy()

        # Verify frozen path helper splits BUNDLE_DIR and DATA_DIR cleanly
        self.assertTrue(os.path.isdir(pf.BUNDLE_DIR))
        self.assertTrue(os.path.isdir(pf.DATA_DIR))
        self.assertTrue(os.path.isdir(ov.LANG_DIR))
        self.assertTrue(os.path.isfile(ov.SKILL_GUIDE_FILE))


if __name__ == "__main__":
    unittest.main(verbosity=2)
