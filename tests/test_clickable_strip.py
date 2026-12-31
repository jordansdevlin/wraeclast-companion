#!/usr/bin/env python3
import copy
import os
import queue
import sys
import time
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
for name in ("pyperclip", "keyboard"):
    if name not in sys.modules:
        mod = types.ModuleType(name)
        mod.paste = lambda: ""
        mod.copy = lambda value: None
        mod.send = lambda key: None
        mod.add_hotkey = lambda *a, **kw: 1
        mod.remove_hotkey = lambda *a, **kw: None
        mod.is_pressed = lambda key: False
        sys.modules[name] = mod

import poe2_overlay as ov

ITEM = """Item Class: Stackable Currency
Rarity: Currency
Divine Orb
--------
Stack Size: 1/10
"""


class ImmediateThread:
    def __init__(self, target=None, args=(), kwargs=None, **kw):
        self.target, self.args, self.kwargs = target, args, kwargs or {}
    def start(self):
        self.target(*self.args, **self.kwargs)
    def join(self, *args):
        pass


class TestClickableHotkeyStrip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.start_patch = mock.patch.object(ov.threading.Thread, "start", lambda self: None)
        cls.start_patch.start()
        try:
            cls.app = ov.App()
        finally:
            cls.start_patch.stop()
        cls.app.r.update_idletasks()

    @classmethod
    def tearDownClass(cls):
        cls.app.r.destroy()

    def setUp(self):
        self.saved = copy.deepcopy(ov.SETTINGS)
        ov.SETTINGS["feat_hotkey_strip"] = True
        ov.SETTINGS["strip_orientation"] = "horizontal"
        ov.SETTINGS["strip_width"] = None
        ov.SETTINGS["strip_height"] = None
        ov.SETTINGS["strip_x"] = 100
        ov.SETTINGS["strip_y"] = 80
        ov.SETTINGS["strip_actions"] = [a for a, _ in ov.HOTKEY_ACTIONS]
        ov.set_language("en")
        self.clip = {"text": ITEM}
        self.save = mock.patch.object(ov, "save_settings", lambda: None)
        self.save.start()
        self.patches = [
            mock.patch.object(ov.pyperclip, "paste", side_effect=lambda: self.clip["text"]),
            mock.patch.object(ov.pyperclip, "copy", side_effect=lambda value: self.clip.__setitem__("text", value)),
            mock.patch.object(ov.keyboard, "send", side_effect=AssertionError("A strip click must not send keystrokes")),
        ]
        self.paste, self.copy, self.send = [p.start() for p in self.patches]
        self.app._strip_note_item = None
        self.app.key_down.clear()
        self.app.sync_hotkey_strip()
        self.app.strip_win.update()

    def drain(self):
        while True:
            try:
                fn = self.app.q.get_nowait()
            except queue.Empty:
                break
            fn()
        self.app.r.update_idletasks()

    def tearDown(self):
        self.drain()
        a = self.app
        for panel in ("ledger", "guide", "exchange", "tracker"):
            if getattr(a, panel + "_win", None) is not None:
                a._close_panel(panel)
        if getattr(a, "help_win", None) is not None:
            a.help_win.destroy()
            a.help_win = None
        if getattr(a, "settings_win", None) is not None:
            a.settings_win.close()
        a._each_overlay_context(a.hide)
        ov.SETTINGS["feat_hotkey_strip"] = False
        a.sync_hotkey_strip()
        for p in self.patches:
            p.stop()
        self.save.stop()
        ov.SETTINGS.clear()
        ov.SETTINGS.update(self.saved)
        ov.set_language("en")

    def click(self, action):
        chip = self.app.strip_buttons[action]
        chip.update_idletasks()
        chip.event_generate("<ButtonPress-1>", x=3, y=3)
        chip.event_generate("<ButtonRelease-1>", x=3, y=3)
        self.app.r.update()

    def test_all_buttons_map_to_their_actions(self):
        a = self.app
        expected = [act for act, _ in ov.HOTKEY_ACTIONS]
        self.assertEqual(set(a.strip_buttons), set(expected))
        panel_methods = {
            "skill_guide": "open_skill_guide",
            "stuck_diag": "open_skill_guide",
            "currency_exchange": "open_currency_exchange",
            "map_tracker": "open_map_tracker",
            "help_overlay": "open_help_overlay",
            "ledger": "open_ledger",
            "settings": "open_settings",
        }
        for action, method in panel_methods.items():
            with self.subTest(action=action), mock.patch.object(a, method) as fn:
                self.click(action)
                if action == "stuck_diag":
                    fn.assert_called_once_with("stuck")
                else:
                    fn.assert_called_once_with()

        item_methods = {
            "price_copy": ("trig", (True,)),
            "price_only": ("trig", (False,)),
            "craft": ("trig_craft", ()),
            "trade": ("live", ()),
        }
        for action, (method, args) in item_methods.items():
            with self.subTest(action=action), mock.patch.object(ov.threading, "Thread", ImmediateThread), \
                    mock.patch.object(a, method) as fn:
                self.click(action)
                fn.assert_called_once_with(*args, clipboard_item=ITEM)

        for action, method in (("refresh", "refresh"), ("undercut", "toggle_undercut"),
                               ("hide", "hide_if_visible"), ("hotkey_strip", "toggle_hotkey_strip")):
            with self.subTest(action=action), mock.patch.object(a, method) as fn:
                self.click(action)
                fn.assert_called_once_with()
        self.send.assert_not_called()

    def test_second_click_closes_panels_and_updates_active_state(self):
        a = self.app
        for action in ("skill_guide", "stuck_diag", "currency_exchange", "map_tracker",
                       "help_overlay", "ledger", "settings"):
            with self.subTest(action=action):
                normal = a.strip_buttons[action].cget("bg")
                self.click(action)
                self.assertTrue(a._strip_is_active(action))
                active = a.strip_buttons[action].cget("bg")
                self.assertNotEqual(active, normal)
                self.click(action)
                self.assertFalse(a._strip_is_active(action))
                self.assertEqual(a.strip_buttons[action].cget("bg"), normal)

        self.click("skill_guide")
        self.click("ledger")
        a._close_panel("ledger")
        time.sleep(0.2)
        a.r.update()
        self.assertEqual(a.strip_buttons["ledger"].cget("bg"), ov.UI_BUTTON)

    def test_clipboard_pricing_sends_no_keystrokes(self):
        a = self.app
        ov.SETTINGS["hold_to_show"] = True
        with mock.patch.object(ov.threading, "Thread", ImmediateThread), mock.patch.object(a, "show") as show:
            self.click("price_only")
            self.drain()
            show.assert_called_once()
            self.assertEqual(show.call_args.args[2]["name"], "Divine Orb")
            self.assertFalse(show.call_args.args[3]["copy"])
        self.send.assert_not_called()
        self.copy.assert_not_called()
        self.assertEqual(self.clip["text"], ITEM)

    def test_clipboard_price_copy_craft_and_trade(self):
        a = self.app
        with mock.patch.object(ov.threading, "Thread", ImmediateThread), \
                mock.patch.object(a, "show") as show, mock.patch.object(a, "show_craft") as craft, \
                mock.patch.object(ov, "live_trade_check", return_value={"error": "offline"}):
            self.click("price_copy")
            self.drain()
            self.assertTrue(show.call_args.args[3]["copy"])
            self.click("craft")
            self.drain()
            self.assertEqual(craft.call_args.args[4], ITEM)
            self.click("trade")
            self.drain()
            self.assertEqual(show.call_args.args[2]["name"], "Divine Orb")
        self.send.assert_not_called()

    def test_missing_clipboard_item_shows_translated_hint(self):
        a = self.app
        for content in ("", "some unrelated text"):
            self.clip["text"] = content
            with mock.patch.object(ov.threading, "Thread", ImmediateThread), \
                    mock.patch.object(a, "show") as show, mock.patch.object(a, "show_craft") as craft:
                for action in ("price_copy", "price_only", "craft", "trade"):
                    self.click(action)
                    self.drain()
                    self.assertIsNotNone(a._strip_hint)
                show.assert_not_called()
                craft.assert_not_called()
        ov.set_language("de")
        a._show_strip_clipboard_hint()
        label = a._strip_hint.winfo_children()[0]
        hint = "No item on the clipboard. In the game, hover over an item and press Ctrl+C, then click again."
        self.assertEqual(label.cget("text"), ov.tr(hint))
        self.assertNotEqual(label.cget("text"), hint)
        self.send.assert_not_called()
        self.copy.assert_not_called()

    def test_keyboard_hotkey_still_copies_from_game(self):
        # The existing keyboard path remains separate from clipboard-only clicks.
        self.send.side_effect = lambda key: self.clip.__setitem__("text", ITEM)
        with mock.patch.object(self.app, "show"):
            self.app.trig(False)
            self.drain()
        self.send.assert_called_once_with("ctrl+c")

    def test_move_resize_and_button_drag_are_separate(self):
        a = self.app
        w = a.strip_win
        x, y = w.winfo_x(), w.winfo_y()
        chip = a.strip_buttons["skill_guide"]
        chip.event_generate("<ButtonPress-1>", x=3, y=3, rootx=chip.winfo_rootx()+3, rooty=chip.winfo_rooty()+3)
        chip.event_generate("<B1-Motion>", x=50, y=30, rootx=chip.winfo_rootx()+50, rooty=chip.winfo_rooty()+30)
        chip.event_generate("<ButtonRelease-1>", x=-10, y=-10)
        w.update()
        self.assertEqual((w.winfo_x(), w.winfo_y()), (x, y))
        self.assertFalse(a._strip_is_active("skill_guide"))

        grip = a.strip_move_grip
        gx, gy = grip.winfo_rootx()+2, grip.winfo_rooty()+2
        grip.event_generate("<ButtonPress-1>", x=2, y=2, rootx=gx, rooty=gy)
        grip.event_generate("<B1-Motion>", x=32, y=22, rootx=gx+30, rooty=gy+20)
        grip.event_generate("<ButtonRelease-1>", x=32, y=22, rootx=gx+30, rooty=gy+20)
        w.update()
        self.assertEqual((ov.SETTINGS["strip_x"], ov.SETTINGS["strip_y"]), (x+30, y+20))

        width, height = w.winfo_width(), w.winfo_height()
        resize = a.strip_resize_grip
        rx, ry = resize.winfo_rootx()+2, resize.winfo_rooty()+2
        resize.event_generate("<ButtonPress-1>", x=2, y=2, rootx=rx, rooty=ry)
        resize.event_generate("<B1-Motion>", x=42, y=17, rootx=rx+40, rooty=ry+15)
        resize.event_generate("<ButtonRelease-1>", x=42, y=17, rootx=rx+40, rooty=ry+15)
        w.update()
        # The strip never grows past the screen, so expect the clamp on small CI displays.
        self.assertEqual((ov.SETTINGS["strip_width"], ov.SETTINGS["strip_height"]),
                         (max(220, w.winfo_reqwidth(), min(width+40, w.winfo_screenwidth())),
                          max(32, w.winfo_reqheight(), min(height+15, w.winfo_screenheight()))))

        ov.SETTINGS["feat_hotkey_strip"] = False
        a.sync_hotkey_strip()
        ov.SETTINGS["feat_hotkey_strip"] = True
        a.sync_hotkey_strip()
        a.strip_win.update()
        # Reopening keeps the dragged position, unless that would push the strip off a small screen.
        shown = a.strip_win
        expect_x = min(x+30, max(0, shown.winfo_screenwidth() - shown.winfo_width()))
        expect_y = min(y+20, max(0, shown.winfo_screenheight() - shown.winfo_height()))
        self.assertEqual((shown.winfo_x(), shown.winfo_y()), (expect_x, expect_y))
        self.assertEqual((ov.SETTINGS["strip_x"], ov.SETTINGS["strip_y"]), (x+30, y+20))
        self.assertEqual((a.strip_win.winfo_width(), a.strip_win.winfo_height()), (ov.SETTINGS["strip_width"], ov.SETTINGS["strip_height"]))

    def test_rtl_vertical_layout_and_live_bindings(self):
        a = self.app
        ov.SETTINGS["strip_actions"] = ["price_copy", "craft", "ledger"]
        ov.SETTINGS["hotkeys"]["price_copy"] = "alt+o"
        ov.set_language("ar")
        a.sync_hotkey_strip()
        a.strip_win.update()
        b = a.strip_buttons
        self.assertGreater(b["price_copy"].winfo_x(), b["craft"].winfo_x())
        self.assertIn("ALT+O", b["price_copy"].cget("text"))
        ov.SETTINGS["strip_orientation"] = "vertical"
        a.sync_hotkey_strip()
        a.strip_win.update()
        b = a.strip_buttons
        self.assertLess(b["price_copy"].winfo_y(), b["craft"].winfo_y())


    def test_full_strip_fits_laptop_screen_widths(self):
        """A full horizontal strip wraps onto extra rows instead of hanging off 1024/1280/1366 screens."""
        a = self.app
        all_actions = [action for action, _ in ov.HOTKEY_ACTIONS]
        for screen_w, screen_h in ((1024, 768), (1280, 720), (1366, 768), (1920, 1080), (2560, 1440)):
            for lang in ("en", "de", "ar"):
                with self.subTest(screen=screen_w, lang=lang):
                    ov.set_language(lang)
                    ov.SETTINGS["strip_orientation"] = "horizontal"
                    ov.SETTINGS["strip_actions"] = list(all_actions)
                    ov.SETTINGS["strip_width"] = None
                    ov.SETTINGS["strip_height"] = None
                    ov.SETTINGS["strip_x"] = None
                    ov.SETTINGS["strip_y"] = 8
                    monitor = (0, 0, screen_w, screen_h)
                    with mock.patch.object(a, "_strip_monitor", return_value=monitor):
                        ov.SETTINGS["feat_hotkey_strip"] = False
                        a.sync_hotkey_strip()
                        ov.SETTINGS["feat_hotkey_strip"] = True
                        a.sync_hotkey_strip()
                        w = a.strip_win
                        w.update()
                        self.assertLessEqual(w.winfo_reqwidth(), screen_w)
                        self.assertLessEqual(w.winfo_width(), screen_w)
                        self.assertGreaterEqual(w.winfo_x(), 0)
                        self.assertLessEqual(w.winfo_x() + w.winfo_width(), screen_w)
                        for chip in a.strip_buttons.values():
                            self.assertGreaterEqual(chip.winfo_rootx(), w.winfo_rootx())
                            self.assertLessEqual(chip.winfo_rootx() + chip.winfo_width(),
                                                 w.winfo_rootx() + w.winfo_width())
                        rows = {chip.winfo_y() for chip in a.strip_buttons.values()}
                        if screen_w >= 1920 and lang == "en":
                            self.assertEqual(len(rows), 1)
                        if screen_w <= 1366 and lang in ("en", "de"):
                            self.assertGreaterEqual(len(rows), 2)
        ov.set_language("en")

    def test_windows_style_is_interactive_and_nonactivating(self):
        import ctypes
        from unittest.mock import MagicMock
        user32 = MagicMock()
        state = {"style": 0x00000020 | 0x00080000}
        def get(hwnd, index):
            return state["style"]
        get_mock = MagicMock(side_effect=get)
        def put(hwnd, index, value):
            state["style"] = value
            return 0
        put_mock = MagicMock(side_effect=put)
        user32.GetWindowLongPtrW = get_mock
        user32.SetWindowLongPtrW = put_mock
        fake_os = types.SimpleNamespace(name="nt")
        with mock.patch.object(ov, "os", fake_os), \
                mock.patch.object(self.app, "_win32_api", return_value=user32), \
                mock.patch.object(self.app, "_win32_handle", return_value=123):
            self.app._set_strip_window_style(self.app.strip_win)
        self.assertEqual(state["style"] & 0x00000020, 0)
        self.assertTrue(state["style"] & 0x08000000)
        self.assertTrue(state["style"] & 0x00000080)


if __name__ == "__main__":
    unittest.main(verbosity=2)
