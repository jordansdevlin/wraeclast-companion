#!/usr/bin/env python3
"""Comprehensive tests for PoE 2 Skill Guide, Settings scroll/Language fix, and 38-language externalized i18n."""
import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import types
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
import poe2_overlay as ov

SAMPLE_VOLCANIC = """Item Class: Skill Gems
Rarity: Gem
Volcanic Fissure
--------
Attack, AoE, Slam, Fire, Fissure, Melee
Level: 11
--------
Requirements:
Level: 41
Str: 95
"""

SAMPLE_SUNDER = """Item Class: Skill Gems
Rarity: Gem
Sunder
--------
Attack, AoE, Slam, Melee
Level: 11
"""

SAMPLE_DEVASTATE = """Item Class: Support Gems
Rarity: Gem
Devastate
--------
Support, Attack
"""

SAMPLE_BRUTALITY = """Item Class: Support Gems
Rarity: Gem
Brutality I
--------
Support
"""

SAMPLE_HERALD_ASH = """Item Class: Spirit Gems
Rarity: Gem
Herald of Ash
--------
Spirit: 30
"""

SAMPLE_UNCUT_SKILL = """Item Class: Uncut Skill Gems
Rarity: Gem
Uncut Skill Gem (Level 13)
--------
Right click to engrave a Skill Gem.
"""

SAMPLE_UNKNOWN_GEM = """Item Class: Skill Gems
Rarity: Gem
Mystery Future Slam
--------
Level: 5
"""


def _set_jordan_titan():
    ov.SETTINGS["build_class"] = "Warrior"
    ov.SETTINGS["build_ascendancy"] = "Titan"
    ov.SETTINGS["build_weapon"] = "mace_2h"
    ov.SETTINGS["build_goal"] = "fire_fissure"
    ov.SETTINGS["build_level"] = 48
    ov.SETTINGS["build_skills"] = ["Volcanic Fissure", "Sunder", "Armour Breaker"]
    ov.SETTINGS["build_passives"] = ["Hulking Form", "The Molten One's Gift", "Skullcrusher", "Split the Earth"]


class TestSkillGuideEngine(unittest.TestCase):
    def setUp(self):
        self._saved = dict(ov.SETTINGS)
        _set_jordan_titan()

    def tearDown(self):
        ov.SETTINGS.clear()
        ov.SETTINGS.update(self._saved)
        ov.set_language("en")

    def test_offline_data_metadata_and_sources(self):
        data = ov.load_skill_guide_data()
        meta = data["meta"]
        self.assertIn("1.0", meta["patch"])
        sources_txt = json.dumps(meta.get("sources") or []).lower()
        self.assertIn("grindinggear", sources_txt)
        self.assertIn("poe2db", sources_txt)
        self.assertNotIn("poe.ninja", sources_txt)
        self.assertGreaterEqual(len(data["gems"]), 30)
        self.assertGreaterEqual(len(data["passives"]), 35)

    def test_gem_detection_and_parsing(self):
        for raw, exp_kind in (
            (SAMPLE_VOLCANIC, "skill"),
            (SAMPLE_DEVASTATE, "support"),
            (SAMPLE_HERALD_ASH, "spirit"),
            (SAMPLE_UNCUT_SKILL, "uncut_skill"),
        ):
            it = ov.parse(raw)
            self.assertTrue(ov.is_gem_item(raw, it), f"Should detect gem for {exp_kind}")
            info = ov.parse_gem_info(raw, it)
            self.assertEqual(info["kind"], exp_kind)

        it_uncut = ov.parse(SAMPLE_UNCUT_SKILL)
        self.assertEqual(ov.parse_gem_info(SAMPLE_UNCUT_SKILL, it_uncut)["level"], 13)

    def test_jordan_titan_acceptance_criteria(self):
        prof = ov.build_profile()
        self.assertTrue(prof["is_titan"])
        self.assertTrue(prof["has_fissure"])

        # 1. Volcanic Fissure tooltip advice
        it_vf = ov.parse(SAMPLE_VOLCANIC)
        res_vf = ov.gem_analyse(SAMPLE_VOLCANIC, it_vf, prof)
        joined_vf = " ".join([res_vf["verdict"], res_vf["catch"]] + res_vf["titan_notes"])
        self.assertIn("1.50x", joined_vf)
        self.assertIn("Skullcrusher", joined_vf)
        self.assertIn("Crushing Impacts", joined_vf)
        self.assertIn("Armour Breaker", joined_vf)
        self.assertIn("Devastate", joined_vf)
        self.assertIn("Mountain Splitter", joined_vf)
        self.assertIn("Hooded One", res_vf["switch_cost"])
        self.assertEqual(len(res_vf["supports"]), 3)

        # 2. Sunder cannot break armour itself
        it_su = ov.parse(SAMPLE_SUNDER)
        res_su = ov.gem_analyse(SAMPLE_SUNDER, it_su, prof)
        joined_su = " ".join([res_su["catch"]] + res_su["titan_notes"]).lower()
        self.assertIn("cannot break armour", joined_su)

        # 3. Brutality I warns as a trap on saved Volcanic Fissure
        it_br = ov.parse(SAMPLE_BRUTALITY)
        res_br = ov.gem_analyse(SAMPLE_BRUTALITY, it_br, prof)
        self.assertTrue(res_br["traps_saved"], "Brutality I must warn on Volcanic Fissure")

        # 4. Devastate fits saved skills
        it_dv = ov.parse(SAMPLE_DEVASTATE)
        res_dv = ov.gem_analyse(SAMPLE_DEVASTATE, it_dv, prof)
        self.assertIn("Volcanic Fissure", res_dv["compatible_saved"])

        # 5. Comparisons: armour break vs stun, fire vs split
        c1 = ov.compare_choices("armour_break_vs_stun", prof)
        self.assertIn("Devastate", c1["verdict"])
        c2 = ov.compare_choices("fire_vs_split", prof)
        self.assertIn("conversion", c2["verdict"].lower())

        # 6. Passives: Mountain Splitter is in avoid; Crushing Impacts recommended
        p_rec = ov.passive_recommendations(prof)
        avoid_names = [p["name"] for p in p_rec["avoid"]]
        rec_names = [p["name"] for p in p_rec["recommended"]]
        saved_names = [p["name"] for p in p_rec["saved"]]
        self.assertIn("Mountain Splitter", avoid_names)
        self.assertIn("Crushing Impacts", rec_names)
        self.assertIn("Skullcrusher", saved_names)

    def test_uncut_picker_and_unknown_gem(self):
        prof = ov.build_profile()
        it_u = ov.parse(SAMPLE_UNCUT_SKILL)
        res_u = ov.gem_analyse(SAMPLE_UNCUT_SKILL, it_u, prof)
        self.assertEqual(res_u["kind"], "uncut")
        self.assertEqual(res_u["gem_level"], 13)
        self.assertEqual(len(res_u["picks"]), 3)

        it_unk = ov.parse(SAMPLE_UNKNOWN_GEM)
        res_unk = ov.gem_analyse(SAMPLE_UNKNOWN_GEM, it_unk, prof)
        self.assertTrue(res_unk["basic"])

    def test_roadmaps_curated_and_basic(self):
        prof = ov.build_profile()
        rm = ov.roadmap_for_profile(prof)
        self.assertEqual(rm["id"], "warrior_2h_mace")
        self.assertFalse(rm["basic"])
        guides_txt = json.dumps(rm.get("guides") or []).lower()
        self.assertTrue("maxroll" in guides_txt or "mobalytics" in guides_txt)

        rm_witch = ov.roadmap_for_profile(prof, "witch_basic")
        self.assertTrue(rm_witch["basic"])

    def test_hotkey_defaults_and_reserved(self):
        self.assertEqual(ov.DEFAULT_HOTKEYS["skill_guide"], "f2")
        self.assertNotIn("f2", ov.RESERVED_HOTKEYS)
        self.assertIn("f1", ov.RESERVED_HOTKEYS)
        self.assertIn("f8", ov.RESERVED_HOTKEYS)
        self.assertIn("f12", ov.RESERVED_HOTKEYS)


class TestExternalizedI18n(unittest.TestCase):
    def test_beta_languages_and_parity(self):
        lang_dir = ov.LANG_DIR
        idx = json.load(open(os.path.join(lang_dir, "index.json"), encoding="utf-8"))
        langs = idx["languages"]
        self.assertEqual(len(langs), 38, f"Expected 38 languages, got {len(langs)}")

        en = json.load(open(os.path.join(lang_dir, "en.json"), encoding="utf-8"))
        en_keys = set(en.keys())
        ph_re = re.compile(r"\{[^{}]+\}")

        for entry in langs:
            code = entry["code"]
            self.assertTrue(entry["native"], f"{code} missing native name")
            self.assertTrue(entry["english"], f"{code} missing english name")
            self.assertTrue(entry["region"], f"{code} missing region")
            p = os.path.join(lang_dir, f"{code}.json")
            self.assertTrue(os.path.exists(p), f"Missing {p}")
            d = json.load(open(p, encoding="utf-8"))
            self.assertEqual(set(d.keys()), en_keys, f"Key parity mismatch in {code}")
            for k, v in d.items():
                self.assertEqual(set(ph_re.findall(k)), set(ph_re.findall(v)),
                                 f"Placeholder mismatch in {code} for key {k!r}: {v!r}")

    def test_rtl_and_windows_script_fonts(self):
        for code in ("ar", "he", "fa"):
            self.assertTrue(ov.is_rtl(code), f"{code} should be RTL")
        self.assertFalse(ov.is_rtl("en"))
        self.assertFalse(ov.is_rtl("hi"))

        shaped = ov.rtl_shape("دليل المهارات", "ar")
        self.assertTrue(shaped)
        # Windows 11 font mapping checks
        self.assertEqual(ov.script_fonts_for("hi")[0], "Nirmala UI")
        self.assertEqual(ov.script_fonts_for("th")[0], "Leelawadee UI")
        self.assertEqual(ov.script_fonts_for("el")[0], "Segoe UI")
        self.assertEqual(ov.script_fonts_for("ar")[0], "Segoe UI")
        self.assertEqual(ov.script_fonts_for("ja")[0], "Yu Gothic UI")
        self.assertEqual(ov.script_fonts_for("ko")[0], "Malgun Gothic")
        self.assertEqual(ov.script_fonts_for("zh-Hans")[0], "Microsoft YaHei UI")
        self.assertEqual(ov.script_fonts_for("zh-Hant")[0], "Microsoft JhengHei UI")
        self.assertEqual(ov.script_fonts_for("en")[0], "Fontin")


class TestTkUIAndSettingsScroll(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _set_jordan_titan()
        cls.app = ov.App()
        cls.app.r.update_idletasks()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.app.r.destroy()
        except Exception:
            pass

    def test_settings_language_at_top_and_all_tabs_scrollable_reachable(self):
        self.app.open_settings()
        sw = self.app.settings_win
        sw.win.update_idletasks()
        # Resizable window
        self.assertEqual(sw.win.resizable(), (1, 1))
        # Language picker is the VERY FIRST widget at top of Look tab
        sw.show_tab("Look")
        sw.win.update_idletasks()
        children = sw.content.winfo_children()
        self.assertGreaterEqual(len(children), 2)
        self.assertLess(children[0].winfo_y(), children[1].winfo_y())
        self.assertTrue(hasattr(sw, "language_picker"))

        # Every single settings tab renders and all rows are reachable within scrollregion
        for tab_name in ("Look", "Layout", "My Build", "Popup", "Hotkeys", "Pricing", "Tiers"):
            sw.show_tab(tab_name)
            sw.win.update()
            bbox = sw.content_canvas.bbox("all")
            self.assertIsNotNone(bbox, f"Tab {tab_name} has empty scrollregion")
            req_h = sw.content.winfo_reqheight()
            self.assertGreaterEqual(bbox[3], req_h - 4, f"Tab {tab_name} clips content below scrollregion")
            # Scroll to bottom and back to top cleanly
            sw.content_canvas.yview_moveto(1.0)
            sw.win.update_idletasks()
            sw.content_canvas.yview_moveto(0.0)
        sw.close()

    def test_f3_gem_tooltip_and_f2_skill_guide_tabs(self):
        # F3 gem tooltip
        for raw in (SAMPLE_VOLCANIC, SAMPLE_DEVASTATE, SAMPLE_UNCUT_SKILL):
            it = ov.parse(raw)
            res = ov.appraise(it)
            self.app.show_craft(400, 300, it, res, raw)
            self.app.r.update_idletasks()
            self.assertGreater(len(self.app.craft_frame.winfo_children()), 3)

        # F2 Skill Guide panel with all 5 sub-tabs
        for tab in ("gems", "uncut", "compare", "roadmap", "passives"):
            self.app.open_skill_guide(tab=tab)
            self.app.guide_win.update()
            self.assertTrue(self.app.guide_win.winfo_exists())
        self.app._close_panel("guide")
        self.assertIsNone(self.app.guide_win)


if __name__ == "__main__":
    unittest.main(verbosity=2)
