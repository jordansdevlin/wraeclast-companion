#!/usr/bin/env python3
"""Dragging a settings slider must not re-render every window on each tick."""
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
        _mod.add_hotkey = lambda *a, **kw: 1
        _mod.remove_hotkey = lambda *a, **kw: None
        _mod.is_pressed = lambda k: False
        sys.modules[_m] = _mod

try:
    import poe2_overlay as ov
except ImportError:
    import poe2_shop_overlay_skillguide as ov


def _scales(widget, out):
    try:
        children = widget.winfo_children()
    except Exception:
        children = []
    for child in children:
        if isinstance(child, ov.tk.Scale):
            out.append(child)
        _scales(child, out)


class TestSliderDrag(unittest.TestCase):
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

    def test_slider_ticks_do_not_refresh_language_ui(self):
        app = self.app
        app.open_settings()
        sw = app.settings_win
        sw.show_tab("Look")
        sw.win.update()
        scales = []
        _scales(sw.win, scales)
        self.assertGreaterEqual(len(scales), 2)

        calls = {"refresh": 0, "draw": 0}
        orig_refresh = app.refresh_language_ui
        orig_draw = sw.draw

        def counted_refresh():
            calls["refresh"] += 1
            return orig_refresh()

        def counted_draw(*a, **k):
            calls["draw"] += 1
            return orig_draw(*a, **k)

        app.refresh_language_ui = counted_refresh
        sw.draw = counted_draw
        try:
            scale = scales[0]
            start = float(scale.get())
            for i in range(8):
                scale.set(start + (i + 1) * float(scale.cget("resolution") or 0.05))
                sw.win.update_idletasks()
            self.assertEqual(calls["refresh"], 0, "language refresh ran during slider ticks")
            self.assertEqual(calls["draw"], 0, "settings window was fully redrawn during slider ticks")
            scale.event_generate("<ButtonRelease-1>")
            sw.win.update()
            sw.win.after(200, lambda: None)
            sw.win.update()
            self.assertEqual(calls["refresh"], 0, "language refresh ran after slider release")
        finally:
            app.refresh_language_ui = orig_refresh
            sw.draw = orig_draw

    def test_language_change_still_refreshes(self):
        app = self.app
        calls = {"refresh": 0}
        orig = app.refresh_language_ui

        def counted():
            calls["refresh"] += 1
            return orig()

        app.refresh_language_ui = counted
        try:
            ov.SETTINGS["language"] = "fr"
            ov.apply_settings_globals()
            app.apply_live_settings()
            self.assertGreaterEqual(calls["refresh"], 1)
            calls["refresh"] = 0
            app.apply_live_settings()
            self.assertEqual(calls["refresh"], 0)
        finally:
            app.refresh_language_ui = orig
            ov.SETTINGS["language"] = "en"
            ov.apply_settings_globals()
            app.apply_live_settings()


if __name__ == "__main__":
    unittest.main()
