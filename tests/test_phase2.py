#!/usr/bin/env python3
"""Comprehensive tests for Phase 2 features, Translated Item View, Hotkey Strip, ? Live Help, and Settings Migration."""
import json
import os
import sys
import tempfile
import time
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

import poe2_features as pf
import poe2_overlay as ov

WAYSTONE_DEADLY = """Item Class: Waystones
Rarity: Rare
Brimstone Passage Waystone (Tier 14)
--------
Waystone Tier: 14
Item Quantity: +72%
Item Rarity: +95%
--------
Monsters reflect 18% of Elemental Damage
Monsters cannot be Stunned
Players are Cursed with Elemental Weakness
"""

WAYSTONE_CLEAN = """Item Class: Waystones
Rarity: Magic
Waystone (Tier 8)
--------
Waystone Tier: 8
Item Quantity: +24%
--------
Area has patches of Burning Ground
"""

RARE_MACE_OLD = """Item Class: Two Hand Maces
Rarity: Rare
Dread Maul
Expert Leaping Greathammer
--------
Physical Damage: 180-310
Attacks per Second: 1.15
--------
Item Level: 45
--------
+62 to maximum Life
+24% to Fire Resistance
"""

RARE_MACE_NEW = """Item Class: Two Hand Maces
Rarity: Rare
Apocalypse Crusher
Expert Leaping Greathammer
--------
Physical Damage: 320-520
Attacks per Second: 1.25
--------
Item Level: 76
--------
Adds 24 to 48 Fire Damage
+98 to maximum Life
+38% to Fire Resistance
+31% to Cold Resistance
+2 to Level of all Melee Skills
"""


class TestPhase2Logic(unittest.TestCase):
    def setUp(self):
        self._saved = dict(ov.SETTINGS)
        ov.SETTINGS["build_class"] = "Warrior"
        ov.SETTINGS["build_ascendancy"] = "Titan"
        ov.SETTINGS["build_weapon"] = "mace_2h"
        ov.SETTINGS["build_goal"] = "fire_fissure"
        ov.SETTINGS["build_level"] = 68
        ov.SETTINGS["build_skills"] = ["Volcanic Fissure", "Sunder"]
        ov.SETTINGS["build_passives"] = ["Hulking Form", "The Molten One's Gift", "Skullcrusher", "Split the Earth"]

    def tearDown(self):
        ov.SETTINGS.clear()
        ov.SETTINGS.update(self._saved)
        ov.set_language("en")

    def test_waystone_danger_check(self):
        prof = ov.build_profile()
        it_d = ov.parse(WAYSTONE_DEADLY)
        self.assertTrue(pf.is_waystone_item(WAYSTONE_DEADLY, it_d))
        res_d = pf.waystone_analyse(WAYSTONE_DEADLY, it_d, prof)
        self.assertEqual(res_d["verdict"], "SELL")  # High tier + deadly -> SELL
        danger_names = [n for n, _ in res_d["dangers"]]
        self.assertIn("Elemental Reflect", danger_names)
        self.assertIn("Stun Immunity", danger_names)

        it_c = ov.parse(WAYSTONE_CLEAN)
        res_c = pf.waystone_analyse(WAYSTONE_CLEAN, it_c, prof)
        self.assertEqual(res_c["verdict"], "RUN")

    def test_price_trend_arrows(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump({"last_ts": int(time.time()), "days": {
                "2026-12-24": {"divine orb": 300.0, "chaos orb": 20.0},
                "2026-12-30": {"divine orb": 360.0, "chaos orb": 16.0},
            }}, tf)
            path = tf.name
        try:
            up = pf.price_trend("Divine Orb", 360.0, path)
            self.assertEqual(up["arrow"], "▲")
            self.assertIn("Sell now", up["hint"])
            dn = pf.price_trend("Chaos Orb", 16.0, path)
            self.assertEqual(dn["arrow"], "▼")
            self.assertIn("Hold", dn["hint"])
        finally:
            os.unlink(path)

    def test_currency_exchange_and_fairness(self):
        prices = {"divine orb": 360.0, "chaos orb": 18.0, "vaal orb": 4.5}
        self.assertAlmostEqual(pf.convert_currency(1, "Divine Orb", "Exalted Orb", prices), 360.0)
        self.assertAlmostEqual(pf.convert_currency(1, "Divine Orb", "Chaos Orb", prices), 20.0)
        fair = pf.evaluate_trade_fairness(1, "Divine Orb", 355, "Exalted Orb", prices)
        self.assertEqual(fair["verdict"], "FAIR")
        bad = pf.evaluate_trade_fairness(1, "Divine Orb", 250, "Exalted Orb", prices)
        self.assertIn("BAD DEAL", bad["verdict"])
        great = pf.evaluate_trade_fairness(1, "Divine Orb", 400, "Exalted Orb", prices)
        self.assertEqual(great["verdict"], "GREAT DEAL")

    def test_ledger_profit_summary(self):
        now = time.time()
        rows = [
            {"name": "Headhunter", "unit_ex": 1200.0, "stack": 1, "status": "sold", "listed_at": now - 7200, "sold_at": now - 3600},
            {"name": "Divine Orb", "unit_ex": 360.0, "stack": 2, "status": "sold", "listed_at": now - 3 * 86400, "sold_at": now - 2 * 86400},
            {"name": "Unsold Ring", "unit_ex": 50.0, "stack": 1, "status": "listed", "listed_at": now - 1000},
        ]
        s = pf.ledger_profit_summary(rows, now=now)
        self.assertEqual(s["today_ex"], 1200.0)
        self.assertEqual(s["week_ex"], 1920.0)
        self.assertEqual(s["sold_count"], 2)
        self.assertEqual(s["best_sellers"][0][0], "Headhunter")
        self.assertNotEqual(s["avg_sell_text"], "—")

    def test_gear_upgrade_check_and_stuck_diagnostic(self):
        it_old = ov.parse(RARE_MACE_OLD)
        it_new = ov.parse(RARE_MACE_NEW)
        s_old = pf.extract_gear_stats(RARE_MACE_OLD, it_old)
        s_new = pf.extract_gear_stats(RARE_MACE_NEW, it_new)
        cmp = pf.gear_upgrade_compare(s_new, s_old, ov.build_profile())
        self.assertEqual(cmp["verdict"], "CLEAR UPGRADE")

        # Outdated weapon + low res + unused Spirit -> flagged in Stuck diagnostic
        issues = pf.stuck_diagnostic(ov.build_profile(), {"Weapon": s_old})
        titles = [t for _, t, _ in issues]
        self.assertIn("Outdated Weapon", titles)
        self.assertIn("Elemental Resistances", titles)
        self.assertIn("Unused Spirit", titles)

    def test_client_txt_readonly_parser_and_tracker(self):
        w_line = "2026/12/31 01:45:12 123456 [INFO Client 99] @From <Guild> BuyerGuy: Hi, I would like to buy your Brimstone Ring listed for 45 exalted in Conquerors of Wraeclast"
        ev_w = pf.parse_client_log_line(w_line)
        self.assertEqual(ev_w["type"], "whisper")
        self.assertEqual(ev_w["buyer"], "BuyerGuy")
        self.assertEqual(ev_w["item"], "Brimstone Ring")

        z_line = "2026/12/31 01:46:00 123457 [INFO Client 99] : You have entered Savannah."
        ev_z = pf.parse_client_log_line(z_line)
        self.assertEqual(ev_z["type"], "zone")
        self.assertEqual(ev_z["zone"], "Savannah")

        tracker = pf.MapRunTracker()
        tracker.enter_zone("Savannah", now=1000.0)
        tracker.enter_zone("Hideout", now=1240.0)
        self.assertEqual(len(tracker.runs), 1)
        self.assertEqual(tracker.runs[0]["zone"], "Savannah")
        self.assertEqual(tracker.runs[0]["duration_s"], 240.0)

    def test_translated_item_view_placeholder_substitution_and_coverage(self):
        for lang in ("de", "ja", "ar"):
            res = pf.translate_mod_line("Adds 24 to 48 Fire Damage", lang)
            self.assertTrue(res["matched"], f"Should match mod template in {lang}")
            self.assertIn("24", res["translated"])
            self.assertIn("48", res["translated"])
            self.assertNotIn("#", res["translated"])
            self.assertTrue(res["explanation"], f"Should have explanation in {lang}")

            cov = pf.item_translation_coverage(lang)
            self.assertGreaterEqual(cov["mods_pct"], 80.0, f"Low mod coverage for {lang}: {cov}")
            self.assertGreaterEqual(cov["terms_pct"], 25.0, f"Low term coverage for {lang}: {cov}")

    def test_settings_migration_preserves_jordan_custom_settings(self):
        old_custom = {
            "language": "de",
            "popup_x": 144, "popup_y": 288, "popup_width": 460, "popup_height": 520,
            "craft_x": 600, "craft_y": 150, "craft_scale": 1.45,
            "tier_red_min": 500, "tier_green_colour": "#00ff99",
            "hotkeys": {
                "price_copy": "alt+o",
                "craft": "alt+c",
                "ledger": "alt+l",
                "settings": "alt+s",
            },
        }
        migrated = pf.merge_settings_safely(ov.SETTINGS_DEFAULTS, old_custom)
        # Every custom user setting MUST survive untouched
        self.assertEqual(migrated["language"], "de")
        self.assertEqual(migrated["popup_x"], 144)
        self.assertEqual(migrated["popup_width"], 460)
        self.assertEqual(migrated["craft_scale"], 1.45)
        self.assertEqual(migrated["tier_red_min"], 500)
        self.assertEqual(migrated["hotkeys"]["price_copy"], "alt+o")
        self.assertEqual(migrated["hotkeys"]["craft"], "alt+c")
        self.assertEqual(migrated["hotkeys"]["ledger"], "alt+l")
        self.assertEqual(migrated["hotkeys"]["settings"], "alt+s")
        # New keys get defaults without clobbering old hotkeys
        self.assertEqual(migrated["hotkeys"]["skill_guide"], "f2")
        self.assertEqual(migrated["hotkeys"]["currency_exchange"], "ctrl+e")
        self.assertIn("feat_waystone_check", migrated)
        self.assertFalse(migrated["feat_client_log"])


class TestPhase2TkUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ov.App()
        cls.app.r.update_idletasks()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.app.r.destroy()
        except Exception:
            pass

    def test_help_overlay_and_hotkey_strip_show_live_remapped_bindings(self):
        orig_hk = dict(ov.SETTINGS["hotkeys"])
        try:
            ov.SETTINGS["hotkeys"]["price_copy"] = "alt+o"
            # ? Help overlay reads LIVE bindings
            self.app.open_help_overlay()
            self.app.help_win.update()
            self.assertEqual(self.app.help_rows["price_copy"], "ALT+O")
            self.app.open_help_overlay()  # toggle close

            # Hotkey Strip updates live & respects orientation
            ov.SETTINGS["feat_hotkey_strip"] = True
            self.app.sync_hotkey_strip()
            self.app.strip_win.update()
            self.assertTrue(any(act == "price_copy" and hk == "ALT+O" for act, hk, _ in self.app.strip_live_items))
            ov.SETTINGS["hotkeys"]["price_copy"] = "alt+p"
            self.app._render_hotkey_strip()
            self.assertTrue(any(act == "price_copy" and hk == "ALT+P" for act, hk, _ in self.app.strip_live_items))
            ov.SETTINGS["feat_hotkey_strip"] = False
            self.app.sync_hotkey_strip()
        finally:
            ov.SETTINGS["hotkeys"] = orig_hk

    def test_waystone_exchange_tracker_and_tools_tab_render(self):
        # Waystone tooltip
        it_ws = ov.parse(WAYSTONE_DEADLY)
        self.app.show_craft(300, 120, it_ws, ov.appraise(it_ws), WAYSTONE_DEADLY)
        self.app.r.update_idletasks()
        self.assertGreater(len(self.app.craft_frame.winfo_children()), 2)

        # Currency exchange & Map tracker & Stuck? tab
        self.app.open_currency_exchange()
        self.app.exchange_win.update()
        self.app._close_panel("exchange")

        self.app.open_map_tracker()
        self.app.tracker_win.update()
        self.app._close_panel("tracker")

        self.app.open_skill_guide("stuck")
        self.app.guide_win.update()
        self.app._close_panel("guide")

        # Settings Tools tab scrollable & reachable
        self.app.open_settings()
        sw = self.app.settings_win
        sw.show_tab("Tools")
        sw.win.update()
        self.assertIsNotNone(sw.content_canvas.bbox("all"))
        sw.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
