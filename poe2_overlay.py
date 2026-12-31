# ============================================================================
#  Wraeclast Companion
# ----------------------------------------------------------------------------
#  A small price and crafting overlay for Path of Exile 2.
#  Hover an item, press a hotkey, and a tooltip-style popup shows its price
#  in the currency that fits it best. Rare and magic gear is estimated from
#  its modifiers. The crafting helper explains the next useful step for that
#  item, and the shop ledger keeps track of what you listed and sold.
#
#  Hotkeys (all can be changed in Settings, default F4):
#    F5   price the hovered item and copy the shop note
#    F11  price the hovered item without changing the clipboard
#    F3   crafting helper (tap to open)
#    F7   live check on the official trade site
#    F6   shop ledger
#    F10  refresh prices
#    F9   undercut on/off
#    F4   settings
#    Esc  hide the overlay
#
#  Data credits:
#    Prices: poe.ninja and poe2scout.
#    Loot-filter tiers and colours follow NeverSink's filter.
#
#  Terms of use:
#    One action per keypress. The clipboard is only read, or written with the
#    shop note when you ask for it. The overlay never reads game memory and
#    never clicks or types into the game.
#
#  Built with Grok Bot
# ============================================================================

import os
import re
import sys
import shutil
import json
import time
import queue
import difflib
import threading
import statistics
import urllib.parse
import webbrowser
import poe2_features as pf

import requests

# ------------------------------- SETTINGS -----------------------------------
# These are defaults. They are copied into shop_overlay_settings.json the first
# time the overlay runs; after that, edit shop_overlay_settings.json instead.
LEAGUE = ""              # "" = auto-detect the current league (recommended). Or e.g. "Standard".
UNDERCUT_PERCENT = 10    # used only while undercut mode is ON (toggle with F9)
TRADE_MATCH_PERCENT = 85 # F7 searches for similar items with your best mods at >= this % of your roll
POESESSID = ""           # optional. Leave empty - the trade check works without logging in.
AUTO_HIDE_SECONDS = 14   # overlay hides itself after this many seconds
PRICE_NOTE_STYLE = "auto"  # "auto" = keep whatever note style the item already had (~price or ~b/o),
                           # otherwise default to ~price. Or force "price" / "b/o".
# ----------------------------------------------------------------------------

APP_VERSION = "0.9.0-beta"
REPO_URL = "https://github.com/jordansdevlin/wraeclast-companion"
BOX_W = 460
CACHE_VERSION = 4
BUNDLE_DIR = pf.BUNDLE_DIR
DATA_DIR = pf.DATA_DIR
HERE = BUNDLE_DIR
CACHE = os.path.join(DATA_DIR, "daily_prices.json")
STATS_CACHE = os.path.join(DATA_DIR, "trade_stats_cache.json")
SETTINGS_FILE = os.path.join(DATA_DIR, "shop_overlay_settings.json")
LEDGER_FILE = os.path.join(DATA_DIR, "shop_ledger.json")


def _migrate_portable_user_files():
    """On first frozen run, copy existing settings/ledger from beside the exe if present."""
    if not getattr(sys, "frozen", False):
        return
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    if os.path.normcase(exe_dir) == os.path.normcase(DATA_DIR):
        return
    for name in ("shop_overlay_settings.json", "shop_ledger.json"):
        src = os.path.join(exe_dir, name)
        dst = os.path.join(DATA_DIR, name)
        if os.path.isfile(src) and not os.path.exists(dst):
            try:
                shutil.copy2(src, dst)
            except Exception as e:
                print(f"[Setup] could not migrate {name}:", e)


_migrate_portable_user_files()


def atomic_write_json(path, data):
    """Atomically write JSON to disk via a temporary sibling file."""
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


def load_settings():
    """Load shop_overlay_settings.json, creating it with defaults if missing."""
    defaults = dict(SETTINGS_DEFAULTS)
    try:
        if os.path.exists(SETTINGS_FILE):
            with open(SETTINGS_FILE, encoding="utf-8") as f:
                d = json.load(f)
            defaults.update({k: v for k, v in d.items() if k in defaults})
            if "popup_font_scale" not in d or "menu_font_scale" not in d:
                try:
                    old_scale = float(d.get("font_scale", 1.0) or 1.0)
                except (TypeError, ValueError):
                    old_scale = 1.0
                if "popup_font_scale" not in d:
                    defaults["popup_font_scale"] = old_scale
                if "menu_font_scale" not in d:
                    defaults["menu_font_scale"] = old_scale
            # One-time change to persistent tap mode; later user choices are preserved.
            if not d.get("display_mode_version"):
                defaults["hold_to_show"] = False
                defaults["tap_auto_hide"] = False
                defaults["display_mode_version"] = 1
                atomic_write_json(SETTINGS_FILE, defaults)
        else:
            atomic_write_json(SETTINGS_FILE, defaults)
    except Exception as e:
        print("[Settings] could not read settings file, using defaults:", e)
    return defaults


# ========================= CONFIG / SETTINGS ================================
# Defaults for shop_overlay_settings.json. Missing keys fall back to these.
SETTINGS_DEFAULTS = {
    "league": LEAGUE, "undercut_percent": UNDERCUT_PERCENT,
    "trade_match_percent": TRADE_MATCH_PERCENT, "poesessid": POESESSID,
    "auto_hide_seconds": AUTO_HIDE_SECONDS, "price_note_style": PRICE_NOTE_STYLE,
    "undercut_on": False,
    "popup_alpha": 0.75, "craft_alpha": 0.75, "ledger_alpha": 0.92, "font_scale": 1.0,
    "popup_font_scale": 1.0, "menu_font_scale": 1.0,
    "popup_scale": 1.0, "craft_scale": 1.3, "ledger_scale": 1.0,
    "popup_position": "tooltip", "craft_position": "tooltip", "ledger_position": "centre",
    "popup_x": None, "popup_y": None, "craft_x": None, "craft_y": None,
    "ledger_x": None, "ledger_y": None,
    "popup_width": None, "popup_height": None, "craft_width": None, "craft_height": None,
    "ledger_width": None, "ledger_height": None,
    "popup_gap_fraction": 0.42, "tap_seconds": 2.5, "hold_to_show": False, "tap_auto_hide": False, "display_mode_version": 1,
    "price_refresh_hours": 24, "rare_caution": 70, "language": "en",
    "show_range_text": True, "show_craft_tip": True, "show_trade_hint": True,
    "show_mod_legend": True, "show_note_controls": True,
    "ledger_show_sold": True, "ledger_show_totals": True,
    "craft_detail": "normal",
    "tier_green_min": None, "tier_purple_min": None, "tier_orange_min": None, "tier_red_min": None,
    "tier_green_colour": "#5aff82", "tier_purple_colour": "#d264ff",
    "tier_orange_colour": "#ff9628", "tier_red_colour": "#ff4646",
    "guide_alpha": 0.92, "guide_scale": 1.0, "guide_position": "centre",
    "guide_x": None, "guide_y": None, "guide_width": None, "guide_height": None,
    "build_class": "", "build_ascendancy": "", "build_weapon": "",
    "build_goal": "balanced", "build_level": 1,
    "build_skills": [], "build_passives": [], "build_updated": "",
    "feat_waystone_check": True, "feat_price_trends": True, "feat_currency_exchange": True,
    "feat_ledger_profit": True, "feat_gear_upgrade": True, "feat_stuck_diag": True,
    "feat_translated_items": True, "feat_show_english_orig": True,
    "feat_client_log": False, "feat_whisper_alerts": True, "feat_whisper_sound": True,
    "feat_whisper_ledger": True, "feat_map_tracker": True, "client_log_path": "",
    "feat_hotkey_strip": False, "strip_orientation": "horizontal", "strip_clickthrough": True,
    "strip_alpha": 0.85, "strip_x": None, "strip_y": 8, "strip_width": None, "strip_height": None,
    "strip_actions": ["price_copy", "craft", "skill_guide", "ledger", "currency_exchange", "help_overlay", "settings"],
    "equipped_gear": {},
    "exchange_alpha": 0.92, "tracker_alpha": 0.92,
    "hotkeys": {
        "price_copy": "f5", "price_only": "f11", "craft": "f3", "skill_guide": "f2",
        "currency_exchange": "ctrl+e", "stuck_diag": "ctrl+f2", "map_tracker": "ctrl+f7",
        "hotkey_strip": "ctrl+f9", "help_overlay": "ctrl+h",
        "trade": "f7", "ledger": "f6", "refresh": "f10", "undercut": "f9",
        "hide": "esc", "settings": "f4",
    },
}
SETTINGS = load_settings()
LEAGUE = str(SETTINGS.get("league") or "").strip()
UNDERCUT_PERCENT = float(SETTINGS.get("undercut_percent") or 10)
TRADE_MATCH_PERCENT = float(SETTINGS.get("trade_match_percent") or 85)
POESESSID = str(SETTINGS.get("poesessid") or "")
AUTO_HIDE_SECONDS = float(SETTINGS.get("auto_hide_seconds") or 14)
PRICE_NOTE_STYLE = str(SETTINGS.get("price_note_style") or "auto")
UNDERCUT_ON = [False]

HOTKEY_ACTIONS = [
    ("price_copy", "Price + copy note"),
    ("price_only", "Price only"),
    ("craft", "Crafting helper"),
    ("skill_guide", "Skill guide"),
    ("currency_exchange", "Currency exchange"),
    ("stuck_diag", "Why am I stuck?"),
    ("map_tracker", "Map run tracker"),
    ("hotkey_strip", "Toggle hotkey strip"),
    ("help_overlay", "Hotkey help (?)"),
    ("trade", "Live trade check"),
    ("ledger", "Shop ledger"),
    ("refresh", "Refresh prices"),
    ("undercut", "Undercut on/off"),
    ("hide", "Hide overlay"),
    ("settings", "Settings"),
]
DEFAULT_HOTKEYS = dict(SETTINGS_DEFAULTS["hotkeys"])
RESERVED_HOTKEYS = {"f1", "f8", "f12"}

LANGUAGES = [
    ("en", "English"), ("fr", "Français"), ("de", "Deutsch"), ("es", "Español"),
    ("pt-BR", "Português (Brasil)"), ("ru", "Русский"), ("ja", "日本語"), ("ko", "한국어"),
    ("th", "ไทย"), ("zh-Hans", "简体中文"), ("zh-Hant", "繁體中文"), ("tl", "Tagalog"),
    ("vi", "Tiếng Việt"), ("id", "Bahasa Indonesia"), ("ms", "Bahasa Melayu"), ("hi", "हिन्दी"),
]

TAB_KEYS = {
    "Look": ["popup_alpha", "ledger_alpha", "popup_font_scale", "menu_font_scale", "popup_gap_fraction", "language"],
    "Popup": ["hold_to_show", "tap_auto_hide", "tap_seconds", "auto_hide_seconds", "show_range_text", "show_craft_tip",
              "show_trade_hint", "show_mod_legend", "show_note_controls", "craft_detail",
              "ledger_show_sold", "ledger_show_totals"],
    "Hotkeys": ["hotkeys"],
    "Pricing": ["league", "undercut_percent", "trade_match_percent", "price_refresh_hours",
                "poesessid", "rare_caution", "price_note_style", "undercut_on"],
    "My Build": ["build_class", "build_ascendancy", "build_weapon", "build_goal",
                 "build_level", "build_skills", "build_passives", "build_updated", "equipped_gear"],
    "Tools": ["feat_waystone_check", "feat_price_trends", "feat_currency_exchange",
              "feat_ledger_profit", "feat_gear_upgrade", "feat_stuck_diag",
              "feat_translated_items", "feat_show_english_orig",
              "feat_hotkey_strip", "strip_orientation", "strip_clickthrough", "strip_actions",
              "feat_client_log", "feat_whisper_alerts", "feat_whisper_sound",
              "feat_whisper_ledger", "feat_map_tracker", "client_log_path"],
    "Tiers": ["tier_green_min", "tier_purple_min", "tier_orange_min", "tier_red_min",
              "tier_green_colour", "tier_purple_colour", "tier_orange_colour", "tier_red_colour"],
}
TAB_KEYS["About"] = []
TAB_KEYS["Layout"] = [
    key for panel, alpha in (("popup", "popup_alpha"), ("craft", "craft_alpha"), ("ledger", "ledger_alpha"))
    for key in (panel + "_scale", alpha, panel + "_position", panel + "_x", panel + "_y",
         panel + "_width", panel + "_height")
]


def hotkey_for(action):
    keys = SETTINGS.get("hotkeys") or {}
    if not isinstance(keys, dict):
        keys = {}
    return str(keys.get(action) or DEFAULT_HOTKEYS.get(action) or "").lower()


def hotkey_base(hotkey):
    hotkey = (hotkey or "").lower().replace(" ", "")
    return hotkey.split("+")[-1] if hotkey else ""


def normalize_hotkey(text):
    text = (text or "").strip().lower().replace(" ", "")
    text = text.replace("control", "ctrl").replace("escape", "esc")
    parts = [p for p in text.split("+") if p]
    mods = [p for p in parts if p in ("ctrl", "alt", "shift")]
    keys = [p for p in parts if p not in ("ctrl", "alt", "shift")]
    order = [m for m in ("ctrl", "alt", "shift") if m in mods]
    return "+".join(order + keys)


def hotkey_conflicts(hotkeys):
    """Return a list of plain-English conflict messages."""
    problems = []
    seen = {}
    for action, label in HOTKEY_ACTIONS:
        hk = normalize_hotkey(hotkeys.get(action, ""))
        if not hk:
            problems.append(f"{label}: no key set")
            continue
        if hk in seen:
            problems.append(f"{label} and {seen[hk]} both use {hk.upper()}")
        else:
            seen[hk] = label
        base = hotkey_base(hk)
        if hk == base and base in RESERVED_HOTKEYS:
            why = {"f1": "PoE 2 performance overlay", "f8": "PoE 2 screenshot", "f12": "Steam screenshot"}[base]
            problems.append(f"Warning: {label} uses {hk.upper()}, which is the {why}")
    return problems


def save_settings():
    """Persist current SETTINGS to shop_overlay_settings.json."""
    try:
        atomic_write_json(SETTINGS_FILE, SETTINGS)
    except Exception as e:
        print("[Settings] could not save:", e)


def apply_settings_globals():
    global LEAGUE, UNDERCUT_PERCENT, TRADE_MATCH_PERCENT, POESESSID, AUTO_HIDE_SECONDS, PRICE_NOTE_STYLE
    LEAGUE = str(SETTINGS.get("league") or "").strip()
    try:
        UNDERCUT_PERCENT = float(SETTINGS.get("undercut_percent") or 10)
    except (TypeError, ValueError):
        UNDERCUT_PERCENT = 10
    try:
        TRADE_MATCH_PERCENT = float(SETTINGS.get("trade_match_percent") or 85)
    except (TypeError, ValueError):
        TRADE_MATCH_PERCENT = 85
    POESESSID = str(SETTINGS.get("poesessid") or "")
    try:
        AUTO_HIDE_SECONDS = float(SETTINGS.get("auto_hide_seconds") or 14)
    except (TypeError, ValueError):
        AUTO_HIDE_SECONDS = 14
    PRICE_NOTE_STYLE = str(SETTINGS.get("price_note_style") or "auto")
    UNDERCUT_ON[0] = bool(SETTINGS.get("undercut_on"))
    lang = str(SETTINGS.get("language") or "en")
    set_language(lang)
    # Keep settings and the picker in sync when a saved language is unavailable.
    SETTINGS["language"] = CURRENT_LANG





# ============================== LANGUAGES ===================================
# English source text -> translations. Game item and currency names stay in English.
CURRENT_LANG = "en"

def tr(text, _depth=0):
    """Translate one user-facing string. English is returned unchanged.

    Besides exact matches, this handles lines joined by newlines, " | " or
    " • ", template strings with {0} placeholders, and a sentence that ends
    with a full stop that the table stores without it.
    """
    if text is None:
        return text
    if not isinstance(text, str) or CURRENT_LANG == "en" or not text or _depth > 6:
        return text
    table = TRANSLATIONS.get(CURRENT_LANG) or {}
    if text in table:
        return table[text]
    spaced = " " + text
    if spaced in table:
        return table[spaced].lstrip()
    stripped = text.strip()
    if stripped != text and stripped in table:
        lead = text[:len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()):]
        return lead + table[stripped] + trail
    if text.endswith(".") and text[:-1] in table:
        return table[text[:-1]] + "."
    if "\n" in text:
        parts = text.split("\n")
        done = [tr(part, _depth + 1) for part in parts]
        if done != parts:
            return "\n".join(done)
    for src, dst in _TEMPLATE_CACHE.get(CURRENT_LANG, []):
        m = src.fullmatch(text)
        if m:
            vals = [tr(g, _depth + 1) for g in m.groups()]
            try:
                out = dst.format(*vals)
            except Exception:
                continue
            if out != text:
                return out
    for sep in ("|", "•"):
        if sep in text:
            parts = text.split(sep)
            done = []
            changed = False
            for part in parts:
                core = part.strip()
                translated = tr(core, _depth + 1) if core else core
                if translated != core:
                    changed = True
                lead = part[:len(part) - len(part.lstrip())]
                trail = part[len(part.rstrip()):]
                done.append(lead + translated + trail)
            if changed:
                return sep.join(done)
    # Embedded stack phrases, which are stored as templates with a leading space.
    m = re.search(r" \(whole stack of (\d+)\)", text)
    if m:
        piece = m.group(0)
        translated = tr(piece, _depth + 1)
        if translated != piece:
            return tr(text.replace(piece, translated, 1), _depth + 1) if text.replace(piece, translated, 1) != text else translated
    m = re.fullmatch(r"stack of (\d+): (.+)", text)
    if m and "Stack of {0}: {1}" in table:
        return table["Stack of {0}: {1}"].format(m.group(1), tr(m.group(2), _depth + 1))

    # A known sentence followed by another known sentence.
    if ". " in text:
        # Prefer peeling a known trailing sentence, then translate the front.
        cut = text.rfind(". ")
        while cut != -1:
            head, tail = text[:cut + 1], text[cut + 2:]
            right = tr(tail, _depth + 1)
            left = tr(head, _depth + 1)
            if right != tail or left != head:
                return left + " " + right
            cut = text.rfind(". ", 0, cut)
    return text



def feedback_issue_url(version=None, language=None):
    """GitHub new-issue chooser, with version and language in the query string.

    Opening this URL does not send overlay data. The browser only loads the page.
    """
    version = APP_VERSION if version is None else version
    language = CURRENT_LANG if language is None else language
    query = urllib.parse.urlencode({"version": version, "language": language})
    return f"{REPO_URL.rstrip('/')}/issues/new/choose?{query}"


def open_feedback_page():
    webbrowser.open(feedback_issue_url())

def set_language(lang):
    global CURRENT_LANG
    CURRENT_LANG = lang if lang in dict(LANGUAGES) else "en"


_REVERSE_TR = None
_ENGLISH_KEYS = None


def _translation_indexes():
    global _REVERSE_TR, _ENGLISH_KEYS
    if _REVERSE_TR is not None:
        return
    rev = {}
    english = set()
    en_table = TRANSLATIONS.get("en") or {}
    english.update(en_table.keys())
    english.update(v for v in en_table.values() if isinstance(v, str))
    for lang, table in TRANSLATIONS.items():
        for src, dst in table.items():
            if isinstance(src, str):
                english.add(src)
            if lang == "en" or not isinstance(dst, str) or not dst or dst == src:
                continue
            rev.setdefault(dst, src)
            try:
                shaped = rtl_shape(dst, lang)
            except Exception:
                shaped = dst
            if shaped and shaped != dst:
                rev.setdefault(shaped, src)
    _REVERSE_TR = rev
    _ENGLISH_KEYS = english


def canonical_source(text):
    """Return the English source for text that may already be translated or RTL-shaped."""
    if not isinstance(text, str) or not text:
        return text
    _translation_indexes()
    if text in _ENGLISH_KEYS:
        return text
    hit = _REVERSE_TR.get(text)
    if hit:
        return hit
    stripped = text.strip()
    if stripped != text and stripped in _REVERSE_TR:
        lead = text[:len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()):]
        return lead + _REVERSE_TR[stripped] + trail
    return text


def _same_rendering(source, incoming):
    if not isinstance(source, str) or not isinstance(incoming, str):
        return False
    if incoming == source:
        return True
    try:
        rendered = tr(source)
    except Exception:
        rendered = source
    if incoming == rendered:
        return True
    try:
        if incoming == rtl_shape(rendered):
            return True
    except Exception:
        pass
    return False


def remember_source(widget, incoming):
    prev = getattr(widget, "_src_text", None)
    if isinstance(prev, str) and _same_rendering(prev, incoming):
        return prev
    canon = canonical_source(incoming)
    # If the previous source is English and the new text is a rendering of it, keep it.
    if isinstance(prev, str) and _same_rendering(prev, canon):
        return prev
    widget._src_text = canon
    return canon




_TEMPLATE_CACHE = {}


def _compile_templates():
    for lang, table in TRANSLATIONS.items():
        compiled = []
        for src, dst in table.items():
            if "{0}" not in src and "{1}" not in src:
                continue
            # Skip templates that are only placeholders, such as "{0}. {1}".
            literal = re.sub(r"\{\d+\}", "", src)
            if not literal.strip():
                continue
            if src.strip() in ("{0}. {1}", "{0}: {1}"):
                continue
            pattern = re.escape(src)
            pattern = re.sub(r"\\\{(\d+)\\\}", r"(.*?)", pattern)
            try:
                compiled.append((re.compile(pattern, re.S), dst))
            except re.error:
                pass
        compiled.sort(key=lambda x: -len(x[0].pattern))
        _TEMPLATE_CACHE[lang] = compiled


# Fonts that can draw scripts Fontin does not contain.
_FONT_FALLBACKS = {
    "ru": ["Segoe UI", "Arial", "Noto Sans", "DejaVu Sans"],
    "vi": ["Segoe UI", "Arial", "Noto Sans", "DejaVu Sans"],
    "ja": ["Yu Gothic UI", "Yu Gothic", "Meiryo", "Noto Sans CJK JP", "Noto Sans CJK SC"],
    "ko": ["Malgun Gothic", "Noto Sans CJK KR", "Noto Sans CJK SC"],
    "zh-Hans": ["Microsoft YaHei", "Noto Sans CJK SC"],
    "zh-Hant": ["Microsoft JhengHei", "Noto Sans CJK TC", "Noto Sans CJK SC"],
    "th": ["Leelawadee UI", "Tahoma", "Sarabun", "Bai Jamjuree", "Noto Sans Thai"],
    "hi": ["Nirmala UI", "Mangal", "Noto Sans Devanagari"],
}


def language_font(base, root=None, available=None):
    meta = LANGUAGE_BY_CODE.get(CURRENT_LANG)
    script = (meta.get("script") if meta else "latin") or "latin"
    if script == "latin":
        return base
    names = script_fonts_for(CURRENT_LANG)
    if available is None:
        try:
            import tkinter.font as tkfont
            available = {f.lower(): f for f in tkfont.families(root)}
        except Exception:
            return base
    for name in names:
        if name.lower() in available:
            return available[name.lower()]
    return base


def _widget_panel_scale(w):
    try:
        top = w.winfo_toplevel()
        return float(getattr(top, "_layout_scale", 1.0))
    except Exception:
        return 1.0



def _font_scope(widget):
    # popup = price/crafting tooltip panels; menu = settings, guides, ledger, strip, help.
    try:
        top = widget.winfo_toplevel()
        if widget.winfo_class() == "Menu":
            parent = widget.nametowidget(widget.winfo_parent())
            top = parent.winfo_toplevel()
    except Exception:
        return "menu"
    scope = getattr(top, "_font_scope", None)
    if scope in ("popup", "menu"):
        return scope
    panel = getattr(top, "_layout_panel", None)
    if panel in ("popup", "craft"):
        return "popup"
    if panel:
        return "menu"
    if getattr(top, "_overlay_context", False):
        return "popup"
    try:
        if top.winfo_class() == "Tk":
            return "popup"
    except Exception:
        pass
    return "menu"


def _text_scale(scope):
    key = "popup_font_scale" if scope == "popup" else "menu_font_scale"
    try:
        return float(SETTINGS.get(key, SETTINGS.get("font_scale", 1.0)) or 1.0)
    except (TypeError, ValueError):
        return 1.0


STANDARD_BODY_SIZE = 10  # halfway between the old small menu body (9) and popup body (11)


def _requested_font_size(base, fallback):
    """Point size written on the widget, not the substituted font's metrics."""
    try:
        if isinstance(base, (tuple, list)) and len(base) >= 2:
            return int(float(base[1]))
        text = str(base).strip()
        if text.startswith("{"):
            end = text.find("}")
            tail = text[end + 1:].strip() if end != -1 else ""
            if tail:
                return int(float(tail.split()[0]))
        parts = text.split()
        for tok in reversed(parts):
            raw = tok.strip("{}")
            if raw.lstrip("-").replace(".", "", 1).isdigit():
                return int(float(raw))
    except Exception:
        pass
    return fallback


def _normalised_font_size(family, size, scope):
    """One shared body size at 1.00 for menus and popups; headings stay proportional."""
    try:
        size = int(size)
    except (TypeError, ValueError):
        return size
    sign = -1 if size < 0 else 1
    size = abs(size)
    fam = (family or "").lower()
    heading = "smallcaps" in fam or size >= 12
    if heading:
        old_body = 9 if scope == "menu" else 11
        size = max(STANDARD_BODY_SIZE + 1, int(round(size * STANDARD_BODY_SIZE / float(old_body))))
    else:
        size = STANDARD_BODY_SIZE
    return sign * size


def _apply_ttk_fonts(widget, family, size):
    try:
        import tkinter.ttk as ttk
        style = ttk.Style(widget)
        style.configure("TCombobox", font=(family, size))
        widget.option_add("*TCombobox*Listbox.font", (family, size))
        widget.option_add("*Listbox.font", (family, size))
    except Exception:
        pass


def apply_fonts(widget):
    """Apply font scale and a script-capable fallback font to a window."""
    if widget is None:
        return
    scale = None  # chosen per widget from popup or menu text size
    stack = [widget]
    font_cache = {}
    available = None
    while stack:
        w = stack.pop()
        try:
            stack.extend(w.winfo_children())
        except Exception:
            pass
        try:
            if "font" not in w.keys():
                continue
            if getattr(w, "_layout_skip", False):
                continue
            if not hasattr(w, "_base_font"):
                w._base_font = w.cget("font")
            base = w._base_font
            import tkinter.font as tkfont
            key = str(base)
            if key not in font_cache:
                if available is None:
                    available = {name.lower(): name for name in tkfont.families(w)}
                metrics = tkfont.Font(root=w, font=base).actual()
                actual_family, actual_size = metrics["family"], metrics["size"]
                actual_size = _requested_font_size(base, actual_size)
                font_cache[key] = (language_font(actual_family, w, available), actual_size)
            family, size = font_cache[key]
            scope = _font_scope(w)
            size = _normalised_font_size(family, size, scope)
            scale = _text_scale(scope)
            new_size = int(round(size * scale * _widget_panel_scale(w))) if size else size
            if new_size == 0:
                new_size = size
            w.configure(font=(family, abs(new_size)) if new_size else family)
            if w.winfo_class() in ("TCombobox", "Listbox"):
                _apply_ttk_fonts(w, family, abs(new_size) if new_size else 11)
            if is_rtl(CURRENT_LANG):
                if "justify" in w.keys() and w.cget("justify") == "left":
                    if not hasattr(w, "_orig_justify"):
                        w._orig_justify = "left"
                    w.configure(justify="right")
                if "anchor" in w.keys() and w.cget("anchor") == "w":
                    if not hasattr(w, "_orig_anchor"):
                        w._orig_anchor = "w"
                    w.configure(anchor="e")
                if "text" in w.keys() and not getattr(w, "_rtl_shaped", False):
                    txt = str(w.cget("text") or "")
                    if txt and any("\u0590" <= ch <= "\u06ff" or "\u0750" <= ch <= "\u077f" for ch in txt):
                        shaped = rtl_shape(txt, CURRENT_LANG)
                        if shaped != txt:
                            w._i18n_lock = True
                            try:
                                w.configure(text=shaped)
                            finally:
                                w._i18n_lock = False
                            w._rtl_shaped = True
            else:
                if hasattr(w, "_orig_justify") and "justify" in w.keys():
                    try:
                        w.configure(justify=w._orig_justify)
                    except Exception:
                        pass
                if hasattr(w, "_orig_anchor") and "anchor" in w.keys():
                    try:
                        w.configure(anchor=w._orig_anchor)
                    except Exception:
                        pass
                try:
                    w._rtl_shaped = False
                except Exception:
                    pass
        except Exception:
            pass



LANG_DIR = os.path.join(HERE, "lang")
RTL_LANGS = {"ar", "he", "fa"}

_SCRIPT_FONTS = {
    "latin":     ["Fontin", "Segoe UI", "DejaVu Sans"],
    "indic":     ["Nirmala UI", "Noto Sans Devanagari", "Noto Sans Malayalam", "DejaVu Sans"],
    "thai":      ["Leelawadee UI", "Tahoma", "Noto Sans Thai", "DejaVu Sans"],
    "lao":       ["Leelawadee UI", "Noto Sans Lao", "DejaVu Sans"],
    "khmer":     ["Leelawadee UI", "Noto Sans Khmer", "DejaVu Sans"],
    "myanmar":   ["Myanmar Text", "Noto Sans Myanmar", "DejaVu Sans"],
    "ethiopic":  ["Ebrima", "Noto Serif Ethiopic", "Segoe UI Historic", "DejaVu Sans"],
    "cyrillic":  ["Segoe UI", "DejaVu Sans"],
    "greek":     ["Segoe UI", "DejaVu Sans"],
    "georgian":  ["Segoe UI", "Noto Sans Georgian", "Segoe UI Historic", "DejaVu Sans"],
    "armenian":  ["Segoe UI", "Noto Sans Armenian", "Segoe UI Historic", "DejaVu Sans"],
    "arabic":    ["Segoe UI", "Noto Sans Arabic", "Segoe UI Historic", "DejaVu Sans"],
    "hebrew":    ["Segoe UI", "IBM Plex Sans Hebrew", "Segoe UI Historic", "DejaVu Sans"],
    "mongolian": ["Mongolian Baiti", "Segoe UI", "DejaVu Sans"],
    "cjk_sc":    ["Microsoft YaHei UI", "Microsoft YaHei", "Noto Sans CJK SC"],
    "cjk_tc":    ["Microsoft JhengHei UI", "Microsoft JhengHei", "Noto Sans CJK TC"],
    "japanese":  ["Yu Gothic UI", "Yu Gothic", "Meiryo", "Noto Sans CJK JP"],
    "korean":    ["Malgun Gothic", "Noto Sans CJK KR"],
}

def _load_external_translations():
    meta_list = []
    trans = {}
    idx_path = os.path.join(LANG_DIR, "index.json")
    if os.path.exists(idx_path):
        try:
            idx = json.load(open(idx_path, encoding="utf-8"))
            meta_list = idx.get("languages") or []
        except Exception as e:
            print("[i18n] could not read lang/index.json:", e)
    available = []
    for entry in meta_list:
        code = entry["code"]
        if code == "en":
            available.append(entry)
            continue
        p = os.path.join(LANG_DIR, f"{code}.json")
        if os.path.exists(p):
            try:
                with open(p, encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    raise ValueError("translation file must contain a JSON object")
                trans[code] = data
                available.append(entry)
            except Exception as e:
                print(f"[i18n] could not load {code}.json:", e)
    if meta_list and not any(entry["code"] == "en" for entry in available):
        available.insert(0, {"code": "en", "native": "English", "english": "English",
                             "region": "Europe & Americas", "rtl": False, "script": "latin"})
    return available, trans

LANGUAGE_META, TRANSLATIONS = _load_external_translations()
LANGUAGE_BY_CODE = {m["code"]: m for m in LANGUAGE_META}
if LANGUAGE_META:
    LANGUAGES = [(m["code"], m["native"]) for m in LANGUAGE_META]
    RTL_LANGS = {m["code"] for m in LANGUAGE_META if m.get("rtl")}

try:
    import arabic_reshaper as _arabic_reshaper
    from bidi.algorithm import get_display as _bidi_get_display
except Exception:
    _arabic_reshaper = None
    _bidi_get_display = None

def is_rtl(lang=None):
    code = CURRENT_LANG if lang is None else lang
    return code in RTL_LANGS

def rtl_shape(text, lang=None):
    """Shape Arabic/Persian glyphs and apply Unicode BiDi visual order for Tk."""
    if not text or not is_rtl(lang):
        return text
    if "{" in text and "}" in text:
        return text
    out = text
    try:
        if _arabic_reshaper is not None and (lang or CURRENT_LANG) in ("ar", "fa"):
            out = _arabic_reshaper.reshape(out)
        if _bidi_get_display is not None:
            out = _bidi_get_display(out)
    except Exception:
        return text
    return out

def script_fonts_for(lang=None):
    code = CURRENT_LANG if lang is None else lang
    meta = LANGUAGE_BY_CODE.get(code)
    script = (meta.get("script") if meta else "latin") or "latin"
    return _SCRIPT_FONTS.get(script, _SCRIPT_FONTS["latin"])




_compile_templates()
apply_settings_globals()

# ============================== PRICE DATA ==================================
UA = f"WraeclastCompanion/{APP_VERSION} (desktop price & skill guide overlay)"
H = {"User-Agent": UA, "Accept": "application/json"}
SCOUT = "https://api.poe2scout.com/poe2"
NINJA = "https://poe.ninja/poe2/api/economy"
TRADE = "https://www.pathofexile.com/api/trade2"

# Everything is stored internally in EXALTED ORBS. Fallbacks only used if the
# snapshot has no price for that currency.
FALLBACK_EX = {
    "exalted orb": 1.0, "divine orb": 300.0, "chaos orb": 20.0, "regal orb": 1.0,
    "orb of augmentation": 0.25, "orb of annulment": 150.0, "mirror of kalandra": 1000000.0,
}

# Currencies that can be used as a price, cheapest first is decided at runtime.
# (snapshot name, display name, plural display, trade/note tag)
DENOMS = [
    ("orb of augmentation", "Orb of Augmentation", "Orbs of Augmentation", "aug"),
    ("exalted orb", "Exalted Orb", "Exalted Orbs", "exalted"),
    ("regal orb", "Regal Orb", "Regal Orbs", "regal"),
    ("chaos orb", "Chaos Orb", "Chaos Orbs", "chaos"),
    ("orb of annulment", "Orb of Annulment", "Orbs of Annulment", "annul"),
    ("divine orb", "Divine Orb", "Divine Orbs", "divine"),
    ("mirror of kalandra", "Mirror of Kalandra", "Mirrors of Kalandra", "mirror"),
]
# Trade listing currency ids -> snapshot item names (for the F7 live check)
TRADE_CUR = {
    "exalted": "exalted orb", "divine": "divine orb", "chaos": "chaos orb", "regal": "regal orb",
    "aug": "orb of augmentation", "alch": "orb of alchemy", "annul": "orb of annulment",
    "transmute": "orb of transmutation", "vaal": "vaal orb", "chance": "orb of chance",
    "mirror": "mirror of kalandra", "gcp": "gemcutter's prism", "artificers": "artificer's orb",
    "exalted-orb": "exalted orb", "divine-orb": "divine orb", "chaos-orb": "chaos orb",
}


class PriceDB:
    """Daily price snapshot cache backed by poe.ninja and poe2scout."""
    def __init__(self):
        self.prices = {}        # lower name -> average price in exalted
        self.display = {}       # lower name -> proper name
        self.league = LEAGUE or "Unknown"
        self.ts = 0.0
        self.source = ""
        self.meta = {}          # key -> {"trend": weekly % change, "listings": n}
        self.lock = threading.Lock()
        self.loading = False
        self.status = "Loading prices..."

    # ---- helpers ----
    def get(self, name):
        if not name:
            return None
        return self.prices.get(name.lower().strip())

    def cur(self, name):
        v = self.prices.get(name)
        if v and v > 0:
            return v
        return FALLBACK_EX.get(name, 1.0)

    def div_rate(self):
        return max(1.0, self.cur("divine orb"))

    def age_text(self):
        if not self.ts:
            return "no snapshot yet"
        mins = (time.time() - self.ts) / 60.0
        if mins < 60:
            return f"{int(mins)} min old"
        return f"{mins / 60.0:.1f} h old"

    def lookup(self, it):
        """Find a snapshot price for an item.
        Returns (price_ex, matched_name, info) where info has keys:
        key, fuzzy (bool), trend, listings.  (None, None, {}) if not found."""
        names = []
        for n in (it.get("name"), it.get("base")):
            if n:
                n = n.strip()
                names.append(n)
                if n.lower().startswith("superior "):
                    names.append(n[9:])
        extra = []
        for n in names:
            m = re.match(r"^(.*?)\s*\(Level (\d+)\)$", n)
            if m:
                extra.append(f"Uncut Skill Gem (Level {m.group(2)})")
        names += extra

        def info(key, fuzzy=False):
            d = dict(self.meta.get(key, {}))
            d["key"] = key
            d["fuzzy"] = fuzzy
            return d

        # uniques: prefer the same base type (Runemastered bases differ) and corrupted state
        if it.get("rarity") == "Unique" and it.get("name"):
            nm = it["name"].lower().strip()
            base = (it.get("base") or "").lower().strip()
            corr = "c" if it.get("corrupted") else "n"
            for key in (f"{nm}|{base}|{corr}", f"{nm}|{base}", f"{nm}|{corr}", nm):
                if key in self.prices:
                    return self.prices[key], it["name"], info(key)
        for n in names:
            v = self.prices.get(n.lower())
            if v is not None:
                return v, n, info(n.lower())
        # tablets: poe.ninja lists them per rarity ("Abyss Tablet" rare/normal)
        if it.get("rarity") in ("Normal", "Magic", "Rare"):
            for n in names:
                key = f"{n.lower()}|{it['rarity'].lower()}"
                if key in self.prices:
                    return self.prices[key], n, info(key)
        # fuzzy match (typos / small naming differences), only for non-rares
        if it.get("rarity") not in ("Rare", "Magic"):
            keys = [k for k in self.prices if "|" not in k]
            for n in names:
                m = difflib.get_close_matches(n.lower(), keys, n=1, cutoff=0.88)
                if m:
                    return self.prices[m[0]], self.display.get(m[0], m[0]), info(m[0], fuzzy=True)
        return None, None, {}

    # ---- cache ----
    def load_cache(self):
        try:
            with open(CACHE, encoding="utf-8") as f:
                d = json.load(f)
            if d.get("version") == CACHE_VERSION and len(d.get("prices", {})) > 100:
                with self.lock:
                    self.prices = d["prices"]
                    self.display = d.get("display", {})
                    self.league = d.get("league", self.league)
                    self.ts = d.get("ts", 0)
                    self.source = d.get("source", "cache")
                    self.meta = d.get("meta", {})
                return True
        except Exception:
            pass
        return False

    def save_cache(self):
        try:
            atomic_write_json(CACHE, {"version": CACHE_VERSION, "ts": self.ts, "league": self.league,
                                      "source": self.source, "prices": self.prices,
                                      "display": self.display, "meta": self.meta})
        except Exception:
            pass

    def ensure_loaded(self, force=False):
        if self.loading:
            return
        self.loading = True
        try:
            have = self.load_cache() if not self.prices else True
            fresh = have and (time.time() - self.ts) < max(1.0, float(SETTINGS.get("price_refresh_hours") or 24)) * 3600 and len(self.prices) > 100
            if LEAGUE and have and self.league != LEAGUE:
                fresh = False
            saved_rates = self.meta.get("__tier_rates__") if isinstance(self.meta, dict) else None
            valid_rates = isinstance(saved_rates, dict)
            if valid_rates:
                for name in ("divine orb", "chaos orb", "orb of augmentation"):
                    try:
                        v = float(saved_rates.get(name, 0))
                        if not (0 < v < float("inf")):
                            valid_rates = False
                    except (TypeError, ValueError):
                        valid_rates = False
            else:
                if not isinstance(self.meta, dict):
                    self.meta = {}
                elif "__tier_rates__" in self.meta:
                    self.meta["__tier_rates__"] = {}
            if have and not valid_rates:
                fresh = False       # upgrade an older or incomplete snapshot
            if force or not fresh:
                self.refresh()
            else:
                self.status = "Prices loaded from today's snapshot"
                pf.record_price_snapshot(self.prices)
        finally:
            self.loading = False

    # ---- network ----
    def refresh(self):
        self.status = "Downloading daily prices..."
        print("[Prices] Downloading daily snapshot...")
        prices, display, meta = {}, {}, {}
        league = LEAGUE
        source = ""
        try:
            league, n = self._from_scout(league, prices, display, meta)
            if n > 100:
                source = "poe2scout"
        except Exception as e:
            print("[Prices] poe2scout failed:", e)
        try:
            n2 = self._from_ninja(league, prices, display, meta, fill_only=bool(source))
            if n2:
                source = (source + " + poe.ninja") if source else "poe.ninja"
        except Exception as e:
            print("[Prices] poe.ninja failed:", e)

        if len(prices) > 100:
            meta.setdefault("__tier_rates__", {})
            with self.lock:
                self.prices = prices
                self.display = display
                self.league = league or self.league
                self.ts = time.time()
                self.source = source
                self.meta = meta
            self.save_cache()
            self.status = "Snapshot updated"
        else:
            self.status = "Could not download prices - using last snapshot" if self.prices else "Could not download prices (check internet)"
        print(f"[Prices] {len(self.prices)} items | league: {self.league} | source: {self.source or 'none'} | {self.status}")

    def _get_json(self, url, timeout=15):
        r = requests.get(url, headers=H, timeout=timeout)
        if r.status_code != 200:
            return None
        return r.json()

    @staticmethod
    def _avg(item):
        """Daily average: mean of the recent daily price logs (up to 7 days)."""
        logs = [p.get("Price") for p in (item.get("PriceLogs") or []) if p and p.get("Price")]
        logs = [float(x) for x in logs if float(x) > 0]
        if logs:
            return sum(logs) / len(logs)
        cp = item.get("CurrentPrice")
        return float(cp) if cp else None

    def _from_scout(self, league, prices, display, meta):
        leagues = self._get_json(f"{SCOUT}/Leagues") or []
        if not league:
            cur = [l for l in leagues if l.get("IsCurrent") and not str(l.get("Value", "")).startswith("HC ")]
            if cur:
                league = cur[0]["Value"]
            elif leagues:
                league = leagues[0]["Value"]
            else:
                league = "Standard"
        lg = urllib.parse.quote(league)
        cats = self._get_json(f"{SCOUT}/Leagues/{lg}/Items/Categories") or {}
        count = 0
        groups = [("Currencies", "CurrencyCategories"), ("Uniques", "UniqueCategories")]
        for kind, key in groups:
            for c in cats.get(key, []):
                page, pages = 1, 1
                while page <= pages and page < 20:
                    url = (f"{SCOUT}/Leagues/{lg}/{kind}/ByCategory?category={urllib.parse.quote(c['ApiId'])}"
                           f"&perPage=250&page={page}")
                    d = self._get_json(url)
                    if not d:
                        break
                    pages = int(d.get("Pages") or 1)
                    for it in d.get("Items", []):
                        val = self._avg(it)
                        if not val:
                            continue
                        if kind == "Uniques":
                            nm = it.get("Name") or it.get("Text")
                        else:
                            nm = it.get("Text")
                        if not nm or nm.upper() == "INCOMPLETE":
                            continue
                        k = nm.lower().strip()
                        if k not in prices:
                            prices[k] = val
                            display[k] = nm
                            count += 1
                            logs = [p.get("Price") for p in (it.get("PriceLogs") or []) if p and p.get("Price")]
                            if len(logs) >= 2 and logs[-1]:
                                meta[k] = {"trend": round((logs[0] - logs[-1]) / logs[-1] * 100.0, 1)}
                            if it.get("CurrentQuantity"):
                                meta.setdefault(k, {})["listings"] = it.get("CurrentQuantity")
                            if kind == "Currencies" and k in ("orb of augmentation", "chaos orb", "divine orb", "vaal orb"):
                                try:
                                    current = float(it.get("CurrentPrice") or 0)
                                    if current > 0:
                                        meta.setdefault("__tier_rates__", {})[k] = current
                                except (TypeError, ValueError):
                                    pass
                        if kind == "Uniques" and it.get("Name"):
                            base = ((it.get("ItemMetadata") or {}).get("base_type") or it.get("Type") or "")
                            if base:
                                kb = f"{it['Name'].lower().strip()}|{base.lower().strip()}"
                                if kb not in prices:
                                    prices[kb] = val
                                    display[kb] = it["Name"]
                    page += 1
        # make sure exalted is exactly 1
        prices["exalted orb"] = 1.0
        display.setdefault("exalted orb", "Exalted Orb")
        return league, count

    def _from_ninja(self, league, prices, display, meta, fill_only):
        if not league:
            lgs = self._get_json(f"{NINJA}/leagues") or []
            pick = [l for l in lgs if not str(l.get("id", "")).startswith("HC ")
                    and l.get("id") not in ("Standard", "Hardcore")
                    and "Early Access" not in str(l.get("id", ""))]
            league = (pick[0]["id"] if pick else (lgs[0]["id"] if lgs else "Standard"))
        lg = urllib.parse.quote(league)
        added = 0

        def put(name, val, key=None, trend=None, listings=None):
            nonlocal added
            if not name or val is None or val <= 0:
                return
            k = (key or name).lower().strip()
            if k in prices:
                if trend is not None and "trend" not in meta.get(k, {}):
                    meta.setdefault(k, {})["trend"] = trend
                return
            prices[k] = val
            display.setdefault(k, name)
            m = {}
            if trend is not None:
                m["trend"] = trend
            if listings is not None:
                m["listings"] = listings
            if m:
                meta.setdefault(k, {}).update(m)
            added += 1

        ex_types = ["Currency", "Fragments", "Runes", "SoulCores", "Essences", "Ritual", "Expedition",
                    "Delirium", "Breach", "Abyss", "UncutGems", "LineageSupportGems", "Verisium",
                    "Idols", "Forgemarks"]
        for t in ex_types:
            d = self._get_json(f"{NINJA}/exchange/current/overview?league={lg}&type={t}")
            if not d:
                continue
            core = d.get("core", {})
            primary = core.get("primary", "exalted")
            rates = core.get("rates", {}) or {}
            if primary == "exalted":
                to_ex = 1.0
            elif "exalted" in rates:
                to_ex = float(rates["exalted"])          # exalted per 1 primary
            elif primary == "divine":
                to_ex = self.cur("divine orb")
            else:
                continue
            names = {}
            for i in (core.get("items", []) or []) + (d.get("items", []) or []):
                if "id" in i:
                    names[i["id"]] = i.get("name", i["id"])
            for ln in d.get("lines", []):
                v = ln.get("primaryValue")
                if v is None:
                    continue
                live_name = names.get(ln.get("id"))
                if t == "Currency" and live_name in ("Orb of Augmentation", "Chaos Orb", "Divine Orb", "Vaal Orb"):
                    try:
                        current = float(v) * to_ex
                        # Use the same current poe.ninja rates as the generated loot filter.
                        if current > 0:
                            meta.setdefault("__tier_rates__", {})[live_name.lower()] = current
                    except (TypeError, ValueError):
                        pass
                tr = (ln.get("sparkline") or {}).get("totalChange")
                put(names.get(ln.get("id")), float(v) * to_ex, trend=tr)

        item_types = ["UniqueWeapons", "UniqueArmours", "UniqueAccessories", "UniqueFlasks", "UniqueCharms",
                      "UniqueJewels", "UniqueSanctumRelics", "UniqueTablets", "PrecursorTablets"]
        div_ex = self.cur("divine orb")
        for t in item_types:
            d = self._get_json(f"{NINJA}/stash/current/item/overview?league={lg}&type={t}")
            if not d:
                continue
            for ln in d.get("lines", []):
                v = ln.get("primaryValue")
                if v is None:
                    continue
                v = float(v) * div_ex   # poe.ninja stash overviews are priced in Divine Orbs
                tr = (ln.get("sparkLine") or {}).get("totalChange")
                lc = ln.get("listingCount")
                if t == "PrecursorTablets":
                    nm = ln.get("name")
                    var = (ln.get("variant") or "").lower()
                    if nm and var:
                        k = f"{nm.lower()}|{var}"
                        if k not in prices:
                            prices[k] = v
                            display[k] = nm
                            added += 1
                            if tr is not None:
                                meta.setdefault(k, {})["trend"] = tr
                else:
                    nm = ln.get("name")
                    if not nm:
                        continue
                    base = (ln.get("baseType") or "").lower().strip()
                    corr = "c" if ln.get("corrupted") else "n"
                    nl = nm.lower().strip()
                    # plain name: keep the listing with most listings (the common version)
                    k = nl
                    if k not in prices or (lc or 0) > (meta.get(k, {}).get("listings") or 0):
                        if k not in prices or not fill_only:
                            prices[k] = v
                            display.setdefault(k, nm)
                            meta.setdefault(k, {}).update({"listings": lc or 0, **({"trend": tr} if tr is not None else {})})
                            added += 1
                    if base:
                        put(nm, v, key=f"{nl}|{base}", trend=tr, listings=lc)
                        put(nm, v, key=f"{nl}|{base}|{corr}", trend=tr, listings=lc)
                    put(nm, v, key=f"{nl}|{corr}", trend=tr, listings=lc)
        prices["exalted orb"] = 1.0
        return added


DB = PriceDB()


# =========================== PRICE FORMATTING ===============================
# Price formatting. Daily prices themselves are loaded by PriceDB above.
def _nice(n):
    if n >= 100:
        return f"{int(round(n))}"
    if n >= 10:
        return f"{int(round(n))}"
    if n >= 1:
        r = round(n * 2) / 2.0
        return f"{r:g}"
    r = round(n, 1)
    return f"{r:g}"


def natural_price(ex):
    """Pick the currency that fits this value best. Returns dict."""
    ex = max(0.0, float(ex))
    options = []
    for key, disp, plural, tag in DENOMS:
        options.append((DB.cur(key), key, disp, plural, tag))
    options.sort(key=lambda o: o[0])
    ex_price = DB.cur("exalted orb")
    # Regal Orbs are often worth about the same as Exalted Orbs; players quote
    # exalts, so drop Regal from the choices when they are close in value.
    regal = DB.cur("regal orb")
    if 0.5 * ex_price <= regal <= 2.0 * ex_price:
        options = [o for o in options if o[1] != "regal orb"]
    chosen = options[0]
    for o in options:
        if ex >= o[0] * 0.9:
            chosen = o
    # just under 1 Exalted: still say Exalted rather than several Augments
    if chosen[1] == "orb of augmentation" and ex >= 0.7 * ex_price:
        chosen = [o for o in options if o[1] == "exalted orb"][0]
    val, key, disp, plural, tag = chosen
    amount = ex / val if val > 0 else ex
    if amount < 0.1 and key == "orb of augmentation":
        txt = "< 0.1 Orb of Augmentation"
        amt_note = 0.1
    else:
        amt_note = float(_nice(amount))
        name = plural if amt_note >= 2 else disp
        txt = f"~{_nice(amount)} {name}"
    return {"text": txt, "amount": amt_note, "tag": tag, "key": key, "disp": disp}


def equivalents(ex, skip_key):
    parts = []
    dv = DB.div_rate()
    if skip_key != "divine orb" and ex >= dv * 0.5:
        parts.append(f"{_nice(ex / dv)} Div")
    if skip_key != "exalted orb" and ex < dv * 0.5:
        parts.append(f"{_nice(ex)} Ex")
    if skip_key != "chaos orb":
        c = DB.cur("chaos orb")
        if c * 0.9 <= ex < dv * 0.9:
            parts.append(f"{_nice(ex / c)} Chaos")
    return " / ".join(parts)


def note_text(p, style="~price"):
    return f"{style} {_nice(p['amount'])} {p['tag']}"


# ============================== ITEM PARSING ================================
PROP_PREFIXES = (
    "quality", "physical damage", "elemental damage", "fire damage", "cold damage", "lightning damage",
    "chaos damage", "critical hit chance", "attacks per second", "reload time", "weapon range",
    "spirit", "armour", "evasion rating", "energy shield", "ward", "block chance", "chance to block",
    "requires", "level", "sockets", "stack size", "item level", "waystone tier", "map tier",
    "waystone drop chance", "revives available", "limited to", "radius", "duration", "charges",
    "mana cost", "cooldown", "attack time", "charm slots", "grants skill", "talisman tier",
    "recover", "lasts", "consumes", "currently has", "experience", "monster", "pack size",
    "item rarity", "item quantity", "magic monsters", "rare monsters", "waystone", "sanctum",
)
FLAG_LINES = {
    "corrupted", "mirrored", "unidentified", "sanctified", "twice corrupted", "split", "desecrated",
    "fractured item", "foil", "vestigial", "unmodifiable", "double corrupted",
}


def _clean_mod(line):
    s = line.strip()
    s = re.sub(r"\s*\((?:implicit|rune|enchant|fractured|desecrated|crafted|added rune|mutated|augment)\)\s*$", "", s, flags=re.I)
    s = re.sub(r"\s*[—-]\s*Unscalable Value\s*$", "", s)
    # advanced item descriptions show ranges: 21(20-24)%  ->  21%
    s = re.sub(r"(\d+(?:\.\d+)?)\(\d+(?:\.\d+)?-\d+(?:\.\d+)?\)", r"\1", s)
    return s.strip()


def parse(txt):
    """Parse a Path of Exile 2 Ctrl+C / Ctrl+Alt+C clipboard block into a dict."""
    if not txt or "Rarity:" not in txt:
        return {}
    txt = txt.replace("\r\n", "\n").replace("\r", "\n")
    secs = [s.strip() for s in txt.strip().split("--------") if s.strip()]
    hdr = [l.strip() for l in secs[0].splitlines() if l.strip()]
    it = {"rarity": "", "name": "", "base": "", "cls": "", "tier": None, "mods": [], "implicits": [],
          "pdps": 0.0, "edps": 0.0, "cdps": 0.0, "es": 0.0, "ev": 0.0, "arm": 0.0, "spirit": 0.0,
          "aps": 1.0, "crit": 0.0, "ilvl": 0, "stack": 1, "quality": 0, "corrupted": False,
          "unidentified": False, "note": "", "sockets": 0}
    for l in hdr:
        if l.startswith("Item Class:"):
            it["cls"] = l.split(":", 1)[1].strip()
        elif l.startswith("Rarity:"):
            it["rarity"] = l.split(":", 1)[1].strip()
    ri = next((i for i, l in enumerate(hdr) if l.startswith("Rarity:")), -1)
    nms = hdr[ri + 1:] if ri != -1 else []
    it["name"] = nms[0] if nms else ""
    it["base"] = nms[1] if len(nms) >= 2 else (nms[0] if nms else "")
    if it["rarity"] == "Normal" and not nms:
        pass

    aps, pd, ed, cd = 1.0, 0.0, 0.0, 0.0
    for s in secs[1:]:
        lines = [l.strip() for l in s.splitlines() if l.strip()]
        if not lines:
            continue
        first = lines[0].lower()
        if first.startswith("requirements"):
            continue
        if first.startswith(("grants skill", "enchantments", "bonded")) and len(lines) > 1 and ":" in lines[0] and not lines[0].startswith("Grants Skill:"):
            pass
        for l in lines:
            low = l.lower()
            if l.startswith("{") and l.endswith("}"):
                continue  # advanced mod description header
            if low in FLAG_LINES:
                if low == "corrupted":
                    it["corrupted"] = True
                if low == "unidentified":
                    it["unidentified"] = True
                if low == "mirrored":
                    it["mirrored"] = True
                if low == "sanctified":
                    it["sanctified"] = True
                if low == "fractured item":
                    it["fractured"] = True
                if low == "desecrated":
                    it["desecrated"] = True
                continue
            if low.startswith("note:"):
                it["note"] = l.split(":", 1)[1].strip()
                continue
            if low.startswith(("requires", "level:", "str:", "dex:", "int:")) and ":" in l:
                continue
            m = re.match(r"^([A-Za-z' ]+?)(?:\s*\([^)]*\))?\s*:\s*(.*)$", l)
            if m and not re.search(r"modifier", low):
                key = m.group(1).strip().lower()
                val = m.group(2)
                ns = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", val)]
                if key in ("waystone tier", "map tier") and ns:
                    it["tier"] = int(ns[0]); continue
                if key == "attacks per second" and ns:
                    aps = ns[0]; continue
                if key == "critical hit chance" and ns:
                    it["crit"] = ns[0]; continue
                if key == "physical damage" and len(ns) >= 2:
                    pd = (ns[0] + ns[1]) / 2.0; continue
                if key == "elemental damage":
                    ed = sum((ns[i] + ns[i + 1]) / 2.0 for i in range(0, len(ns) - 1, 2)); continue
                if key == "chaos damage" and len(ns) >= 2:
                    cd = (ns[0] + ns[1]) / 2.0; continue
                if key == "energy shield" and ns:
                    it["es"] = ns[0]; continue
                if key == "evasion rating" and ns:
                    it["ev"] = ns[0]; continue
                if key == "armour" and ns:
                    it["arm"] = ns[0]; continue
                if key == "spirit" and ns:
                    it["spirit"] = ns[0]; continue
                if key == "item level" and ns:
                    it["ilvl"] = int(ns[0]); continue
                if key == "stack size" and ns:
                    it["stack"] = int(ns[0]); continue
                if key == "quality" and ns:
                    it["quality"] = ns[0]; continue
                if key == "sockets":
                    it["sockets"] = len(re.findall(r"\S+", val)); continue
                if key.startswith(PROP_PREFIXES) or key in ("quality",):
                    continue
                # unknown "Key: value" line -> treat as property, skip
                continue
            if low.startswith("grants skill"):
                continue
            mod = _clean_mod(l)
            if not mod:
                continue
            if "(implicit)" in low or "(enchant)" in low:
                it["implicits"].append(mod)
            else:
                it["mods"].append(mod)
    it["aps"] = aps
    it["pdps"], it["edps"], it["cdps"] = pd * aps, ed * aps, cd * aps
    return it


# ============================ RARE / MAGIC MODEL ============================
def slot_of(it):
    """Map a PoE 2 Item Class string to an internal valuation slot key."""
    c = (it.get("cls") or "").lower()
    b = (it.get("base") or "").lower()
    table = [
        ("bow", "bow"), ("crossbow", "crossbow"), ("wand", "wand"), ("stave", "staff"), ("staff", "staff"),
        ("sceptre", "sceptre"), ("quarterstaff", "quarterstaff"), ("spear", "spear"), ("talisman", "talisman"),
        ("dagger", "melee1h"), ("claw", "melee1h"), ("sword", "melee"), ("axe", "melee"), ("mace", "melee"),
        ("flail", "melee"), ("trap", "trap"),
        ("body armour", "body"), ("helmet", "helmet"), ("glove", "gloves"), ("boot", "boots"),
        ("shield", "shield"), ("buckler", "shield"), ("focus", "focus"), ("foci", "focus"), ("quiver", "quiver"),
        ("amulet", "amulet"), ("ring", "ring"), ("belt", "belt"), ("jewel", "jewel"), ("charm", "charm"),
        ("flask", "flask"), ("waystone", "waystone"), ("tablet", "tablet"),
    ]
    for k, v in table:
        if k in c:
            if v == "melee" and ("two hand" in c):
                return "melee2h"
            if v == "melee":
                return "melee1h"
            return v
    if "staff" in b:
        return "staff"
    return "other"


WEAPON_SLOTS = {"bow", "crossbow", "wand", "staff", "sceptre", "quarterstaff", "spear", "talisman",
                "melee1h", "melee2h", "trap"}
CASTER_WEAPONS = {"wand", "staff", "sceptre"}

# Each rule: (regex, slots or None=any, (good, great, godly) thresholds, (w_good, w_great, w_godly) in DIVINE,
#             label, value_mode)  value_mode: "max" (default) or "avg" for "Adds A to B" lines.
def R(rx, slots, th, w, label, mode="max"):
    return {"rx": re.compile(rx, re.I), "slots": slots, "th": th, "w": w, "label": label, "mode": mode}

ARMOUR_ALL = {"body", "helmet", "gloves", "boots", "shield", "focus"}
RULES = [
    # ---- skill levels ----
    R(r"to Level of all Skills$", None, (1, 2, 3), (4, 12, 40), "skill levels"),
    R(r"to Level of all Melee Skills", {"melee1h", "melee2h", "quarterstaff", "spear", "talisman"}, (2, 3, 4), (0.5, 3, 12), "melee levels"),
    R(r"to Level of all Melee Skills", {"gloves"}, (1, 2, 2), (0.5, 3, 5), "melee levels"),
    R(r"to Level of all Melee Skills", {"amulet"}, (1, 2, 3), (1, 4, 15), "melee levels"),
    R(r"to Level of all Melee Skills", None, (1, 2, 3), (0.5, 2, 6), "melee levels"),
    R(r"to Level of all Projectile Skills", {"bow", "crossbow", "spear"}, (2, 3, 4), (0.5, 3, 12), "projectile levels"),
    R(r"to Level of all Projectile Skills", {"amulet"}, (1, 2, 3), (1, 4, 15), "projectile levels"),
    R(r"to Level of all Projectile Skills", {"quiver"}, (1, 1, 1), (2, 2, 2), "projectile levels"),
    R(r"to Level of all Projectile Skills", None, (1, 2, 3), (0.5, 2, 6), "projectile levels"),
    R(r"to Level of all (\w+ )?Spell Skills", {"staff"}, (3, 4, 5), (0.5, 2, 8), "spell levels"),
    R(r"to Level of all (\w+ )?Spell Skills", {"wand"}, (2, 3, 4), (0.5, 2, 6), "spell levels"),
    R(r"to Level of all (\w+ )?Spell Skills", {"amulet"}, (1, 2, 3), (1, 4, 15), "spell levels"),
    R(r"to Level of all (\w+ )?Spell Skills", {"focus"}, (1, 1, 1), (0.5, 0.5, 0.5), "spell levels"),
    R(r"to Level of all (\w+ )?Spell Skills", None, (1, 2, 3), (0.5, 2, 6), "spell levels"),
    R(r"to Level of all Minion Skills", {"sceptre"}, (2, 3, 4), (0.5, 2, 8), "minion levels"),
    R(r"to Level of all Minion Skills", {"helmet"}, (1, 2, 2), (0.5, 2, 3), "minion levels"),
    R(r"to Level of all Minion Skills", {"amulet"}, (1, 2, 3), (1, 3, 10), "minion levels"),
    R(r"to Level of all Minion Skills", None, (1, 2, 3), (0.5, 2, 5), "minion levels"),
    R(r"to Level of all (Attack|Trap) Skills", None, (1, 2, 3), (0.5, 1.5, 4), "skill levels"),
    R(r"to Level of all \w+ Skills", None, (1, 2, 3), (0.3, 1, 3), "skill levels"),
    R(r"to Level of all \w+ Skill Gems", None, (1, 1, 2), (0.3, 0.3, 1), "skill levels"),

    # ---- spirit ----
    R(r"^\+?\d+ to Spirit$", {"body"}, (30, 45, 56), (1, 3, 8), "spirit"),
    R(r"^\+?\d+ to Spirit$", {"amulet"}, (20, 35, 46), (1, 3, 8), "spirit"),
    R(r"^\+?\d+ to Spirit$", None, (10, 15, 15), (0.5, 1, 1.5), "spirit"),
    R(r"% increased Spirit", None, (20, 40, 55), (0.3, 1, 2), "spirit"),

    # ---- movement speed ----
    R(r"% increased Movement Speed$", {"boots"}, (20, 30, 35), (0.5, 3, 8), "movement speed"),
    R(r"% increased Movement Speed", None, (1, 2, 3), (0.2, 0.5, 1), "movement speed"),

    # ---- life / ES / mana ----
    R(r"to maximum Life$", {"body"}, (80, 150, 210), (0.2, 1, 3), "life"),
    R(r"to maximum Life$", {"belt"}, (70, 120, 155), (0.2, 0.8, 2.5), "life"),
    R(r"to maximum Life$", {"shield"}, (70, 120, 170), (0.2, 0.7, 2), "life"),
    R(r"to maximum Life$", {"helmet"}, (60, 110, 150), (0.2, 0.7, 2), "life"),
    R(r"to maximum Life$", {"amulet", "gloves", "boots"}, (50, 90, 130), (0.15, 0.6, 1.8), "life"),
    R(r"to maximum Life$", {"ring"}, (40, 80, 115), (0.15, 0.5, 1.5), "life"),
    R(r"to maximum Life$", None, (40, 80, 120), (0.1, 0.4, 1), "life"),
    R(r"% increased maximum Life", None, (4, 6, 7), (0.3, 0.8, 1.5), "life %"),
    R(r"to maximum Energy Shield$", {"body", "focus"}, (40, 65, 85), (0.2, 0.7, 1.8), "energy shield"),
    R(r"to maximum Energy Shield$", {"amulet"}, (30, 55, 78), (0.2, 0.6, 1.5), "energy shield"),
    R(r"to maximum Energy Shield$", None, (20, 35, 48), (0.1, 0.4, 1), "energy shield"),
    R(r"% increased maximum Energy Shield", {"amulet"}, (25, 38, 45), (0.3, 0.8, 1.5), "energy shield %"),
    R(r"% increased maximum Energy Shield", None, (8, 12, 16), (0.1, 0.3, 0.6), "energy shield %"),
    R(r"to maximum Mana$", None, (80, 130, 165), (0.05, 0.2, 0.5), "mana"),

    # ---- resistances ----
    R(r"to all Elemental Resistances", {"amulet", "ring", "shield"}, (8, 12, 16), (0.3, 0.8, 1.8), "all res"),
    R(r"to all Elemental Resistances", None, (6, 10, 14), (0.2, 0.5, 1), "all res"),
    R(r"to (Fire|Cold|Lightning) Resistance$", None, (20, 32, 40), (0.1, 0.4, 1.0), "resistance"),
    R(r"to Chaos Resistance$", None, (10, 17, 23), (0.15, 0.5, 1.2), "chaos res"),
    R(r"to (Fire|Cold|Lightning) and Chaos Resistances", None, (8, 12, 15), (0.2, 0.5, 1), "resistance"),
    R(r"to Maximum (Fire|Cold|Lightning|Chaos) Resistance|to all Maximum Elemental Resistances", None, (1, 2, 3), (1, 3, 6), "max res"),

    # ---- rarity ----
    R(r"increased Rarity of Items found", None, (8, 13, 16), (0.2, 0.6, 1.5), "rarity"),

    # ---- crit ----
    R(r"increased Critical Hit Chance for Spells", {"staff"}, (40, 70, 90), (0.3, 1, 2.5), "spell crit"),
    R(r"increased Critical Hit Chance for Spells", None, (25, 45, 58), (0.3, 0.8, 2), "spell crit"),
    R(r"increased Critical Hit Chance", {"bow", "crossbow", "spear", "quarterstaff", "talisman", "melee1h", "melee2h"}, (25, 40, 55), (0.3, 1, 2.5), "crit chance"),
    R(r"increased Critical Hit Chance", {"amulet"}, (18, 28, 35), (0.3, 0.8, 1.8), "crit chance"),
    R(r"increased Critical Hit Chance", {"gloves", "helmet"}, (15, 24, 30), (0.2, 0.6, 1.2), "crit chance"),
    R(r"increased Critical Hit Chance", {"quiver", "ring"}, (15, 25, 33), (0.2, 0.6, 1.2), "crit chance"),
    R(r"increased Critical Hit Chance", None, (15, 25, 35), (0.2, 0.5, 1), "crit chance"),
    R(r"to Critical Damage Bonus$|increased Critical Damage Bonus|increased Critical Spell Damage Bonus", {"staff"}, (25, 40, 52), (0.3, 1, 2.5), "crit damage"),
    R(r"to Critical Damage Bonus$", None, (12, 18, 23), (0.3, 0.8, 2), "crit damage"),
    R(r"increased Critical Damage Bonus|increased Critical Spell Damage Bonus", None, (15, 25, 34), (0.2, 0.7, 1.6), "crit damage"),

    # ---- speeds ----
    R(r"increased Attack Speed", {"bow", "crossbow"}, (9, 13, 17), (0.3, 1, 2.5), "attack speed"),
    R(r"increased Attack Speed", {"quiver"}, (7, 11, 14), (0.3, 0.8, 1.8), "attack speed"),
    R(r"increased Attack Speed", WEAPON_SLOTS, (12, 19, 25), (0.3, 1, 2.5), "attack speed"),
    R(r"increased Attack Speed", None, (7, 11, 14), (0.2, 0.5, 1), "attack speed"),
    R(r"increased Cast Speed", {"staff"}, (20, 32, 42), (0.3, 1, 2.5), "cast speed"),
    R(r"increased Cast Speed", {"wand"}, (14, 21, 27), (0.3, 0.8, 2), "cast speed"),
    R(r"increased Cast Speed", {"amulet"}, (10, 16, 21), (0.3, 0.8, 1.8), "cast speed"),
    R(r"increased Cast Speed", None, (8, 14, 19), (0.2, 0.5, 1), "cast speed"),

    # ---- weapon damage ----
    R(r"% increased Physical Damage$", WEAPON_SLOTS, (80, 130, 165), (0.3, 1.2, 3), "phys %"),
    R(r"% increased Physical Damage$", None, (30, 60, 80), (0.1, 0.3, 0.6), "phys %"),
    R(r"Adds \d+ to \d+ Physical Damage", {"bow", "crossbow", "spear", "quarterstaff", "talisman", "melee2h"}, (15, 30, 45), (0.2, 0.8, 2), "flat phys", "avg"),
    R(r"Adds \d+ to \d+ Physical Damage", WEAPON_SLOTS, (12, 22, 32), (0.2, 0.7, 1.6), "flat phys", "avg"),
    R(r"Adds \d+ to \d+ Physical Damage to Attacks", {"gloves", "ring", "quiver"}, (8, 14, 20), (0.2, 0.6, 1.5), "flat phys", "avg"),
    R(r"Adds \d+ to \d+ (Fire|Cold) Damage", {"quarterstaff", "talisman", "melee2h"}, (60, 110, 150), (0.2, 0.8, 2), "flat ele", "avg"),
    R(r"Adds \d+ to \d+ (Fire|Cold) Damage", WEAPON_SLOTS, (45, 85, 115), (0.2, 0.7, 1.8), "flat ele", "avg"),
    R(r"Adds \d+ to \d+ Lightning Damage", {"quarterstaff", "talisman", "melee2h"}, (70, 120, 160), (0.2, 0.8, 2), "flat ele", "avg"),
    R(r"Adds \d+ to \d+ Lightning Damage", WEAPON_SLOTS, (50, 90, 115), (0.2, 0.7, 1.8), "flat ele", "avg"),
    R(r"Adds \d+ to \d+ (Fire|Cold) damage to Attacks", {"gloves", "ring", "quiver"}, (12, 22, 30), (0.2, 0.6, 1.4), "flat ele", "avg"),
    R(r"Adds \d+ to \d+ Lightning damage to Attacks", {"gloves", "ring", "quiver"}, (15, 25, 33), (0.2, 0.6, 1.4), "flat ele", "avg"),
    R(r"% increased Elemental Damage with Attacks", {"quarterstaff", "talisman", "melee2h"}, (60, 95, 120), (0.2, 0.6, 1.5), "ele %"),
    R(r"% increased Elemental Damage with Attacks", None, (45, 70, 87), (0.2, 0.5, 1.2), "ele %"),
    R(r"% increased (Fire|Cold|Lightning|Chaos) Damage$", {"ring"}, (18, 28, 35), (0.1, 0.3, 0.7), "ele %"),
    R(r"% more Spell Damage", {"staff"}, (40, 65, 85), (0.5, 1.5, 4), "more spell damage"),
    R(r"% more Spell Damage", None, (20, 35, 50), (0.4, 1, 2.5), "more spell damage"),
    R(r"Gain \d+% of Damage as Extra", {"staff", "wand"}, (25, 40, 52), (0.4, 1.2, 3), "extra damage"),
    R(r"Gain \d+% of Damage as Extra", None, (15, 25, 30), (0.3, 0.8, 1.5), "extra damage"),
    R(r"% increased Spell Damage", {"wand", "staff"}, (55, 85, 110), (0.2, 0.7, 2.0), "spell damage"),
    R(r"% increased Spell Damage", None, (20, 32, 39), (0.2, 0.5, 1), "spell damage"),
    R(r"additional Arrows|fire an additional Arrow|additional Projectiles|additional bolt", None, (1, 1, 2), (1, 1, 3), "extra projectiles"),
    R(r"Surpassing chance to fire an additional", None, (50, 100, 170), (0.3, 0.8, 1.5), "extra projectiles"),

    # ---- defences ----
    R(r"% increased (Armour|Evasion Rating|Energy Shield)( and (Armour|Evasion|Energy Shield))?(, (Armour|Evasion) and Energy Shield)?$", {"body", "shield", "focus"}, (50, 80, 100), (0.1, 0.4, 1), "defences %"),
    R(r"% increased (Armour|Evasion Rating|Energy Shield)( and (Armour|Evasion|Energy Shield))?(, (Armour|Evasion) and Energy Shield)?$", ARMOUR_ALL, (45, 70, 90), (0.1, 0.3, 0.7), "defences %"),
    R(r"% increased (Armour|Evasion Rating|Energy Shield)", {"amulet"}, (25, 38, 45), (0.1, 0.3, 0.6), "defences %"),
    R(r"of Armour also applies to Elemental Damage", None, (25, 35, 42), (0.2, 0.5, 1), "armour to ele"),
    R(r"additional Physical Damage Reduction", None, (4, 6, 8), (0.3, 0.6, 1), "phys reduction"),
    R(r"increased Block chance", None, (15, 22, 28), (0.1, 0.3, 0.6), "block"),
    R(r"^Cannot be Frozen$|^Immune to", None, (1, 1, 1), (1, 1, 1), "immunity"),
    R(r"Has \d+ Charm Slots", None, (2, 2, 3), (0.3, 0.3, 0.8), "charm slots"),
    R(r"to all Attributes$", None, (10, 16, 22), (0.1, 0.3, 0.6), "attributes"),
    R(r"Leech .*% of Physical (Attack )?Damage as Life", None, (6, 8, 9), (0.1, 0.2, 0.4), "leech"),
]


# PoE 2 1.0 jewel modifiers (poe2db Ruby, Emerald, Sapphire and Time-Lost pages).
# Each ordinary modifier has a single tier from item level 1. Good = lower/middle
# roll, great = near maximum, godly = maximum (or a boosted value above it).
# These weights only order modifiers for trade searches; they are not Divine prices.
_JW = (0.01, 0.02, 0.03)
_JEWEL_SET = {"jewel"}
_JDMG = r"(?:Projectile|Melee|Attack|Spell|Elemental|Global Physical|Physical|Fire|Cold|Lightning|Chaos|Area)"
JEWEL_RULES = [
    R(rf"^\d+(?:\.\d+)?% increased {_JDMG} Damage$", _JEWEL_SET, (8, 11, 12), _JW, "jewel damage"),
    R(r"^Minions deal \d+(?:\.\d+)?% increased Damage$", _JEWEL_SET, (8, 11, 12), _JW, "jewel minion damage"),
    R(r"^\d+(?:\.\d+)?% increased Minion Damage$", _JEWEL_SET, (8, 11, 12), _JW, "jewel minion damage"),
    R(r"^\d+(?:\.\d+)?% increased Damage with (?:Bows|Crossbows|Daggers|Maces|Quarterstaves|Swords|Spears)$",
      _JEWEL_SET, (9, 11, 12), _JW, "jewel weapon damage"),
    R(r"^\d+(?:\.\d+)?% increased Attack Speed$", _JEWEL_SET, (2, 4, 4), _JW, "attack speed"),
    R(r"^\d+(?:\.\d+)?% increased Cast Speed$", _JEWEL_SET, (2, 4, 4), _JW, "cast speed"),
    R(r"^\+?\d+(?:\.\d+)?% (?:increased |to )Critical Damage Bonus$", _JEWEL_SET, (12, 16, 18), _JW, "crit damage"),
    R(r"^\d+(?:\.\d+)?% increased maximum Energy Shield$", _JEWEL_SET, (12, 16, 18), _JW, "energy shield %"),

    # Time-Lost jewels grant smaller bonuses to passives in their radius.
    R(rf"^Small Passive Skills in Radius also grant \d+(?:\.\d+)?% increased {_JDMG} Damage$",
      _JEWEL_SET, (1, 2, 2), _JW, "jewel damage"),
    R(r"^Small Passive Skills in Radius also grant \d+(?:\.\d+)?% increased Damage with \w+$",
      _JEWEL_SET, (1, 2, 2), _JW, "jewel weapon damage"),
    R(r"^Notable Passive Skills in Radius also grant \d+(?:\.\d+)?% increased (Attack|Cast) Speed$",
      _JEWEL_SET, (1, 2, 2), _JW, "jewel speed"),
    R(r"^Notable Passive Skills in Radius also grant \+?\d+(?:\.\d+)?% (?:increased |to )Critical Damage Bonus$",
      _JEWEL_SET, (6, 8, 9), _JW, "crit damage"),
    R(r"^Small Passive Skills in Radius also grant \d+(?:\.\d+)?% increased maximum Energy Shield$",
      _JEWEL_SET, (2, 3, 3), _JW, "energy shield %"),
    R(r"^Notable Passive Skills in Radius also grant \d+(?:\.\d+)?% increased maximum Life$",
      _JEWEL_SET, (1, 1, 2), _JW, "life %"),
    R(r"^Notable Passive Skills in Radius also grant \+?\d+ to Maximum Rage$",
      _JEWEL_SET, (1, 1, 2), _JW, "rage"),
    R(r"^Notable Passive Skills in Radius also grant \d+(?:\.\d+)?% increased Block chance$",
      _JEWEL_SET, (2, 3, 3), _JW, "block"),
]

# Secondary jewel defences remain useful, but are less broadly sought after.
JEWEL_RULES += [
    R(r"^\d+(?:\.\d+)?% increased (?:Armour|Evasion Rating)$", _JEWEL_SET, (12, 17, 18), _JW, "defences %"),
    R(r"^\d+(?:\.\d+)?% increased Block chance$", _JEWEL_SET, (4, 5, 6), _JW, "block"),
    R(r"^\+?\d+ to Maximum Rage$", _JEWEL_SET, (1, 2, 2), _JW, "rage"),
    R(r"^Gain \d+ Rage on Melee Hit$", _JEWEL_SET, (1, 2, 2), _JW, "rage"),
    R(r"^Small Passive Skills in Radius also grant \d+(?:\.\d+)?% increased (?:Armour|Evasion Rating)$",
      _JEWEL_SET, (2, 3, 3), _JW, "defences %"),
]


def _nums(s):
    return [float(n) for n in re.findall(r"\d+(?:\.\d+)?", s)]


def grade_mod(line, slot):
    """Return (grade, weight_div, label, value) for one mod line."""
    clean = line.replace("(crafted)", "").strip()
    # Jewels never fall back to equipment thresholds or equipment weights.
    for rule in (JEWEL_RULES if slot == "jewel" else RULES):
        if rule["slots"] is not None and slot not in rule["slots"]:
            continue
        if re.match(r"^(companions?|allies|minions|totems?) ", clean, re.I):
            continue
        if not rule["rx"].search(clean):
            continue
        ns = _nums(clean)
        if rule["mode"] == "avg" and len(ns) >= 2:
            v = (ns[0] + ns[1]) / 2.0
        elif "additional Arrows" in rule["label"] or rule["label"] == "extra projectiles" and "Surpassing" not in clean:
            v = max(ns) if ns else 1
        else:
            v = max(ns) if ns else 1
        g, gr, go = rule["th"]
        if v >= go:
            return "godly", rule["w"][2], rule["label"], v
        if v >= gr:
            return "great", rule["w"][1], rule["label"], v
        if v >= g:
            return "good", rule["w"][0], rule["label"], v
        return "normal", rule["w"][0] * 0.15, rule["label"], v
    return "normal", 0.0, "", 0


def weapon_dps_div(it, slot):
    """Estimate weapon base value in Divine Orbs from physical and elemental DPS."""
    dps = it["pdps"] + it["edps"] + it["cdps"]
    if slot not in WEAPON_SLOTS or slot in CASTER_WEAPONS or dps <= 0:
        return 0.0, dps
    if dps >= 900:
        return 12.0, dps
    if dps >= 750:
        return 6.0, dps
    if dps >= 600:
        return 2.5, dps
    if dps >= 500:
        return 1.0, dps
    if dps >= 400:
        return 0.3, dps
    return 0.0, dps


def _jewel_estimate(graded, div):
    """Estimate a jewel in Divine Orbs from combinations of its own modifiers.

    Based on live Patch 1.0 trade: jewels with one or two relevant modifiers
    mostly list for a few Exalted Orbs, even with maximum rolls. Three or more
    related modifiers are worth more, and three or four maximum rolls command
    several Divine Orbs. Caps apply to ordinary jewels; genuine top-tier
    combinations retain their multi-Divine value.
    """
    rank = {"good": 1, "great": 2, "godly": 3}
    scores = sorted((rank[x["grade"]] for x in graded if x["grade"] in rank), reverse=True)[:4]
    div = div or 300.0
    n = len(scores)
    if n == 0:
        return min(0.2 / div, 0.0005), []
    top = scores.count(3)
    strong = sum(1 for v in scores if v >= 2)
    quality = sum(v - 1 for v in scores)
    combos = ["3+ strong jewel mods"] if strong >= 3 else []

    if n == 1:
        cheap_ex = 1.0 + 0.5 * quality
    elif n == 2:
        cheap_ex = 1.5 + 1.25 * quality
    elif n == 3:
        cheap_ex = 12.0 + 12.0 * quality
    else:
        cheap_ex = 20.0 + 14.0 * quality
    est = cheap_ex / div

    if top >= 4:
        premium = 25.0
    elif top == 3:
        premium = 12.0 + (0.0 if n == 3 else (1.0 if scores[3] == 1 else 3.0))
    elif top == 2:
        premium = 0.0
        if n >= 3:
            # Each additional near-maximum modifier makes a pair of top rolls more desirable.
            premium = sum(0.02 if v == 1 else 0.40 for v in scores[2:])
            if n == 4 and scores[2] == 2 and scores[3] == 2:
                premium += 0.6
    elif strong >= 3:
        premium = 0.20 + 0.15 * (strong - 3)
    else:
        premium = 0.0
    est = max(est, premium)

    # Only jewels without three maximum rolls are capped at ordinary-jewel prices.
    if top == 2:
        est = min(est, 2.0)
    elif top < 2:
        est = min(est, 0.75)
    else:
        est = min(est, 30.0)
    return est, combos


def evaluate_gear(it):
    """Heuristic rare/magic evaluation. Returns dict with estimate in exalted, verdict, graded mods."""
    slot = slot_of(it)
    graded = []
    labels = {}
    for m in it["implicits"] + it["mods"]:
        g, w, label, v = grade_mod(m, slot)
        graded.append({"text": m, "grade": g, "w": w, "label": label, "v": v})
        if label and g != "normal":
            labels.setdefault(label, []).append((g, v, w))

    total = sum(x["w"] for x in graded)
    dps_div, dps = weapon_dps_div(it, slot)
    total += dps_div

    # defence totals for armour
    if slot in ("body", "helmet", "gloves", "boots", "shield", "focus"):
        if it["es"] >= 500 or it["ev"] >= 1200 or it["arm"] >= 1400:
            total += 1.0
        elif it["es"] >= 350 or it["ev"] >= 900 or it["arm"] >= 1000:
            total += 0.3

    combos = []
    mult = 1.0
    grades_of = lambda lab: [g for g, v, w in labels.get(lab, [])]

    def has(lab, levels=("good", "great", "godly")):
        return any(g in levels for g in grades_of(lab))

    res_count = len(labels.get("resistance", [])) + len(labels.get("chaos res", [])) + 2 * len(labels.get("all res", []))
    good_res = sum(1 for lab in ("resistance", "chaos res", "all res") for g in grades_of(lab) if g in ("good", "great", "godly"))

    if slot == "boots":
        if has("movement speed", ("great", "godly")) and (has("life") or has("energy shield")) and good_res >= 2:
            mult *= 2.2; combos.append("MS + life + resistances")
        elif has("movement speed") and good_res >= 2:
            mult *= 1.5; combos.append("MS + resistances")
    if slot in WEAPON_SLOTS:
        lvl = any(has(l, ("great", "godly")) for l in ("melee levels", "projectile levels", "spell levels", "minion levels", "skill levels"))
        if dps >= 600 and lvl:
            mult *= 2.0; combos.append("high DPS + skill levels")
        elif dps >= 500 and lvl:
            mult *= 1.5; combos.append("good DPS + skill levels")
        if lvl and (has("crit chance", ("great", "godly")) or has("crit damage", ("great", "godly"))):
            mult *= 1.3; combos.append("skill levels + crit")
        if slot in CASTER_WEAPONS and lvl and (has("more spell damage", ("great", "godly")) or has("extra damage", ("great", "godly")) or has("cast speed", ("great", "godly"))):
            mult *= 1.6; combos.append("spell levels + spell damage/speed")
    if slot in ("amulet",):
        lvl = any(has(l, ("great", "godly")) for l in ("melee levels", "projectile levels", "spell levels", "minion levels", "skill levels"))
        if lvl and (has("spirit") or good_res >= 2 or has("life", ("great", "godly"))):
            mult *= 1.6; combos.append("skill levels + spirit/life/res")
        if has("spirit", ("great", "godly")) and (has("life") or good_res >= 1):
            mult *= 1.4; combos.append("spirit + life/res")
    if slot in ("body", "helmet", "gloves", "shield", "focus"):
        if has("life", ("great", "godly")) and good_res >= 2:
            mult *= 1.6; combos.append("high life + resistances")
        if has("spirit", ("great", "godly")) and (has("life") or good_res >= 1):
            mult *= 1.5; combos.append("spirit + life/res")
    if slot in ("ring", "belt"):
        if has("life", ("great", "godly")) and good_res >= 2:
            mult *= 1.6; combos.append("life + resistances")
        elif good_res >= 3:
            mult *= 1.3; combos.append("triple resistance")
    total *= mult
    godly_n = sum(1 for x in graded if x["grade"] == "godly")
    great_n = sum(1 for x in graded if x["grade"] == "great")
    good_n = sum(1 for x in graded if x["grade"] == "good")

    div = DB.div_rate()
    est_div = total
    # Rein in inflated mid-tier rares (0 godly mods) without ever lowering godly items.
    if slot == "jewel":
        est_div, combos = _jewel_estimate(graded, div)
    elif godly_n == 0:
        if great_n == 0 and not combos:
            if good_n > 0:
                # Ordinary rolls flood trade at roughly 1 Exalted Orb.
                est_div = min(est_div * 0.02, max(0.014, 5.0 / (div or 300.0)))
        elif great_n == 1 and not combos:
            est_div *= 0.08
        elif not combos:
            est_div *= 0.12
        else:
            est_div *= 0.12  # A matching combination already multiplies the base score.
    if it["rarity"] == "Magic":
        est_div = min(est_div, max(0.5, est_div * 0.6))
    if it.get("corrupted") and godly_n == 0:
        est_div *= 0.85
    if godly_n == 0 and great_n == 0 and good_n == 0:
        # nothing sought-after: keep the estimate small (a few augments to ~1 exalt)
        est_div = min(est_div, 1.0 / div) if div else est_div
    floor = 0.0005  # divines
    est_div = max(floor, est_div)
    est_ex = est_div * div

    strong = godly_n >= 1 or great_n >= 2 or (great_n >= 1 and good_n >= 2) or est_div >= 4
    if godly_n >= 2 or est_div >= 25:
        verdict, vcol = "JACKPOT? CHECK TRADE BEFORE LISTING", "#fb923c"
    elif godly_n >= 1 or est_div >= 8:
        verdict, vcol = "HIGH VALUE - CHECK TRADE BEFORE LISTING", "#facc15"
    elif strong or est_div >= 0.5:
        verdict, vcol = "WORTH LISTING", "#5ce68a"
    elif est_div >= 0.03:
        verdict, vcol = "MAYBE WORTH LISTING - CHECK", "#38bdf8"
    else:
        verdict, vcol = "LOW VALUE", "#a8a29e"
    uncertain = strong or godly_n >= 1
    return {"ex": est_ex, "div": est_div, "verdict": verdict, "vcol": vcol, "graded": graded,
            "combos": combos, "slot": slot, "dps": dps, "uncertain": uncertain,
            "counts": (good_n, great_n, godly_n)}



def is_hot_mod(mod_line):
    """Return True if a modifier grades as good, great, or godly for the given slot."""
    g, w, label, v = grade_mod(mod_line, "other")
    return g in ("great", "godly")



# ============================ LIVE TRADE CHECK ==============================
class RateLimiter:
    """Token-bucket rate limiter for read-only official trade API queries."""
    def __init__(self):
        self.blocked_until = 0.0

    def check(self):
        left = self.blocked_until - time.time()
        return left if left > 0 else 0

    def update(self, resp):
        if resp.status_code == 429:
            ra = resp.headers.get("Retry-After")
            try:
                wait = float(ra)
            except Exception:
                wait = 60.0
            self.blocked_until = time.time() + max(5.0, wait)
            return
        # Obey every rule the server reports (per IP and per account).
        for scope in ("Ip", "Account"):
            rules = resp.headers.get(f"X-Rate-Limit-{scope}", "")
            state = resp.headers.get(f"X-Rate-Limit-{scope}-State", "")
            try:
                rl = [r.split(":") for r in rules.split(",") if r]
                st = [x.split(":") for x in state.split(",") if x]
                for r, x in zip(rl, st):
                    limit, period, penalty = int(r[0]), int(r[1]), int(r[2])
                    hits, _, restricted = int(x[0]), int(x[1]), int(x[2])
                    if restricted > 0:
                        self.blocked_until = max(self.blocked_until, time.time() + restricted)
                    elif hits >= limit - 1:
                        # one request away from the limit: wait out the window
                        self.blocked_until = max(self.blocked_until, time.time() + period)
            except Exception:
                pass


LIMITER = RateLimiter()          # trade search requests
FETCH_LIMITER = RateLimiter()    # trade fetch requests (separate limits)
DATA_LIMITER = RateLimiter()     # trade data files
_STATS = {"map": None}


def _trade_headers():
    h = {"User-Agent": UA, "Accept": "application/json", "Content-Type": "application/json"}
    if POESESSID:
        h["Cookie"] = "POESESSID=" + POESESSID
    return h


def _norm_stat(s):
    s = s.lower()
    s = re.sub(r"\[([^\]|]+)\|([^\]]+)\]", r"\2", s)
    s = re.sub(r"\[([^\]]+)\]", r"\1", s)
    s = re.sub(r"\((?:implicit|rune|enchant|fractured|desecrated|crafted)\)", "", s)
    s = re.sub(r"\d+(?:\.\d+)?", "#", s)
    s = s.replace("+#", "#")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def load_trade_stats():
    if _STATS["map"] is not None:
        return _STATS["map"]
    data = None
    try:
        if os.path.exists(STATS_CACHE) and time.time() - os.path.getmtime(STATS_CACHE) < 7 * 86400:
            with open(STATS_CACHE, encoding="utf-8") as f:
                data = json.load(f)
    except Exception:
        data = None
    if data is None:
        if DATA_LIMITER.check() > 0:
            raise RuntimeError("trade site rate limit, try again later")
        r = requests.get(f"{TRADE}/data/stats", headers=_trade_headers(), timeout=20)
        DATA_LIMITER.update(r)
        if r.status_code != 200:
            raise RuntimeError(f"trade stats HTTP {r.status_code}")
        data = r.json()
        try:
            with open(STATS_CACHE, "w", encoding="utf-8") as f:
                json.dump(data, f)
        except Exception:
            pass
    m = {}
    for g in data.get("result", []):
        gid = g.get("id")
        if gid not in ("explicit", "implicit", "fractured", "desecrated", "crafted", "rune", "enchant"):
            continue
        for e in g.get("entries", []):
            key = (gid, _norm_stat(e.get("text", "")))
            m.setdefault(key, e.get("id"))
    _STATS["map"] = m
    return m


def _mod_stat_id(stats, line, implicit=False):
    key = _norm_stat(line)
    order = ["implicit"] if implicit else ["explicit", "fractured", "desecrated", "crafted", "rune", "implicit"]
    for gid in order:
        if (gid, key) in stats:
            return stats[(gid, key)]
    return None


def _filter_value(line):
    ns = _nums(line)
    if not ns:
        return None
    if re.search(r"adds # to #|adds \d+ to \d+", _norm_stat(line)):
        if len(ns) >= 2:
            return (ns[0] + ns[1]) / 2.0
    return ns[0] if len(ns) == 1 else max(ns)


def trade_price_to_ex(price):
    if not price:
        return None
    cur = str(price.get("currency", "")).lower()
    amt = price.get("amount")
    if amt is None:
        return None
    name = TRADE_CUR.get(cur, cur.replace("-", " "))
    v = DB.get(name)
    if v is None:
        v = DB.get(name + " orb")
    if v is None:
        return None
    return float(amt) * v


TRADE_CATEGORY = {
    "bow": "weapon.bow", "crossbow": "weapon.crossbow", "wand": "weapon.wand", "staff": "weapon.staff",
    "sceptre": "weapon.sceptre", "spear": "weapon.spear", "talisman": "weapon.talisman",
    "melee1h": "weapon.onemelee", "melee2h": "weapon.twomelee", "quarterstaff": "weapon.warstaff",
    "body": "armour.chest", "helmet": "armour.helmet", "gloves": "armour.gloves", "boots": "armour.boots",
    "shield": "armour.shield", "focus": "armour.focus", "quiver": "armour.quiver", "amulet": "accessory.amulet",
    "ring": "accessory.ring", "belt": "accessory.belt", "jewel": "jewel",
}


def live_trade_check(it):
    """Search official trade for similar items. Returns dict for display."""
    wait = LIMITER.check()
    if wait > 0:
        return {"error": f"Trade site rate limit - wait {int(wait)} s and press F7 again"}
    try:
        stats = load_trade_stats()
    except Exception as e:
        return {"error": f"Could not load trade stats ({e})", "open": True}

    graded = evaluate_gear(it)["graded"] if it["rarity"] in ("Rare", "Magic") else []
    cands = []
    pool = graded if graded else [{"text": m, "w": 0, "grade": "normal"} for m in it["mods"]]
    strong = [g for g in pool if g.get("grade") in ("good", "great", "godly")]
    if len(strong) >= 2:
        pool = strong
    for g in sorted(pool, key=lambda x: -x["w"]):
        sid = _mod_stat_id(stats, g["text"], implicit=g["text"] in it["implicits"])
        fv = _filter_value(g["text"])
        if sid and fv and sid not in [c[0] for c in cands]:
            cands.append((sid, fv, g["text"]))
    weapon = slot_of(it) in WEAPON_SLOTS and slot_of(it) not in CASTER_WEAPONS
    cands = cands[:(3 if weapon else 4)]

    dps = it["pdps"] + it["edps"] + it["cdps"]

    def run(filters, use_type=True, dps_min=None):
        q = {"query": {"status": {"option": "any"}, "stats": [{"type": "and", "filters": filters}]},
             "sort": {"price": "asc"}}
        tf = {}
        if it["rarity"] in ("Rare", "Magic", "Normal", "Unique"):
            tf["rarity"] = {"option": it["rarity"].lower()}
        cat = TRADE_CATEGORY.get(slot_of(it))
        if cat and not (use_type and it.get("base")):
            tf["category"] = {"option": cat}
        q["query"]["filters"] = {"type_filters": {"filters": tf}}
        if dps_min:
            q["query"]["filters"]["equipment_filters"] = {"filters": {"dps": {"min": int(dps_min)}}}
        if it.get("rarity") == "Unique" and it.get("name"):
            q["query"]["name"] = it["name"]
            if it.get("base") and use_type:
                q["query"]["type"] = it["base"]
            q["query"]["filters"].setdefault("misc_filters", {"filters": {}})["filters"]["corrupted"] = {
                "option": "true" if it.get("corrupted") else "false"}
        elif use_type and it.get("base"):
            q["query"]["type"] = it["base"]
        lg = urllib.parse.quote(DB.league)
        if LIMITER.check() > 0:
            return None, None, "rate"
        r = requests.post(f"{TRADE}/search/poe2/{lg}", headers=_trade_headers(), data=json.dumps(q), timeout=20)
        LIMITER.update(r)
        if r.status_code == 429:
            return None, None, "rate"
        if r.status_code != 200:
            return None, None, f"HTTP {r.status_code}"
        d = r.json()
        ids = d.get("result", [])[:30]
        if not ids:
            return d, [], None
        out = []
        for a in range(0, len(ids), 10):
            if FETCH_LIMITER.check() > 0:
                if out:
                    break
                return d, [], "rate"
            time.sleep(0.4)
            f = requests.get(f"{TRADE}/fetch/{','.join(ids[a:a + 10])}?query={d.get('id')}", headers=_trade_headers(), timeout=20)
            FETCH_LIMITER.update(f)
            if f.status_code != 200:
                if out:
                    break
                return d, [], f"fetch HTTP {f.status_code}"
            out.extend(f.json().get("result", []))
        return d, out, None

    pct = TRADE_MATCH_PERCENT / 100.0
    dm = round(dps * 0.85) if weapon and dps > 0 else None
    attempts = []   # (filters, use_same_base, dps_min)
    is_unique = it.get("rarity") == "Unique"
    if is_unique:
        attempts.append(([], True, None))      # uniques: match by name + base only
        attempts.append(([], False, None))
    elif cands:
        attempts.append(([{"id": s, "value": {"min": round(v * pct, 1)}} for s, v, t in cands], False, dm))
        if len(cands) > 3:
            attempts.append(([{"id": s, "value": {"min": round(v * pct, 1)}} for s, v, t in cands[:3]], False, dm))
        attempts.append(([{"id": s, "value": {"min": round(v * 0.75, 1)}} for s, v, t in cands[:2]], False,
                         round(dps * 0.7) if dm else None))
    elif dm:
        attempts.append(([], False, dm))
    else:
        attempts.append(([], True, None))

    last_err = None
    for i, (filters, use_type, dmin) in enumerate(attempts):
        d, results, err = run(filters, use_type=use_type, dps_min=dmin)
        if err == "rate":
            return {"error": "Trade site rate limit reached - try again in a minute"}
        if err:
            last_err = err
            continue
        priced = []
        for res in results or []:
            pr = (res.get("listing") or {}).get("price") or {}
            ex = trade_price_to_ex(pr)
            if not ex:
                continue
            # ignore joke / placeholder listings (e.g. 99999 mirrors)
            if ex > 3000 * DB.div_rate():
                continue
            priced.append(ex)
        if len(priced) >= 3 or (priced and i == len(attempts) - 1):
            url = f"https://www.pathofexile.com/trade2/search/poe2/{urllib.parse.quote(DB.league)}/{d.get('id')}"
            return {"prices": priced[:10], "upper": priced[10:30] if len(priced) > 12 else [],
                    "total": d.get("total"), "url": url,
                    "used": [t for s, v, t in cands[:len(filters)]], "relaxed": i > 0, "dps": dmin}
        last_err = None
    if last_err:
        return {"error": f"Trade search failed ({last_err})", "open": True}
    return {"prices": [], "total": 0, "used": [t for s, v, t in cands]}


# =============================== APPRAISAL ==================================

def apply_rare_caution(ev):
    """Scale a Rare/Magic estimate by the caution slider.

    50 = the original estimate. Higher = more careful (lower estimate).
    Default 70 is more careful than the original. Items with at least one
    GODLY modifier are never priced below the original estimate.
    """
    try:
        caution = float(SETTINGS.get("rare_caution", 70))
    except (TypeError, ValueError):
        caution = 70.0
    caution = min(100.0, max(0.0, caution))
    if caution >= 50:
        factor = 1.0 - (caution - 50.0) / 50.0 * 0.30
    else:
        factor = 1.0 + (50.0 - caution) / 50.0 * 0.30
    godly_n = 0
    try:
        godly_n = int((ev.get("counts") or (0, 0, 0))[2])
    except Exception:
        godly_n = 0
    if godly_n >= 1:
        factor = max(factor, 1.0)
    if abs(factor - 1.0) < 1e-9:
        return ev
    ev = dict(ev)
    ev["ex"] = float(ev["ex"]) * factor
    if "div" in ev:
        ev["div"] = float(ev["div"]) * factor
    return ev


def appraise(it):
    """Decide what to show. Returns dict."""
    out = {"lines": [], "graded": None, "verdict": "", "vcol": "#e5c890", "warn": "", "note": "",
           "price_text": "", "sub_text": "", "col": "#5ce68a", "copy": True, "estimate": True}
    style = "~price"
    if PRICE_NOTE_STYLE == "b/o":
        style = "~b/o"
    elif PRICE_NOTE_STYLE == "auto" and it.get("note", "").startswith("~b/o"):
        style = "~b/o"
    out["style"] = style

    rarity = it.get("rarity", "")
    stack = max(1, int(it.get("stack") or 1))

    # waystones
    if it.get("tier") and "waystone" in (it.get("cls", "") + it.get("base", "")).lower():
        t = it["tier"]
        v = DB.lookup(dict(it, name=f"Waystone (Tier {t})", base=f"Waystone (Tier {t})"))[0]
        if v is None:
            ex_rate = 1.0
            v = {1: 0.1, 2: 0.1, 3: 0.1, 4: 0.1, 5: 0.1}.get(t, 15.0 if t >= 16 else (0.2 if t < 11 else (0.5 if t < 14 else 1.0))) * ex_rate
            out["warn"] = "Waystone prices are a rough tier estimate"
        if t >= 16:
            out["warn"] = "Tier 16 Waystones never drop naturally (Vaal Orb only) - check trade (F7) before selling"
        return finish_price(out, it, v, stack, f"Waystone Tier {t}")

    db_price, matched, info = (None, None, {})
    cls_low = (it.get("cls", "") + " " + it.get("base", "") + " " + it.get("name", "")).lower()
    if "tablet" in cls_low and rarity != "Unique":
        # tablets: price by tablet type + rarity (magic/rare tablet names are random)
        for tname in ("abyss tablet", "breach tablet", "delirium tablet", "expedition tablet",
                      "irradiated tablet", "overseer tablet", "ritual tablet", "temple tablet", "precursor tablet"):
            if tname in cls_low:
                key = f"{tname}|{rarity.lower()}"
                db_price = DB.prices.get(key) or DB.prices.get(tname)
                break
    elif rarity not in ("Rare", "Magic"):
        db_price, matched, info = DB.lookup(it)

    if db_price is not None:
        return finish_price(out, it, db_price, stack, "Daily average", info)

    if rarity in ("Rare", "Magic") and (it["mods"] or it["pdps"] > 0 or it["es"] > 0 or it["implicits"]):
        ev = evaluate_gear(it)
        ev = apply_rare_caution(ev)
        p = natural_price(ev["ex"])
        out["graded"] = ev["graded"]
        out["verdict"] = ev["verdict"]
        out["vcol"] = ev["vcol"]
        out["price_text"] = p["text"]
        eq = equivalents(ev["ex"], p["key"])
        g, gr, go = ev["counts"]
        bits = []
        if eq:
            bits.append(f"~ {eq}")
        bits.append(f"{go} godly / {gr} great / {g} good mods")
        out["sub_text"] = "   ".join(bits)
        out["col"] = "#facc15"
        if "time-lost" in (it.get("base", "") + " " + it.get("name", "")).lower():
            out["warn"] = "Time-Lost Jewel - check exact radius and passive bonuses on live trade (F7)"
        elif ev["uncertain"]:
            out["warn"] = "Estimate from mods only - press F7 to check live trade before listing"
        if ev["combos"]:
            out["combo"] = "Combo: " + ", ".join(ev["combos"])
        n_amt, n_tag, n_key = note_amount(ev["ex"])
        out["note"] = f"{style} {n_amt} {n_tag}"
        out["note_amount"], out["note_tag"] = n_amt, n_tag
        out["unit_ex"] = ev["ex"]
        out["stack"] = 1
        out["estimate"] = True
        return out

    # unique / currency not in database
    if rarity == "Unique":
        out["price_text"] = "Not in price list"
        out["verdict"] = "UNIQUE - CHECK TRADE BEFORE LISTING"
        out["vcol"] = "#facc15"
        out["warn"] = "No daily price found for this unique. Press F7 to look it up on trade."
        out["col"] = "#facc15"
        out["note"] = ""
        out["lines"] = it["mods"]
        return out

    out["price_text"] = "No price found"
    out["verdict"] = ""
    out["sub_text"] = "This item isn't in today's price snapshot"
    out["col"] = "#d8c39e"
    out["note"] = ""
    out["lines"] = it["mods"]
    return out


def note_amount(total_ex):
    """Whole-number note for a total value. Picks the natural currency, but if
    rounding to a whole number would be far off, uses a smaller currency."""
    total_ex = max(0.0, float(total_ex))
    if UNDERCUT_ON[0]:
        total_ex *= (100 - UNDERCUT_PERCENT) / 100.0
    p = natural_price(total_ex)
    options = []
    for key, disp, plural, tag in DENOMS:
        options.append((DB.cur(key), key, tag))
    options.sort()
    ex_price = DB.cur("exalted orb")
    regal = DB.cur("regal orb")
    if 0.5 * ex_price <= regal <= 2.0 * ex_price:
        options = [o for o in options if o[1] != "regal orb"]
    chosen = None
    for val, key, tag in options:
        if key == p["key"]:
            chosen = (val, key, tag)
    if chosen is None:
        chosen = (DB.cur(p["key"]), p["key"], p["tag"])
    amt = total_ex / chosen[0]
    whole = int(round(amt))
    if whole >= 1 and abs(whole - amt) / max(amt, 1e-9) <= 0.2:
        return whole, chosen[2], chosen[1]
    # rounding would be off by more than 20%: use the largest smaller currency that gives >= 2
    smaller = [o for o in options if o[0] < chosen[0]]
    for val, key, tag in reversed(smaller):
        a = total_ex / val
        if a >= 1.5:
            return max(1, int(round(a))), tag, key
    return max(1, whole), chosen[2], chosen[1]


def finish_price(out, it, unit_ex, stack, label, info=None):
    """Attach formatted note text, currency equivalents, and undercut price to an appraisal."""
    info = info or {}
    p = natural_price(unit_ex)
    out["price_text"] = p["text"] + (" each" if stack > 1 else "")
    eq = equivalents(unit_ex, p["key"])
    sub = []
    if stack > 1:
        tot = natural_price(unit_ex * stack)
        sub.append(f"Stack of {stack}: {tot['text']}")
    if eq:
        sub.append(f"~ {eq}" + (" each" if stack > 1 else ""))
    sub.append(label)
    tr = info.get("trend")
    if tr is not None:
        sub.append(f"week {'+' if tr >= 0 else ''}{tr:.0f}%")
    if info.get("listings"):
        sub.append(f"{int(info['listings'])} listed")
    out["sub_text"] = "   ".join(sub)
    if info.get("fuzzy"):
        out["warn"] = f"Name matched approximately to '{info.get('key')}' - check it"
    total_ex = unit_ex * stack
    dv = DB.div_rate()
    if total_ex >= dv * 5:
        out["verdict"], out["vcol"] = "JACKPOT - HIGH VALUE", "#fb923c"
    elif total_ex >= dv * 0.8:
        out["verdict"], out["vcol"] = "HIGH VALUE", "#facc15"
    elif total_ex >= dv * 0.1:
        out["verdict"], out["vcol"] = "WORTH LISTING", "#5ce68a"
    else:
        out["verdict"], out["vcol"] = "", "#a8a29e"
    # the note prices the WHOLE stack, as a whole number
    n_amt, n_tag, n_key = note_amount(unit_ex * stack)
    out["note"] = f"{out['style']} {n_amt} {n_tag}"
    out["note_amount"], out["note_tag"] = n_amt, n_tag
    out["unit_ex"] = unit_ex
    out["stack"] = stack
    out["lines"] = it["mods"]
    out["col"] = "#5ce68a"
    return out



# =========================== CRAFTING ADVISOR ===============================
# Beginner-friendly crafting advice. Everything here is a guide: crafting in
# PoE 2 is random, so costs and outcomes are estimates.

CRAFT_GEAR_SLOTS = {"bow", "crossbow", "wand", "staff", "sceptre", "quarterstaff", "spear", "talisman",
                    "melee1h", "melee2h", "trap", "body", "helmet", "gloves", "boots", "shield", "focus",
                    "quiver", "amulet", "ring", "belt", "jewel"}
CRAFT_SMALL_SLOTS = {"jewel"}          # rare jewels hold 2 prefixes + 2 suffixes

# Prefix / suffix of common mods, used only when the copy is a normal Ctrl+C
# (the advanced Ctrl+Alt+C copy says it outright). "likely" because a few mods
# exist on both sides in special forms.
_SUFFIX_RX = re.compile(
    r"(to (?:Fire|Cold|Lightning|Chaos) Resistance|to all Elemental Resistances|to all Resistances|"
    r"to (?:Strength|Dexterity|Intelligence)$|to all Attributes|"
    r"increased Attack Speed|increased Cast Speed|to Level of all .*Skills|increased Rarity of Items found|"
    r"increased Critical Hit Chance|increased Critical Damage Bonus|Critical Hit Chance for Spells|"
    r"Life Regeneration|Mana Regeneration|increased Life Regeneration|increased Mana Regeneration|"
    r"reduced Attribute Requirements|of Armour also applies|Gain Deflection|reduced .* Duration on you|"
    r"Stun Threshold$|increased Stun|Life Leech|Mana Leech|Leeches .* as (?:Life|Mana)|"
    r"increased Projectile Speed|increased Skill Effect Duration|increased Cooldown Recovery|"
    r"to Accuracy Rating$|increased Accuracy|Chance to|increased Charm|increased Flask|increased Light Radius|"
    r"increased Presence|increased Area of Effect for Attacks|increased Thorns)", re.I)
_PREFIX_RX = re.compile(
    r"(to maximum Life$|to maximum Mana$|to maximum Energy Shield$|increased maximum Life|"
    r"increased Movement Speed|to Spirit$|increased Spirit|"
    r"Adds \d.* Damage|increased Physical Damage|increased (?:Fire|Cold|Lightning|Chaos) Damage|"
    r"increased Spell Damage|increased Elemental Damage|Gain .* as Extra|"
    r"^\+?\d+ to (?:Armour|Evasion Rating)$|increased (?:Armour|Evasion|Evasion Rating|Energy Shield)(?: and (?:Armour|Evasion Rating|Energy Shield))?$|"
    r"increased Armour, Evasion and Energy Shield|increased Energy Shield Recharge|^Adds \d+ to \d+)", re.I)


def craft_guess_side(line, slot):
    """'prefix' / 'suffix' / '' for a normal-copy mod line."""
    s = line.strip()
    if slot in ("wand", "staff", "focus", "sceptre") and re.search(r"to Level of all .*Spell Skills", s, re.I):
        return "prefix"
    if re.search(r"increased Energy Shield Recharge", s, re.I):
        return "suffix"
    if _SUFFIX_RX.search(s) and not re.search(r"Adds \d", s):
        return "suffix"
    if _PREFIX_RX.search(s):
        return "prefix"
    if re.search(r"to maximum Life|to maximum Mana|to maximum Energy Shield", s, re.I):
        return "prefix"
    return ""


_ADV_HDR = re.compile(
    r"^\{\s*(.*?)\b(Prefix|Suffix|Implicit|Enchant(?:ment)?|Rune|Corruption(?: Enhancement)?|Scourge|Sanctum)?\s*"
    r"(?:Modifier)?\s*(?:\"([^\"]*)\")?\s*(?:\(Tier:\s*(\d+)\))?\s*(?:[—-]\s*(.*?))?\s*\}$", re.I)


def craft_parse_mods(raw, it):
    """Return (mods, advanced). Each mod: text, lines, side, tier, kind.
    Understands the advanced copy (Ctrl+Alt+C) and falls back to a normal copy."""
    raw = (raw or "").replace("\r\n", "\n").replace("\r", "\n")
    advanced = bool(re.search(r"^\{\s*.*Modifier", raw, re.M))
    slot = slot_of(it)
    mods = []
    if advanced:
        secs = [s.strip() for s in raw.strip().split("--------") if s.strip()]
        cur = None
        started = False
        for s in secs:
            lines = [l.strip() for l in s.splitlines() if l.strip()]
            if not lines:
                continue
            if lines[0].lower().startswith(("requirements", "requires")):
                continue
            for l in lines:
                if l.startswith("{") and l.endswith("}"):
                    m = _ADV_HDR.match(l)
                    inner = l[1:-1].strip()
                    side_word = (m.group(2) or "").lower() if m else ""
                    kind = "explicit"
                    low = inner.lower()
                    if "implicit" in low:
                        kind = "implicit"
                    elif "enchant" in low:
                        kind = "enchant"
                    elif "rune" in low or "soul core" in low or "bonded" in low:
                        kind = "rune"
                    side = side_word if side_word in ("prefix", "suffix") else ""
                    tier = int(m.group(4)) if m and m.group(4) else None
                    src = ""
                    for word in ("desecrated", "crafted", "fractured", "essence"):
                        if word in low:
                            src = word
                    cur = {"text": "", "lines": [], "side": side, "tier": tier, "kind": kind,
                           "name": (m.group(3) if m else "") or "", "src": src, "header": inner}
                    if kind == "explicit":
                        mods.append(cur)
                    else:
                        mods.append(cur)
                    started = True
                    continue
                low = l.lower()
                if low in FLAG_LINES or low.startswith("note:"):
                    continue
                if cur is not None and started:
                    if re.match(r"^[A-Za-z' ]+(?:\s*\([^)]*\))?\s*:", l) and not cur["lines"]:
                        continue
                    cur["lines"].append(_clean_mod(l))
        mods = [m for m in mods if m["lines"]]
        for m in mods:
            m["text"] = " / ".join(m["lines"])
        return mods, True

    # normal copy: one line per mod (hybrid mods show as two lines - we can't tell)
    for l in it.get("implicits") or []:
        mods.append({"text": l, "lines": [l], "side": "", "tier": None, "kind": "implicit", "name": "", "src": ""})
    for l in it.get("mods") or []:
        src = ""
        if "(crafted)" in l.lower():
            src = "crafted"
        if "(desecrated)" in l.lower():
            src = "desecrated"
        if "(fractured)" in l.lower():
            src = "fractured"
        mods.append({"text": l, "lines": [l], "side": craft_guess_side(l, slot), "tier": None,
                     "kind": "explicit", "name": "", "src": src})
    return mods, False


def _craft_price(name):
    v = DB.prices.get(name.lower())
    try:
        return float(v) if v and float(v) > 0 else None
    except Exception:
        return None


def _craft_cost(names):
    total, missing = 0.0, []
    for n in names:
        p = _craft_price(n)
        if p is None:
            missing.append(n)
        else:
            total += p
    return total, missing


def _craft_money(ex, strip_tilde=False):
    """Format an Exalted Orb cost in natural currency for crafting guides."""
    if ex is None:
        return "?"
    text = natural_price(ex)["text"]
    return text.lstrip("~ ") if strip_tilde else text


# ---- currency guide -------------------------------------------------------
# name -> (what it does, when a beginner should use it, common use)
CRAFT_CURRENCY = {
    "orb of transmutation": ("Turns a normal (white) item into a magic (blue) item with 1 random modifier.",
                             "Use it on a good white base you want to craft yourself, ideally item level 75 or higher.",
                             "First step of Transmute, Augment, Regal crafting."),
    "orb of augmentation": ("Adds a second random modifier to a magic item that has only one.",
                            "Use it when your magic item's first modifier is good and you want one more.",
                            "Second step of Transmute, Augment, Regal crafting."),
    "regal orb": ("Upgrades a magic item to a rare (yellow) item and adds 1 random modifier. Existing modifiers stay.",
                  "Use it when a magic item has one or two good modifiers worth keeping.",
                  "Turns a good magic item rare so you can keep adding modifiers with Exalted Orbs."),
    "exalted orb": ("Adds 1 random modifier to a rare item that has an open prefix or suffix slot.",
                    "Use it on a rare with good modifiers and open slots. It is also the main trading currency.",
                    "Filling open slots on a promising rare. Greater and Perfect versions avoid the weakest tiers."),
    "chaos orb": ("Removes 1 random modifier from a rare item and adds 1 new random modifier.",
                  "Only on a rare that is almost good. It can remove your best modifier, so it is risky.",
                  "Trying to replace a bad modifier. Omens can steer which modifier is removed."),
    "orb of annulment": ("Removes 1 random modifier from a magic or rare item.",
                         "Rarely as a beginner: it is expensive and you cannot choose what it removes.",
                         "Opening a slot on a full rare, or removing a bad modifier (risky)."),
    "orb of alchemy": ("Upgrades a normal or magic item straight to a rare item with 4 random modifiers.",
                       "Fine for waystones or a white base. Never use it on a magic item with a good modifier: it replaces it.",
                       "Rolling waystones before maps; fast rares without step-by-step crafting."),
    "vaal orb": ("Corrupts an item with an unpredictable change. A corrupted item usually cannot be modified further.",
                 "Only on an item you are happy to lose or that you would sell anyway. Corruption is permanent.",
                 "A final gamble on a finished item, hoping for a strong corrupted bonus."),
    "divine orb": ("Rerolls the numbers of an item's modifiers, without changing which modifiers it has.",
                   "Only on very valuable items with low rolls. It is one of the most valuable currencies.",
                   "Perfecting the rolls of an expensive item; also a big trading currency."),
    "orb of chance": ("Turns a normal item into a random unique of that base, or destroys it.",
                      "Only on bases whose unique is valuable. Most of the time the item is destroyed.",
                      "Gambling for a specific valuable unique."),
    "artificer's orb": ("Adds an augment socket to a martial weapon, wand, staff or armour piece.",
                        "Use it on good gear that has no free socket, then put a rune or soul core in.",
                        "Making room for a rune on your weapon or armour."),
    "gemcutter's prism": ("Improves the quality of a skill gem.",
                          "Use it on your main skill gem once you are happy with it.",
                          "Adding quality to your main skill."),
    "glassblower's bauble": ("Improves the quality of a flask.",
                             "Use it on the life or mana flask you rely on.",
                             "Better flask recovery."),
    "armourer's scrap": ("Improves the quality of an armour piece, raising its defences.",
                         "Use it on armour you plan to keep or craft on.",
                         "More Armour, Evasion or Energy Shield on a good base."),
    "blacksmith's whetstone": ("Improves the quality of a weapon, raising its damage.",
                               "Use it on a weapon you plan to keep or craft on.",
                               "More damage on a good weapon base."),
    "scroll of wisdom": ("Identifies an unidentified item.",
                         "Use it on unidentified rares and uniques to see their modifiers.",
                         "Identifying drops."),
    "fracturing orb": ("Locks one random modifier on a rare item with at least 4 modifiers so it can never be removed.",
                       "Not for beginners: it is very expensive and the locked modifier is random.",
                       "Endgame crafting: lock the best modifier, then craft around it."),
    "hinekora's lock": ("Lets you see what the next currency would do to an item before you use it.",
                        "Not for beginners: it is one of the rarest items in the game.",
                        "Making an expensive gamble, like a Vaal Orb, safe."),
    "mirror of kalandra": ("Creates a mirrored copy of an item. The copy cannot be modified.",
                           "Never use it as a beginner. It is the rarest currency in the game.",
                           "Copying perfect items; the top trading currency."),
}
for _n, _lvl in (("greater orb of transmutation", 44), ("perfect orb of transmutation", 70)):
    CRAFT_CURRENCY[_n] = (f"Like an Orb of Transmutation, but the modifier it adds cannot be a weak tier (minimum modifier level {_lvl}).",
                          "Only worth it on a very good base; it costs much more than the normal orb.",
                          "Starting a careful craft with a stronger first modifier.")
for _n, _lvl in (("greater orb of augmentation", 44), ("perfect orb of augmentation", 70)):
    CRAFT_CURRENCY[_n] = (f"Like an Orb of Augmentation, but the added modifier cannot be a weak tier (minimum modifier level {_lvl}).",
                          "Only worth it when the magic item is already very good.",
                          "Adding a stronger second modifier to a magic item.")
CRAFT_CURRENCY["greater regal orb"] = ("Like a Regal Orb, but the added modifier cannot be the weakest tiers.",
                                       "Only when the magic item's modifiers are already great.",
                                       "Upgrading a strong magic item to rare.")
CRAFT_CURRENCY["perfect regal orb"] = ("Like a Regal Orb, but the added modifier cannot be below modifier level 50.",
                                       "Only when the magic item's modifiers are already great.",
                                       "Upgrading a strong magic item to rare.")
for _n, _lvl in (("greater exalted orb", 35), ("perfect exalted orb", 50)):
    CRAFT_CURRENCY[_n] = (f"Like an Exalted Orb, but the added modifier cannot be a weak tier (minimum modifier level {_lvl}).",
                          "Only on rares that are already valuable.",
                          "Filling an open slot on a high-value rare.")
for _n, _lvl in (("greater chaos orb", 35), ("perfect chaos orb", 50)):
    CRAFT_CURRENCY[_n] = (f"Like a Chaos Orb, but the new modifier cannot be a weak tier (minimum modifier level {_lvl}). It still removes a random modifier first.",
                          "Risky, like a Chaos Orb. Not recommended for beginners.",
                          "Replacing a bad modifier on a valuable rare.")
for _n, _s in (("lesser jeweller's orb", "3"), ("greater jeweller's orb", "4"), ("perfect jeweller's orb", "5")):
    CRAFT_CURRENCY[_n] = (f"Gives a skill gem {_s} support gem sockets.",
                          "Use it on your main skill gem so you can link more supports.",
                          "More support gems on your main skill.")

CRAFT_OMENS = {
    "omen of sinistral annulment": "your next Orb of Annulment removes only a prefix",
    "omen of dextral annulment": "your next Orb of Annulment removes only a suffix",
    "omen of greater annulment": "your next Orb of Annulment removes two modifiers",
    "omen of sinistral erasure": "your next Chaos Orb removes only a prefix",
    "omen of dextral erasure": "your next Chaos Orb removes only a suffix",
    "omen of whittling": "your next Chaos Orb removes the lowest level modifier",
    "omen of sinistral exaltation": "your next Exalted Orb adds only a prefix",
    "omen of dextral exaltation": "your next Exalted Orb adds only a suffix",
    "omen of greater exaltation": "your next Exalted Orb adds two random modifiers",
    "omen of homogenising exaltation": "your next Exalted Orb adds a modifier of the same type as one already on the item",
    "omen of catalysing exaltation": "your next Exalted Orb uses up catalyst quality to favour that type of modifier",
    "omen of sinistral coronation": "your next Regal Orb adds only a prefix",
    "omen of dextral coronation": "your next Regal Orb adds only a suffix",
    "omen of homogenising coronation": "your next Regal Orb adds a modifier of the same type as one already on the item",
    "omen of sinistral alchemy": "your next Orb of Alchemy gives the maximum number of prefixes",
    "omen of dextral alchemy": "your next Orb of Alchemy gives the maximum number of suffixes",
    "omen of sanctification": "your next Divine Orb on a rare item Sanctifies it",
    "omen of the blessed": "your next Divine Orb rerolls only implicit modifiers",
    "omen of chance": "your next Orb of Chance will not destroy the item",
    "omen of the ancients": "your next Orb of Chance upgrades the item to a random unique of the same item class",
    "omen of corruption": "your next Vaal Orb always changes the item",
    "omen of light": "your next Orb of Annulment removes only a desecrated modifier",
    "omen of sinistral crystallisation": "your next Alloy, Perfect or Corrupted Essence removes only a prefix",
    "omen of dextral crystallisation": "your next Alloy, Perfect or Corrupted Essence removes only a suffix",
    "omen of sinistral necromancy": "your next Desecration adds only a prefix",
    "omen of dextral necromancy": "your next Desecration adds only a suffix",
    "omen of abyssal echoes": "the next time you reveal desecrated modifiers you can reroll the options once",
}


def craft_currency_info(it):
    """Guide for a crafting currency / material, or None if the item is not one."""
    name = (it.get("name") or it.get("base") or "").strip()
    key = name.lower()
    rarity = it.get("rarity", "")
    cls = (it.get("cls") or "").lower()
    price = _craft_price(key)
    price_txt = _craft_money(price) + " each" if price is not None else "no price in today's snapshot"
    stack = it.get("stack") or 1
    base = {"name": name, "price": price, "price_txt": price_txt, "stack": stack}

    if key in CRAFT_CURRENCY:
        does, when, use = CRAFT_CURRENCY[key]
        return dict(base, kind="currency", does=does, when=when, use=use)
    if "essence" in key:
        if key.startswith("perfect ") or any(w in key for w in ("horror", "hysteria", "insanity", "delirium", "abyss", "essence of the breach")) and not key.startswith(("lesser", "greater")):
            does = "Removes 1 random modifier from a rare item and adds its own guaranteed modifier."
            when = "Only on a rare that can afford to lose a random modifier. Risky."
        else:
            does = "Upgrades a magic item to a rare item and adds its own guaranteed modifier."
            when = "Use it on a magic item that already has a good modifier you want to keep."
        if key.startswith("perfect ") or key in ("essence of horror", "essence of hysteria", "essence of insanity",
                                                  "essence of delirium", "essence of the abyss"):
            does = "Removes 1 random modifier from a rare item and adds its own guaranteed modifier."
            when = "Only on a rare that can afford to lose a random modifier. Risky."
        return dict(base, kind="essence", does=does, when=when,
                    use="Guaranteeing one specific modifier. The essence tooltip lists what it adds on each item type.")
    if key.startswith("omen"):
        eff = CRAFT_OMENS.get(key)
        if eff:
            does = f"While active in your inventory, {eff}."
            when = "For targeted crafting once you understand prefixes and suffixes. Many omens are expensive."
            use = "Right-click it to activate it, then use the matching currency."
        else:
            does = "An omen. Some omens change your next currency use; others help in Ritual or maps, or protect you."
            when = "Read the omen's own tooltip to see exactly what it does."
            use = "Right-click it to activate it."
        return dict(base, kind="omen", does=does, when=when, use=use)
    if "soul core" in key:
        return dict(base, kind="rune", does="A soul core: put it into an augment socket on gear to add its bonus. The bonus depends on the slot.",
                    when="Use it on gear you plan to keep. A socketed soul core cannot be taken back out.",
                    use="Adding resistances, damage or defences to finished gear.")
    if re.search(r"\brune\b", key):
        return dict(base, kind="rune", does="A rune: put it into an augment socket on a weapon or armour to add its bonus. The bonus depends on the slot.",
                    when="Use it on gear you plan to keep. A socketed rune cannot be taken back out.",
                    use="Adding resistances, damage or defences to gear.")
    if "catalyst" in key:
        if key.startswith("vaal"):
            return dict(base, kind="catalyst", does="Improves the quality of a ring or amulet, possibly above the normal maximum, with a chance to corrupt it.",
                        when="Only on jewellery you are willing to corrupt.", use="Pushing jewellery quality past 20%.")
        refined = key.startswith("refined")
        return dict(base, kind="catalyst", does=("Adds quality to a jewel. " if refined else "Adds quality to a ring or amulet. ") +
                    "The catalyst type decides which kind of modifier the quality boosts.",
                    when="Use it on jewellery with good modifiers of the matching type.",
                    use="Boosting life, resistances, attributes or damage on jewellery.")
    if "liquid" in key and "verisium" not in key or "distilled" in key:
        return dict(base, kind="emotion", does="A liquid emotion (also called a distilled emotion). Three of them instill an amulet with a notable passive skill.",
                    when="Use them once you have an amulet worth keeping.",
                    use="Getting a passive skill on your amulet without spending passive points.")
    if re.search(r"\b(jawbone|collarbone|rib|cranium)\b", key):
        return dict(base, kind="bone", does="Desecrates a rare item: it gains a hidden desecrated modifier (a random modifier is removed first if the item is full). At the Well of Souls you pick 1 of 3 revealed modifiers.",
                    when="Advanced crafting. Try it only once you are comfortable with prefixes and suffixes.",
                    use="Adding a modifier you can choose, including some that cannot roll otherwise.")
    if key.endswith("alloy"):
        return dict(base, kind="alloy", does="A Verisium alloy: removes 1 random modifier from a rare item and adds a fixed modifier that depends on the item type.",
                    when="Advanced crafting, and risky because the removed modifier is random.",
                    use="Adding a specific crafted modifier.")
    if "infuser" in key:
        return dict(base, kind="currency", does="A Vaal infuser: improves quality, with a chance of corrupting the item.",
                    when="Only on items you are willing to corrupt.", use="Quality above the normal maximum.")
    if key.endswith("shard") and any(w in key for w in ("transmutation", "regal", "artificer", "chance")):
        return dict(base, kind="currency", does="A currency shard. Several shards combine into the full orb.",
                    when="Collect them; they turn into the full currency.", use="Saving up for the full orb.")
    if rarity == "Currency" or "currency" in cls or "omen" in cls or "essence" in cls:
        return dict(base, kind="other", does="A crafting or trade material. Read its tooltip in game for the exact effect.",
                    when="Check its price here before you use or sell it.", use="")
    return None


# ---- item advice ----------------------------------------------------------
def _craft_slots_max(slot, rarity):
    if rarity == "Magic":
        return 1, 1
    if slot in CRAFT_SMALL_SLOTS:
        return 2, 2
    return 3, 3


def craft_analyse(raw, it, res):
    """Full crafting report for an item. Returns dict used by the F3 popup and the tip line."""
    flags = {line.strip().lower() for line in (raw or "").splitlines()}
    if "mirrored" in flags:
        it["mirrored"] = True
    if "sanctified" in flags:
        it["sanctified"] = True
    if "fractured item" in flags:
        it["fractured"] = True
    if "desecrated" in flags:
        it["desecrated"] = True
    rep = _craft_analyse_base(raw, it, res)
    if rep.get("kind") != "currency":
        try:
            build_craft_plan(raw, it, res, rep)
            build_craft_guide(it, res, rep)
        except Exception as e:
            print("[Craft] plan error:", e)
    return rep


def _craft_analyse_base(raw, it, res):
    """Full crafting report for an item. Returns dict used by the F3 popup and the tip line."""
    mods, advanced = craft_parse_mods(raw, it)
    slot = slot_of(it)
    rarity = it.get("rarity", "")
    explicits = [m for m in mods if m["kind"] == "explicit"]
    graded = []
    for m in explicits:
        best = ("normal", 0.0, "", 0)
        for line in m["lines"]:
            g, w, label, v = grade_mod(line, slot)
            order = {"normal": 0, "good": 1, "great": 2, "godly": 3}
            if order[g] > order[best[0]] or (order[g] == order[best[0]] and w > best[1]):
                best = (g, w, label, v)
        m["grade"] = best[0]
        graded.append(m)

    report = {"mods": mods, "advanced": advanced, "slot": slot, "rarity": rarity,
              "ilvl": it.get("ilvl") or 0, "steps": [], "verdict": "", "cost": "", "kind": "item"}

    cur = craft_currency_info(it)
    if cur:
        report.update(cur)
        report["kind"] = "currency"
        return report

    value_ex = res.get("unit_ex")
    report["value_ex"] = value_ex
    tier = value_tier(value_ex)
    report["tier"] = tier
    money = lambda ex: _craft_money(ex).lstrip("~ ")
    cost_of = lambda *names: money(_craft_cost(list(names))[0])

    if rarity == "Unique":
        report["verdict"] = "Unique items have fixed modifiers, so normal crafting orbs don't help. Check its price with F5, then sell it or use it."
        report["tip"] = "Unique: check its price with F5, then sell or use it."
        return report
    if it.get("mirrored"):
        report["verdict"] = "Mirrored items cannot be modified. Sell it or use it as it is."
        report["tip"] = "Mirrored: cannot be modified. Sell or use it."
        return report
    if it.get("sanctified"):
        report["verdict"] = "Sanctified items usually cannot be modified further. Sell it or use it as it is."
        report["tip"] = "Sanctified: usually cannot be modified further. Sell or use it."
        return report
    if it.get("corrupted"):
        report["verdict"] = "Corrupted items can't be crafted further. Sell it or use it as it is."
        report["tip"] = "Corrupted: can't be crafted further. Sell or use it."
        return report
    if it.get("unidentified"):
        report["verdict"] = "This item is unidentified. Identify it with a Scroll of Wisdom, then hold F3 again."
        report["tip"] = "Unidentified: identify it first, then check again."
        return report
    if slot not in CRAFT_GEAR_SLOTS:
        if slot == "waystone":
            report["verdict"] = ("Waystones: an Orb of Alchemy makes it rare, which usually means more monsters and more loot. "
                                 "Check the new modifiers before you run it.")
            report["cost"] = f"Orb of Alchemy: {cost_of('orb of alchemy')}"
            report["tip"] = "Waystone: Alchemy makes it rare for more loot."
        else:
            report["verdict"] = "No crafting advice for this item type."
            report["tip"] = ""
        return report

    pmax, smax = _craft_slots_max(slot, rarity)
    pre = [m for m in explicits if m["side"] == "prefix"]
    suf = [m for m in explicits if m["side"] == "suffix"]
    unknown = [m for m in explicits if not m["side"]]
    report["counts"] = (len(pre), pmax, len(suf), smax, len(unknown))
    if unknown:
        # normal copy: prefix/suffix not shown, and a hybrid modifier shows as two lines
        report["open_est"] = max(0, pmax + smax - len(explicits))
        open_p = open_s = None
    else:
        open_p = max(0, pmax - len(pre))
        open_s = max(0, smax - len(suf))
    report["open"] = (open_p, open_s)

    good = [m for m in explicits if m["grade"] in ("good", "great", "godly")]
    strong = [m for m in explicits if m["grade"] in ("great", "godly")]
    ilvl = report["ilvl"]
    value_txt = money(value_ex) if value_ex else "very little"
    exalt = cost_of("exalted orb")
    chaos_price = DB.cur("chaos orb")

    def ilvl_note():
        if ilvl >= 82:
            return ""
        if ilvl >= 75:
            return " Item level is a bit under 82, so a few of the very best tiers can't roll."
        return ""

    # ---------------- normal (white) ----------------
    if rarity == "Normal":
        base_price = None
        try:
            base_price, _, _ = DB.lookup(it)
        except Exception:
            pass
        if ilvl < 65:
            report["verdict"] = (f"Low item level ({ilvl}): the best modifiers can't roll on it. "
                                 "Fine to craft for yourself while levelling, but not worth crafting to sell.")
            report["tip"] = "Low item level: only craft it for yourself, not to sell."
            return report
        first = cost_of("orb of transmutation", "orb of augmentation", "regal orb")
        report["steps"] = [
            f"Orb of Transmutation ({cost_of('orb of transmutation')}): turns it blue (magic) with 1 random modifier.",
            "If that modifier is useful, Orb of Augmentation adds a second one. If it is junk, stop: start a new base instead.",
            f"If both are good, Regal Orb ({cost_of('regal orb')}) turns it yellow (rare) and adds 1 modifier. Don't use Alchemy: it replaces the modifiers.",
            f"Exalted Orbs ({exalt} each) fill empty slots. An Exalt only adds, it never removes a modifier.",
        ]
        report["cost"] = f"Transmute + Augment + Regal: about {first}. Each Exalted Orb: {exalt}."
        sell = ""
        if base_price and base_price >= chaos_price * 0.5:
            sell = f" Note: this base already sells for about {money(base_price)}, so selling it uncrafted may be safer."
        if ilvl < 75:
            report["verdict"] = (f"Item level {ilvl}: usable, but the top tiers need item level 75-82. "
                                 "Only craft it cheaply, and stop if the first modifiers are bad." + sell)
            report["tip"] = "Okay base, but top tiers need ilvl 75-82. Craft cheaply or sell."
        else:
            report["verdict"] = (f"Good base (item level {ilvl}): Transmute, Augment, then Regal, and Exalt the empty slots. "
                                 "Crafting is random, so check after every step." + sell)
            report["tip"] = "Good white base: Transmute, Augment, Regal, then Exalt. Check each step."
        return report

    # ---------------- magic (blue) ----------------
    if rarity == "Magic":
        n = len(explicits)
        if ilvl < 65 and not strong:
            report["verdict"] = f"Low item level ({ilvl}) magic item: not worth spending currency on. Use it or vendor it."
            report["tip"] = "Low item level magic item: use it or vendor it."
            return report
        if strong or (good and ilvl >= 70):
            if n <= 1:
                report["steps"] = [
                    f"Orb of Augmentation ({cost_of('orb of augmentation')}): adds a second modifier.",
                    "If the second modifier is bad, stop. Don't use Alchemy: it would replace the good modifier.",
                    f"If both are good, Regal Orb ({cost_of('regal orb')}) or a matching Essence turns it rare.",
                ]
                report["tip"] = "Good magic item: Augment it, then Regal if both modifiers are good."
            else:
                report["steps"] = [
                    f"Regal Orb ({cost_of('regal orb')}): turns it rare, keeps both modifiers and adds 1.",
                    "Or use an Essence that adds a modifier buyers want (like a resistance).",
                    f"Then Exalted Orbs ({exalt} each) fill the empty slots.",
                ]
                report["tip"] = "Good magic item: Regal (or an Essence), then Exalt."
            report["verdict"] = "Promising magic item: keep building it one step at a time." + ilvl_note()
        else:
            report["verdict"] = "No strong modifiers here: not worth spending currency on. Use it for now, or vendor/disenchant it."
            report["tip"] = "Weak magic item: not worth crafting."
        return report

    # ---------------- rare (yellow) ----------------
    if rarity == "Rare":
        if open_p is not None:
            open_total = open_p + open_s
            slots_txt = f"{open_p} empty prefix slot{'s' if open_p != 1 else ''}, {open_s} empty suffix slot{'s' if open_s != 1 else ''}"
        else:
            open_total = report.get("open_est", 0)
            slots_txt = f"about {open_total} empty slot{'s' if open_total != 1 else ''}"
        report["slots_txt"] = slots_txt
        valuable = tier == "red" or (value_ex or 0) >= DB.div_rate()

        if valuable or len(strong) >= 3:
            report["verdict"] = (f"Already valuable (about {value_txt}): sell it or use it. "
                                 "More crafting rarely adds much and can waste currency.")
            if open_total >= 1:
                report["steps"] = [f"Optional: one Exalted Orb ({exalt}) can only add a modifier, never remove one. Check the price first."]
            report["tip"] = "Already valuable: sell or use it rather than crafting more."
            return report

        if len(strong) >= 1 and open_total == 0:
            annul = cost_of("orb of annulment")
            report["steps"] = [
                f"Safest: sell it as it is (about {value_txt}) or use it.",
                f"Risky: Orb of Annulment ({annul}) removes 1 random modifier. It can remove your best one.",
            ]
            report["verdict"] = ("This rare is full, and it has good modifiers mixed with weaker ones. "
                                 "For a beginner, selling is the safe choice. Annulment is a gamble.")
            report["tip"] = "Full rare with good mods: sell it; Annulment is a gamble."
            return report

        if open_total >= 1 and (strong or len(good) >= 2) and ilvl >= 70:
            report["steps"] = [
                f"Exalted Orb ({exalt}): adds 1 random modifier in an empty slot. It never removes a modifier.",
                "Look at the new modifier. If it is useful and slots remain, you can Exalt once more.",
                "Stop when it is full, or when new modifiers are weak. Then sell it or use it.",
            ]
            report["cost"] = f"{exalt} for each Exalted Orb ({slots_txt})."
            report["verdict"] = (f"Good modifiers and room for more: one Exalt is a cheap, fairly safe try. "
                                 f"It is worth about {value_txt} now. The new modifier is random." + ilvl_note())
            report["tip"] = f"Good rare with empty slots: try one Exalt ({exalt})."
            return report

        if open_total >= 1 and len(good) >= 1 and ilvl >= 70:
            report["verdict"] = (f"Decent rare with {slots_txt}. One Exalted Orb ({exalt}) is a cheap try, "
                                 "but if the result is weak, stop and sell or vendor it.")
            report["steps"] = [f"Optional: one Exalted Orb ({exalt}), then check the result."]
            report["tip"] = f"Decent rare: one Exalt ({exalt}) is a cheap try."
            return report

        report["verdict"] = "Weak rare: not worth crafting. Use it for now, or vendor/disenchant it."
        report["tip"] = "Weak rare: not worth crafting. Vendor or disenchant it."
        return report

    report["verdict"] = "No crafting advice for this item."
    return report



# ---- item-specific crafting plan (F3) --------------------------------------
LAST_GEAR = {"it": None, "raw": None, "res": None, "t": 0.0, "rep": None}
LAST_GEAR_SECONDS = 300  # "the last few minutes"


def remember_gear(raw, it, res):
    """Remember the last gear item checked with F3/F5/F11, for currency verdicts."""
    try:
        if craft_currency_info(it):
            return
        if slot_of(it) not in CRAFT_GEAR_SLOTS and it.get("rarity") not in ("Normal", "Magic", "Rare", "Unique"):
            return
        LAST_GEAR.update(it=it, raw=raw, res=res, t=time.time(), rep=None)
    except Exception:
        pass


def _cp_money(ex):
    """Short currency formatter for inline crafting steps (no leading '~ ')."""
    return _craft_money(ex, strip_tilde=True)


def _cp_cheapest(names):
    best = None
    for n in names:
        p = _craft_price(n)
        if p is not None and (best is None or p < best[1]):
            best = (n, p)
    return best


def _cp_essence_for(slot):
    """A sensible cheap Essence for this slot, with its live price."""
    if slot in WEAPON_SLOTS:
        names = ["greater essence of abrasion", "greater essence of battle", "essence of abrasion"]
        what = "physical damage"
    elif slot in ("ring", "amulet", "belt"):
        names = ["greater essence of insulation", "greater essence of grounding", "greater essence of thawing"]
        what = "a resistance"
    elif slot in ("boots",):
        names = ["greater essence of enhancement", "greater essence of insulation"]
        what = "defences or a resistance"
    else:
        names = ["greater essence of the body", "greater essence of insulation", "greater essence of enhancement"]
        what = "life or a resistance"
    got = _cp_cheapest(names)
    if not got:
        return "Essence", None, what
    return got[0].title().replace("'S", "'s"), got[1], what


def _cp_bone():
    return _cp_cheapest(["preserved jawbone", "preserved rib", "gnawed jawbone", "preserved collarbone", "gnawed rib"])


def _cp_rune(slot):
    if slot in ("ring", "amulet", "belt", "jewel", "quiver"):
        return None
    if slot in WEAPON_SLOTS:
        names = ["iron rune", "storm rune", "glacial rune", "adept rune"]
    else:
        names = ["body rune", "desert rune", "mind rune", "stone rune"]
    return _cp_cheapest(names)


def build_craft_plan(raw, it, res, rep):
    """Turn the crafting report into a short, item-specific plan.

    Adds: plan (ordered steps), options (ranked by expected value minus cost),
    waste (currencies not worth using here), verdict_label.
    """
    plan, waste, options = [], [], []
    rarity = it.get("rarity", "")
    slot = rep.get("slot") or slot_of(it)
    ilvl = rep.get("ilvl") or 0
    value = res.get("unit_ex") or 0.0
    label = "sell as-is"

    def add_option(name, why, cost, gain):
        if cost is None:
            cost = 0.0
        options.append({"name": name, "why": why, "cost": cost, "gain": gain, "net": gain - cost})

    def step(text):
        plan.append(text)

    if rarity == "Unique":
        label = "sell as-is"
        waste.append("Crafting orbs: Unique modifiers are fixed, so orbs cannot improve it.")
        rep.update(plan=plan, waste=waste, options=options, verdict_label=label)
        return rep
    if it.get("mirrored") or it.get("sanctified"):
        label = "sell as-is"
        waste.append("Any crafting currency: mirrored or sanctified items cannot be modified.")
        rep.update(plan=plan, waste=waste, options=options, verdict_label=label)
        return rep
    if it.get("corrupted"):
        label = "sell as-is"
        waste.append("Any crafting currency: corrupted items usually cannot be modified.")
        rep.update(plan=plan, waste=waste, options=options, verdict_label=label)
        return rep
    if it.get("unidentified"):
        label = "sell as-is"
        step("Scroll of Wisdom: identify it first, then check again with F3.")
        rep.update(plan=plan, waste=waste, options=options, verdict_label="identify first")
        return rep
    if slot not in CRAFT_GEAR_SLOTS:
        rep.update(plan=plan, waste=waste, options=options, verdict_label="")
        return rep

    explicits = [m for m in rep.get("mods", []) if m.get("kind") == "explicit"]
    good = [m for m in explicits if m.get("grade") in ("good", "great", "godly")]
    strong = [m for m in explicits if m.get("grade") in ("great", "godly")]
    godly = [m for m in explicits if m.get("grade") == "godly"]
    tier = value_tier(res.get("unit_ex"))
    div = DB.div_rate() or 300.0
    chaos = DB.cur("chaos orb") or 20.0
    exalt_p = _craft_price("exalted orb") or 1.0
    open_p, open_s = rep.get("open", (None, None))
    if open_p is None:
        open_total = rep.get("open_est", 0) if rarity == "Rare" else max(0, 2 - len(explicits))
    else:
        open_total = open_p + open_s
    valuable = tier == "red" or value >= div or len(godly) >= 1 and value >= div * 0.5
    sockets = int(it.get("sockets") or 0)

    # Expected value of one added random modifier, as a fraction of the item's worth.
    # Deliberately modest: most added modifiers are not the one buyers want.
    def exalt_gain():
        base = max(value, exalt_p)
        if strong:
            return base * 0.30
        if good:
            return base * 0.18
        return base * 0.06

    if rarity == "Normal":
        base_price = None
        try:
            base_price, _, _ = DB.lookup(it)
        except Exception:
            pass
        if ilvl < 65:
            label = "vendor"
            waste.append("All crafting currency: the item level is too low for the best modifiers.")
        elif base_price and base_price >= chaos * 0.5:
            label = "sell as-is"
            step(f"Sell the base as it is (about {_cp_money(base_price)}): crafting it is a gamble.")
            waste.append("Orb of Alchemy and Exalted Orbs: this base already sells well uncrafted.")
        else:
            label = "worth crafting" if ilvl >= 75 else "craft once then sell"
            t = _craft_price("orb of transmutation") or 0.25
            a = _craft_price("orb of augmentation") or 0.25
            r = _craft_price("regal orb") or 1.0
            step(f"1. Orb of Transmutation ({_cp_money(t)}): makes it magic with 1 random modifier.")
            step("2. Orb of Augmentation (" + _cp_money(a) + "): adds a second modifier, only if the first one is good.")
            step(f"3. Regal Orb ({_cp_money(r)}): makes it rare and keeps both modifiers, if both are good.")
            step(f"4. Exalted Orb ({_cp_money(exalt_p)}): fills empty slots. It only adds, never removes.")
            add_option("Orb of Transmutation", "cheap first step on a white base", t, max(value, t) * (0.8 if ilvl >= 75 else 0.3))
            waste.append("Orb of Alchemy: it skips the checks, so you cannot stop when the first modifier is bad.")
            waste.append("Chaos Orb and Orb of Annulment: nothing good to protect yet, and both can ruin a roll.")
    elif rarity == "Magic":
        n = len(explicits)
        if ilvl < 65 and not strong:
            label = "vendor"
            waste.append("All crafting currency: low item level and no strong modifier.")
        elif strong or (good and ilvl >= 70):
            label = "worth crafting"
            if n <= 1:
                a = _craft_price("orb of augmentation") or 0.25
                step(f"1. Orb of Augmentation ({_cp_money(a)}): adds a second modifier to the good one.")
                step("2. If that second modifier is bad, stop and start another base.")
                add_option("Orb of Augmentation", "adds a second modifier for very little", a, max(value, a) * 0.5)
            else:
                r = _craft_price("regal orb") or 1.0
                ename, ep, ewhat = _cp_essence_for(slot)
                step(f"1. Regal Orb ({_cp_money(r)}): makes it rare, keeps both modifiers and adds 1.")
                if ep is not None:
                    step(f"   Or {ename} ({_cp_money(ep)}): makes it rare and guarantees {ewhat}.")
                step(f"2. Then Exalted Orbs ({_cp_money(exalt_p)} each) fill the empty slots.")
                add_option("Regal Orb", "keeps both good modifiers and makes it rare", r, max(value, r) * 0.6)
                if ep is not None:
                    add_option(ename, f"guarantees {ewhat} instead of a random third modifier", ep, max(value, ep) * 0.7)
            waste.append("Orb of Alchemy: it replaces the good modifiers already on this magic item.")
            waste.append("Orb of Annulment: expensive, and it could remove the good modifier.")
        else:
            label = "vendor"
            waste.append("All crafting currency: no strong modifier to build around.")
    elif rarity == "Rare":
        if valuable or len(strong) >= 3:
            label = "sell as-is"
            if open_total >= 1 and not godly:
                step(f"Optional: one Exalted Orb ({_cp_money(exalt_p)}) can only add a modifier. Check the price first.")
            waste.append("Chaos Orb, Orb of Annulment, Essences and bones: they can remove a valuable modifier.")
            if godly:
                waste.append("Anything that removes a modifier: this item has a godly modifier worth keeping.")
        elif len(strong) >= 1 and open_total == 0:
            label = "sell as-is"
            step(f"Sell it as it is (about {_cp_money(value) if value else 'its listed worth'}).")
            annul = _craft_price("orb of annulment")
            waste.append(f"Orb of Annulment ({_cp_money(annul)}): it removes a random modifier and can hit your best one.")
            waste.append("Chaos Orb: same risk, and the new modifier is random.")
            bone = _cp_bone()
            if bone and value >= bone[1] * 3 and not godly:
                step(f"Advanced only: {bone[0].title()} ({_cp_money(bone[1])}) lets you pick 1 of 3 desecrated modifiers, but a random modifier is removed first.")
        elif open_total >= 1 and (strong or len(good) >= 2) and ilvl >= 70:
            label = "worth crafting" if strong else "craft once then sell"
            step(f"1. Exalted Orb ({_cp_money(exalt_p)}): adds 1 random modifier in an empty slot and never removes one.")
            step("2. Check the new modifier. If it is useful and a slot is still empty, you can Exalt once more.")
            step("3. Stop when it is full or the new modifiers are weak, then sell it or use it.")
            add_option("Exalted Orb", "adds a modifier without risking the good ones", exalt_p, exalt_gain())
            ge = _craft_price("greater exalted orb")
            if ge is not None:
                add_option("Greater Exalted Orb", "same as an Exalt, but avoids the weakest tiers", ge, exalt_gain() * 1.15)
            omen = _craft_price("omen of greater exaltation")
            if omen is not None and open_total >= 2:
                add_option("Omen of Greater Exaltation + Exalted Orb", "adds two modifiers at once while slots are open", omen + exalt_p, exalt_gain() * 1.6)
            bone = _cp_bone()
            if bone and strong:
                add_option(bone[0].title(), "desecration: pick 1 of 3 modifiers, good when a slot is open", bone[1], exalt_gain() * 1.3)
            rune = _cp_rune(slot)
            if rune and sockets > 0 and (strong or len(good) >= 2):
                step(f"If you will use it yourself: {rune[0].title()} ({_cp_money(rune[1])}) in the empty socket adds a bonus.")
            waste.append("Chaos Orb: it removes a random modifier, which could be a good one.")
            waste.append("Orb of Annulment: expensive, and it can remove a good modifier.")
            waste.append("Orb of Alchemy: it does nothing useful on a rare.")
        elif open_total >= 1 and len(good) >= 1 and ilvl >= 70:
            label = "craft once then sell"
            step(f"1. One Exalted Orb ({_cp_money(exalt_p)}), then check the result.")
            step("2. If the new modifier is weak, stop and sell or vendor it.")
            add_option("Exalted Orb", "one cheap try on a decent rare", exalt_p, exalt_gain())
            waste.append("Chaos Orb and Orb of Annulment: too risky for an item that is only decent.")
        else:
            label = "vendor" if value < chaos * 0.25 else "sell as-is"
            waste.append("All crafting currency: the modifiers are weak, so spending more rarely pays off.")
    else:
        label = ""

    options.sort(key=lambda o: o["net"], reverse=True)
    rep.update(plan=plan, waste=waste[:4], options=options[:4], verdict_label=label)
    return rep


_CURRENCY_USE = {
    "orb of transmutation": "Worth it on a good white base of item level 75+. Don't waste it on low item level or poor bases.",
    "orb of augmentation": "Worth it on a magic item whose first modifier is good. Don't waste it when that modifier is junk.",
    "regal orb": "Worth it on a magic item with one or two good modifiers. Don't waste it on a weak magic item.",
    "exalted orb": "Worth it on a good rare with empty slots. Don't waste it on weak rares or items you will vendor.",
    "chaos orb": "Worth it only on a rare that is almost good. Don't use it on a rare with a modifier you want to keep.",
    "orb of annulment": "Worth it only to open a slot on a valuable full rare. Don't waste it on cheap items.",
    "orb of alchemy": "Worth it on waystones or a white base. Don't use it on a magic item with a good modifier.",
    "vaal orb": "Worth it only on an item you are happy to lose. Don't use it on gear you need.",
    "divine orb": "Worth it on a very valuable item with low rolls. Don't waste it on ordinary items.",
    "orb of chance": "Worth it only on a base whose unique is valuable. Don't waste it otherwise: it usually destroys the item.",
}


def currency_use_line(it, rep):
    key = (it.get("name") or it.get("base") or "").strip().lower()
    if key in _CURRENCY_USE:
        return _CURRENCY_USE[key]
    kind = rep.get("kind")
    if "essence" in key:
        if key.startswith("perfect ") or key in ("essence of horror", "essence of hysteria", "essence of insanity", "essence of delirium", "essence of the abyss"):
            return "Worth it on a valuable rare that can afford to lose a random modifier. Don't waste it on cheap rares."
        return "Worth it on a magic item that already has a good modifier. Don't waste it on weak magic items."
    if key.startswith("omen"):
        return "Worth it when you want to steer one specific craft on a valuable item. Don't waste expensive omens on cheap gear."
    if re.search(r"\b(jawbone|collarbone|rib|cranium)\b", key):
        return "Worth it on a good rare where choosing 1 of 3 modifiers matters. Don't waste it on weak rares."
    if "soul core" in key or re.search(r"\brune\b", key):
        return "Worth it on gear you will keep that has an empty augment socket. Don't waste it on items you will sell soon."
    if "catalyst" in key:
        return "Worth it on a ring, amulet or jewel with good modifiers of the matching type. Don't waste it on weak jewellery."
    if key.endswith("alloy"):
        return "Worth it on a good rare when you want its fixed modifier. Don't waste it: it removes a random modifier."
    if "greater" in key or "perfect" in key:
        return "Worth it on a strong item where avoiding weak tiers matters. Don't waste it on ordinary bases."
    return "Check the price before you use or sell it. Don't spend it on items you would vendor."


def currency_last_item_verdict(it):
    """Direct verdict for a currency against the last gear item, or ''."""
    last = LAST_GEAR.get("it")
    if not last or time.time() - LAST_GEAR.get("t", 0) > LAST_GEAR_SECONDS:
        return ""
    name = last.get("name") or last.get("base") or "item"
    key = (it.get("name") or it.get("base") or "").strip().lower()
    rarity = last.get("rarity", "")
    rep = LAST_GEAR.get("rep")
    if rep is None:
        try:
            rep = craft_analyse(LAST_GEAR.get("raw") or "", last, LAST_GEAR.get("res") or {})
            LAST_GEAR["rep"] = rep
        except Exception:
            rep = {}
    plan_label = rep.get("verdict_label", "")
    good_target = plan_label in ("worth crafting", "craft once then sell")
    why_bad = {
        "sell as-is": "that item is better sold as it is",
        "vendor": "that item is not worth spending currency on",
        "identify first": "identify that item first",
    }.get(plan_label, "it does not fit that item")

    ok = False
    reason = why_bad
    if last.get("corrupted") or rarity == "Unique":
        ok, reason = False, "that item cannot be improved with crafting currency"
    elif "transmutation" in key and "shard" not in key:
        ok = rarity == "Normal" and good_target
        reason = "it is a white base worth starting" if ok else ("it is not a white base" if rarity != "Normal" else why_bad)
    elif "augmentation" in key:
        ok = rarity == "Magic" and good_target
        reason = "it is a magic item worth a second modifier" if ok else ("it is not a magic item" if rarity != "Magic" else why_bad)
    elif "regal" in key or ("essence" in key and not key.startswith("perfect ") and key not in ("essence of horror", "essence of hysteria", "essence of insanity", "essence of delirium", "essence of the abyss")):
        ok = rarity == "Magic" and good_target
        reason = "it is a promising magic item to make rare" if ok else ("it is not a magic item" if rarity != "Magic" else why_bad)
    elif "exalt" in key and "omen" not in key:
        ok = rarity == "Rare" and plan_label in ("worth crafting", "craft once then sell")
        reason = "it is a good rare with room for another modifier" if ok else ("it is not a rare" if rarity != "Rare" else why_bad)
    elif "alchemy" in key:
        ok = rarity == "Normal" and good_target
        reason = "it is a white base" if ok else "Alchemy is not the best choice for that item"
    elif "chaos" in key or "annulment" in key or key.startswith("perfect essence") or key in ("essence of horror", "essence of hysteria", "essence of insanity", "essence of delirium", "essence of the abyss"):
        ok = False
        reason = "it removes a random modifier, which is risky on that item"
    elif "vaal" in key:
        ok = False
        reason = "corruption is permanent, so it is not worth it unless you accept losing the item"
    elif "rune" in key or "soul core" in key:
        ok = int(last.get("sockets") or 0) > 0 and plan_label != "vendor"
        reason = "it has an empty socket" if ok else "no empty socket is shown, or the item is not worth it"
    elif re.search(r"\b(jawbone|collarbone|rib|cranium)\b", key):
        ok = rarity == "Rare" and plan_label == "worth crafting"
        reason = "it is a good rare" if ok else why_bad
    elif key.startswith("omen"):
        ok = rarity in ("Rare", "Magic") and plan_label == "worth crafting"
        reason = "it is a promising item" if ok else why_bad
    else:
        ok = good_target
        reason = "that item is worth crafting" if ok else why_bad
    verdict = "worth it" if ok else "not worth it"
    return f"On your last item ({name}): {verdict} - {reason}"



def _guide_rating(m, slot):
    """Plain rating for one explicit mod, judged for this item class.

    Ratings stay cautious: a mod is called weak only when it is filler for
    that slot. Uncertain cases say to check trade.
    """
    text = m.get("text") or ""
    grade = m.get("grade") or "normal"
    low = text.lower()
    weapon = slot in WEAPON_SLOTS
    caster = slot in CASTER_WEAPONS
    attack_weapon = weapon and not caster
    armour = slot in ("body", "helmet", "gloves", "boots", "shield")
    jewellery = slot in ("ring", "amulet", "belt")

    if weapon and re.search(r"to (strength|dexterity|intelligence)$", low):
        return "weak replace", "filler on a weapon"
    if attack_weapon and re.search(r"spell damage|to level of all spell|cast speed", low):
        return "weak replace", "spell modifier on an attack weapon"
    if caster and re.search(r"adds \d+ to \d+ physical damage", low) and "spell" not in low:
        return "ok", "attack damage on a caster weapon; check trade"
    if slot == "boots" and "movement speed" in low:
        if grade in ("good", "great", "godly"):
            return "great keep", "movement speed on boots"
        return "ok", "movement speed, but a low roll"
    if slot != "boots" and "movement speed" in low and armour:
        return "weak replace", "movement speed is mainly for boots"
    if armour and re.search(r"adds \d+ to \d+ .*damage", low):
        return "weak replace", "added damage is filler on armour"
    if jewellery and re.search(r"adds \d+ to \d+ physical damage", low):
        return "ok", "added damage on jewellery helps some attack builds; check trade"
    if slot in ("flask", "charm") and re.search(r"duration|charges|recovery", low):
        if grade in ("great", "godly"):
            return "great keep", "flask or charm uptime"
        return "ok", "useful flask or charm modifier"
    if slot == "jewel" and re.search(r"increased .*damage|critical|maximum life|maximum energy shield", low):
        if grade in ("great", "godly", "good"):
            return "great keep", "useful jewel modifier"
    if slot == "quiver" and re.search(r"projectile|bow|arrow|attack speed|adds \d+ to \d+", low):
        if grade in ("great", "godly"):
            return "great keep", "useful quiver modifier"
        if grade == "good":
            return "ok", "useful quiver modifier, not top tier"
    if slot == "focus" and re.search(r"spell|energy shield|cast speed", low):
        if grade in ("great", "godly"):
            return "great keep", "useful focus modifier"
    if weapon and re.search(r"adds \d+ to \d+ physical damage", low):
        if grade in ("great", "godly"):
            return "great keep", "flat physical damage"
        if grade == "good":
            return "ok", "flat physical, but a low roll"
        return "ok", "flat physical, low roll"
    if weapon and re.search(r"adds \d+ to \d+ (fire|cold|lightning) damage", low):
        if grade in ("great", "godly"):
            return "ok", "elemental damage helps some builds; check trade"
        return "ok", "small elemental roll; check trade if unsure"
    if "level of all" in low and "skills" in low:
        if caster and "spell" in low:
            return "great keep", "spell skill levels"
        if attack_weapon and "spell" in low:
            return "weak replace", "spell skill levels on an attack weapon"
        return "great keep", "skill levels are valuable"
    if (armour or jewellery) and re.search(r"to maximum life|resistance", low):
        if grade in ("great", "godly"):
            return "great keep", "life or resistance"
        if grade == "good":
            return "ok", "life or resistance, not top tier"
    if grade == "godly":
        return "great keep", "godly roll"
    if grade == "great":
        return "great keep", "strong roll"
    if grade == "good":
        return "ok", "useful, not top tier"
    return "weak replace", "low value for this item"


def _rate_endgame_mod(text, kind):
    """Rate one modifier on a Waystone or Tablet."""
    low = (text or "").lower()
    if kind == "waystone":
        if re.search(r"quantity of items found|rarity of items found|pack size|rare monsters|waystone drop chance", low):
            return "great keep", "more loot or Waystone sustain"
        if re.search(r"reflect|cannot regenerate|less recovery|extra damage as|critical strike|penetrates", low):
            return "ok", "dangerous map modifier; check your build"
        return "ok", "standard Waystone modifier"
    # tablet
    if re.search(r"quantity of items found|rarity of items found|pack size|rare monsters|additional (?:breach|ritual|shrine|strongbox|essence|boss)", low):
        return "great keep", "high-demand Tablet modifier"
    return "ok", "filler Tablet modifier"


def _jewel_hint(base):
    """Short colour-specific modifier hint for PoE 2 1.0 jewels."""
    low = (base or "").lower()
    if "time-lost" in low:
        return "Time-Lost jewel: boosts nearby passives. Always check live trade (F7) before crafting."
    if "ruby" in low:
        return "Ruby jewel: best mods are Fire/Physical/Melee damage, Armour, Block, or Rage."
    if "emerald" in low:
        return "Emerald jewel: best mods are Lightning/Projectile damage, Attack Speed, or Crit Damage."
    if "sapphire" in low:
        return "Sapphire jewel: best mods are Cold/Spell damage, Energy Shield, Cast Speed, or Crit Damage."
    return "Jewels ignore item level: every jewel modifier rolls from item level 1."


def build_craft_guide(it, res, rep):
    """Compact per-item crafting guide lines for the F3 gear view."""
    if rep.get("kind") == "currency":
        return rep
    slot = rep.get("slot") or slot_of(it)
    rarity = it.get("rarity", "")
    ilvl = rep.get("ilvl") or it.get("ilvl") or 0
    value = res.get("unit_ex")
    value_txt = res.get("price_text") or (_cp_money(value) if value else "unknown")
    base = it.get("base") or it.get("name") or "this item"
    exalt = _cp_money(_craft_price("exalted orb"))
    alch = _cp_money(_craft_price("orb of alchemy"))
    vaal = _cp_money(_craft_price("vaal orb"))
    div_orb = _cp_money(_craft_price("divine orb"))
    div_rate = DB.div_rate() or 300.0

    # ---- Dedicated F3 guide: Waystones ----
    if slot == "waystone":
        tier = it.get("tier") or 0
        explicits = [m for m in rep.get("mods", []) if m.get("kind") == "explicit"]
        mods_out = []
        good_n = 0
        for m in explicits:
            rating, why = _rate_endgame_mod(m.get("text"), "waystone")
            if rating == "great keep":
                good_n += 1
            mods_out.append({"text": m.get("text") or "", "side": "", "tier": "", "rating": rating, "why": why})
        n_mods = len(explicits)
        if it.get("unidentified"):
            verdict = f"Identify first: Waystone Tier {tier or '?'}, worth {value_txt}. Unidentified Waystones cannot open a map."
            how = ["Scroll of Wisdom: identify it first, then hold F3 again."]
            stop = "Stop: identify before running or selling."
        elif tier >= 16:
            verdict = f"Sell it: Waystone Tier {tier}, worth {value_txt}. Rare Tier 16 (Vaal-only). Worth selling on trade."
            how = ["Check live trade (F7) before running it; Tier 16 Waystones sell well."]
            stop = "Stop: corrupted Tier 16 cannot be crafted further."
        elif tier >= 15 and rarity in ("Normal", "Magic"):
            verdict = f"Worth crafting: Waystone Tier {tier}, worth {value_txt}. Roll it rare for more loot and Tablet slots."
            how = [
                f"Orb of Alchemy ({alch}): make it rare, then Exalted Orb ({exalt}) to 6 modifiers to open all 3 Tablet slots.",
                f"Optional gamble: Vaal Orb ({vaal}) on a Tier 15 has a 1-in-4 chance to hit Tier 16.",
            ]
            stop = "Stop once it has 6 modifiers (3 Tablet slots), then run or sell."
        elif tier >= 15 and n_mods < 6 and not it.get("corrupted"):
            verdict = f"Craft or run: Waystone Tier {tier}, worth {value_txt}. {n_mods} modifiers now; 6 open all 3 Tablet slots."
            how = [
                f"Exalted Orb ({exalt}): fill up to 6 modifiers to unlock all 3 Tablet slots.",
                f"Optional gamble: Vaal Orb ({vaal}) for a 1-in-4 shot at Tier 16.",
            ]
            stop = "Stop at 6 modifiers, then run it or sell it."
        elif tier >= 15:
            verdict = f"Run it or sell it: Waystone Tier {tier}, worth {value_txt}. 6 modifiers open all 3 Tablet slots."
            how = ["Check dangerous modifiers before running, or list it if Rarity and Quantity are high."]
            stop = "Stop: ready to run or sell as is."
        else:
            verdict = f"Run or reforge: Waystone Tier {tier or '?'}, worth {value_txt}. Save Exalted Orbs for Tier 15."
            how = ["Run it for progression, or reforge 3 of the same tier into 1 higher tier."]
            stop = "Stop: do not spend expensive currency on low-tier Waystones."
        rep["guide"] = {
            "verdict": verdict,
            "mods": mods_out,
            "slots": f"Waystone modifiers: {n_mods} (6 open all 3 Tablet slots)",
            "swap": "",
            "how": how,
            "stop": stop,
        }
        return rep

    # ---- Dedicated F3 guide: Tablets ----
    if slot == "tablet":
        explicits = [m for m in rep.get("mods", []) if m.get("kind") == "explicit"]
        mods_out = []
        good_n = 0
        for m in explicits:
            rating, why = _rate_endgame_mod(m.get("text"), "tablet")
            if rating == "great keep":
                good_n += 1
            mods_out.append({"text": m.get("text") or "", "side": "", "tier": "", "rating": rating, "why": why})
        if rarity in ("Normal", "Magic") and len(explicits) < 2 and not it.get("corrupted"):
            verdict = f"Worth crafting: {base}, worth {value_txt}. Roll for Quantity, Rarity, or Pack Size."
            how = ["Use Orb of Transmutation and Orb of Augmentation to aim for Item Quantity, Item Rarity, or Pack Size."]
            stop = "Stop after Augment: sell if it hits Quantity or Rarity, otherwise use it."
        elif good_n >= 2:
            verdict = f"Run it or sell it: {base}, worth {value_txt}. Solid Tablet for the Map Device."
            how = ["Press F7 to check live trade before listing, or pair it with a 6-mod Tier 15 Waystone."]
            stop = "Stop: don't touch, sell now or run in a juiced map."
        elif good_n == 1:
            verdict = f"Run it or sell it: {base}, worth {value_txt}. Solid Tablet for the Map Device."
            how = ["Multiple Tablets of the same type stack in the Map Device."]
            stop = "Stop: do not spend Chaos or Annulment on Tablets."
        else:
            verdict = f"Use as filler: {base}, worth {value_txt}. Weak Tablet modifiers."
            how = ["Use it as filler in the Map Device or sell cheap. Do not spend currency on it."]
            stop = "Stop: vendor or use as filler."
        rep["guide"] = {
            "verdict": verdict,
            "mods": mods_out,
            "slots": f"Tablet modifiers: {len(explicits)}",
            "swap": "",
            "how": how,
            "stop": stop,
        }
        return rep

    # ---- Dedicated F3 guide: Unique variants ----
    if rarity == "Unique":
        sockets = int(it.get("sockets") or 0)
        corrupted = bool(it.get("corrupted"))
        if corrupted and sockets >= 2:
            verdict = f"Sell as is: {it.get('name') or base}, worth {value_txt}. Corrupted variant with {sockets} sockets — check trade (F7)."
            how = ["Extra augment sockets from corruption can multiply a Unique's price above the daily average."]
            stop = "Stop: corrupted items cannot be modified. Check live trade (F7) before listing."
        elif corrupted:
            verdict = f"Sell as is: {it.get('name') or base}, worth {value_txt}. Corrupted Unique — check trade (F7)."
            how = ["Check the corruption implicit on live trade (F7) before listing at the daily average."]
            stop = "Stop: corrupted items cannot be modified."
        elif (value or 0) >= div_rate * 2:
            verdict = f"Sell as is: {it.get('name') or base}, worth {value_txt}. High-value Unique — check roll quality."
            how = [
                f"Divine Orb ({div_orb}): only worth it if key numeric rolls are near the bottom of their range.",
                f"Vaal Orb ({vaal}): endgame gamble for an extra socket or implicit; can brick resale value.",
            ]
            stop = "Stop: don't touch, sell now unless you are purposely gambling."
        else:
            verdict = f"Sell as is: {it.get('name') or base}, worth {value_txt}. Unique modifiers are fixed."
            how = ["Skip crafting orbs: Unique modifiers cannot be improved with Exalted or Chaos Orbs."]
            stop = "Stop: sell as is or use it."
        rep["guide"] = {
            "verdict": verdict,
            "mods": [],
            "slots": "",
            "swap": "",
            "how": how,
            "stop": stop,
        }
        return rep

    lines = []
    mods_out = []

    label = (rep.get("verdict_label") or "").strip()
    shown = {
        "worth crafting": "Worth crafting",
        "craft once then sell": "Craft once then sell",
        "sell as-is": "Sell as is",
        "vendor": "Vendor",
        "identify first": "Identify first",
    }.get(label, "Check trade")

    reason_bits = [base]
    if ilvl:
        reason_bits.append(f"item level {ilvl}")
    reason_bits.append(f"worth {value_txt}")
    if ilvl and ilvl < 65 and slot != "jewel":
        reason = "low item level, so the best tiers cannot roll"
    elif label == "sell as-is":
        reason = "don't touch, sell now"
    elif label == "vendor":
        reason = "vendor it"
    elif label == "worth crafting":
        reason = "good base and room to improve"
    elif label == "craft once then sell":
        reason = "one Exalt here is a coin flip worth taking"
    else:
        reason = "check trade before spending currency"
    verdict = f"{shown}: {', '.join(reason_bits)}. {reason}."

    explicits = [m for m in rep.get("mods", []) if m.get("kind") == "explicit"]
    swap = None
    for m in explicits:
        rating, why = _guide_rating(m, slot)
        side = m.get("side") or "?"
        tier = f"T{m['tier']}" if m.get("tier") else "T?"
        side_txt = {"prefix": "Prefix", "suffix": "Suffix"}.get(side, "Prefix/suffix ?")
        mods_out.append({
            "text": m.get("text") or "",
            "side": side_txt,
            "tier": tier,
            "rating": rating,
            "why": why,
        })
        if rating == "weak replace" and (swap is None or side == "suffix"):
            swap = mods_out[-1]

    open_p, open_s = rep.get("open", (None, None))
    if rarity == "Rare":
        if open_p is None:
            slots = f"Open slots: about {rep.get('open_est', 0)} (prefix/suffix unknown on a normal copy)"
        else:
            slots = f"Open slots: {open_p} prefix, {open_s} suffix"
    elif rarity == "Magic":
        slots = f"Magic item: {len(explicits)} modifier{'s' if len(explicits) != 1 else ''}"
    else:
        slots = ""

    if swap:
        swap_line = f"Swap first: {swap['text']} ({swap['side']}, {swap['tier']}) - {swap['why']}"
    elif open_p or open_s:
        swap_line = "Nothing weak to swap: fill an open slot instead"
    else:
        swap_line = "No weak modifier stands out. Check trade before changing it."

    how = []
    exalt = _cp_money(_craft_price("exalted orb"))
    chaos = _cp_money(_craft_price("chaos orb"))
    annul = _cp_money(_craft_price("orb of annulment"))
    whittle = _craft_price("omen of whittling")
    dex_annul = _craft_price("omen of dextral annulment")
    sin_annul = _craft_price("omen of sinistral annulment")
    dex_erase = _craft_price("omen of dextral erasure")
    sin_erase = _craft_price("omen of sinistral erasure")

    if rarity == "Normal":
        for st in (rep.get("plan") or [])[:4]:
            how.append(st)
    elif rarity == "Magic":
        for st in (rep.get("plan") or [])[:3]:
            how.append(st)
    elif rarity == "Rare":
        has_open = (open_p or 0) + (open_s or 0) > 0 if open_p is not None else (rep.get("open_est") or 0) > 0
        if has_open and label in ("worth crafting", "craft once then sell"):
            how.append(f"Open slot: Exalted Orb ({exalt}) adds 1 random modifier and never removes one.")
        elif has_open and label == "sell as-is":
            how.append(f"Optional: one Exalted Orb ({exalt}) only adds a modifier. Check the price first.")
        if swap and label not in ("vendor",):
            side = swap["side"]
            item_value = value or 0
            if side == "Suffix" and dex_annul:
                extra = " Costs more than this item is worth." if dex_annul > item_value else ""
                how.append(f"Remove that suffix: Omen of Dextral Annulment ({_cp_money(dex_annul)}) + Orb of Annulment ({annul}). Still random among suffixes.{extra}")
            elif side == "Prefix" and sin_annul:
                extra = " Costs more than this item is worth." if sin_annul > item_value else ""
                how.append(f"Remove that prefix: Omen of Sinistral Annulment ({_cp_money(sin_annul)}) + Orb of Annulment ({annul}). Still random among prefixes.{extra}")
            if whittle:
                extra = " Costs more than this item is worth." if whittle > item_value else ""
                how.append(f"Omen of Whittling ({_cp_money(whittle)}) + Chaos Orb ({chaos}): removes the lowest level modifier, then adds one. Check trade if unsure.{extra}")
            how.append(f"Chaos Orb ({chaos}) or Orb of Annulment ({annul}) alone: removes a random modifier. Can hit a keeper.")
        if not how:
            for st in (rep.get("plan") or [])[:2]:
                how.append(st)
            if rep.get("waste"):
                how.append("Skip: " + rep["waste"][0])

    if slot == "jewel":
        how.append(_jewel_hint(base))
    if it.get("fractured") and label not in ("vendor",):
        how.append("Fractured modifier: it stays. Do not spend currency hoping to remove it.")
    if it.get("desecrated"):
        how.append("Desecrated modifier: a bone already marked this item. Check trade before changing it.")
    quality = it.get("quality") or 0
    if rarity in ("Normal", "Magic", "Rare") and 0 < quality < 20 and not it.get("corrupted") and slot in CRAFT_GEAR_SLOTS:
        how.append("Quality is under 20%. Add quality before selling if you will keep or list it.")
    sockets = it.get("sockets") or 0
    if sockets and rarity in ("Normal", "Magic", "Rare") and label != "vendor":
        how.append("Socket shown: a rune or soul core is worth it only if you will keep this item.")

    if label == "sell as-is":
        stop = "Stop: sell as is. Do not risk a keeper modifier."
    elif label == "vendor":
        stop = "Stop: vendor it. Do not spend currency."
    elif label == "worth crafting":
        stop = "Stop when the weak modifier is gone or the new modifier is weak, then sell or use it."
    elif label == "craft once then sell":
        stop = "Stop after one try, then sell."
    else:
        stop = "Stop and check trade if you are unsure."

    # If the item has a weak mod and is not already a jackpot, crafting can be worth it.
    if swap and label == "sell as-is" and (value or 0) < (DB.div_rate() or 300) * 3:
        pass

    rep["guide"] = {
        "verdict": verdict,
        "mods": mods_out,
        "slots": slots,
        "swap": swap_line,
        "how": how[:6],
        "stop": stop,
    }
    return rep


def craft_tip(raw, it, res):
    """Return a concise one-line crafting hint for the main price popup."""
    try:
        rep = craft_analyse(raw, it, res)
    except Exception:
        return ""
    if rep.get("kind") == "currency":
        line = currency_use_line({"name": rep.get("name", "")}, rep)
        return f"Crafting tip: {line}"
    label = (rep.get("verdict_label") or "").strip()
    nice = {"worth crafting": "Worth crafting", "craft once then sell": "Craft once then sell",
            "sell as-is": "Sell as is", "vendor": "Vendor", "identify first": "Identify first"}.get(label, "")
    if rep.get("options"):
        best = rep["options"][0]
        tip = f"Next: {best['name']} ({_cp_money(best.get('cost'))})"
    elif rep.get("plan"):
        tip = rep["plan"][0]
    elif rep.get("waste"):
        tip = "Skip: " + rep["waste"][0]
    else:
        tip = rep.get("tip") or rep.get("verdict") or ""
    if nice and tip:
        tip = nice + ". " + tip
    elif nice:
        tip = nice
    if not tip:
        return ""
    full = f"Crafting tip: {tip}  (F3 for details)"
    translated = tr(full) if "tr" in globals() else full
    if translated != full:
        return translated
    if len(tip) > 90:
        tip = tip[:87].rstrip() + "..."
    return f"Crafting tip: {tip}  (F3 for details)"


# ================================== UI ======================================
import tkinter as tk
from tkinter import ttk
import math
import pyperclip
import keyboard

UI_BG = "#070706"
TREND_COLOURS = {"up": "#5aff82", "down": "#ff4646", "flat": "#a39d92"}
WAYSTONE_COLOURS = {
    "RUN": "#5aff82",
    "RUN CAREFULLY": "#f0d060",
    "SKIP": "#ff9628",
    "SELL": "#ff4646",
}
UI_EDGE = "#211a13"
UI_BORDER = "#6a5539"
UI_BRONZE = "#a58a61"
UI_GOLD = "#d9c79f"
UI_GREY = "#918b80"
UI_BLUE = "#8888ff"
UI_WARN = "#bd8d5b"
UI_BUTTON = "#100e0c"

GRADE_STYLE = {
    "godly": ("#dfbc80", UI_BG, "normal", "GODLY"),
    "great": ("#c9ae80", UI_BG, "normal", "GREAT"),
    "good": ("#8888ff", UI_BG, "normal", "GOOD"),
    "normal": ("#8888ff", UI_BG, "normal", ""),
}
RARITY_STYLE = {"Unique": ("#af6025", "#2b1b10"), "Rare": ("#ffff77", "#26230f"),
                "Magic": ("#8888ff", "#161630"), "Currency": ("#aa9e82", "#211e17"),
                "Gem": ("#1ba29b", "#0f2523"), "Normal": ("#c8c8c8", "#1e1d1b")}
NOTE_TAGS = [(tag, disp) for key, disp, plural, tag in DENOMS]
TAG_TO_KEY = {tag: key for key, disp, plural, tag in DENOMS}


def _ui_mix(a, b, t):
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ca, cb))


def _ui_divider(parent, diamond=True, background=UI_BG):
    """Centred tooltip divider that fades out towards both ends."""
    h = 9 if diamond else 3
    c = tk.Canvas(parent, width=1, height=h, bg=background, bd=0, highlightthickness=0)

    def draw(event):
        w = event.width
        c.delete("all")
        if w < 20:
            return
        mid = w / 2.0
        half = (w * 0.86) / 2.0
        y = h // 2
        left = mid - half
        step = 4
        pos = 0.0
        while pos < half * 2:
            end = min(half * 2, pos + step)
            centre = (pos + end) / 2.0
            dist = abs(centre - half)
            if not diamond or dist > 8:
                fade = max(0.0, 1.0 - dist / half)
                col = _ui_mix(background, getattr(c, "_divider_colour", "#554b3e"), min(1.0, fade * 1.5))
                c.create_line(left + pos, y, left + end, y, fill=col, width=1)
            pos = end
        if diamond:
            c.create_polygon(mid, y - 3, mid + 3, y, mid, y + 3, mid - 3, y,
                             fill="#6b563c", outline="#6b563c")
    c.bind("<Configure>", draw)
    c._draw_divider = draw
    c._divider_colour = "#554b3e"
    c.pack(fill="x", pady=1)
    return c



def _ui_set_line(c, colour):
    c._divider_colour = colour
    w = c.winfo_width()
    c.delete("all")
    if w > 1:
        class _E:
            width = w
        c._draw_divider(_E())


# How far (as a fraction of screen height) the popup sits from the cursor,
# so it lands beside the game tooltip. Raise it if they still overlap.
POPUP_GAP_FRACTION = 0.42  # default; the settings window can change popup_gap_fraction


# ============================ PANEL LAYOUT ==================================
PANEL_MARGIN = 16
PANEL_POSITIONS = [
    ("tooltip", "Beside tooltip"),
    ("top-left", "Top-left"),
    ("top-right", "Top-right"),
    ("bottom-left", "Bottom-left"),
    ("bottom-right", "Bottom-right"),
    ("centre", "Centre"),
    ("custom", "Custom"),
]
PANEL_MIN_SIZE = {"popup": (320, 240), "craft": (360, 260), "ledger": (520, 300), "guide": (620, 420), "exchange": (540, 400), "tracker": (520, 380), "strip": (220, 34)}
PANEL_ALPHA = {"popup": "popup_alpha", "craft": "craft_alpha", "ledger": "ledger_alpha", "guide": "guide_alpha", "exchange": "exchange_alpha", "tracker": "tracker_alpha", "strip": "strip_alpha"}


def _setting_number(key, lo, hi, default):
    """Read a numeric setting safely and keep it within its allowed range."""
    try:
        value = float(SETTINGS.get(key, default))
        if not math.isfinite(value):
            raise ValueError
    except (TypeError, ValueError):
        value = default
    return max(lo, min(hi, value))


def panel_scale(panel):
    """Return the independent size multiplier for one panel."""
    key = panel + "_scale"
    return _setting_number(key, 0.7, 2.0, SETTINGS_DEFAULTS[key])


def panel_custom_size(panel):
    """Return saved manual dimensions, or None when the panel uses automatic sizing."""
    try:
        w, h = SETTINGS.get(panel + "_width"), SETTINGS.get(panel + "_height")
        if w is None or h is None:
            return None
        w, h = float(w), float(h)
        if not math.isfinite(w) or not math.isfinite(h) or w <= 0 or h <= 0:
            return None
        mw, mh = PANEL_MIN_SIZE[panel]
        return max(mw, int(round(w))), max(mh, int(round(h)))
    except (TypeError, ValueError, OverflowError):
        return None


def panel_alpha(panel):
    """Return the independent opacity for one panel."""
    key = PANEL_ALPHA[panel]
    return _setting_number(key, 0.3, 1.0, SETTINGS_DEFAULTS[key])


def panel_position(panel):
    """Return a valid position mode for one panel."""
    key = panel + "_position"
    value = SETTINGS.get(key, SETTINGS_DEFAULTS[key])
    return value if value in dict(PANEL_POSITIONS) else SETTINGS_DEFAULTS[key]


def _geometry(x, y, w=None, h=None):
    """Build a Tk geometry string; explicit plus signs preserve negative monitor coordinates."""
    size = "" if w is None else f"{int(w)}x{int(h)}"
    return f"{size}+{int(round(x))}+{int(round(y))}"


_MONITOR_CACHE = {"time": 0.0, "monitors": None, "game": None}


def list_monitors(root):
    """Return visible monitor rectangles as (left, top, right, bottom)."""
    now = time.monotonic()
    if _MONITOR_CACHE["monitors"] and now - _MONITOR_CACHE["time"] < 0.5:
        return list(_MONITOR_CACHE["monitors"])
    monitors = []
    try:
        if os.name == "nt":
            import ctypes
            user32 = ctypes.WinDLL("user32", use_last_error=True)

            class RECT(ctypes.Structure):
                _fields_ = [(n, ctypes.c_int32) for n in ("left", "top", "right", "bottom")]

            class MONITORINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint32), ("rcMonitor", RECT),
                            ("rcWork", RECT), ("dwFlags", ctypes.c_uint32)]

            callback_type = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                                               ctypes.POINTER(RECT), ctypes.c_ssize_t)
            user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]
            user32.GetMonitorInfoW.restype = ctypes.c_int
            user32.EnumDisplayMonitors.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                                    callback_type, ctypes.c_ssize_t]
            user32.EnumDisplayMonitors.restype = ctypes.c_int

            def collect(handle, dc, rect, data):
                info = MONITORINFO()
                info.cbSize = ctypes.sizeof(MONITORINFO)
                if user32.GetMonitorInfoW(handle, ctypes.byref(info)):
                    r = info.rcMonitor
                    rect_tuple = (r.left, r.top, r.right, r.bottom)
                    if info.dwFlags & 1:
                        monitors.insert(0, rect_tuple)
                    else:
                        monitors.append(rect_tuple)
                return 1

            callback = callback_type(collect)
            user32.EnumDisplayMonitors(None, None, callback, 0)
        else:
            import subprocess
            try:
                output = subprocess.run(["xrandr", "--listmonitors"], capture_output=True,
                                        text=True, timeout=1, check=False).stdout
                for m in re.finditer(r"(\d+)/\d+x(\d+)/\d+([+-]\d+)([+-]\d+)", output):
                    w, h, x, y = map(int, m.groups())
                    item = (x, y, x + w, y + h)
                    if "*" in m.string[m.string.rfind("\n", 0, m.start()) + 1:m.start()]:
                        monitors.insert(0, item)
                    else:
                        monitors.append(item)
            except (OSError, subprocess.SubprocessError):
                pass
    except Exception:
        monitors = []
    if not monitors:
        monitors = [(0, 0, max(1, root.winfo_screenwidth()), max(1, root.winfo_screenheight()))]
    _MONITOR_CACHE["time"] = now
    _MONITOR_CACHE["monitors"] = list(monitors)
    return monitors


def monitor_for_rect(x, y, w, h, monitors):
    """Choose the monitor overlapping a rectangle most, or the nearest monitor."""
    def overlap(m):
        return max(0, min(x + w, m[2]) - max(x, m[0])) * max(0, min(y + h, m[3]) - max(y, m[1]))

    best = max(monitors, key=overlap)
    if overlap(best) > 0:
        return best
    cx, cy = x + w / 2, y + h / 2

    def distance(m):
        dx = max(m[0] - cx, 0, cx - (m[2] - 1))
        dy = max(m[1] - cy, 0, cy - (m[3] - 1))
        return dx * dx + dy * dy

    return min(monitors, key=distance)


def game_monitor(root, x=None, y=None):
    """Find the game's monitor using ordinary desktop window information."""
    monitors = list_monitors(root)
    if os.name == "nt":
        import ctypes
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)

            class RECT(ctypes.Structure):
                _fields_ = [(n, ctypes.c_int32) for n in ("left", "top", "right", "bottom")]

            user32.GetForegroundWindow.restype = ctypes.c_void_p
            user32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
            user32.FindWindowW.restype = ctypes.c_void_p
            user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
            user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(RECT)]
            user32.IsIconic.argtypes = [ctypes.c_void_p]

            def is_game(hwnd):
                if not hwnd:
                    return False
                title = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(hwnd, title, 256)
                return title.value.lower().startswith("path of exile")

            hwnd = user32.GetForegroundWindow()
            if not is_game(hwnd):
                hwnd = user32.FindWindowW("POEWindowClass", None)
                if not hwnd:
                    hwnd = user32.FindWindowW(None, "Path of Exile 2")
            if hwnd and not user32.IsIconic(hwnd):
                rect = RECT()
                if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                    monitor = monitor_for_rect(rect.left, rect.top, max(1, rect.right - rect.left),
                                               max(1, rect.bottom - rect.top), monitors)
                    _MONITOR_CACHE["game"] = monitor
                    return monitor
        except Exception:
            pass
    cached = _MONITOR_CACHE.get("game")
    if os.name == "nt" and cached in monitors:
        return cached
    if x is not None and y is not None:
        for m in monitors:
            if m[0] <= x < m[2] and m[1] <= y < m[3]:
                return m
    return monitors[0]


def clamp_panel(x, y, w, h, monitors, margin=0):
    """Keep an entire panel on one visible monitor."""
    m = monitor_for_rect(x, y, w, h, monitors)
    left, top, right, bottom = m
    mx = min(margin, max(0, (right - left - w) // 2))
    my = min(margin, max(0, (bottom - top - h) // 2))
    nx = max(left + mx, min(int(round(x)), right - w - mx))
    ny = max(top + my, min(int(round(y)), bottom - h - my))
    return int(nx), int(ny)


def anchored_position(mode, monitor, w, h, margin=PANEL_MARGIN):
    """Calculate a corner or centre position within a monitor."""
    left, top, right, bottom = monitor
    if mode in ("top-left", "bottom-left"):
        x = left + margin
    elif mode in ("top-right", "bottom-right"):
        x = right - w - margin
    else:
        x = left + (right - left - w) // 2
    if mode in ("top-left", "top-right"):
        y = top + margin
    elif mode in ("bottom-left", "bottom-right"):
        y = bottom - h - margin
    else:
        y = top + (bottom - top - h) // 2
    return clamp_panel(x, y, w, h, [monitor], margin)


def custom_panel_position(panel):
    """Return saved custom coordinates, or None if none have been saved."""
    try:
        x, y = SETTINGS.get(panel + "_x"), SETTINGS.get(panel + "_y")
        if x is None or y is None:
            return None
        x, y = float(x), float(y)
        if math.isfinite(x) and math.isfinite(y):
            return int(round(x)), int(round(y))
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def resolve_panel_position(panel, root, x, y, w, h, beside=None):
    """Resolve a panel's configured position and clamp it to visible monitors."""
    monitors = list_monitors(root)
    monitor = game_monitor(root, x, y)
    mode = panel_position(panel)
    if mode == "custom":
        saved = custom_panel_position(panel)
        if saved is not None:
            return clamp_panel(saved[0], saved[1], w, h, monitors)
        mode = SETTINGS_DEFAULTS[panel + "_position"]
    if mode == "tooltip":
        if beside is not None:
            px, py = beside
        else:
            gap = int((monitor[3] - monitor[1]) * _setting_number("popup_gap_fraction", 0.0, 1.0, 0.42))
            px = x - gap - w if x > (monitor[0] + monitor[2]) // 2 else x + gap
            py = y - h // 2
        # Prefer the monitor beside the cursor when several monitors are connected.
        return clamp_panel(px, py, w, h, [monitor], 8)
    return anchored_position(mode, monitor, w, h)




def _ui_transparency(window):
    try:
        window.attributes("-alpha", float(SETTINGS.get("ledger_alpha", 0.92)))
    except tk.TclError:
        pass


class _GameHeader:
    """Ornate, rarity-tinted header drawn entirely with standard Tk canvas shapes."""
    def __init__(self, parent, font):
        self.canvas = tk.Canvas(parent, width=1, height=64, bg=UI_BG, bd=0, highlightthickness=0)
        self.font = font
        self.title = ""
        self.base = ""
        self.fg = UI_GOLD
        self.tint = "#211e17"
        self.canvas.bind("<Configure>", self.draw)

    def set(self, title, base, fg, tint):
        self.title = canonical_source(title) if isinstance(title, str) else title
        self.base = base
        self.fg, self.tint = fg, tint
        self.draw()

    def draw(self, event=None):
        c = self.canvas
        if event is not None:
            state = (c.winfo_width(), c.winfo_height())
            if state == getattr(self, "_last_configured", None):
                return
            self._last_configured = state
        w = c.winfo_width()
        sc = getattr(self, "scale", 1.0)
        if w <= 1:
            w = int(round(BOX_W * sc))
        c.delete("all")

        # Measure text first so long names wrap without being clipped.
        t1 = c.create_text(w / 2, 0, text=tr(self.title), anchor="n", width=w - 112,
                           font=(self.font, int(round(15 * sc))), justify="center", fill=self.fg)
        b1 = c.bbox(t1) or (0, 0, 0, 22)
        h1 = b1[3] - b1[1]
        t2 = None
        h2 = 0
        if self.base:
            t2 = c.create_text(w / 2, 0, text=self.base, anchor="n", width=w - 112,
                               font=(self.font, int(round(13 * sc))), justify="center", fill=self.fg)
            b2 = c.bbox(t2) or (0, 0, 0, 20)
            h2 = b2[3] - b2[1]
        total = h1 + h2
        h = max(int(round((44 if not self.base else 64) * sc)), total + int(round(18 * sc)))
        if int(c.cget("height")) != h:
            c.config(height=h)
        top = (h - total) / 2
        c.coords(t1, w / 2, top - b1[1])
        if t2 is not None:
            c.coords(t2, w / 2, top + h1 - b2[1])

        # Smooth dark gradient, tinted by the item's rarity.
        # Draw as one image to keep the header smooth and avoid visible banding.
        key = (w, h, self.fg, self.tint)
        if getattr(self, "_image_key", None) != key:
            dark = [int(UI_BG[i:i+2], 16) for i in (1, 3, 5)]
            tint = _ui_mix(UI_BG, self.fg, .30)
            tint_rgb = [int(tint[i:i+2], 16) for i in (1, 3, 5)]
            # Generate a smaller gradient and enlarge it with Tk itself.
            sw, sh = (w + 3) // 4, (h + 1) // 2
            img = tk.PhotoImage(master=c, width=sw, height=sh)
            palette = [
                "#%02x%02x%02x" % tuple(round(u + (z - u) * q / 100) for u, z in zip(dark, tint_rgb))
                for q in range(101)
            ]
            horizontal = [
                .40 + .60 * (abs((x * 4 + 2) - w / 2) / (w / 2)) ** 2.2
                for x in range(sw)
            ]
            rows = []
            for yy in range(sh):
                v = min(h - 1, yy * 2) / max(1, h - 1)
                vertical = (1.0 - .30 * v) if v < .5 else (1.0 - v) * 1.70
                rows.append("{" + " ".join(
                    palette[min(100, round(hs * vertical * 100))] for hs in horizontal) + "}")
            img.put(" ".join(rows), to=(0, 0))
            img = img.zoom(4, 2)
            self._image = img
            self._image_key = key
        c.create_image(0, 0, image=self._image, anchor="nw")

        # Subtle embossed diamond pattern in the upper half, as on game tooltips.
        mid = h / 2
        for x in range(54, w - 48, 18):
            d = abs(x - w / 2) / (w / 2)
            pattern = _ui_mix(UI_BG, self.fg, .12 + .13 * d)
            c.create_line(x - 9, mid - 3, x, 9, x + 9, mid - 3,
                          x, mid - 3, x - 9, mid - 3, fill=pattern, width=1)

        edge = _ui_mix(UI_BG, self.fg, .62)
        faint = _ui_mix(UI_BG, self.fg, .32)
        darkcol = _ui_mix(UI_BG, self.fg, .16)
        for y, yi in ((3, 6), (h - 4, h - 7)):
            for x in range(12, w - 12, 12):
                end = min(w - 12, x + 12)
                d = abs((x + end) / 2 - w / 2) / (w / 2)
                c.create_line(x, y, end, y, fill=_ui_mix(UI_BG, edge, .65 + .35 * d))
            c.create_line(50, yi, w - 50, yi, fill=faint)

        # Mirrored curling flourishes, inset from both ends.
        sy = (h - 8) / 56.0
        for mirror in (False, True):
            def P(points):
                out = []
                for x, y in points:
                    xx = w - x if mirror else x
                    out.extend((xx, mid + y * sy))
                return out

            for sign in (-1, 1):
                c.create_line(*P([(8, sign * 27), (5, sign * 18), (7, sign * 9),
                                  (13, sign * 13), (12, sign * 22), (19, sign * 25),
                                  (27, sign * 20), (25, sign * 13), (19, sign * 14),
                                  (21, sign * 18)]),
                              smooth=True, fill=edge, width=1)
                c.create_polygon(*P([(25, sign * 9), (31, sign * 15), (43, sign * 20),
                                     (51, sign * 18), (39, sign * 13), (33, sign * 5)]),
                                 fill=darkcol, outline=faint, smooth=True)

            c.create_polygon(*P([(10, 0), (23, -12), (32, -10), (47, 0),
                                 (32, 10), (23, 12)]),
                             fill=_ui_mix(UI_BG, self.fg, .10), outline=edge, width=1)
            c.create_polygon(*P([(18, 0), (27, -6), (38, 0), (27, 6)]),
                             fill=_ui_mix(UI_BG, self.fg, .35), outline=faint)
            c.create_line(*P([(47, 0), (57, 0)]), fill=faint)

        # Text and its shadow sit above the artwork.
        for item in (t1, t2):
            if item is None:
                continue
            coords = c.coords(item)
            shadow = c.create_text(coords[0] + 1, coords[1] + 1,
                                   text=c.itemcget(item, "text"), anchor="n", width=w - 112,
                                   font=c.itemcget(item, "font"), justify="center", fill="#000000")
            c.tag_raise(shadow)
            c.tag_raise(item)


# Same value tiers and colours as the four-tier loot filter.
VALUE_TIERS = {
    "red":    ("#ff4646", "#2c0c0a", "DIVINE+"),
    "orange": ("#ff9628", "#2b1908", "CHAOS – DIVINE"),
    "purple": ("#d264ff", "#24102e", "EXALT – CHAOS"),
    "green":  ("#5aff82", "#0b2110", "AUG – EXALT"),
    "none":   ("#8a8780", "#151413", ""),
}
_TIER_DEFAULT_COLOURS = {k: v[0] for k, v in VALUE_TIERS.items()}


def tier_colour(tier):
    key = {"red": "tier_red_colour", "orange": "tier_orange_colour",
           "purple": "tier_purple_colour", "green": "tier_green_colour"}.get(tier)
    if key:
        c = str(SETTINGS.get(key) or "")
        if re.fullmatch(r"#[0-9a-fA-F]{6}", c):
            return c
    return VALUE_TIERS.get(tier, ("#8a8780",))[0]



def value_tier(ex):
    """Classify one item using current currency rates from the price snapshot."""
    if ex is None:
        return "unknown"
    try:
        ex = float(ex)
    except (TypeError, ValueError):
        return "unknown"
    if not math.isfinite(ex) or ex < 0:
        return "unknown"

    live = DB.meta.get("__tier_rates__", {}) or {}

    def rate(name):
        v = live.get(name)
        try:
            if v is not None and float(v) > 0:
                return float(v)
        except (TypeError, ValueError):
            pass
        return DB.cur(name)

    exalted = DB.cur("exalted orb")
    def custom(name):
        v = SETTINGS.get(name)
        if v is None or v == "":
            return None
        try:
            v = float(v)
        except (TypeError, ValueError):
            return None
        return v if math.isfinite(v) and v >= 0 else None

    red_min = custom("tier_red_min")
    orange_min = custom("tier_orange_min")
    purple_min = custom("tier_purple_min")
    green_min = custom("tier_green_min")
    if red_min is None and orange_min is None and purple_min is None and green_min is None:
        if ex >= rate("divine orb") * 0.999999:
            return "red"
        if ex >= rate("chaos orb") * 0.999999:
            return "orange"
        if ex > exalted * 1.005:
            return "purple"
        if ex >= rate("orb of augmentation") * 0.999999:
            return "green"
        return "none"
    # Custom thresholds are in Exalted Orbs. A missing one keeps the live default.
    if ex >= (red_min if red_min is not None else rate("divine orb") * 0.999999):
        return "red"
    if ex >= (orange_min if orange_min is not None else rate("chaos orb") * 0.999999):
        return "orange"
    if purple_min is not None:
        if ex >= purple_min:
            return "purple"
    elif ex > exalted * 1.005:
        return "purple"
    if ex >= (green_min if green_min is not None else rate("orb of augmentation") * 0.999999):
        return "green"
    return "none"



_I18N_READY = False

def _i18n_install():
    global _I18N_READY
    if _I18N_READY:
        return
    if not hasattr(tk, "Label") or not hasattr(tk, "Misc"):
        return
    _I18N_READY = True
    orig_configure = tk.Misc.configure
    def wrapped_configure(self, cnf=None, **kw):
        if isinstance(kw.get("text"), str) and not getattr(self, "_i18n_lock", False):
            source = remember_source(self, kw["text"])
            kw = dict(kw)
            kw["text"] = tr(source)
            self._rtl_shaped = False
        return orig_configure(self, cnf, **kw)
    tk.Misc.configure = wrapped_configure
    tk.Misc.config = wrapped_configure

    orig_label = tk.Label.__init__
    def label_init(self, master=None, cnf={}, **kw):
        if isinstance(kw.get("text"), str):
            self._pending_src = canonical_source(kw["text"])
            kw = dict(kw)
            kw["text"] = tr(self._pending_src)
        orig_label(self, master, cnf, **kw)
        if hasattr(self, "_pending_src"):
            self._src_text = self._pending_src
    tk.Label.__init__ = label_init

    orig_button = tk.Button.__init__
    def button_init(self, master=None, cnf={}, **kw):
        if isinstance(kw.get("text"), str):
            src = canonical_source(kw["text"])
            kw = dict(kw)
            kw["text"] = tr(src)
            orig_button(self, master, cnf, **kw)
            self._src_text = src
            return
        orig_button(self, master, cnf, **kw)
    tk.Button.__init__ = button_init

_i18n_install()


def retranslate(widget):
    if widget is None:
        return
    stack = [widget]
    while stack:
        w = stack.pop()
        try:
            stack.extend(w.winfo_children())
        except Exception:
            pass
        src = getattr(w, "_src_text", None)
        if isinstance(src, str):
            try:
                src = canonical_source(src)
                w._src_text = src
                w._rtl_shaped = False
                w._i18n_lock = True
                w.configure(text=tr(src))
            except Exception:
                pass
            finally:
                w._i18n_lock = False
    apply_fonts(widget)



# ================================= LEDGER ===================================
class Ledger:
    """Shop ledger: items you added to your shop, saved in shop_ledger.json."""
    def __init__(self):
        self.rows = []
        self.load()

    def load(self):
        try:
            with open(LEDGER_FILE, encoding="utf-8") as f:
                self.rows = json.load(f).get("rows", [])
        except Exception:
            self.rows = []

    def save(self):
        try:
            atomic_write_json(LEDGER_FILE, {"rows": self.rows})
        except Exception as e:
            print("[Ledger] could not save:", e)

    def add(self, it, res, note):
        self.rows.append({
            "name": it.get("name") or it.get("base"), "base": it.get("base"), "rarity": it.get("rarity"),
            "stack": res.get("stack", 1), "note": note, "unit_ex": res.get("unit_ex"),
            "status": "listed", "time": time.strftime("%Y-%m-%d %H:%M"),
            "item": {k: v for k, v in it.items() if isinstance(v, (str, int, float, bool, list, type(None)))},
        })
        self.save()

    def reprice(self):
        n = 0
        for row in self.rows:
            if row.get("status") != "listed":
                continue
            it = dict(row.get("item") or {})
            if not it:
                continue
            it.setdefault("mods", []); it.setdefault("implicits", [])
            if it.get("rarity") in ("Rare", "Magic") and "tablet" not in (it.get("cls") or "").lower() \
                    and not it.get("mods"):
                continue  # rare estimates depend on mods; older rows may not have them saved
            res = appraise(it)
            if res.get("note") and res["note"] != row.get("note"):
                style = row.get("note", "~price").split(" ")[0] or "~price"
                row["note"] = style + " " + " ".join(res["note"].split(" ")[1:])
                row["unit_ex"] = res.get("unit_ex")
                n += 1
        self.save()
        return n


LEDGER = Ledger()




# ============================ SETTINGS WINDOW ===============================

# ============================= SKILL GUIDE ==================================
SKILL_GUIDE_FILE = os.path.join(HERE, "skill_guide_data.json")
_SKILL_GUIDE_CACHE = None


def load_skill_guide_data():
    """Load offline patch-stamped skill guide data from skill_guide_data.json."""
    global _SKILL_GUIDE_CACHE
    if _SKILL_GUIDE_CACHE is not None:
        return _SKILL_GUIDE_CACHE
    try:
        if os.path.exists(SKILL_GUIDE_FILE):
            with open(SKILL_GUIDE_FILE, encoding="utf-8") as f:
                _SKILL_GUIDE_CACHE = json.load(f)
                return _SKILL_GUIDE_CACHE
    except Exception as e:
        print("[SkillGuide] could not load data:", e)
    _SKILL_GUIDE_CACHE = {
        "meta": {"patch": "1.0.1", "updated": "", "sources": []},
        "classes": {}, "weapons": [], "goals": [],
        "gems": {}, "passives": {}, "comparisons": [], "roadmaps": []
    }
    return _SKILL_GUIDE_CACHE


def build_profile():
    """Return the user's saved local My Build profile."""
    cls = str(SETTINGS.get("build_class") or "").strip()
    asc = str(SETTINGS.get("build_ascendancy") or "").strip()
    weapon = str(SETTINGS.get("build_weapon") or "").strip()
    goal = str(SETTINGS.get("build_goal") or "balanced").strip() or "balanced"
    try:
        level = max(1, min(100, int(float(SETTINGS.get("build_level") or 1))))
    except (TypeError, ValueError):
        level = 1
    skills = [str(s).strip() for s in (SETTINGS.get("build_skills") or []) if str(s).strip()]
    passives = [str(p).strip() for p in (SETTINGS.get("build_passives") or []) if str(p).strip()]
    updated = str(SETTINGS.get("build_updated") or "").strip()
    passive_low = {p.lower() for p in passives}
    skill_low = {s.lower() for s in skills}
    titan_passives = {"hulking form", "the molten one's gift", "skullcrusher", "split the earth"}
    is_titan = (
        asc.lower() == "titan"
        or (cls.lower() == "warrior" and weapon == "mace_2h")
        or len(passive_low & titan_passives) >= 2
    )
    has_fissure = (
        goal == "fire_fissure"
        or "volcanic fissure" in skill_low
        or "forge hammer" in skill_low
        or "split the earth" in passive_low
        or "the molten one's gift" in passive_low
    )
    return {
        "class": cls, "ascendancy": asc, "weapon": weapon, "goal": goal,
        "level": level, "skills": skills, "passives": passives, "updated": updated,
        "passive_low": passive_low, "skill_low": skill_low,
        "is_titan": is_titan, "has_fissure": has_fissure,
        "has_profile": bool(cls or asc or weapon or skills or passives or goal != "balanced"),
    }


def save_to_build(kind, name):
    """Add a skill or passive to the local My Build profile and record timestamp."""
    name = (name or "").strip()
    if not name:
        return False
    key = "build_skills" if kind == "skill" else "build_passives"
    items = list(SETTINGS.get(key) or [])
    if any(x.lower() == name.lower() for x in items):
        return False
    items.append(name)
    SETTINGS[key] = items
    SETTINGS["build_updated"] = time.strftime("%Y-%m-%d %H:%M")
    save_settings()
    return True


def _normalize_gem_name(name):
    s = (name or "").strip()
    s = re.sub(r"\s*\(Level\s+\d+\)\s*$", "", s, flags=re.I)
    s = re.sub(r"\s+Support\s*$", "", s, flags=re.I)
    return s.strip()


def lookup_gem(name):
    """Look up a gem in offline data by exact or normalized name."""
    data = load_skill_guide_data()
    gems = data.get("gems") or {}
    if not name:
        return None
    if name in gems:
        return gems[name]
    norm = _normalize_gem_name(name).lower()
    for k, v in gems.items():
        if k.lower() == norm:
            return v
    for k, v in gems.items():
        if _normalize_gem_name(k).lower() == norm:
            return v
    return None


def is_gem_item(raw, it):
    """Return True if parsed clipboard item is a Skill, Support, Spirit, or Uncut gem."""
    if not it:
        return False
    rarity = (it.get("rarity") or "").lower()
    cls = (it.get("cls") or "").lower()
    name = (it.get("name") or it.get("base") or "").strip()
    name_low = name.lower()
    if rarity == "gem" or "gem" in cls:
        return True
    if name_low.startswith(("uncut skill gem", "uncut support gem", "uncut spirit gem")):
        return True
    if lookup_gem(name) is not None and rarity in ("", "gem", "normal", "currency"):
        return True
    return False


def parse_gem_info(raw, it):
    """Extract gem name, kind and level from clipboard text without altering parse()."""
    name = (it.get("name") or it.get("base") or "").strip()
    cls = (it.get("cls") or "").lower()
    name_low = name.lower()
    gem_level = 0
    m = re.search(r"\(Level\s+(\d+)\)", name, flags=re.I)
    if m:
        gem_level = int(m.group(1))
    if not gem_level and raw:
        for pat in (r"(?:Skill|Support|Spirit)\s+Gem\s+Level\s*:\s*(\d+)",
                    r"^Level\s*:\s*(\d+)", r"^Item Level\s*:\s*(\d+)"):
            m2 = re.search(pat, raw, flags=re.I | re.M)
            if m2:
                gem_level = int(m2.group(1))
                break
    if not gem_level and it.get("ilvl"):
        gem_level = int(it["ilvl"])

    if "uncut" in name_low or "uncut" in cls:
        if "support" in name_low or "support" in cls:
            kind = "uncut_support"
        elif "spirit" in name_low or "spirit" in cls:
            kind = "uncut_spirit"
        else:
            kind = "uncut_skill"
    elif "support" in cls or name_low.endswith(" support"):
        kind = "support"
    elif "spirit" in cls:
        kind = "spirit"
    else:
        entry = lookup_gem(name)
        kind = entry["kind"] if entry else "skill"
    return {"name": name, "clean_name": _normalize_gem_name(name), "kind": kind, "level": gem_level}


def _profile_weapon_label(code):
    data = load_skill_guide_data()
    for c, label in data.get("weapons") or []:
        if c == code:
            return label
    return code or "Any weapon"


def _profile_goal_label(code):
    data = load_skill_guide_data()
    for c, label in data.get("goals") or []:
        if c == code:
            return label
    return code or "Balanced"


def _titan_advice_lines(prof, gem=None):
    """Return Titan-specific verified insights when relevant to the profile."""
    if not prof.get("is_titan"):
        return []
    lines = []
    pl = prof["passive_low"]
    gname = (gem or {}).get("name", "").lower()
    gtags = {t.lower() for t in (gem or {}).get("tags", [])}

    if "skullcrusher" in pl or prof["ascendancy"].lower() == "titan":
        lines.append("Titan stun engine: Skullcrusher (1.20x) x Crushing Impacts (1.25x) = 1.50x (50% more damage) during Heavy Stun.")
    if "the molten one's gift" in pl or prof["has_fissure"]:
        lines.append("Don't pick between stun and armour break: build Heavy Stun and add Armour Breaker or Devastate so The Molten One's Gift boosts both Physical and Fire hits.")
        lines.append("Lean Fire without full conversion: scale both halves with Melee, Attack, Area and Fissure bonuses.")
    if "fissure" in gtags or gname in ("volcanic fissure", "forge hammer") or prof["has_fissure"]:
        lines.append("Skip Mountain Splitter for fissure skills: it only counts Slams that do NOT create fissures.")
    if gname == "sunder":
        lines.append("Sunder cannot break armour itself — pair it with Armour Breaker or Devastate.")
    if "hulking form" in pl:
        lines.append("Hulking Form gives 50% stronger Small Passives (not direct fire/fissure damage) — pair with Overheating Blow or Splitting Ground.")
    return lines


def uncut_gem_picks(uncut_kind, gem_level, prof=None):
    """Recommend best gems to cut from an Uncut Skill, Support, or Spirit Gem."""
    prof = prof or build_profile()
    data = load_skill_guide_data()
    gems = list((data.get("gems") or {}).values())
    target_kind = {"uncut_skill": "skill", "uncut_support": "support", "uncut_spirit": "spirit"}.get(uncut_kind, "skill")
    level = max(1, int(gem_level or 1))
    # Support gem tiers are 1..3; skill/spirit gems scale 1..20.
    candidates = [g for g in gems if g.get("kind") == target_kind]

    def score(g):
        s = 0
        if prof["weapon"] and prof["weapon"] in (g.get("weapons") or []):
            s += 40
        if prof["goal"] and prof["goal"] in (g.get("goals") or []):
            s += 30
        if prof["class"]:
            cls_low = prof["class"].lower()
            if any(a.startswith(cls_low) for a in (g.get("archetypes") or [])):
                s += 25
        if prof["is_titan"] and g["name"] in ("Volcanic Fissure", "Forge Hammer", "Sunder", "Armour Breaker", "Seismic Cry", "Devastate", "Fist of War I", "Herald of Ash"):
            s += 20
        if g["name"].lower() in prof["skill_low"]:
            s += 10
        if g.get("basic"):
            s -= 15
        s += min(15, int(g.get("tier") or 1))
        return s

    unlocked = [g for g in candidates if int(g.get("tier") or 1) <= level]
    upcoming = [g for g in candidates if int(g.get("tier") or 1) > level]
    unlocked.sort(key=score, reverse=True)
    upcoming.sort(key=lambda g: (int(g.get("tier") or 1), -score(g)))

    picks = unlocked[:3]
    next_up = upcoming[0] if upcoming else None
    if picks:
        names = ", ".join(p["name"] for p in picks[:2])
        verdict = f"Best cuts at gem level {level}: {names}."
    else:
        verdict = f"No curated {target_kind} gems found at level {level}."

    if next_up and score(next_up) >= 45:
        save_note = f"Cut now for an immediate upgrade, or save a higher gem for {next_up['name']} (Tier {next_up['tier']}, character level {next_up['req_level']})."
    elif picks and any(p["name"].lower() in prof["skill_low"] for p in picks):
        save_note = "Use it now to level your main skill or fill a missing link."
    else:
        save_note = "Use it now — don't hoard uncut gems while levelling."

    if target_kind == "skill":
        catch = "Spirit gems are separate: an Uncut Skill Gem cannot cut a Herald or persistent Spirit buff."
    elif target_kind == "spirit":
        catch = "Check your free Spirit before cutting (most Heralds and buffs reserve 30 Spirit)."
    else:
        catch = "Every support adds an attribute requirement (+5 Str/Dex/Int) and two supports of the same category cannot share a skill."

    return {
        "kind": "uncut",
        "uncut_kind": uncut_kind,
        "gem_level": level,
        "title": f"Uncut {target_kind.title()} Gem (Level {level})",
        "verdict": verdict,
        "picks": picks,
        "save_note": save_note,
        "catch": catch,
        "titan_notes": _titan_advice_lines(prof)[:2] if prof["is_titan"] else [],
        "switch_cost": "Reshaping a gem with the Hooded One resets added Jeweller's Orb sockets.",
        "basic": False,
    }


def gem_analyse(raw, it, prof=None):
    """Analyse a Skill, Support, Spirit, or Uncut gem tailored to My Build."""
    prof = prof or build_profile()
    info = parse_gem_info(raw, it)
    if info["kind"].startswith("uncut_"):
        return uncut_gem_picks(info["kind"], info["level"], prof)

    gem = lookup_gem(info["name"])
    if gem is None:
        return {
            "kind": "gem",
            "gem_kind": info["kind"],
            "name": info["clean_name"] or info["name"],
            "basic": True,
            "verdict": f"Basic entry: {info['clean_name'] or info['name']} is not in the curated list yet.",
            "role": f"{info['kind'].title()} gem. Open Skill Guide [F2] to browse curated Warrior, Ranger and Monk gems.",
            "supports": [],
            "supports_by_stage": {},
            "combos": [],
            "passives": [],
            "saved_passives": [],
            "catch": "Check weapon and attribute requirements on the gem before investing Jeweller's Orbs.",
            "titan_notes": [],
            "switch_cost": "Reshaping a gem with the Hooded One resets added Jeweller's Orb sockets.",
            "reqs": "",
            "compatible_saved": [],
            "traps_saved": [],
        }

    # Build requirements summary
    req_parts = []
    if gem.get("req_level"):
        req_parts.append(f"Lv {gem['req_level']}+")
    if gem.get("req_attr"):
        req_parts.append(gem["req_attr"])
    if gem.get("spirit_cost"):
        req_parts.append(f"{gem['spirit_cost']} Spirit")
    if gem.get("weapons") and gem["kind"] != "support":
        req_parts.append(", ".join(_profile_weapon_label(w) for w in gem["weapons"][:2]))
    reqs = "  |  ".join(req_parts)

    # Verdict tailored to profile
    verdict = gem["verdict"]
    weapon_mismatch = (
        prof["weapon"] and gem.get("weapons") and gem["kind"] != "support"
        and prof["weapon"] not in gem["weapons"]
    )
    if weapon_mismatch:
        verdict = f"Weapon mismatch for {_profile_weapon_label(prof['weapon'])} — {gem['verdict']}"

    # Support-specific saved-skill compatibility check
    compatible_saved = []
    traps_saved = []
    if gem["kind"] == "support":
        compat = {s.lower() for s in (gem.get("compatible_skills") or [])}
        data_gems = load_skill_guide_data().get("gems") or {}
        for sk in prof["skills"]:
            sk_entry = data_gems.get(sk) or lookup_gem(sk)
            sk_skip = {x.lower() for x in ((sk_entry or {}).get("skip") or [])}
            if gem["name"].lower() in sk_skip:
                traps_saved.append(f"Skip on {sk}: {gem['catch']}")
            elif sk.lower() in compat:
                compatible_saved.append(sk)
        if traps_saved:
            verdict = f"Skip on your saved build — {traps_saved[0]}"
        elif compatible_saved:
            verdict = f"Fits your saved skill(s): {', '.join(compatible_saved)}. {gem['verdict']}"

    # Stage-appropriate supports
    stage = "early" if prof["level"] < 22 else ("mid" if prof["level"] < 45 else "endgame")
    sbs = gem.get("supports_by_stage") or {}
    best_supports = list(sbs.get(stage) or sbs.get("mid") or sbs.get("early") or [])[:3]

    # Separate passives already saved vs recommended
    all_passives = list(gem.get("passives") or [])
    saved_p = [p for p in all_passives if p.lower() in prof["passive_low"]]
    next_p = [p for p in all_passives if p.lower() not in prof["passive_low"]]

    titan_notes = _titan_advice_lines(prof, gem) if prof["is_titan"] and (
        "mace_2h" in (gem.get("weapons") or []) or "mace_1h" in (gem.get("weapons") or []) or gem["kind"] == "support"
    ) else []

    return {
        "kind": "gem",
        "gem_kind": gem["kind"],
        "name": gem["name"],
        "basic": bool(gem.get("basic")),
        "verdict": verdict,
        "role": gem.get("role") or "",
        "reqs": reqs,
        "conversion": gem.get("conversion") or "",
        "stage": stage,
        "supports": best_supports,
        "supports_by_stage": sbs,
        "combos": list(gem.get("combos") or []),
        "passives": next_p,
        "saved_passives": saved_p,
        "catch": gem.get("catch") or "",
        "titan_notes": titan_notes,
        "switch_cost": gem.get("switch_cost") or "Reshaping a gem with the Hooded One resets added Jeweller's Orb sockets.",
        "compatible_saved": compatible_saved,
        "traps_saved": traps_saved,
    }


def compare_choices(comp_id=None, prof=None):
    """Return profile-aware 'Which is better?' comparison dict."""
    prof = prof or build_profile()
    data = load_skill_guide_data()
    comps = data.get("comparisons") or []
    if not comps:
        return None
    chosen = next((c for c in comps if c["id"] == comp_id), None) if comp_id else None
    if chosen is None:
        # Pick the most relevant comparison for the current profile
        if prof["weapon"] == "bow" or prof["class"].lower() == "ranger":
            chosen = next((c for c in comps if c["id"] == "lightning_vs_poison_bow"), comps[0])
        elif prof["weapon"] == "quarterstaff" or prof["class"].lower() == "monk":
            chosen = next((c for c in comps if c["id"] == "cold_vs_lightning_monk"), comps[0])
        else:
            chosen = comps[0]
    verdict = chosen["titan_verdict"] if prof["is_titan"] and chosen.get("titan_verdict") else chosen["default_verdict"]
    notes = []
    if prof["is_titan"] and chosen["id"] in ("armour_break_vs_stun", "fire_vs_split", "sunder_vs_fissure"):
        notes = _titan_advice_lines(prof)[:3]
    return {
        "id": chosen["id"],
        "title": chosen["title"],
        "verdict": verdict,
        "points": list(chosen.get("points") or []),
        "changes_if": chosen.get("changes_if") or "",
        "profile_notes": notes,
    }


def roadmap_for_profile(prof=None, roadmap_id=None):
    """Return the matching levelling roadmap for the profile or selected archetype."""
    prof = prof or build_profile()
    data = load_skill_guide_data()
    roadmaps = data.get("roadmaps") or []
    if not roadmaps:
        return None
    if roadmap_id:
        found = next((r for r in roadmaps if r["id"] == roadmap_id), None)
        if found:
            return found
    if prof["weapon"] == "mace_1h" or prof["goal"] == "thorns":
        found = next((r for r in roadmaps if r["id"] == "warrior_shield"), None)
        if found:
            return found
    if prof["weapon"] == "bow" or prof["class"].lower() == "ranger":
        found = next((r for r in roadmaps if r["id"] == "ranger_bow"), None)
        if found:
            return found
    if prof["weapon"] == "quarterstaff" or prof["class"].lower() == "monk":
        found = next((r for r in roadmaps if r["id"] == "monk_quarterstaff"), None)
        if found:
            return found
    if prof["class"]:
        found = next((r for r in roadmaps if r.get("class", "").lower() == prof["class"].lower()), None)
        if found:
            return found
    return roadmaps[0]


def passive_recommendations(prof=None):
    """Return verified notable picks tailored to the user's My Build profile."""
    prof = prof or build_profile()
    data = load_skill_guide_data()
    passives = list((data.get("passives") or {}).values())

    def score(p):
        s = 0
        if prof["weapon"] and prof["weapon"] in (p.get("weapons") or []):
            s += 35
        if prof["goal"] and prof["goal"] in (p.get("goals") or []):
            s += 35
        if prof["ascendancy"] and p.get("ascendancy", "").lower() == prof["ascendancy"].lower():
            s += 30
        if prof["is_titan"] and p["name"] in ("Crushing Impacts", "Overheating Blow", "Devastation", "Splitting Ground", "Earthbreaker", "Skullcrusher", "The Molten One's Gift", "Split the Earth"):
            s += 25
        if prof["has_fissure"] and p["name"] == "Mountain Splitter":
            s -= 60
        if prof["weapon"] == "mace_2h" and p["name"] in ("Retaliation", "Fortified Aegis"):
            s -= 60
        return s

    saved = []
    recommended = []
    avoid = []
    for p in passives:
        if p["name"].lower() in prof["passive_low"]:
            saved.append(p)
        elif (prof["has_fissure"] and p["name"] == "Mountain Splitter") or (
                prof["weapon"] == "mace_2h" and p["name"] in ("Retaliation", "Fortified Aegis")):
            avoid.append(p)
        else:
            sc = score(p)
            if sc > 0 or not prof["has_profile"]:
                recommended.append((sc, p))
    recommended.sort(key=lambda x: (-x[0], x[1]["name"]))
    return {
        "saved": saved,
        "recommended": [p for _, p in recommended[:8]],
        "avoid": avoid,
        "titan_notes": _titan_advice_lines(prof) if prof["is_titan"] else [],
    }


class SettingsWindow:
    """Tabbed in-app settings dialog opened with F4."""
    def __init__(self, app):
        self.app = app
        self.win = None
        self.tab = "Look"
        self.capture_action = None
        self.msg = None

    def toggle_window(self):
        if self.win is not None and self.win.winfo_exists():
            self.close()
        else:
            self.open()

    def close(self):
        if self.win is not None and self.win.winfo_exists():
            self.win.destroy()
        self.win = None
        def finish_editing():
            if getattr(self.app, "_layout_editing", False):
                self.app._layout_editing = False
                if self.app.visible and not self.app.hover:
                    self.app.schedule_hide()
        self.app._each_overlay_context(finish_editing)

    def open(self):
        w = tk.Toplevel(self.app._main_root())
        self.win = w
        w.title(tr("Settings"))
        w.configure(bg=UI_BG)
        w.attributes("-topmost", True)
        try:
            w.attributes("-alpha", float(SETTINGS.get("ledger_alpha", 0.92)))
        except tk.TclError:
            pass
        sh = w.winfo_screenheight() or 900
        default_h = min(660, max(480, sh - 100))
        menu_scale = max(1.0, _text_scale("menu"))
        w.geometry(f"{int(round(860 * menu_scale))}x{default_h}")
        w.resizable(True, True)
        w.minsize(640, 460)
        def _esc(_e=None):
            if self.capture_action:
                return
            self.close()
        w.bind("<Escape>", _esc)
        self.body = tk.Frame(w, bg=UI_BG, bd=0, highlightthickness=0)
        self.body.pack(fill="both", expand=True)
        self.header = _GameHeader(self.body, self.app.font_title)
        self.header.canvas.pack(fill="x")
        self.header.set(tr("Settings"), "", "#aa9e82", "#211e17")
        self.tabs = tk.Frame(self.body, bg=UI_BG)
        self.tabs.pack(fill="x", pady=(4, 0))
        self.footer = tk.Frame(self.body, bg=UI_BG, pady=6)
        self.footer.pack(fill="x", side="bottom")
        # Scrollable PoE-styled container for every settings tab so no row is hidden
        scroll_wrap = tk.Frame(self.body, bg=UI_BG, bd=0, highlightthickness=0)
        scroll_wrap.pack(fill="both", expand=True)
        self.content_canvas = tk.Canvas(scroll_wrap, bg=UI_BG, bd=0, highlightthickness=0)
        self.content_scroll = tk.Scrollbar(
            scroll_wrap, orient="vertical", command=self.content_canvas.yview,
            bg=UI_EDGE, troughcolor=UI_BG, activebackground=UI_BRONZE,
            highlightthickness=0, bd=0, width=10
        )
        self.content_canvas.configure(yscrollcommand=self.content_scroll.set)
        self.content_scroll.pack(side="right", fill="y")
        self.content_canvas.pack(side="left", fill="both", expand=True)
        self.content = tk.Frame(self.content_canvas, bg=UI_BG, padx=16, pady=6)
        self._content_win = self.content_canvas.create_window((0, 0), window=self.content, anchor="nw")
        def _sync_scroll(_e=None):
            self.content_canvas.configure(scrollregion=self.content_canvas.bbox("all"))
        def _sync_width(e):
            self.content_canvas.itemconfigure(self._content_win, width=e.width)
        self.content.bind("<Configure>", _sync_scroll)
        self.content_canvas.bind("<Configure>", _sync_width)
        def _on_wheel(e):
            if e.num == 4:
                self.content_canvas.yview_scroll(-3, "units")
            elif e.num == 5:
                self.content_canvas.yview_scroll(3, "units")
            elif getattr(e, "delta", 0):
                self.content_canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")
        w.bind("<MouseWheel>", _on_wheel)
        w.bind("<Button-4>", _on_wheel)
        w.bind("<Button-5>", _on_wheel)
        self.draw()

    def draw(self):
        for f in (self.tabs, self.content, self.footer):
            for c in f.winfo_children():
                c.destroy()
        row = tk.Frame(self.tabs, bg=UI_BG)
        row.pack(anchor="center")
        for name in ("Look", "Layout", "My Build", "Tools", "Popup", "Hotkeys", "Pricing", "Tiers", "About"):
            fg = UI_GOLD if name == self.tab else UI_GREY
            b = tk.Label(row, text=tr(name), fg=fg, bg=UI_BG, font=(self.app.font_title, 12), padx=9, cursor="hand2")
            b.pack(side="left")
            b.bind("<Button-1>", lambda e, n=name: self.show_tab(n))
        _ui_divider(self.tabs)
        if hasattr(self, "content_canvas"):
            self.content_canvas.yview_moveto(0)
        getattr(self, "tab_" + self.tab.lower().replace(" ", "_"))()
        bb = tk.Frame(self.footer, bg=UI_BG)
        bb.pack(anchor="center")
        if self.tab != "About":
            self.app._button(bb, tr("Reset this tab"), self.reset_tab).pack(side="left", padx=4)
            self.app._button(bb, tr("Reset everything"), self.reset_all).pack(side="left", padx=4)
        self.app._button(bb, tr("Close"), self.close).pack(side="left", padx=4)
        self.msg = tk.Label(self.footer, text="", fg=UI_WARN, bg=UI_BG, font=(self.app.font_body, 10))
        self.msg.pack()
        apply_fonts(self.win)

    def show_tab(self, name):
        self.tab = name
        self.capture_action = None
        self.draw()

    def note(self, text, colour=UI_WARN):
        if self.msg is not None and self.msg.winfo_exists():
            self.msg.config(text=tr(text), fg=colour)

    def changed(self, key, value):
        SETTINGS[key] = value
        if key in ("popup_scale", "craft_scale", "ledger_scale"):
            panel = key[:-6]
            SETTINGS[panel + "_width"] = None
            SETTINGS[panel + "_height"] = None
        save_settings()
        apply_settings_globals()
        self.app.apply_live_settings()

    def row(self, label, help_text):
        fr = tk.Frame(self.content, bg=UI_BG)
        fr.pack(fill="x", pady=3)
        left = tk.Frame(fr, bg=UI_BG)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text=tr(label), fg=UI_GOLD, bg=UI_BG, font=(self.app.font_body, 11), anchor="w").pack(fill="x")
        tk.Label(left, text=tr(help_text), fg=UI_GREY, bg=UI_BG, font=(self.app.font_body, 9),
                 anchor="w", justify="left", wraplength=430).pack(fill="x")
        right = tk.Frame(fr, bg=UI_BG)
        right.pack(side="right")
        return right

    def slider(self, key, label, help_text, lo, hi, step, fmt):
        right = self.row(label, help_text)
        var = tk.DoubleVar(value=float(SETTINGS.get(key, SETTINGS_DEFAULTS.get(key) or lo)))
        val = tk.Label(right, text=fmt.format(var.get()), fg=UI_GOLD, bg=UI_BG, font=(self.app.font_body, 10), width=8)
        val.pack(side="right")
        pending = {"job": None, "num": None}

        def apply_now():
            pending["job"] = None
            if pending["num"] is not None:
                self.changed(key, pending["num"])

        def on_move(v):
            # The number updates instantly; the setting is applied once the
            # slider rests for a moment, so dragging stays smooth.
            num = round(float(v) / step) * step
            val.config(text=fmt.format(num))
            pending["num"] = num
            if pending["job"] is not None:
                try:
                    self.win.after_cancel(pending["job"])
                except Exception:
                    pass
            pending["job"] = self.win.after(150, apply_now)

        sc = tk.Scale(right, from_=lo, to=hi, resolution=step, orient="horizontal", variable=var,
                      showvalue=False, length=180, bg=UI_BG, fg=UI_GOLD, troughcolor="#1a1612",
                      highlightthickness=0, bd=0, sliderrelief="flat", command=on_move)
        sc.pack(side="right")
        sc.bind("<ButtonRelease-1>", lambda _e: apply_now())

    def toggle(self, key, label, help_text):
        right = self.row(label, help_text)
        var = tk.BooleanVar(value=bool(SETTINGS.get(key, SETTINGS_DEFAULTS.get(key))))
        def on():
            self.changed(key, bool(var.get()))
        cb = tk.Checkbutton(right, variable=var, command=on, bg=UI_BG, fg=UI_GOLD, selectcolor="#1a1612",
                            activebackground=UI_BG, activeforeground=UI_GOLD, highlightthickness=0, bd=0)
        cb.pack()

    def entry(self, key, label, help_text, secret=False, numeric=False):
        right = self.row(label, help_text)
        var = tk.StringVar(value="" if SETTINGS.get(key) is None else str(SETTINGS.get(key)))
        e = tk.Entry(right, textvariable=var, width=18, bg=UI_BUTTON, fg="#d8d0bf", insertbackground=UI_GOLD,
                     relief="flat", bd=0, highlightthickness=0, show="*" if secret else "")
        e.pack()
        def commit(_e=None):
            text = var.get().strip()
            if numeric:
                if text == "":
                    self.changed(key, None if key.startswith("tier_") else SETTINGS_DEFAULTS.get(key))
                    return
                try:
                    self.changed(key, float(text))
                except ValueError:
                    self.note("Please enter a number.")
                return
            self.changed(key, text)
        e.bind("<FocusOut>", commit)
        e.bind("<Return>", commit)

    def choice(self, key, label, help_text, options):
        right = self.row(label, help_text)
        labels = [tr(o[1]) for o in options]
        current = SETTINGS.get(key, options[0][0])
        var = tk.StringVar(value=next((tr(o[1]) for o in options if o[0] == current), labels[0]))
        menu = tk.OptionMenu(right, var, *labels)
        menu.config(bg=UI_BUTTON, fg=UI_GOLD, activebackground="#1a1612", highlightthickness=0, bd=0, relief="flat")
        menu.pack()
        def on_pick(*_):
            picked = var.get()
            for code, name in options:
                if tr(name) == picked:
                    self.changed(key, code)
                    if key == "language":
                        self.draw()
                    break
        var.trace_add("write", on_pick)

    def _language_picker(self):
        """Searchable language list at the top of the Look tab. One click applies a language."""
        f = self.content
        box = tk.Frame(f, bg=UI_BG, bd=0, highlightthickness=1, highlightbackground=UI_EDGE, padx=10, pady=8)
        box.pack(fill="x", pady=(2, 10))
        top = tk.Frame(box, bg=UI_BG)
        top.pack(fill="x")
        tk.Label(top, text=tr("Language"), fg=UI_GOLD, bg=UI_BG, font=(self.app.font_title, 12)).pack(side="left")
        cur_code = SETTINGS.get("language", "en")
        cur_meta = LANGUAGE_BY_CODE.get(cur_code, {"native": cur_code, "english": cur_code, "region": ""})
        cur_lbl = tk.Label(top, text=f"{cur_meta['native']} ({cur_meta['english']})",
                           fg="#5aff82", bg=UI_BG, font=(self.app.font_body, 10))
        cur_lbl.pack(side="right")
        tk.Label(box, text=tr("Language of the overlay, ledger, crafting helper and this window. Item text copied from the game is still read in English."),
                 fg=UI_GREY, bg=UI_BG, font=(self.app.font_body, 9), anchor="w", justify="left", wraplength=690).pack(fill="x", pady=(2, 4))
        tk.Label(box, text=tr("Click a language to switch."),
                 fg=UI_GOLD, bg=UI_BG, font=(self.app.font_body, 9), anchor="w").pack(fill="x", pady=(0, 6))

        ctrl = tk.Frame(box, bg=UI_BG)
        ctrl.pack(fill="x")
        tk.Label(ctrl, text="⌕  " + tr("Search"), fg=UI_BRONZE, bg=UI_BG,
                 font=(self.app.font_body, 10)).pack(side="left", padx=(0, 6))
        search_var = tk.StringVar()
        placeholder = tr("Type to search languages…")
        search = tk.Entry(ctrl, textvariable=search_var, width=28, bg=UI_BUTTON, fg=UI_GREY,
                          insertbackground=UI_GOLD, relief="flat", highlightthickness=1,
                          highlightbackground=UI_BORDER, font=(self.app.font_body, 10))
        search.pack(side="left", padx=(0, 6))
        region_var = tk.StringVar(value=tr("All"))
        regions = [tr("All")] + sorted({m["region"] for m in LANGUAGE_META})
        reg_cb = ttk.Combobox(ctrl, textvariable=region_var, values=regions, state="readonly", width=26)
        reg_cb.pack(side="left", padx=(0, 6))

        list_fr = tk.Frame(box, bg=UI_BG, highlightthickness=1, highlightbackground=UI_BORDER)
        list_fr.pack(fill="x", pady=(8, 0))
        scroll = tk.Scrollbar(list_fr, orient="vertical")
        scroll.pack(side="right", fill="y")
        lang_list = tk.Listbox(
            list_fr, height=8, activestyle="none", exportselection=False,
            bg=UI_BUTTON, fg=UI_GOLD, selectbackground=UI_BUTTON, selectforeground=UI_GOLD,
            highlightthickness=0, relief="flat", bd=0,
            font=(self.app.font_body, 10), yscrollcommand=scroll.set,
        )
        lang_list.pack(side="left", fill="both", expand=True)
        scroll.config(command=lang_list.yview)

        rows = []  # ("header", region) or ("lang", code, label)
        placeholder_on = {"v": True}

        def _query():
            if placeholder_on["v"]:
                return ""
            return search_var.get().strip().lower()

        def _show_placeholder():
            placeholder_on["v"] = True
            search_var.set(placeholder)
            search.configure(fg=UI_GREY)

        def _hide_placeholder():
            if placeholder_on["v"]:
                placeholder_on["v"] = False
                search_var.set("")
                search.configure(fg=UI_GOLD)

        def _apply(code):
            if code and code != SETTINGS.get("language"):
                self.changed("language", code)
                self.draw()

        def _refresh_langs(*_):
            if placeholder_on["v"] and search_var.get() != placeholder:
                # User typed while the placeholder was showing only if focus handler missed it.
                if search_var.get():
                    placeholder_on["v"] = False
                    search.configure(fg=UI_GOLD)
            q = _query()
            reg = region_var.get()
            rows.clear()
            lang_list.delete(0, "end")
            grouped = {}
            for m in LANGUAGE_META:
                if reg != tr("All") and m["region"] != reg:
                    continue
                hay = f"{m['code']} {m['native']} {m['english']} {m['region']}".lower()
                if q and q not in hay:
                    continue
                grouped.setdefault(m["region"], []).append(m)
            matches = []
            for region in sorted(grouped):
                rows.append(("header", region))
                lang_list.insert("end", "  " + region)
                lang_list.itemconfig("end", fg=UI_BRONZE, bg=UI_BG)
                for m in grouped[region]:
                    lbl = f"{m['native']} — {m['english']}" if m["native"] != m["english"] else m["english"]
                    rows.append(("lang", m["code"], lbl))
                    matches.append(m["code"])
                    lang_list.insert("end", "    " + lbl)
            cur = SETTINGS.get("language", "en")
            only = len(matches) == 1
            for i, row in enumerate(rows):
                if row[0] != "lang":
                    continue
                code = row[1]
                if code == cur:
                    lang_list.itemconfig(i, fg="#5aff82", bg="#16301c")
                elif only:
                    lang_list.itemconfig(i, fg="#ffe08a", bg="#2a2416")
                else:
                    lang_list.itemconfig(i, fg=UI_GOLD, bg=UI_BUTTON)
            lang_list.selection_clear(0, "end")
            # Keep the active language in view without marking any other row as selected.
            for i, row in enumerate(rows):
                if row[0] == "lang" and row[1] == cur:
                    lang_list.see(i)
                    break

        def _on_click(event):
            idx = lang_list.nearest(event.y)
            if idx < 0 or idx >= len(rows):
                return
            row = rows[idx]
            if row[0] == "lang":
                _apply(row[1])

        def _on_enter(_event=None):
            for row in rows:
                if row[0] == "lang":
                    _apply(row[1])
                    break
            return "break"

        def _on_focus_in(_event=None):
            _hide_placeholder()
            _refresh_langs()

        def _on_focus_out(_event=None):
            if not search_var.get().strip() or placeholder_on["v"]:
                _show_placeholder()
            _refresh_langs()

        def _wheel(event):
            lang_list.yview_scroll(-1 if event.delta > 0 else 1, "units")
            return "break"

        search_var.trace_add("write", _refresh_langs)
        reg_cb.bind("<<ComboboxSelected>>", _refresh_langs)
        lang_list.bind("<ButtonRelease-1>", _on_click)
        lang_list.bind("<MouseWheel>", _wheel)
        lang_list.bind("<Button-4>", lambda e: lang_list.yview_scroll(-1, "units"))
        lang_list.bind("<Button-5>", lambda e: lang_list.yview_scroll(1, "units"))
        search.bind("<FocusIn>", _on_focus_in)
        search.bind("<FocusOut>", _on_focus_out)
        search.bind("<Return>", _on_enter)
        _show_placeholder()
        _refresh_langs()
        self.language_picker = {
            "search": search_var, "region": region_var, "list": lang_list,
            "entry": search, "rows": rows, "apply": _apply, "refresh": _refresh_langs,
            "placeholder": placeholder,
        }


    def _fit_text_size(self):
        """Grow the settings window with menu text size, without exceeding the screen."""
        w = self.win
        if w is None or not w.winfo_exists():
            return
        try:
            scale = _text_scale("menu")
        except Exception:
            scale = 1.0
        w.update_idletasks()
        sw = w.winfo_screenwidth() or 1920
        sh = w.winfo_screenheight() or 1080
        want_w = int(round(860 * max(1.0, scale)))
        want_h = int(round(660 * max(1.0, scale)))
        width = min(sw - 40, max(w.winfo_width(), want_w))
        height = min(sh - 60, max(w.winfo_height(), want_h))
        w.geometry(f"{width}x{height}")
        try:
            self.content_canvas.configure(scrollregion=self.content_canvas.bbox("all"))
        except Exception:
            pass

    def tab_look(self):
        self._language_picker()
        self.slider("popup_alpha", "Popup transparency", "How solid the price popup is. 0.75 is the default.", 0.3, 1.0, 0.01, "{:.2f}")
        self.slider("ledger_alpha", "Ledger transparency", "How solid the shop ledger and this settings window are.", 0.3, 1.0, 0.01, "{:.2f}")
        self.slider("popup_font_scale", "Popup text size", "Price and crafting popups beside the game tooltip. 1.00 is the default.", 0.8, 1.6, 0.05, "{:.2f}")
        self.slider("menu_font_scale", "Menu & panel text size", "Settings, guide panels, shop ledger, hotkey strip and help. 1.00 is the default.", 0.8, 1.6, 0.05, "{:.2f}")
        self.slider("popup_gap_fraction", "Popup distance", "How far the popup sits from the cursor, beside the game tooltip. 0.42 is the default.", 0.15, 0.8, 0.01, "{:.2f}")

    def tab_my_build(self):
        f = self.content
        data = load_skill_guide_data()
        classes_map = data.get("classes") or {}
        weapons_list = data.get("weapons") or []
        goals_list = data.get("goals") or []
        all_gems = sorted([g["name"] for g in (data.get("gems") or {}).values() if g.get("kind") in ("skill", "spirit")])
        all_passives = sorted((data.get("passives") or {}).keys())

        w_code_to_lbl = {c: l for c, l in weapons_list}
        w_lbl_to_code = {l: c for c, l in weapons_list}
        g_code_to_lbl = {c: l for c, l in goals_list}
        g_lbl_to_code = {l: c for c, l in goals_list}

        tk.Label(f, text=tr("MY BUILD PROFILE"), fg=UI_GOLD, bg=UI_BG, font=(self.app.font_title, 12), anchor="w").pack(fill="x", pady=(2, 6))

        cls_var = tk.StringVar(value=SETTINGS.get("build_class") or "")
        asc_var = tk.StringVar(value=SETTINGS.get("build_ascendancy") or "")
        wep_var = tk.StringVar(value=w_code_to_lbl.get(SETTINGS.get("build_weapon") or "", ""))
        goal_var = tk.StringVar(value=g_code_to_lbl.get(SETTINGS.get("build_goal") or "balanced", "Balanced"))
        lvl_var = tk.StringVar(value=str(SETTINGS.get("build_level") or 1))
        upd_var = tk.StringVar()

        def _touch():
            ts = time.strftime("%Y-%m-%d %H:%M")
            SETTINGS["build_updated"] = ts
            upd_var.set(tr("Profile updated: {ts} (local only — not a live game view)").format(ts=ts))
            save_settings()

        ts0 = SETTINGS.get("build_updated") or tr("never")
        upd_var.set(tr("Profile updated: {ts} (local only — not a live game view)").format(ts=ts0))

        def _row(lbl_txt):
            r = tk.Frame(f, bg=UI_BG)
            r.pack(fill="x", pady=4)
            tk.Label(r, text=lbl_txt, fg=UI_GREY, bg=UI_BG, font=(self.app.font_body, 10), width=20, anchor="w").pack(side="left")
            return r

        r1 = _row(tr("Class & Ascendancy"))
        cls_cb = ttk.Combobox(r1, textvariable=cls_var, values=[""] + sorted(classes_map.keys()), state="readonly", width=16)
        cls_cb.pack(side="left", padx=(0, 8))
        asc_cb = ttk.Combobox(r1, textvariable=asc_var, values=[""] + list((classes_map.get(cls_var.get()) or {}).get("ascendancies") or []), state="readonly", width=22)
        asc_cb.pack(side="left")

        def on_cls(_=None):
            c = cls_var.get()
            SETTINGS["build_class"] = c
            ascs = [""] + list((classes_map.get(c) or {}).get("ascendancies") or [])
            asc_cb.configure(values=ascs)
            if asc_var.get() not in ascs:
                asc_var.set("")
                SETTINGS["build_ascendancy"] = ""
            _touch()
        def on_asc(_=None):
            SETTINGS["build_ascendancy"] = asc_var.get()
            _touch()
        cls_cb.bind("<<ComboboxSelected>>", on_cls)
        asc_cb.bind("<<ComboboxSelected>>", on_asc)

        r2 = _row(tr("Weapon & Level"))
        wep_cb = ttk.Combobox(r2, textvariable=wep_var, values=[""] + [l for _, l in weapons_list], state="readonly", width=26)
        wep_cb.pack(side="left", padx=(0, 10))
        tk.Label(r2, text=tr("Lv"), fg=UI_GREY, bg=UI_BG, font=(self.app.font_body, 10)).pack(side="left", padx=(0, 4))
        lvl_e = tk.Entry(r2, textvariable=lvl_var, width=5, bg=UI_BUTTON, fg=UI_GOLD,
                         insertbackground=UI_GOLD, relief="flat", highlightthickness=1,
                         highlightbackground=UI_BORDER, font=(self.app.font_body, 10))
        lvl_e.pack(side="left")
        def on_wep(_=None):
            SETTINGS["build_weapon"] = w_lbl_to_code.get(wep_var.get(), "")
            _touch()
        def on_lvl(*_):
            try:
                SETTINGS["build_level"] = max(1, min(100, int(lvl_var.get())))
                _touch()
            except ValueError:
                pass
        wep_cb.bind("<<ComboboxSelected>>", on_wep)
        lvl_e.bind("<FocusOut>", on_lvl)
        lvl_e.bind("<Return>", on_lvl)

        r3 = _row(tr("Build Goal"))
        goal_cb = ttk.Combobox(r3, textvariable=goal_var, values=[l for _, l in goals_list], state="readonly", width=34)
        goal_cb.pack(side="left")
        def on_goal(_=None):
            SETTINGS["build_goal"] = g_lbl_to_code.get(goal_var.get(), "balanced")
            _touch()
        goal_cb.bind("<<ComboboxSelected>>", on_goal)

        _ui_divider(f)
        tk.Label(f, text=tr("SAVED MAIN SKILLS"), fg=UI_GOLD, bg=UI_BG, font=(self.app.font_title, 11), anchor="w").pack(fill="x", pady=(4, 2))
        sk_row = tk.Frame(f, bg=UI_BG)
        sk_row.pack(fill="x", pady=2)
        sk_pick = tk.StringVar(value=all_gems[0] if all_gems else "")
        ttk.Combobox(sk_row, textvariable=sk_pick, values=all_gems, state="readonly", width=28).pack(side="left", padx=(0, 6))
        sk_lbl = tk.StringVar()
        def _ref_sk():
            items = SETTINGS.get("build_skills") or []
            sk_lbl.set(", ".join(items) if items else tr("None saved yet"))
        def _add_sk():
            if save_to_build("skill", sk_pick.get()):
                _ref_sk()
                upd_var.set(tr("Profile updated: {ts} (local only — not a live game view)").format(ts=SETTINGS.get("build_updated", "")))
        def _clr_sk():
            SETTINGS["build_skills"] = []
            _touch()
            _ref_sk()
        self.app._button(sk_row, tr("Add"), _add_sk).pack(side="left", padx=(0, 4))
        self.app._button(sk_row, tr("Clear"), _clr_sk).pack(side="left")
        _ref_sk()
        tk.Label(f, textvariable=sk_lbl, fg="#cfc6b4", bg=UI_BUTTON, font=(self.app.font_body, 10),
                 anchor="w", justify="left", wraplength=680, padx=8, pady=5).pack(fill="x", pady=(4, 8))

        tk.Label(f, text=tr("SAVED KEY PASSIVES"), fg=UI_GOLD, bg=UI_BG, font=(self.app.font_title, 11), anchor="w").pack(fill="x", pady=(2, 2))
        pa_row = tk.Frame(f, bg=UI_BG)
        pa_row.pack(fill="x", pady=2)
        pa_pick = tk.StringVar(value=all_passives[0] if all_passives else "")
        ttk.Combobox(pa_row, textvariable=pa_pick, values=all_passives, state="readonly", width=28).pack(side="left", padx=(0, 6))
        pa_lbl = tk.StringVar()
        def _ref_pa():
            items = SETTINGS.get("build_passives") or []
            pa_lbl.set(", ".join(items) if items else tr("None saved yet"))
        def _add_pa():
            if save_to_build("passive", pa_pick.get()):
                _ref_pa()
                upd_var.set(tr("Profile updated: {ts} (local only — not a live game view)").format(ts=SETTINGS.get("build_updated", "")))
        def _clr_pa():
            SETTINGS["build_passives"] = []
            _touch()
            _ref_pa()
        self.app._button(pa_row, tr("Add"), _add_pa).pack(side="left", padx=(0, 4))
        self.app._button(pa_row, tr("Clear"), _clr_pa).pack(side="left")
        _ref_pa()
        tk.Label(f, textvariable=pa_lbl, fg="#cfc6b4", bg=UI_BUTTON, font=(self.app.font_body, 10),
                 anchor="w", justify="left", wraplength=680, padx=8, pady=5).pack(fill="x", pady=(4, 8))

        tk.Label(f, textvariable=upd_var, fg=UI_GREY, bg=UI_BG, font=(self.app.font_body, 9), anchor="w").pack(fill="x", pady=(4, 0))
        self.build_controls = {"class": cls_var, "ascendancy": asc_var, "weapon": wep_var, "goal": goal_var, "level": lvl_var}

    def tab_layout(self):
        f = self.content
        tk.Label(f, text=tr("Drag a panel by its title bar or resize it from its edges. Click a panel to pin it; close it with × or Esc."),
                 fg=UI_GREY, bg=UI_BG, font=(self.app.font_body, 10), justify="left",
                 anchor="w", wraplength=700).pack(fill="x", pady=(6, 12))
        self.layout_controls = {}
        panels = (
            ("popup", "Price popup", "F5 / F11"),
            ("craft", "Crafting helper", "F3"),
            ("ledger", "Shop Ledger", "F6"),
        )
        for panel, name, keys in panels:
            card = tk.Frame(f, bg=UI_BG, bd=0, highlightthickness=1,
                            highlightbackground=UI_EDGE, padx=10, pady=6)
            card.pack(fill="x", pady=4)
            card.columnconfigure(0, weight=1, uniform="layout")
            card.columnconfigure(1, weight=1, uniform="layout")
            card.columnconfigure(2, weight=1, uniform="layout")
            title = tk.Label(card, text=f"{tr(name)}  [{keys}]", fg=UI_GOLD, bg=UI_BG,
                             font=(self.app.font_title, 12), anchor="w")
            title.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 3))
            controls = {}
            self.layout_controls[panel] = controls

            reset = self.app._button(card, tr("Reset position & size"), lambda p=panel: self.reset_layout_position(p))
            reset.grid(row=0, column=2, sticky="e")
            controls["reset"] = reset

            def add_slider(col, key, label, lo, hi, step):
                cell = tk.Frame(card, bg=UI_BG)
                cell.grid(row=1, column=col, sticky="ew", padx=(0, 12))
                top = tk.Frame(cell, bg=UI_BG)
                top.pack(fill="x")
                tk.Label(top, text=tr(label), fg=UI_GREY, bg=UI_BG,
                         font=(self.app.font_body, 10)).pack(side="left")
                initial = panel_scale(panel) if key.endswith("_scale") else panel_alpha(panel)
                var = tk.DoubleVar(master=card, value=initial)
                suffix = "x" if key.endswith("_scale") else ""
                value = tk.Label(top, text=f"{initial:.2f}{suffix}", fg=UI_GOLD, bg=UI_BG,
                                 font=(self.app.font_body, 10))
                value.pack(side="right")
                scale = tk.Scale(cell, from_=lo, to=hi, resolution=step, orient="horizontal", variable=var,
                                 showvalue=False, length=160, bg=UI_BG, fg=UI_GOLD, troughcolor="#1a1612",
                                 highlightthickness=0, bd=0, sliderrelief="flat", cursor="hand2")
                scale.pack(fill="x")

                pending = {"job": None, "num": None}

                def apply_layout():
                    pending["job"] = None
                    num = pending["num"]
                    if num is None:
                        return
                    current = panel_scale(panel) if key.endswith("_scale") else panel_alpha(panel)
                    if abs(num - current) > 0.0001:
                        self.changed(key, num)

                def moved(v):
                    num = round(float(v), 2)
                    value.config(text=f"{num:.2f}{suffix}")
                    pending["num"] = num
                    if pending["job"] is not None:
                        try:
                            self.win.after_cancel(pending["job"])
                        except Exception:
                            pass
                    pending["job"] = self.win.after(150, apply_layout)
                def enable_slider():
                    try:
                        if scale.winfo_exists():
                            scale.configure(command=moved)
                    except tk.TclError:
                        pass
                scale.after(100, enable_slider)
                scale._layout_command = moved
                scale.bind("<ButtonRelease-1>", lambda _e: apply_layout())
                return scale

            controls["scale"] = add_slider(0, panel + "_scale", "Size", 0.7, 2.0, 0.05)
            controls["alpha"] = add_slider(1, PANEL_ALPHA[panel], "Transparency", 0.3, 1.0, 0.01)

            cell = tk.Frame(card, bg=UI_BG)
            cell.grid(row=1, column=2, sticky="ew")
            tk.Label(cell, text=tr("Position"), fg=UI_GREY, bg=UI_BG,
                     font=(self.app.font_body, 10), anchor="w").pack(fill="x")
            current = panel_position(panel)
            var = tk.StringVar(master=card, value=tr(dict(PANEL_POSITIONS)[current]))
            menu = tk.Menubutton(cell, textvariable=var, bg=UI_BUTTON, fg=UI_GOLD,
                                 activebackground="#1a1612", activeforeground=UI_GOLD,
                                 highlightthickness=0, bd=0, relief="flat", indicatoron=1,
                                 cursor="hand2", anchor="w", padx=6, pady=2,
                                 font=(self.app.font_body, 10))
            dropdown = tk.Menu(menu, tearoff=0, bg=UI_BG, fg=UI_GOLD, activebackground="#2a2118",
                               activeforeground=UI_GOLD, font=(self.app.font_body, 10))
            for code, label in PANEL_POSITIONS:
                dropdown.add_command(label=tr(label),
                                     command=lambda p=panel, c=code: self.set_layout_position(p, c))
            menu.configure(menu=dropdown)
            menu.pack(fill="x", pady=(1, 0))
            controls["position"] = menu
            controls["position_var"] = var

        tk.Label(f, text=tr("Transparency: higher values make the panel more solid."),
                 fg=UI_GREY, bg=UI_BG, font=(self.app.font_body, 9), anchor="w",
                 justify="left", wraplength=700).pack(fill="x", pady=(8, 0))

    def set_layout_position(self, panel, code):
        if code not in dict(PANEL_POSITIONS):
            return
        if code == "custom" and custom_panel_position(panel) is None:
            win = self.app._panel_window(panel)
            if panel != "ledger":
                self.app._select_panel_context(panel)
            if win is not None and win.winfo_ismapped() and (
                    panel == "ledger" or self.app._current_panel() == panel):
                SETTINGS[panel + "_x"] = int(win.winfo_x())
                SETTINGS[panel + "_y"] = int(win.winfo_y())
        self.changed(panel + "_position", code)
        self.draw()
        if code == "custom":
            if not self.app.show_panel_for_positioning(panel):
                self.note("Open this panel with its hotkey, then drag it to save its position.")

    def reset_layout_position(self, panel):
        if panel != "ledger":
            self.app._select_panel_context(panel)
        self.app.reset_panel_position(panel)
        if self.app._current_panel() == panel and panel != "ledger":
            if getattr(self.app, "_layout_editing", False):
                self.app._layout_editing = False
                if self.app.visible:
                    self.app.schedule_hide()
        self.draw()


    def tab_tools(self):
        f = self.content
        tk.Label(f, text=tr("FEATURE TOGGLES"), fg=UI_GOLD, bg=UI_BG, font=(self.app.font_title, 12), anchor="w").pack(fill="x", pady=(2, 4))

        def _chk(key, label, desc="", cb=None):
            row = tk.Frame(f, bg=UI_BG)
            row.pack(fill="x", pady=2)
            v = tk.BooleanVar(value=bool(SETTINGS.get(key, False)))
            def _on():
                SETTINGS[key] = bool(v.get())
                save_settings()
                if cb:
                    cb()
            tk.Checkbutton(
                row, text=tr(label), variable=v, command=_on,
                bg=UI_BG, fg="#f0e6cf", selectcolor=UI_BUTTON,
                activebackground=UI_BG, activeforeground=UI_GOLD,
                font=(self.app.font_body, 10), anchor="w"
            ).pack(side="left")
            if desc:
                tk.Label(row, text="— " + tr(desc), fg=UI_GREY, bg=UI_BG, font=(self.app.font_body, 9)).pack(side="left", padx=(6, 0))

        _chk("feat_waystone_check", "Waystone danger check", "Flag deadly Waystone mod combos (RUN / CAREFUL / SKIP / SELL)")
        _chk("feat_price_trends", "7-day price trend arrows", "Show ▲/▼/→ 7d trend + Sell now / Hold hint on price popup")
        _chk("feat_gear_upgrade", "Gear upgrade check", "Compare copied gear against saved equipped slot item")
        _chk("feat_ledger_profit", "Ledger profit summary", "Daily/weekly profit, best sellers and average sell time")
        _chk("feat_translated_items", "Translated item view", "Translate item mods, bases & plain-language explanations")
        _chk("feat_show_english_orig", "Show English item names alongside", "Keep small English names visible for trade searches")

        _ui_divider(f)
        tk.Label(f, text=tr("HOTKEY STRIP (ALWAYS-ON MINI BAR)"), fg=UI_GOLD, bg=UI_BG, font=(self.app.font_title, 11), anchor="w").pack(fill="x", pady=(4, 2))
        _chk("feat_hotkey_strip", "Show always-on Hotkey Strip", "Click a hotkey strip button to open or close its panel (never steals focus)",
             cb=lambda: self.app.sync_hotkey_strip())
        tk.Label(f, text=tr(
            "Click the buttons on the Hotkey Strip to use them; click an open panel's button again to close it. "
            "Drag the dotted grip to move the strip, or the end grip to resize it. "
            "Price, Craft and Trade clicks read the item already on the clipboard."
        ), fg=UI_GREY, bg=UI_BG,
                 font=(self.app.font_body, 9), anchor="w", justify="left", wraplength=700).pack(fill="x", pady=(2, 4))

        orow = tk.Frame(f, bg=UI_BG)
        orow.pack(fill="x", pady=3)
        tk.Label(orow, text=tr("Strip layout:"), fg=UI_GREY, bg=UI_BG, font=(self.app.font_body, 10)).pack(side="left", padx=(0, 8))
        o_var = tk.StringVar(value=SETTINGS.get("strip_orientation", "horizontal"))
        o_cb = ttk.Combobox(orow, textvariable=o_var, values=["horizontal", "vertical"], state="readonly", width=14)
        o_cb.pack(side="left")
        def _on_ori(_=None):
            if SETTINGS.get("strip_orientation", "horizontal") != o_var.get():
                SETTINGS["strip_width"] = None
                SETTINGS["strip_height"] = None
            SETTINGS["strip_orientation"] = o_var.get()
            save_settings()
            self.app.sync_hotkey_strip()
        o_cb.bind("<<ComboboxSelected>>", _on_ori)

        _ui_divider(f)
        tk.Label(f, text=tr("CLIENT.TXT LOG READER (OPT-IN, READ-ONLY)"), fg=UI_GOLD, bg=UI_BG, font=(self.app.font_title, 11), anchor="w").pack(fill="x", pady=(4, 2))
        tk.Label(
            f,
            text=tr("GGG Overlay Policy: strictly read-only tail of Client.txt. Never writes game files or sends chat/invites/macros."),
            fg=UI_WARN, bg=UI_BG, font=(self.app.font_body, 9), anchor="w", justify="left", wraplength=700
        ).pack(fill="x", pady=(0, 4))
        _chk("feat_client_log", "Enable passive Client.txt reader (default OFF)", "Powers whisper alerts & map run timer")
        _chk("feat_whisper_alerts", "Trade whisper toast alert", "Shows buyer & item even when tabbed out (no auto-reply)")
        _chk("feat_whisper_sound", "Play alert sound on trade whisper", "Gentle system chime")
        _chk("feat_whisper_ledger", "Log incoming whispers to Shop Ledger", "Passive read-only log entry")
        _chk("feat_map_tracker", "Map run tracker", "Tracks zone entry time + manual loot notes")

        prow = tk.Frame(f, bg=UI_BG)
        prow.pack(fill="x", pady=(4, 6))
        tk.Label(prow, text=tr("Client.txt path:"), fg=UI_GREY, bg=UI_BG, font=(self.app.font_body, 9)).pack(side="left", padx=(0, 6))
        p_var = tk.StringVar(value=SETTINGS.get("client_log_path") or "")
        pe = tk.Entry(prow, textvariable=p_var, width=52, bg=UI_BUTTON, fg=UI_GOLD,
                      insertbackground=UI_GOLD, relief="flat", highlightthickness=1, highlightbackground=UI_BORDER,
                      font=(self.app.font_body, 9))
        pe.pack(side="left", fill="x", expand=True)
        def _save_path(*_):
            SETTINGS["client_log_path"] = p_var.get().strip()
            save_settings()
        pe.bind("<FocusOut>", _save_path)
        pe.bind("<Return>", _save_path)

    def tab_popup(self):
        self.toggle("hold_to_show", "Hold to show", "Off by default: press once to open a panel until you close it. Turn on to hide the panel when you release the key.")
        self.toggle("tap_auto_hide", "Auto-hide in tap mode", "Automatically hides opened panels after the auto-hide time. Off by default.")
        self.slider("tap_seconds", "Quick-tap time", "If you tap the key quickly, the popup stays this many seconds. 2.5 is the default.", 0.5, 10, 0.1, "{:.1f}s")
        self.slider("auto_hide_seconds", "Auto-hide time", "How long the popup stays when hold-to-show is off, or after you move the mouse away.", 3, 60, 1, "{:.0f}s")
        self.toggle("show_range_text", "Range text", "Shows the line that says an item is below Orb of Augmentation and not worth selling.")
        self.toggle("show_craft_tip", "Crafting tip", "Shows the one-line crafting tip on the price popup.")
        self.toggle("show_trade_hint", "Trade hint", "Shows the reminder to check live trade before listing.")
        self.toggle("show_mod_legend", "Modifier legend", "Shows the Godly / Great / Good legend at the bottom of the popup.")
        self.toggle("show_note_controls", "Note controls", "Shows the note box, Copy and Add to shop buttons.")
        self.choice("craft_detail", "Crafting detail", "How much the crafting helper shows. Brief keeps only the verdict and the next move.",
                    [("brief", "Brief"), ("normal", "Normal"), ("detailed", "Detailed")])
        self.toggle("ledger_show_sold", "Show sold items", "When off, sold items are hidden in the shop ledger but still counted in the sold total.")
        self.toggle("ledger_show_totals", "Show ledger totals", "Shows the listed and sold totals at the top of the shop ledger.")

    def tab_hotkeys(self):
        tk.Label(self.content, text=tr("Click a key, then press the new key or a combo such as Ctrl+F6. Click it again to cancel."), fg=UI_GREY,
                 bg=UI_BG, font=(self.app.font_body, 9)).pack(anchor="w")
        keys = dict(DEFAULT_HOTKEYS)
        keys.update(SETTINGS.get("hotkeys") or {})
        for action, label in HOTKEY_ACTIONS:
            right = self.row(label, "Hotkey for this action.")
            text = normalize_hotkey(keys.get(action, "")).upper() or "-"
            b = tk.Label(right, text=text, fg=UI_GOLD, bg=UI_BUTTON, font=(self.app.font_body, 11), padx=10, pady=2, cursor="hand2")
            b.pack()
            b.bind("<Button-1>", lambda e, a=action: self.start_capture(a))
        problems = hotkey_conflicts(keys)
        if problems:
            tk.Label(self.content, text="\n".join(problems), fg="#ff6b6b", bg=UI_BG, font=(self.app.font_body, 10), justify="left").pack(anchor="w", pady=4)

    def start_capture(self, action):
        if self.capture_action == action:
            self.capture_action = None
            self.draw()
            return
        self.capture_action = action
        self.note("Press the new key now. Click the same key again to cancel.")
        self.win.bind("<KeyPress>", self.on_capture)
        self.win.focus_force()

    def on_capture(self, event):
        if not self.capture_action:
            return
        key = (event.keysym or "").lower()
        if key in ("control_l", "control_r", "alt_l", "alt_r", "shift_l", "shift_r"):
            return
        mods = []
        if event.state & 0x4:
            mods.append("ctrl")
        if event.state & 0x20000 or event.state & 0x8:
            mods.append("alt")
        if event.state & 0x1:
            mods.append("shift")
        if key.startswith("f") and key[1:].isdigit():
            name = key
        elif key == "escape":
            name = "esc"
        else:
            name = key
        hk = normalize_hotkey("+".join(mods + [name]))
        keys = dict(DEFAULT_HOTKEYS)
        keys.update(SETTINGS.get("hotkeys") or {})
        keys[self.capture_action] = hk
        problems = [p for p in hotkey_conflicts(keys) if not p.startswith("Warning:")]
        if problems:
            self.note(problems[0])
            return
        SETTINGS["hotkeys"] = keys
        save_settings()
        self.capture_action = None
        self.app.bind_hotkeys()
        self.draw()

    def tab_pricing(self):
        self.entry("league", "League", "Leave empty to detect the current league automatically.")
        self.slider("undercut_percent", "Undercut %", "When undercut mode is on, the shop note is this much below the estimate.", 0, 50, 1, "{:.0f}%")
        self.toggle("undercut_on", "Undercut mode", "Same switch as the undercut hotkey. Off by default.")
        self.slider("trade_match_percent", "Trade match %", "Live trade search looks for similar items with your best mods at least this close to your roll.", 50, 100, 1, "{:.0f}%")
        self.slider("price_refresh_hours", "Price refresh", "How many hours a downloaded price snapshot stays fresh. 24 is the default.", 1, 72, 1, "{:.0f}h")
        self.entry("poesessid", "POESESSID", "Optional. Leave empty. The trade check works without logging in.", secret=True)
        self.slider("rare_caution", "Rare estimate caution", "Higher is more careful, so rare estimates come out lower. Items with a godly modifier are never reduced.", 0, 100, 1, "{:.0f}")
        self.choice("price_note_style", "Note style", "Auto keeps the note style already on the item. Or always use ~price or ~b/o.",
                    [("auto", "Auto"), ("price", "~price"), ("b/o", "~b/o")])

    def tab_tiers(self):
        tk.Label(self.content, text=tr("Leave a threshold empty to keep the live currency default."), fg=UI_GREY,
                 bg=UI_BG, font=(self.app.font_body, 9)).pack(anchor="w")
        self.entry("tier_green_min", "Green starts at", "Worth in Exalted Orbs where green begins. Empty = Orb of Augmentation.", numeric=True)
        self.entry("tier_purple_min", "Purple starts at", "Worth in Exalted Orbs where purple begins. Empty = just above 1 Exalted Orb.", numeric=True)
        self.entry("tier_orange_min", "Orange starts at", "Worth in Exalted Orbs where orange begins. Empty = 1 Chaos Orb.", numeric=True)
        self.entry("tier_red_min", "Red starts at", "Worth in Exalted Orbs where red begins. Empty = 1 Divine Orb.", numeric=True)
        for key, label in (("tier_green_colour", "Green colour"), ("tier_purple_colour", "Purple colour"),
                           ("tier_orange_colour", "Orange colour"), ("tier_red_colour", "Red colour")):
            self.entry(key, label, "Colour as #RRGGBB. The default matches the loot filter.")

    def tab_about(self):
        f = self.content
        tk.Label(f, text=f"Wraeclast Companion  v{APP_VERSION}", fg=UI_GOLD, bg=UI_BG,
                 font=(self.app.font_title, 13), anchor="w").pack(fill="x", pady=(4, 1))
        tk.Label(f, text=tr("Built with Grok Bot"), fg="#cfc6b4", bg=UI_BG,
                 font=(self.app.font_body, 10), anchor="w").pack(fill="x", pady=(0, 6))

        def _section(title, lines, col="#cfc6b4"):
            _ui_divider(f)
            tk.Label(f, text=tr(title), fg=UI_GOLD, bg=UI_BG,
                     font=(self.app.font_title, 11), anchor="w").pack(fill="x", pady=(4, 2))
            for line in lines:
                tk.Label(f, text=tr(line), fg=col, bg=UI_BG, font=(self.app.font_body, 9),
                         anchor="w", justify="left", wraplength=700).pack(fill="x", pady=1)

        _section("DISCLAIMER", [
            "This product isn't affiliated with or endorsed by Grinding Gear Games in any way.",
            "Provided as-is with no warranty. Use at your own risk.",
        ], col=UI_WARN)

        _section("HOW IT WORKS & PRIVACY", [
            "Clipboard is read only once per manual keypress or strip click. Clicking the Hotkey Strip never sends keystrokes to the game.",
            "Client.txt log reading is off by default and strictly read-only when enabled.",
            "Never reads game memory, never modifies game files, never automates gameplay, and includes no Grinding Gear Games art.",
            "Network calls: poe2scout and poe.ninja economy endpoints (daily price refresh), plus the official PoE 2 trade API only when you run a live trade check.",
        ])
        tk.Label(f, text=f"{tr('Your settings and shop ledger are stored locally in:')} {DATA_DIR}",
                 fg=UI_GREY, bg=UI_BG, font=(self.app.font_body, 9),
                 anchor="w", justify="left", wraplength=700).pack(fill="x", pady=(2, 4))

        _section("CREDITS & DATA SOURCES", [
            "Passive tree data: Grinding Gear Games official poe2-skilltree-export.",
            "Gem metadata cross-checked with poe2db.tw (CC BY-NC-SA 3.0; original curated summaries).",
            "Price data: poe2scout and poe.ninja (economy endpoints only).",
            "Loot-filter value tiers inspired by NeverSink's filter (MIT).",
            "Fontin is used only if already installed on your PC; otherwise system fonts are used.",
        ])

        feedback_btn = tk.Button(
            f, text=tr("Send feedback"), command=open_feedback_page,
            bg=UI_BUTTON, fg=UI_GOLD, activebackground="#1a1612", activeforeground=UI_GOLD,
            relief="flat", bd=0, highlightthickness=1, highlightbackground=UI_BORDER,
            font=(self.app.font_body, 10), padx=10, pady=3, cursor="hand2",
        )
        feedback_btn.pack(anchor="w", pady=(10, 4))
        self.about_feedback_button = feedback_btn

    def reset_tab(self):
        for key in TAB_KEYS.get(self.tab, []):
            SETTINGS[key] = json.loads(json.dumps(SETTINGS_DEFAULTS[key]))
        save_settings()
        apply_settings_globals()
        self.app.bind_hotkeys()
        self.app.apply_live_settings()
        self.draw()

    def reset_all(self):
        for key, value in SETTINGS_DEFAULTS.items():
            SETTINGS[key] = json.loads(json.dumps(value))
        save_settings()
        apply_settings_globals()
        self.app.bind_hotkeys()
        self.app.apply_live_settings()
        self.draw()




# ============================== HOTKEYS / APP ===============================

_OVERLAY_CONTEXT_FIELDS = ('_craft_scrollable', '_last_place', '_layout_editing', '_panel_drag', '_panel_scrollable', 'amt_entry', 'amt_var', 'craft_canvas', 'craft_frame', 'craft_host', 'craft_mode', 'craft_scroll_window', 'craft_tip', 'cur_menu', 'cur_var', 'drag', 'fl', 'font_body', 'font_caps', 'font_title', 'footer_frame', 'hdr', 'header_art', 'hover', 'mb', 'mb_frame', 'mod_legend', 'nl', 'note_controls', 'note_style', 'outer_border', 'panel_canvas', 'panel_content', 'panel_content_window', 'pl', 'pl_cur', 'price_div', 'price_section', 'props', 'r', 'tier_frame', 'tier_label', 'tier_line', 'tier_range', 'tmr', 'verdict_frame', 'visible', 'vl', 'wl', 'xl')
_OVERLAY_APPS = []


def _install_overlay_event_routing():
    if getattr(tk.CallWrapper, "_overlay_routing", False):
        return
    original = tk.CallWrapper.__call__
    def dispatch(wrapper, *args):
        try:
            widget = wrapper.widget
            top = widget
            while top is not None and not isinstance(top, (tk.Tk, tk.Toplevel)):
                top = top.master
            app = getattr(top, "_overlay_owner", None)
            if app is not None and getattr(app, "_contexts", None):
                name = getattr(wrapper.func, "__qualname__", "")
                if name != "Misc.after.<locals>.callit":
                    # Global or toplevel bindings receive the actual event widget.
                    idx = app._context_for_window(top)
                    if idx is not None:
                        app._activate_context(idx)
        except (tk.TclError, AttributeError):
            pass
        return original(wrapper, *args)

    tk.CallWrapper.__call__ = dispatch
    tk.CallWrapper._overlay_routing = True


class App:
    """Main Tk overlay application managing hotkeys, popups, ledger, and live trade."""
    def __init__(self):
        _install_overlay_event_routing()
        self.r = tk.Tk()
        self.r.overrideredirect(True)
        self.r.attributes("-topmost", True)
        try:
            self.r.attributes("-alpha", float(SETTINGS.get("popup_alpha", 0.75)))
        except tk.TclError:
            pass
        self.r.configure(bg=UI_BG)
        self.r.withdraw()
        self.tmr = None
        self.q = queue.Queue()
        self.visible = False
        self.hover = False
        self.last_item = None
        self.last_res = None
        self.busy = False
        self.last_press = {}
        self.key_down = set()
        self._key_lock = threading.RLock()
        self._capture_lock = threading.RLock()
        self.ledger_win = None
        self.guide_win = None
        self.exchange_win = None
        self.tracker_win = None
        self.help_win = None
        self.strip_win = None
        self.client_tailer = pf.ClientLogTailer(SETTINGS.get("client_log_path") or "")
        self.map_tracker = pf.MapRunTracker()
        self.drag = None
        UNDERCUT_ON[0] = bool(SETTINGS.get("undercut_on"))

        self._build_panel_ui()

        threading.Thread(target=DB.ensure_loaded, daemon=True).start()
        self._poll_client_log_if_enabled()
        self.r.after(60, self.poll)

    def _build_panel_ui(self):
        """Build the widgets for one overlay window."""
        o = tk.Frame(self.r, bg=UI_BG, padx=0, pady=0, bd=0, highlightthickness=0)
        self.outer_border = o
        o.pack(fill="both", expand=True)
        self.panel_canvas = tk.Canvas(o, bg=UI_BG, bd=0, highlightthickness=0,
                                      width=BOX_W, height=1, yscrollincrement=20)
        self.panel_canvas.pack(fill="both", expand=True)
        edge = tk.Frame(self.panel_canvas, bg=UI_BG, padx=0, pady=0, bd=0)
        self.panel_content = edge
        self.panel_content_window = self.panel_canvas.create_window(
            0, 0, window=edge, anchor="nw", width=BOX_W)
        inn = tk.Frame(edge, bg=UI_BG, bd=0)
        inn.pack(fill="both", expand=True)

        available = {}
        try:
            import tkinter.font as tkfont
            available = {f.lower(): f for f in tkfont.families(self.r)}
        except Exception:
            pass

        def pick_font(*names):
            for name in names:
                if name.lower() in available:
                    return available[name.lower()]
            return "Georgia"

        self.font_title = pick_font("Fontin SmallCaps", "Fontin", "Palatino Linotype", "Georgia")
        # Fontin (regular) is what the game uses for tooltip body text
        if "fontin" in available:
            self.font_body = available["fontin"]
        else:
            self.font_body = self.font_title
        self.font_caps = available.get("fontin smallcaps", self.font_title)

        self.header_art = _GameHeader(inn, self.font_title)
        self.hdr = self.header_art.canvas
        self.hdr.pack(fill="x")
        self.tier_line = _ui_divider(inn, diamond=False)

        self.tier_frame = tk.Frame(inn, bg=UI_BG, padx=8, pady=4)
        self.tier_frame.pack(fill="x")
        self.tier_label = tk.Label(self.tier_frame, text="", fg=UI_GREY, bg=UI_BG,
                                   font=(self.font_title, 16), justify="center",
                                   anchor="center", wraplength=BOX_W - 44, bd=0, pady=0)
        self.tier_label.pack(fill="x")
        self.tier_range = tk.Label(self.tier_frame, text="", fg=UI_GREY, bg=UI_BG,
                                   font=(self.font_body, 9), justify="center", anchor="center", bd=0, pady=0)
        self.tier_range.pack(fill="x")

        self.props = tk.Frame(inn, bg=UI_BG, padx=12, pady=5)
        self.props.pack(fill="x")
        self.price_div = _ui_divider(inn)

        self.verdict_frame = tk.Frame(inn, bg=UI_BG)
        self.verdict_frame.pack(fill="x")
        self.vl = self._centred(self.verdict_frame, UI_BRONZE, 12)
        self.vl.config(fg="#b99d70", font=(self.font_title, 12))
        self.vl.pack(fill="x", pady=(2, 0))

        pf = tk.Frame(inn, bg=UI_BG, padx=12, pady=5)
        pf.pack(fill="x")
        self.price_section = pf
        price_row = tk.Frame(pf, bg=UI_BG)
        self.pl = tk.Label(price_row, text="", fg=UI_GOLD, bg=UI_BG, font=(self.font_title, 15),
                           wraplength=BOX_W - 44, justify="center", bd=0, padx=0, pady=0)
        self.pl.pack(side="left", anchor="s")
        self.pl_cur = tk.Label(price_row, text="", fg="#b9a987", bg=UI_BG, font=(self.font_body, 11),
                               bd=0, padx=0, pady=0)
        self.pl_cur.pack(side="left", anchor="s", pady=(0, 2))

        self.xl = self._centred(pf, "#a6a093", 11)
        self.xl.pack(fill="x")
        self.nl = self._centred(pf, UI_GREY, 11)
        self.nl.pack(fill="x", pady=(2, 0))
        self.wl = self._centred(pf, "#b39168", 10)
        self.wl.pack(fill="x")

        # editable note: amount + currency + Copy + Add to shop
        ef = tk.Frame(pf, bg=UI_BG)
        ef.pack(anchor="center", pady=(6, 0))
        tk.Label(ef, text="Note:", fg=UI_GREY, bg=UI_BG, font=(self.font_body, 10)).pack(side="left")
        self.note_style = "~price"
        self.amt_var = tk.StringVar(value="")
        self.note_controls = ef
        self.amt_entry = tk.Entry(ef, textvariable=self.amt_var, width=6, bg=UI_BUTTON, fg="#d8d0bf",
                                  insertbackground=UI_GOLD, relief="flat", bd=0, highlightthickness=0,
                                  highlightbackground="#3a2d1f", highlightcolor=UI_BORDER,
                                  selectbackground="#3b2e1e", selectforeground="#e6dfd0",
                                  justify="center", font=(self.font_body, 11))
        self.amt_entry.pack(side="left", padx=4)
        self.cur_var = tk.StringVar(value="exalted")
        self.cur_menu = tk.OptionMenu(ef, self.cur_var, *[t for t, d in NOTE_TAGS])
        self.cur_menu.config(bg=UI_BUTTON, fg=UI_BRONZE, activebackground="#2a2118",
                             activeforeground=UI_GOLD, relief="flat", bd=0, highlightthickness=0,
                             indicatoron=1,
                             highlightbackground="#3a2d1f", highlightcolor=UI_BORDER,
                             font=(self.font_body, 10))
        try:
            menu = self.cur_menu["menu"]
            menu.config(bg=UI_BG, fg=UI_BRONZE, activebackground="#3b2e1e", activeforeground=UI_GOLD,
                        bd=0, relief="flat", font=(self.font_body, 10))
        except Exception:
            pass
        self.cur_menu.pack(side="left", padx=2)
        self._button(ef, "COPY", self.copy_edited_note).pack(side="left", padx=3)
        self._button(ef, "ADD TO SHOP", self.add_to_shop).pack(side="left", padx=3)

        self.mb_frame = tk.Frame(inn, bg=UI_BG)
        self.mb_frame.pack(fill="both", expand=True)
        _ui_divider(self.mb_frame)
        self.mb = tk.Frame(self.mb_frame, bg=UI_BG, padx=10, pady=5)
        self.mb.pack(fill="both", expand=True)

        self.craft_canvas = tk.Canvas(inn, bg=UI_BG, bd=0, highlightthickness=0, width=BOX_W, height=1)
        self.craft_host = self.craft_canvas
        self.craft_frame = tk.Frame(self.craft_canvas, bg=UI_BG, padx=12, pady=2)
        self.craft_scroll_window = self.craft_canvas.create_window(
            0, 0, window=self.craft_frame, anchor="nw", width=BOX_W)
        self.craft_mode = False
        for event in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.r.bind(event, self._craft_wheel, add="+")

        self.footer_frame = tk.Frame(inn, bg=UI_BG)
        self.footer_frame.pack(fill="x")
        _ui_divider(self.footer_frame)
        self.fl = tk.Label(inn, text="", fg=UI_GREY, bg=UI_BG, font=(self.font_body, 9),
                           anchor="center", justify="center", padx=12, bd=0, pady=0)
        self.fl.pack(fill="x", pady=(2, 0))
        self.craft_tip = tk.Label(inn, text="", fg="#a89a80", bg=UI_BG, font=(self.font_body, 10),
                                  anchor="center", justify="center", padx=12, bd=0, pady=0,
                                  wraplength=BOX_W - 36)
        self.craft_tip.pack(fill="x", pady=(1, 0))
        bf = tk.Frame(inn, bg=UI_BG, padx=12, pady=3)
        bf.pack(fill="x", side="bottom")
        bfc = tk.Frame(bf, bg=UI_BG)
        bfc.pack(anchor="center")
        self.mod_legend = tk.Label(bfc, text="◆ Godly   ◇ Great   · Good", fg=UI_GREY, bg=UI_BG,
                                   font=(self.font_body, 9))
        self.mod_legend.pack(side="left", padx=(0, 10))
        self._button(bfc, "SHOP [F6]", self.open_ledger).pack(side="left", padx=3)
        self._button(bfc, "CLOSE [ESC]", self.hide).pack(side="left", padx=3)

        # Group information like an in-game tooltip: properties, modifiers, then valuation.
        for widget in inn.pack_slaves():
            widget.pack_forget()
        for widget in (self.hdr, self.tier_line, self.tier_frame,
                       self.props, self.mb_frame, self.price_div, self.verdict_frame,
                       pf, self.footer_frame):
            widget.pack(fill="x")
        self.fl.pack(fill="x", pady=(2, 0))
        self.craft_tip.pack(fill="x", pady=(1, 0))
        bf.pack(fill="x")

        self.r.bind("<Escape>", lambda e: self.hide())
        # drag the popup by its header
        for w in (self.hdr, self.tier_frame, self.tier_label, self.tier_range):
            w.bind("<ButtonPress-1>", self.drag_start)
            w.bind("<B1-Motion>", self.drag_move)
            w.bind("<ButtonRelease-1>", lambda e: self._panel_drag_end(self._current_panel(), e)
                   if getattr(self, "_panel_drag", None) else None)
        # pause auto-hide while the mouse is over the popup
        self.r.bind("<Enter>", self.on_enter)
        self.r.bind("<Leave>", self.on_leave)

    def _centred(self, parent, fg, size=11):
        return tk.Label(parent, text="", fg=fg, bg=UI_BG, font=(self.font_body, size),
                        wraplength=BOX_W - 44, justify="center", anchor="center", bd=0, pady=1, padx=0)

    def _button(self, parent, text, command):
        # Borderless text buttons; a faint fill appears only on hover.
        parent_bg = parent.cget("bg")
        font = (self.font_caps, 10)
        label = text.title().replace("[F6]", "[F6]").replace("[Esc]", "[Esc]")
        b = tk.Button(parent, text=label, command=command, bg=parent_bg, fg="#a08e70",
                      activebackground="#1d1812", activeforeground=UI_GOLD,
                      disabledforeground="#5c5142", relief="flat", overrelief="flat", bd=0,
                      highlightthickness=0, font=font, padx=6, pady=1, cursor="hand2")
        b.bind("<Enter>", lambda e: b.config(bg="#1d1812", fg=UI_GOLD), add="+")
        b.bind("<Leave>", lambda e: b.config(bg=parent_bg, fg="#a08e70"), add="+")
        return b

    def _rich_line(self, parent, segments, size=11, bg=UI_BG, pady=0):
        """One centred line made of differently coloured pieces."""
        row = tk.Frame(parent, bg=bg, bd=0)
        row.pack(fill="x", pady=pady)
        inner = tk.Frame(row, bg=bg, bd=0)
        inner.pack(anchor="center")
        for text, col, *small in segments:
            tk.Label(inner, text=text, fg=col, bg=bg, bd=0, padx=0, pady=0, highlightthickness=0,
                     font=(self.font_body, small[0] if small else size)).pack(side="left", anchor="s")
        return row

    def _mod_line(self, text, col, bg=UI_BG, marker="", tag=""):
        # Long modifiers use a wrapping label; short ones can have a small grade marker.
        wide = len(text) > 38
        try:
            import tkinter.font as tkfont
            f = tkfont.Font(root=self.r, font=(self.font_body, 11))
            width = f.measure(f"{marker}  {text}   ") + (tkfont.Font(root=self.r, font=(self.font_body, 9)).measure(tag) if tag else 0)
            wide = width > BOX_W - 50
        except Exception:
            pass
        wide = False
        marker_width = 20 if marker else 0
        try:
            import tkinter.font as tkfont
            f = tkfont.Font(root=self.r, font=(self.font_body, 11))
            wide = f.measure(text) + 2 * marker_width > BOX_W - 56
        except Exception:
            wide = len(text) > 48
        if wide:
            shown = (f"{marker} " if marker else "") + text
            tk.Label(self.mb, text=shown, fg=col, bg=UI_BG, font=(self.font_body, 11),
                     wraplength=BOX_W - 60, justify="center", anchor="center", bd=0,
                     padx=6, pady=2).pack(fill="x", pady=1)
        elif marker:
            row = tk.Frame(self.mb, bg=UI_BG, bd=0)
            row.pack(fill="x", pady=1)
            inner = tk.Frame(row, bg=bg, bd=0)
            inner.pack(anchor="center")
            left = tk.Frame(inner, bg=bg, width=marker_width, height=20, bd=0)
            left.pack(side="left", fill="y")
            left.pack_propagate(False)
            tk.Label(left, text=marker, fg=col, bg=bg, bd=0, padx=0, pady=0,
                     font=(self.font_body, 10)).place(relx=.35, rely=.5, anchor="center")
            tk.Label(inner, text=text, fg=col, bg=bg, bd=0, padx=0, pady=2,
                     font=(self.font_body, 11)).pack(side="left")
            tk.Frame(inner, bg=bg, width=marker_width, height=1, bd=0).pack(side="left")
        else:
            tk.Label(self.mb, text=text, fg=col, bg=bg, font=(self.font_body, 11),
                     wraplength=BOX_W - 60, justify="center", anchor="center", bd=0,
                     padx=6, pady=2).pack(fill="x", pady=1)

    # ---- thread-safe plumbing: hotkeys only put jobs on a queue ----
    def poll(self):
        self._track_foreground_focus()
        try:
            while True:
                fn = self.q.get_nowait()
                try:
                    fn()
                except Exception as e:
                    print("[Overlay] error:", e)
        except queue.Empty:
            pass
        try:
            self._check_monitor_changes()
        except Exception as e:
            print("[Overlay] monitor check:", e)
        self._main_root().after(60, self.poll)

    def _key_released(self, event):
        try:
            name = (event.name or "").lower()
            with self._hotkey_lock():
                matched = set()
                for action, logical in (("price_copy", "f5"), ("price_only", "f11"),
                                        ("craft", "f3"), ("trade", "f7")):
                    if hotkey_base(hotkey_for(action)) == name:
                        matched.add(logical)
                if matched:
                    self.key_down.difference_update(matched)
                else:
                    self.key_down.discard(name)
            # hold-to-show: letting go of F5 / F11 hides the price popup
            if not SETTINGS.get("hold_to_show", False):
                return
            held = getattr(self, "hold_key", None)
            action = {"f5": "price_copy", "f11": "price_only", "f3": "craft"}.get(held)
            bound = hotkey_base(hotkey_for(action)) if action else None
            if held in ("f5", "f11", "f3") and name == bound:
                self.q.put(self._release_panel)
        except Exception:
            pass

    def _hide_if_released(self, key):
        # the popup can arrive after a very quick tap; then show it briefly
        if getattr(self, "_contexts", None):
            self._select_panel_context("craft" if key == "f3" else "popup")
        if not SETTINGS.get("hold_to_show", False):
            return
        if self._is_pinned():
            return
        if key not in self.key_down:
            if getattr(self, "_layout_editing", False) or getattr(self, "_panel_drag", None):
                return
            if panel_position(self._current_panel()) == "custom":
                self._keep_custom_panel()
                return
            if self.tmr:
                try:
                    self.r.after_cancel(self.tmr)
                except Exception:
                    pass
            self.tmr = self._panel_after(int(float(SETTINGS.get("tap_seconds", 2.5)) * 1000), self._auto_hide)

    def _hotkey_lock(self):
        lock = getattr(self, "_key_lock", None)
        if lock is None:
            lock = threading.RLock()
            self._key_lock = lock
        return lock

    def debounce(self, key, seconds=0.6):
        """Accept one action per physical press; ignore repeats until the key is released."""
        with self._hotkey_lock():
            if key in self.key_down:
                return False
            self.key_down.add(key)
            self.last_press[key] = time.time()
            # Latch the physical key during normal operation. The logical action remains
            # blocked even if repeated keyboard events arrive while it is held.
            return True

    def hide(self):
        self._cancel_panel_motion(self.r)
        self._return_game_focus()
        getattr(self, "_pinned_panels", set()).discard(self._current_panel())
        if getattr(self, "_editing_panel", None) in ("popup", "craft"):
            self._editing_panel = None
            self._set_panel_noactivate(self.r)
        self._layout_editing = False
        self._panel_drag = None
        if self.visible:
            self.r.withdraw()
            self.visible = False
        if self.tmr:
            try:
                self.r.after_cancel(self.tmr)
            except Exception:
                pass
            self.tmr = None

    def hide_if_visible(self):
        def dismiss():
            self._each_overlay_context(self.hide)
            if self._is_pinned("ledger"):
                self._close_panel("ledger")
        self.q.put(dismiss)

    def drag_start(self, e):
        panel = self._current_panel()
        self.drag = None
        self._panel_drag_start(panel, e)

    def drag_move(self, e):
        if getattr(self, "_panel_drag", None):
            self._panel_drag_move(self._panel_drag["panel"], e)
        elif self.drag:
            x, y = clamp_panel(e.x_root - self.drag[0], e.y_root - self.drag[1],
                               self.r.winfo_width(), self.r.winfo_height(), list_monitors(self.r))
            self.r.geometry(_geometry(x, y))

    def on_enter(self, e):
        self.hover = True
        if self.tmr:
            self.r.after_cancel(self.tmr)
            self.tmr = None

    def on_leave(self, e):
        # ignore leave events caused by moving between child widgets
        x, y = self.r.winfo_pointerxy()
        rx, ry = self.r.winfo_rootx(), self.r.winfo_rooty()
        if rx <= x <= rx + self.r.winfo_width() and ry <= y <= ry + self.r.winfo_height():
            return
        self.hover = False
        self.schedule_hide()

    def schedule_hide(self):
        if self.tmr:
            self.r.after_cancel(self.tmr)
        if not SETTINGS.get("hold_to_show", False) and not SETTINGS.get("tap_auto_hide", False):
            self.tmr = None
            return
        if self._is_pinned() or getattr(self, "_panel_drag", None) or getattr(self, "_layout_editing", False):
            self.tmr = None
            return
        self.tmr = self._panel_after(int(AUTO_HIDE_SECONDS * 1000), self._auto_hide)

    def footer(self):
        uc = tr("  |  UNDERCUT ON") if UNDERCUT_ON[0] else ""
        n_items = len([k for k in DB.prices if "|" not in k])
        self.fl.config(text=tr("{0}   |   {1} items   |   snapshot {2}{3}").format(
            DB.league, n_items, tr(DB.age_text()), uc))

    def current_note(self):
        amt = self.amt_var.get().strip()
        try:
            amt_n = max(1, int(round(float(amt))))
        except Exception:
            return ""
        return f"{self.note_style} {amt_n} {self.cur_var.get()}"

    def copy_edited_note(self):
        note = self.current_note()
        if note:
            try:
                pyperclip.copy(note)
                if getattr(self, "last_raw", None):
                    self._strip_note_item = (note, self.last_raw)
                self.nl.config(text=tr("Shop note copied: {0}").format(note))
                self._layout_details()
            except Exception:
                pass

    def add_to_shop(self):
        if not self.last_item or not self.last_res:
            return
        note = self.current_note() or self.last_res.get("note", "")
        LEDGER.add(self.last_item, self.last_res, note)
        self.nl.config(text=tr("Added to shop ledger: {0}   [F6 opens the shop]").format(note))
        self._layout_details()
        if self.ledger_win is not None:
            self.refresh_ledger()

    def _layout_details(self):
        for w in (self.xl, self.nl, self.wl):
            w.pack_forget()
        for w in (self.xl, self.nl, self.wl):
            if w.cget("text"):
                w.pack(fill="x", before=self.note_controls)

    def _show_properties(self, it):
        for w in self.props.winfo_children():
            w.destroy()

        def num(v):
            try:
                return f"{float(v):.0f}" if abs(float(v)) >= 10 or float(v).is_integer() else f"{float(v):.1f}"
            except Exception:
                return str(v)

        props = []
        # Rarity is already expressed by the header; only name the class when no properties exist.
        if it["tier"]:
            props.append(("Tier", str(it["tier"])))
        if it.get("ilvl"):
            props.append(("Item Level", str(it["ilvl"])))
        if (it.get("stack") or 1) > 1:
            props.append(("Stack Size", str(it["stack"])))
        if it.get("quality"):
            props.append(("Quality", f"+{num(it['quality'])}%"))
        if it.get("pdps"):
            props.append(("Physical DPS", num(it["pdps"])))
        if it.get("edps") or it.get("cdps"):
            dps_ele = (it.get("edps") or 0) + (it.get("cdps") or 0)
            props.append(("Other DPS", num(dps_ele)))
        if it.get("arm"):
            props.append(("Armour", num(it["arm"])))
        if it.get("ev"):
            props.append(("Evasion Rating", num(it["ev"])))
        if it.get("es"):
            props.append(("Energy Shield", num(it["es"])))
        if it.get("spirit"):
            props.append(("Spirit", str(num(it["spirit"]))))
        if it.get("sockets"):
            props.append(("Sockets", str(it["sockets"])))

        if not props and it.get("cls"):
            tk.Label(self.props, text=it["cls"], fg=UI_GREY, bg=UI_BG, font=(self.font_body, 11),
                     justify="center", anchor="center", wraplength=BOX_W - 44, bd=0).pack(fill="x")
        groups, cur, length = [], [], 0
        for label, value in props:
            n = len(label) + len(value) + 5
            if cur and (len(cur) >= 2 or length + n > 46):
                groups.append(cur)
                cur, length = [], 0
            cur.append((label, value))
            length += n
        if cur:
            groups.append(cur)
        for group in groups:
            segs = []
            for i, (label, value) in enumerate(group):
                if i:
                    segs.append(("      ", UI_GREY))
                segs.extend([(label + ": ", UI_GREY), (value, "#ffffff")])
            self._rich_line(self.props, segs)
        if it.get("corrupted"):
            tk.Label(self.props, text="Corrupted", fg="#b0443a", bg=UI_BG,
                     font=(self.font_title, 11), justify="center", anchor="center").pack(fill="x")

    def _draw_trend_arrow(self, host):
        ind = getattr(host, "_price_indicators", None)
        if not ind or "arrow" not in ind:
            return
        try:
            import tkinter.font as tkfont
            c = ind["arrow"]
            font = tkfont.Font(root=c, font=ind["value"].cget("font"))
            point_size = font.actual("size")
            pixels = abs(point_size) if point_size < 0 else c.winfo_fpixels("1p") * point_size
            size = max(12, int(round(pixels)))
            direction = ind.get("direction", "flat")
            colour = TREND_COLOURS[direction]
            state = (size, direction, colour)
            if ind.get("drawn") == state:
                return
            ind["drawn"] = state
            c.delete("all")
            c.configure(width=size, height=size)
            s = float(size)
            # Vector drawing avoids missing arrow glyphs in Fontin and language fonts.
            if direction == "flat":
                c.create_line(s * .14, s * .50, s * .86, s * .50,
                              fill=colour, width=max(2, int(round(s * .14))), capstyle="round")
            else:
                points = [(.50, .04), (.94, .49), (.65, .49), (.65, .95),
                          (.35, .95), (.35, .49), (.06, .49)]
                coords = []
                for px, py in points:
                    coords.extend((px * s, (py if direction == "up" else 1.0 - py) * s))
                c.create_polygon(*coords, fill=colour, outline=colour)
        except tk.TclError:
            pass

    def _render_price_indicators(self, verdict, ws, trend):
        """Render coloured indicators from canonical data, independently of language."""
        host = self.verdict_frame
        ind = getattr(host, "_price_indicators", None)
        if ind is None:
            if not ws and not trend:
                return
            ind = {}
            host._price_indicators = ind

        def set_text(w, source, translated, **options):
            w.config(text=translated, **options)
            w._src_text = source
            shaped = rtl_shape(translated) if is_rtl() else translated
            if shaped != translated:
                w._i18n_lock = True
                try:
                    w.config(text=shaped)
                finally:
                    w._i18n_lock = False
            w._rtl_shaped = shaped != translated

        for child in host.pack_slaves():
            child.pack_forget()

        labels = []
        if ws:
            if "badge" not in ind:
                ind["badge"] = tk.Label(host, text="", fg=UI_GOLD, bg=UI_BG,
                    font=(self.font_title, 12), bd=0, padx=10, pady=1,
                    highlightthickness=1, wraplength=BOX_W - 70, justify="center")
                ind["badge"]._base_font = (self.font_title, 12)
            badge = ind["badge"]
            colour = WAYSTONE_COLOURS.get(ws["verdict"], UI_GOLD)
            translated = f"[{tr('Waystone')}: {tr(ws['verdict'])}]"
            set_text(badge, f"[Waystone: {ws['verdict']}]", translated, fg=colour,
                     highlightbackground=colour, highlightcolor=colour)
            badge.pack(anchor="center", pady=(3, 1))
            labels.append(badge)

        if verdict or (not ws and not trend):
            self.vl.pack(fill="x", pady=(2, 0))

        if trend:
            if "row" not in ind:
                row = tk.Frame(host, bg=UI_BG)
                ind["row"] = row
                ind["arrow"] = tk.Canvas(row, width=16, height=16, bg=UI_BG,
                                         bd=0, highlightthickness=0)
                ind["value"] = tk.Label(row, text="", fg=UI_GREY, bg=UI_BG,
                    font=(self.font_title, 12), bd=0, padx=0, pady=1, justify="center")
                ind["hint"] = tk.Label(row, text="", fg="#b99d70", bg=UI_BG,
                    font=(self.font_title, 12), bd=0, padx=0, pady=1,
                    justify="center", wraplength=BOX_W - 160)
                for key in ("value", "hint"):
                    ind[key]._base_font = (self.font_title, 12)
                ind["value"].bind("<Configure>", lambda _e, h=host: self._draw_trend_arrow(h), add="+")
            # price_trend returns canonical arrow identifiers; never inspect translated text.
            direction = {"▲": "up", "▼": "down"}.get(trend.get("arrow"), "flat")
            ind["direction"] = direction
            pct = trend["pct"]
            sign = "+" if pct > 0 else ""
            ind["value"].config(text=f"{sign}{pct:.0f}%", fg=TREND_COLOURS[direction])
            set_text(ind["hint"], f"(7d) · {trend['hint']}", f"(7d) · {tr(trend['hint'])}")
            rtl = is_rtl()
            side = "right" if rtl else "left"
            for key in ("arrow", "value", "hint"):
                ind[key].pack_forget()
            ind["arrow"].pack(side=side, padx=(4, 0) if rtl else (0, 4))
            ind["value"].pack(side=side)
            ind["hint"].pack(side=side, padx=(0, 6) if rtl else (6, 0))
            ind["row"].pack(anchor="center", pady=(1, 0))
            labels.extend((ind["value"], ind["hint"]))

        try:
            custom_font = _text_scale("popup") != 1.0
        except (TypeError, ValueError):
            custom_font = False
        localized = CURRENT_LANG != "en" or custom_font or getattr(self, "_global_fonts_applied", False)
        if localized or ind.get("localized"):
            for label in labels:
                apply_fonts(label)
            ind["localized"] = True
        if trend:
            self._draw_trend_arrow(host)

    def show(self, x, y, it, res):
        self._prepare_panel_window("popup")
        self._last_panels = getattr(self, "_last_panels", {})
        self._last_panels["popup"] = (it, res)
        if getattr(self, "_layout_editing", False) and self._current_panel() != "popup":
            self._layout_editing = False
        if self._current_panel() != "popup":
            getattr(self, "_pinned_panels", set()).discard(self._current_panel())
        self._set_craft_mode(False)
        self.panel_canvas.yview_moveto(0)
        if SETTINGS.get("show_note_controls", True):
            self.note_controls.pack(anchor="center", pady=(6, 0))
        else:
            self.note_controls.pack_forget()
        fg, bg = RARITY_STYLE.get(it["rarity"], ("#c8c8c8", "#1e1d1b"))
        self.header_art.set(it["name"] or it["base"],
                            it["base"] if it["base"] and it["base"] != it["name"] else "",
                            fg, bg)
        self._show_properties(it)

        # Classify one item, just like the loot filter; stack totals remain shown below.
        tier = value_tier(res.get("unit_ex"))
        tier_range = ""
        if tier == "unknown":
            tcol, tbg = "#8a8780", "#151413"
            ttext = "PRICE UNKNOWN – CHECK TRADE"
        else:
            tcol, tbg, tname = VALUE_TIERS[tier]
            tcol = tier_colour(tier) if tier in ("red", "orange", "purple", "green") else tcol
            precise = res.get("price_text") or natural_price(res["unit_ex"])["text"]
            ttext = "WORTH: " + precise
            tier_range = "Below Orb of Augmentation – not worth selling" if tier == "none" and SETTINGS.get("show_range_text", True) else ""
        self.tier_frame.config(bg=UI_BG)
        self.tier_label.config(text=ttext, fg=tcol, bg=UI_BG)
        self.tier_range.config(text=tier_range, bg=UI_BG)
        if tier_range:
            self.tier_range.pack(fill="x")
        else:
            self.tier_range.pack_forget()
        if tier in ("red", "orange", "purple", "green"):
            _ui_set_line(self.tier_line, _ui_mix(UI_BG, tcol, .72))
        else:
            _ui_set_line(self.tier_line, "#554b3e")

        verdict = res.get("verdict", "")
        ws = None
        trend = None
        if SETTINGS.get("feat_waystone_check", True) and pf.is_waystone_item(getattr(self, "last_raw", ""), it):
            ws = pf.waystone_analyse(getattr(self, "last_raw", ""), it, build_profile())
            verdict = verdict or ws["reason"]
        if SETTINGS.get("feat_price_trends", True) and res.get("unit_ex"):
            tr_info = pf.price_trend(it.get("name") or it.get("base") or "", res.get("unit_ex"))
            if tr_info and tr_info.get("label"):
                trend = tr_info
        self.vl.config(text=verdict, fg="#b99d70")
        self._render_price_indicators(verdict, ws, trend)
        if verdict or ws or trend:
            self.verdict_frame.pack(fill="x", before=self.price_section)
        else:
            self.verdict_frame.pack_forget()

        price = res.get("price_text", "") or ""
        m = re.match(r"^(<\s*\S+|~\s*[-\d.,]+|[-\d.,]+)\s+(.+)$", price)
        if m:
            currency = m.group(2)
            self.pl.config(text=m.group(1), fg=UI_GOLD)
            self.pl_cur.config(text=" " + currency)
            self.pl_cur.pack(side="left", anchor="s", pady=(0, 2))
        else:
            self.pl.config(text=price, fg="#b5a88f")
            self.pl_cur.config(text="")
            self.pl_cur.pack_forget()

        # Wrap secondary details between complete pieces of information.
        import tkinter.font as tkfont
        detail_font = tkfont.Font(root=self.r, font=(self.font_body, 11))
        detail_lines = []
        for source_line in (res.get("sub_text", "") or "").split("\n"):
            current = ""
            for part in re.split(r" {3,}", source_line.strip()):
                part = part.strip()
                if not part:
                    continue
                m_listed = re.fullmatch(r"(\d+) listed", part)
                if m_listed:
                    part = f"{int(m_listed.group(1)):,} listed"
                candidate = (current + "  |  " + part) if current else part
                if current and detail_font.measure(candidate) > BOX_W - 52:
                    detail_lines.append(current)
                    current = part
                else:
                    current = candidate
            if current:
                detail_lines.append(current)
        if res.get("combo"):
            detail_lines.append(res["combo"])
        extra = "\n".join(detail_lines)
        self.xl.config(text=extra)
        stack = res.get("stack", 1)
        stack_txt = f" (whole stack of {stack})" if stack and stack > 1 else ""
        if res.get("note") and res.get("copy", True):
            self.nl.config(text=tr("Shop note copied: {0}{1}").format(res["note"], stack_txt))
        elif res.get("note"):
            self.nl.config(text=tr("Shop note (not copied): {0}{1}").format(res["note"], stack_txt))
        else:
            self.nl.config(text="")
        warn = (res.get("warn", "") or "").replace(
            "Estimate from mods only - press F7 to check live trade before listing",
            "Modifier-based estimate - press F7 to check trade")
        if not SETTINGS.get("show_trade_hint", True):
            warn = ""
        self.wl.config(text=warn)
        self._layout_details()
        if res.get("trade_lines") is None:
            self.last_res = res
            self.note_style = res.get("style", "~price")
            self.amt_var.set(str(res.get("note_amount", "")) if res.get("note") else "")
            if res.get("note_tag"):
                self.cur_var.set(res["note_tag"])

        for w in self.mb.winfo_children():
            w.destroy()
        if res.get("trade_lines") is not None:
            trade_colours = {
                "#38bdf8": "#b99d70",
                "#5ce68a": UI_GOLD,
                "#facc15": "#c9ae80",
                "#fb923c": UI_WARN,
                "#a39480": "#8d8578",
                "#7a6a52": "#776b59",
            }
            for text, col in res["trade_lines"]:
                tk.Label(self.mb, text=text, fg=trade_colours.get(col, UI_GOLD), bg=UI_BG,
                         font=(self.font_body, 11), wraplength=BOX_W - 50,
                         justify="center", anchor="center").pack(fill="x", pady=1)
        elif res.get("graded"):
            order = {"godly": 0, "great": 1, "good": 2, "normal": 3}
            markers = {"godly": "◆", "great": "◇", "good": "·", "normal": ""}
            rows = sorted(res["graded"], key=lambda g: (order[g["grade"]], -g["w"]))[:7]
            for g in rows:
                col, bgc, weight, tag = GRADE_STYLE[g["grade"]]
                # keep ordinary explicit modifiers in the game's blue with no extra marker
                self._mod_line(g["text"], col, bgc, markers[g["grade"]], tag)
        else:
            lns = res.get("lines") or []
            for line in lns[:7]:
                hot = is_hot_mod(line)
                self._mod_line(line, "#c9ae80" if hot else UI_BLUE,
                               UI_BG, "◇" if hot else "", "")
        if self.mb.winfo_children():
            self.mb_frame.pack(fill="x", before=self.price_div)
        else:
            self.mb_frame.pack_forget()
        legend_visible = res.get("trade_lines") is None and bool(res.get("graded")) and SETTINGS.get("show_mod_legend", True)
        self.mod_legend.pack_forget()
        footer_children = self.mod_legend.master.winfo_children()
        if legend_visible:
            self.mod_legend.pack(side="left", padx=(0, 10), before=footer_children[1])
        self.footer()
        tip = craft_tip(getattr(self, "last_raw", ""), it, res) if SETTINGS.get("show_craft_tip", True) else ""
        self.craft_tip.config(text=tip)
        if tip:
            self.craft_tip.pack(fill="x", pady=(1, 0), before=self.craft_tip.master.pack_slaves()[-1])
        else:
            self.craft_tip.pack_forget()
        self.place(x, y)

    def _cancel_panel_motion(self, win=None):
        win = win or self.r
        timer = getattr(win, "_motion_timer", None)
        if timer is not None:
            try:
                win.after_cancel(timer)
            except tk.TclError:
                pass
            win._motion_timer = None

    def _requested_panel_rect(self, win):
        try:
            geometry = win.wm_geometry()
            m = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", geometry)
            if m:
                return tuple(int(v) for v in m.groups()[2:]) + tuple(int(v) for v in m.groups()[:2])
        except (tk.TclError, ValueError):
            pass
        return win.winfo_x(), win.winfo_y(), win.winfo_width(), win.winfo_height()

    def _move_panel_smoothly(self, win, target_x, target_y):
        sx, sy, width, height = self._requested_panel_rect(win)
        self._cancel_panel_motion(win)
        if (sx, sy) == (target_x, target_y):
            return
        started = time.monotonic()
        duration = 0.13

        def step(i):
            win._motion_timer = None
            try:
                if not win.winfo_exists() or not win.winfo_ismapped():
                    return
            except tk.TclError:
                return
            t = min(1.0, max(i / 8.0 if i == 1 else 0.0, (time.monotonic() - started) / duration))
            eased = 1 - (1 - t) ** 3
            x = round(sx + (target_x - sx) * eased)
            y = round(sy + (target_y - sy) * eased)
            win.geometry(_geometry(x, y))
            if t < 1.0:
                win._motion_timer = win.after(16, lambda: step(i + 1))

        step(1)

    def place(self, x, y):
        panel = self._current_panel()
        updating = getattr(self, "_updating_window", None) is self.r and self.visible
        previous_rect = self._requested_panel_rect(self.r) if updating else None
        if not updating:
            self._cancel_panel_motion(self.r)
        self._last_place = (x, y)
        if not updating:
            self._track_foreground_focus()
        self._sync_grip(panel)
        if panel == "craft":
            self._bind_craft_dragging()
        self._scale_widgets(self.r, panel)
        self.r.update_idletasks()
        scale = panel_scale(panel)
        manual = panel_custom_size(panel)
        font_w = _text_scale("popup") if panel in ("popup", "craft") else 1.0
        width = manual[0] if manual else int(round(BOX_W * scale * max(1.0, font_w)))
        monitors = list_monitors(self.r)
        mode = panel_position(panel)
        target = game_monitor(self.r, x, y)
        if mode == "tooltip":
            target = next((m for m in monitors if m[0] <= x < m[2] and m[1] <= y < m[3]), target)
        elif mode == "custom":
            saved = custom_panel_position(panel)
            if saved is not None:
                target = monitor_for_rect(saved[0], saved[1], width,
                                          manual[1] if manual else max(1, self.r.winfo_reqheight()), monitors)
            elif SETTINGS_DEFAULTS[panel + "_position"] == "tooltip":
                target = next((m for m in monitors if m[0] <= x < m[2] and m[1] <= y < m[3]), target)
        margin = 8 if mode in ("tooltip", "custom") else PANEL_MARGIN
        width = min(width, max(1, target[2] - target[0] - 2 * margin))
        if updating:
            follow = (mode == "tooltip" and not self._is_pinned(panel)
                      and not getattr(self, "_panel_drag", None))
            preserve_monitor = target if follow else monitor_for_rect(*previous_rect, monitors)
            width = min(previous_rect[2], preserve_monitor[2] - preserve_monitor[0])
        self._reflow_panel(panel, width)
        requested = self._fit_panel_viewport(width)
        h = manual[1] if manual else max(int(round(300 * scale)), requested)
        h = min(h, max(1, target[3] - target[1] - 2 * margin))
        if updating:
            h = min(previous_rect[3], preserve_monitor[3] - preserve_monitor[1])
        self._fit_panel_viewport(width, h)

        # Sit beside the game's own tooltip instead of on top of it: the game
        # draws its tooltip next to the cursor, so jump a tooltip's width away,
        # towards whichever side of the screen has more room.
        sw, sh = target[2] - target[0], target[3] - target[1]
        gap = int(sh * float(SETTINGS.get("popup_gap_fraction", POPUP_GAP_FRACTION)))
        midpoint = (target[0] + target[2]) // 2
        px = x - gap - width if x > midpoint else x + gap
        py = y - h // 2
        if mode == "tooltip":
            px, py = clamp_panel(px, py, width, h, [target], 8)
        else:
            px, py = resolve_panel_position(panel, self.r, x, y, width, h, beside=(px, py))
        d = getattr(self, "_panel_drag", None)
        if d and d.get("panel") == panel and d.get("xy"):
            px, py = clamp_panel(*d["xy"], width, h, monitors)
        if updating:
            if getattr(self, "_panel_drag", None):
                px, py = previous_rect[0], previous_rect[1]
                follow = False
            if follow:
                if (width, h) != tuple(previous_rect[2:]):
                    self.r.geometry(_geometry(previous_rect[0], previous_rect[1], width, h))
                self._move_panel_smoothly(self.r, px, py)
            else:
                self._cancel_panel_motion(self.r)
                x0, y0 = previous_rect[0], previous_rect[1]
                nx, ny = clamp_panel(x0, y0, width, h, monitors)
                if (nx, ny, width, h) != tuple(previous_rect):
                    self.r.geometry(_geometry(nx, ny, width, h))
            try:
                desired = panel_alpha(panel)
                if abs(float(self.r.attributes("-alpha")) - desired) > 0.001:
                    self._popup_alpha()
            except (tk.TclError, TypeError, ValueError):
                pass
            if not self.hover and not getattr(self, "_panel_drag", None) and not getattr(self, "_layout_editing", False):
                self.schedule_hide()
            return
        self.r.geometry(_geometry(px, py, width, h))
        self._set_panel_noactivate(self.r, disabled=getattr(self, "_editing_panel", None) == panel)
        self.r.deiconify()
        self._set_panel_noactivate(self.r, disabled=getattr(self, "_editing_panel", None) == panel)
        self._popup_alpha()
        self._panel_after(0, self._restore_popup_alpha)
        self.r.lift()
        self.visible = True
        self._schedule_focus_return()
        if not self.hover and not d and not getattr(self, "_layout_editing", False):
            self.schedule_hide()

    def _popup_alpha(self):
        try:
            if getattr(self, "craft_mode", False):
                self.r.attributes("-alpha", panel_alpha("craft"))
            else:
                self.r.attributes("-alpha", float(SETTINGS.get("popup_alpha", 0.75)))
        except tk.TclError:
            pass

    def _restore_popup_alpha(self):
        try:
            if self.r.winfo_exists():
                self._popup_alpha()
        except tk.TclError:
            pass


    # ---- crafting helper (F3) ----
    def _set_craft_mode(self, on):
        if on == getattr(self, "craft_mode", False):
            return
        self.craft_mode = on
        if on:
            self.mod_legend.pack_forget()
            for w in (self.props, self.mb_frame, self.price_div, self.verdict_frame, self.price_section,
                      self.note_controls):
                w.pack_forget()
            self.craft_tip.pack_forget()
            self.craft_host.pack(fill="x", before=self.footer_frame)
        else:
            self.craft_host.pack_forget()
            for w in (self.props, self.mb_frame, self.price_div, self.verdict_frame, self.price_section):
                w.pack(fill="x", before=self.footer_frame)
            if SETTINGS.get("show_note_controls", True):
                self.note_controls.pack(anchor="center", pady=(6, 0))
            else:
                self.note_controls.pack_forget()

    def _craft_heading(self, text):
        tk.Label(self.craft_frame, text=text, fg=UI_BRONZE, bg=UI_BG, font=(self.font_title, 12),
                 anchor="center", justify="center", bd=0).pack(fill="x", pady=(6, 1))

    def _craft_text(self, text, colour="#cfc6b4", size=11, font=None):
        tk.Label(self.craft_frame, text=text, fg=colour, bg=UI_BG, font=(font or self.font_body, size),
                 anchor="center", justify="center", bd=0, wraplength=BOX_W - 44).pack(fill="x", pady=1)

    def show_craft(self, x, y, it, res, raw):
        self._prepare_panel_window("craft")
        self._last_panels = getattr(self, "_last_panels", {})
        self._last_panels["craft"] = (it, res, raw)
        if getattr(self, "_layout_editing", False) and self._current_panel() != "craft":
            self._layout_editing = False
        if self._current_panel() != "craft":
            getattr(self, "_pinned_panels", set()).discard(self._current_panel())
        self._set_craft_mode(True)
        self.panel_canvas.yview_moveto(0)
        self.craft_canvas.yview_moveto(0)
        for w in self.craft_frame.winfo_children():
            w.destroy()
        if is_gem_item(raw, it):
            self._render_gem_tooltip(raw, it)
            self.craft_canvas.update_idletasks()
            self.place(x, y)
            return
        if SETTINGS.get("feat_waystone_check", True) and pf.is_waystone_item(raw, it):
            self._render_waystone_tooltip(raw, it)
            self.craft_canvas.update_idletasks()
            self.place(x, y)
            return
        rep = craft_analyse(raw, it, res)
        fg, bg = RARITY_STYLE.get(it["rarity"], ("#c8c8c8", "#1e1d1b"))
        if rep.get("kind") == "currency":
            fg, bg = RARITY_STYLE["Currency"]
        self.header_art.set(it["name"] or it["base"],
                            it["base"] if it["base"] and it["base"] != it["name"] else "", fg, bg)

        if rep.get("kind") == "currency":
            self.tier_label.config(text="CRAFTING HELPER", fg=UI_GOLD, bg=UI_BG)
            self.tier_range.config(text="")
            self.tier_range.pack_forget()
            _ui_set_line(self.tier_line, "#554b3e")
            stack = rep.get("stack") or 1
            ptxt = rep.get("price_txt") or ""
            if stack > 1 and rep.get("price"):
                ptxt += f"   |   stack of {stack}: {_craft_money(rep['price'] * stack)}"
            self._craft_text(ptxt, UI_GOLD, 13, self.font_title)
            self._craft_text(currency_use_line(it, rep), "#cfc6b4", 11)
            last = currency_last_item_verdict(it)
            if last:
                self._craft_text(last, "#d9c79f", 11)
        else:
            value = res.get("unit_ex")
            tier = value_tier(value)
            if tier == "unknown" or not res.get("price_text"):
                self.tier_label.config(text="CRAFTING HELPER", fg=UI_GOLD, bg=UI_BG)
                _ui_set_line(self.tier_line, "#554b3e")
            else:
                tcol = tier_colour(tier) if tier in ("red", "orange", "purple", "green") else VALUE_TIERS.get(tier, ("#8a8780",))[0]
                self.tier_label.config(text="WORTH: " + res["price_text"], fg=tcol, bg=UI_BG)
                _ui_set_line(self.tier_line, _ui_mix(UI_BG, tcol, .72) if tier in VALUE_TIERS and tier != "none" else "#554b3e")
            self.tier_range.config(text="")
            self.tier_range.pack_forget()

            guide = rep.get("guide") or {}
            self._craft_text(guide.get("verdict") or "Check trade", "#d9c79f", 12, self.font_title)
            colours = {"great keep": "#dfbc80", "ok": "#c9ae80", "weak replace": "#b07060"}
            for m in guide.get("mods") or []:
                tag = " ".join(p for p in (m.get("side"), m.get("tier")) if p).strip()
                line = f"{tag}: {m['text']}  -  {m['rating']}" if tag else f"{m['text']}  -  {m['rating']}"
                self._craft_text(line, colours.get(m["rating"], "#cfc6b4"), 10)
            if guide.get("slots"):
                self._craft_text(guide["slots"], UI_GREY, 10)
            if guide.get("swap"):
                self._craft_text(guide["swap"], "#cfc6b4", 10)
            for line in guide.get("how") or []:
                self._craft_text(line, "#cfc6b4", 10)
            if guide.get("stop"):
                self._craft_text(guide["stop"], "#a89a80", 10)

        self.footer()
        self._append_gear_and_translation_to_craft(raw, it)
        self.place(x, y)

    def trig_craft(self, clipboard_item=None):
        self.hold_key = "f3"
        raw, old = ((clipboard_item, clipboard_item) if clipboard_item is not None
                    else self.grab(advanced=True))
        it = parse(raw)
        if clipboard_item is None:
            self.restore(old)
        if not it:
            return
        x, y = self.pointer()
        res = appraise(it)
        res["copy"] = False
        self.last_item = it
        self.last_raw = raw
        remember_gear(raw, it, res)
        self.q.put(lambda: self.show_craft(x, y, it, res, raw) if clipboard_item is not None
                   else (self.show_craft(x, y, it, res, raw), self._hide_if_released("f3")))

    # ---- item capture (runs in worker thread; no tk calls here) ----
    def grab(self, advanced=False):
        old = ""
        try:
            old = pyperclip.paste()
        except Exception:
            pass
        try:
            pyperclip.copy("")
        except Exception:
            pass
        keyboard.send("ctrl+alt+c" if advanced else "ctrl+c")
        raw = ""
        deadline = time.time() + 0.45
        while time.time() < deadline:
            time.sleep(0.04)
            try:
                raw = pyperclip.paste()
            except Exception:
                raw = ""
            if raw and "Rarity:" in raw:
                break
        return raw, old

    @staticmethod
    def restore(old):
        try:
            pyperclip.copy(old)
        except Exception:
            pass

    def trig(self, copy_note=True, clipboard_item=None):
        self.hold_key = "f5" if copy_note else "f11"
        raw, old = (clipboard_item, clipboard_item) if clipboard_item is not None else self.grab()
        it = parse(raw)
        if clipboard_item is None:
            self.restore(old)          # nothing copied / done with it: give the clipboard back
        if not it:
            return
        self.last_raw = raw
        x, y = self.pointer()
        res = appraise(it)
        res["copy"] = copy_note
        if copy_note and res.get("note"):
            try:
                pyperclip.copy(res["note"])
                self._strip_note_item = (res["note"], raw)
            except Exception:
                pass
        self.last_item = it
        remember_gear(raw, it, res)
        key = "f5" if copy_note else "f11"
        self.q.put(lambda: self.show(x, y, it, res) if clipboard_item is not None
                   else (self.show(x, y, it, res), self._hide_if_released(key)))

    def pointer(self):
        try:
            import ctypes
            class POINT(ctypes.Structure):
                _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
            pt = POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
            return pt.x, pt.y
        except Exception:
            return 200, 200

    def live(self, clipboard_item=None):
        if self.busy:
            return
        self.busy = True
        try:
            with self._capture_lock:
                if clipboard_item is not None:
                    raw = clipboard_item
                else:
                    raw, old = self.grab()
                    self.restore(old)
            it = parse(raw) or self.last_item
            if not it:
                return
            self.last_item = it
            x, y = self.pointer()
            base_res = appraise(it)
            base_res["copy"] = False
            loading = dict(base_res)
            loading["trade_lines"] = [("Checking live trade prices...", "#38bdf8")]
            self.q.put(lambda: self.show(x, y, it, loading))
            res = live_trade_check(it)
            lines = []
            if res.get("error"):
                lines.append((res["error"], "#fb923c"))
                if res.get("open"):
                    try:
                        webbrowser.open(f"https://www.pathofexile.com/trade2/search/poe2/{urllib.parse.quote(DB.league)}")
                    except Exception:
                        pass
            elif not res.get("prices"):
                lines.append(("No similar priced listings found on trade.", "#fb923c"))
            else:
                ps = res["prices"]
                med = statistics.median(ps)
                up = res.get("upper") or []
                lines.append((f"LIVE TRADE: {res.get('total', '?')} similar listings found", "#38bdf8"))
                lines.append((f"Cheapest: {natural_price(ps[0])['text']}    Median of cheapest 10: {natural_price(med)['text']}", "#5ce68a"))
                if up:
                    lines.append((f"Typical asking price (listings #{11}-#{10 + len(up)}): {natural_price(statistics.median(up))['text']}", "#facc15"))
                lows = ", ".join(natural_price(p)["text"].replace("~", "") for p in ps[:5])
                lines.append((f"Lowest few: {lows}", "#a39480"))
                if res.get("used"):
                    lines.append(("Matched mods: " + "; ".join(res["used"]) + (" (relaxed)" if res.get("relaxed") else ""), "#a39480"))
                if res.get("dps"):
                    lines.append((f"Also required: total DPS >= {res['dps']}", "#7a6a52"))
                lines.append(("Asking prices, not sales. The cheapest few are often lowballs.", "#7a6a52"))
            base_res["trade_lines"] = lines
            self.q.put(lambda: self.show(x, y, it, base_res))
            if res.get("url"):
                print("[Trade]", res["url"])
        finally:
            self.busy = False

    def refresh(self):
        threading.Thread(target=lambda: DB.ensure_loaded(force=True), daemon=True).start()
        print("[Prices] Refresh requested (F10).")

    def toggle_undercut(self):
        UNDERCUT_ON[0] = not UNDERCUT_ON[0]
        SETTINGS["undercut_on"] = UNDERCUT_ON[0]
        try:
            atomic_write_json(SETTINGS_FILE, SETTINGS)
        except Exception:
            pass
        print("[Shop] Undercut mode", "ON" if UNDERCUT_ON[0] else "OFF")


    # ---- F3 Gem Tooltip (Skill / Support / Spirit / Uncut Gem) ----
    def _render_gem_tooltip(self, raw, it):
        prof = build_profile()
        analysis = gem_analyse(raw, it, prof)
        gem_fg, gem_bg = RARITY_STYLE["Gem"]
        title = analysis.get("title") or analysis.get("name") or (it.get("name") or "Gem")
        if analysis["kind"] == "uncut":
            sub = tr("Uncut Gem Picker")
        else:
            k_lbl = tr({"skill": "Skill Gem", "support": "Support Gem", "spirit": "Spirit Gem"}.get(analysis.get("gem_kind", "skill"), "Skill Gem"))
            sub = f"{k_lbl}  |  {analysis['reqs']}" if analysis.get("reqs") else k_lbl
            if analysis.get("basic"):
                sub += f"  [{tr('Basic')}]"
        self.header_art.set(title, sub, gem_fg, gem_bg)
        self.tier_label.config(text=tr("SKILL GUIDE"), fg=gem_fg, bg=UI_BG)
        self.tier_range.config(text="")
        self.tier_range.pack_forget()
        _ui_set_line(self.tier_line, gem_fg)

        def _sec(lbl):
            self._craft_text(lbl, UI_GOLD, 10, self.font_title)

        # Blunt verdict
        _sec(tr("VERDICT"))
        self._craft_text(analysis["verdict"], "#f3ead6", 12, self.font_body)

        if analysis["kind"] == "uncut":
            _sec(tr("BEST CUTS FOR YOUR BUILD"))
            for i, p in enumerate(analysis.get("picks") or [], 1):
                col = "#5aff82" if i == 1 else "#cfc6b4"
                self._craft_text(f"{i}. {p['name']} (Tier {p['tier']}, Lv {p['req_level']}+) — {p['verdict']}", col, 11)
            _sec(tr("CUT NOW OR SAVE?"))
            self._craft_text(analysis["save_note"], "#88b8ff", 11)
            _sec(tr("THE CATCH"))
            self._craft_text(analysis["catch"], "#ff9628", 11)
        else:
            if analysis.get("role"):
                _sec(tr("ROLE"))
                role_txt = analysis["role"]
                if analysis.get("conversion"):
                    role_txt += f" ({analysis['conversion']})"
                self._craft_text(role_txt, "#cfc6b4", 11)

            if analysis.get("supports"):
                st_lbl = tr({"early": "Early", "mid": "Mid", "endgame": "Endgame"}.get(analysis.get("stage", "mid"), "Mid"))
                _sec(f"{tr('BEST 3 SUPPORTS')} ({st_lbl})")
                self._craft_text("  •  ".join(analysis["supports"]), "#5aff82", 11)
                sbs = analysis.get("supports_by_stage") or {}
                others = [f"{tr(k.title())}: {', '.join(v[:3])}" for k, v in sbs.items() if k != analysis.get("stage") and v]
                if others:
                    self._craft_text("  |  ".join(others), UI_GREY, 9)

            if analysis.get("compatible_saved"):
                _sec(tr("FITS YOUR SAVED SKILLS"))
                self._craft_text(", ".join(analysis["compatible_saved"]), "#5aff82", 11)
            if analysis.get("traps_saved"):
                _sec(tr("WARNING FOR YOUR BUILD"))
                for w in analysis["traps_saved"]:
                    self._craft_text(w, "#ff4646", 11)

            if analysis.get("combos"):
                _sec(tr("COMBO PARTNERS"))
                self._craft_text(", ".join(analysis["combos"]), "#88b8ff", 11)

            if analysis.get("saved_passives") or analysis.get("passives"):
                _sec(tr("MATCHING PASSIVES"))
                parts = [f"[{tr('Saved')}] {p}" for p in (analysis.get("saved_passives") or [])] + list(analysis.get("passives") or [])
                self._craft_text("  •  ".join(parts), "#cfc6b4", 11)

            if analysis.get("catch"):
                _sec(tr("THE CATCH"))
                self._craft_text(analysis["catch"], "#ff9628", 11)

        if analysis.get("titan_notes"):
            _sec(tr("BUILD NOTES (TITAN)"))
            for n in analysis["titan_notes"][:3]:
                self._craft_text(f"• {n}", "#dfbc80", 10)

        _sec(tr("COST OF SWITCHING"))
        self._craft_text(analysis["switch_cost"], UI_GREY, 10)

        # Action buttons row
        act = tk.Frame(self.craft_frame, bg=UI_BG)
        act.pack(fill="x", pady=(6, 2))
        if analysis["kind"] == "gem" and analysis.get("name"):
            gname = analysis["name"]
            already = gname.lower() in prof["skill_low"]
            btn = self._button(act, tr("Saved in My Build") if already else tr("Save To My Build"), lambda: None)
            def _save():
                save_to_build("skill", gname)
                btn.config(text=tr("Saved in My Build"), fg="#5aff82")
            btn.bind("<Button-1>", lambda _e: _save())
            btn.pack(side="left", padx=(0, 6))
        hk_g = (hotkey_for("skill_guide") or "f2").upper()
        self._button(act, f"{tr('Skill Guide')} [{hk_g}]", lambda: self.open_skill_guide("gems")).pack(side="left")
        apply_fonts(self.craft_frame)

    # ---- F2 Skill Guide Panel (5 tabs: Gems, Uncut Picker, Compare, Levelling, Passives) ----
    def open_skill_guide(self, tab="gems", search_query=""):
        if getattr(self, "guide_win", None) is not None and self.guide_win.winfo_exists():
            self._guide_tab = tab
            self._render_skill_guide(search_query=search_query)
            self.guide_win.lift()
            return
        self._track_foreground_focus()
        w = tk.Toplevel(self._main_root())
        w.withdraw()
        w.overrideredirect(True)
        self.guide_win = w
        w.title(tr("Skill Guide"))
        w.configure(bg=UI_BG)
        w.attributes("-topmost", True)
        _ui_transparency(w)
        w.bind("<Map>", lambda e: _ui_transparency(w) if e.widget is w else None, add="+")
        gw = int(SETTINGS.get("guide_width") or 820)
        gh = int(SETTINGS.get("guide_height") or 560)
        w.geometry(f"{gw}x{gh}")
        body = tk.Frame(w, bg=UI_BG, bd=0)
        body.pack(fill="both", expand=True)
        self.guide_body = body
        self._guide_tab = tab
        self._render_skill_guide(search_query=search_query)
        self._ensure_chrome("guide")
        # Position with saved coords or centred on screen, clamped to monitor
        sw, sh = w.winfo_screenwidth() or 1920, w.winfo_screenheight() or 1080
        gx = SETTINGS.get("guide_x")
        gy = SETTINGS.get("guide_y")
        if gx is None or gy is None:
            gx = max(20, (sw - gw) // 2)
            gy = max(20, (sh - gh) // 2)
        gx = max(0, min(int(gx), max(0, sw - gw)))
        gy = max(0, min(int(gy), max(0, sh - gh)))
        w.geometry(f"{gw}x{gh}+{gx}+{gy}")
        w.bind("<Escape>", lambda e: self._close_panel("guide"))
        w.protocol("WM_DELETE_WINDOW", lambda: self._close_panel("guide"))
        w.deiconify()
        self._set_panel_noactivate(w)
        w.lift()
        apply_fonts(w)
        self._schedule_focus_return()

    def _render_skill_guide(self, search_query=""):
        body = self.guide_body
        for c in body.winfo_children():
            c.destroy()
        prof = build_profile()
        data = load_skill_guide_data()
        meta = data.get("meta") or {}

        hdr = _GameHeader(body, self.font_title)
        hdr.canvas.pack(fill="x")
        p_bits = [x for x in (prof["class"], prof["ascendancy"], _profile_weapon_label(prof["weapon"]) if prof["weapon"] else "") if x]
        p_sub = " · ".join(p_bits) if p_bits else tr("No build profile — open Settings > My Build")
        hdr.set(tr("Skill Guide"), p_sub, "#1ba29b", "#0f2523")

        tbar = tk.Frame(body, bg=UI_BG, padx=10, pady=4)
        tbar.pack(fill="x")
        tabs = [
            ("gems", tr("Gems")),
            ("uncut", tr("Uncut Picker")),
            ("compare", tr("Which Is Better?")),
            ("roadmap", tr("Levelling")),
            ("passives", tr("Passives")),
            ("stuck", tr("Why Am I Stuck?")),
        ]
        cur = getattr(self, "_guide_tab", "gems")
        for key, lbl in tabs:
            fg = UI_GOLD if key == cur else UI_GREY
            b = tk.Label(tbar, text=lbl, fg=fg, bg=UI_BUTTON if key == cur else UI_BG,
                         font=(self.font_title, 11), padx=10, pady=3, cursor="hand2")
            b.pack(side="left", padx=(0, 4))
            b.bind("<Button-1>", lambda _e, k=key: (setattr(self, "_guide_tab", k), self._render_skill_guide()))
        _ui_divider(body)

        content = tk.Frame(body, bg=UI_BG, padx=12, pady=6)
        content.pack(fill="both", expand=True)

        if cur == "gems":
            self._guide_tab_gems(content, data, prof, search_query)
        elif cur == "uncut":
            self._guide_tab_uncut(content, data, prof)
        elif cur == "compare":
            self._guide_tab_compare(content, data, prof)
        elif cur == "roadmap":
            self._guide_tab_roadmap(content, data, prof)
        elif cur == "passives":
            self._guide_tab_passives(content, data, prof)
        elif cur == "stuck":
            self._guide_tab_stuck(content, prof)

        _ui_divider(body)
        foot = tk.Frame(body, bg=UI_BG, padx=12, pady=4)
        foot.pack(fill="x", side="bottom")
        ftxt = tr("Patch {patch} · Offline data: GGG official tree & poe2db · Built with Grok Bot · Not affiliated with GGG").format(
            patch=meta.get("patch", "1.0.1")
        )
        tk.Label(foot, text=ftxt, fg=UI_GREY, bg=UI_BG, font=(self.font_body, 8), anchor="w").pack(side="left")
        apply_fonts(body)

    def _guide_tab_gems(self, parent, data, prof, search_query=""):
        left = tk.Frame(parent, bg=UI_BG, width=240)
        left.pack(side="left", fill="y", padx=(0, 10))
        left.pack_propagate(False)
        right = tk.Frame(parent, bg=UI_BUTTON, padx=12, pady=8, highlightthickness=1, highlightbackground=UI_EDGE)
        right.pack(side="left", fill="both", expand=True)

        q_var = tk.StringVar(value=search_query)
        k_var = tk.StringVar(value="all")
        tk.Label(left, text=tr("Search gems"), fg=UI_GOLD, bg=UI_BG, font=(self.font_body, 9), anchor="w").pack(fill="x")
        tk.Entry(left, textvariable=q_var, bg=UI_BUTTON, fg=UI_GOLD, insertbackground=UI_GOLD,
                 relief="flat", highlightthickness=1, highlightbackground=UI_BORDER,
                 font=(self.font_body, 10)).pack(fill="x", pady=(2, 5))

        frow = tk.Frame(left, bg=UI_BG)
        frow.pack(fill="x", pady=(0, 5))
        for k, lbl in (("all", tr("All")), ("skill", tr("Skill")), ("support", tr("Support")), ("spirit", tr("Spirit"))):
            tk.Radiobutton(frow, text=lbl, variable=k_var, value=k, bg=UI_BG, fg=UI_GREY,
                           selectcolor=UI_BUTTON, activebackground=UI_BG, activeforeground=UI_GOLD,
                           font=(self.font_body, 8), indicatoron=False, padx=5, pady=2, relief="flat").pack(side="left", padx=(0, 3))

        lb = tk.Listbox(left, bg=UI_BUTTON, fg="#cfc6b4", selectbackground=UI_EDGE, selectforeground=UI_GOLD,
                        font=(self.font_body, 10), relief="flat", highlightthickness=1, highlightbackground=UI_EDGE, activestyle="none")
        lb.pack(fill="both", expand=True)

        all_gems = sorted((data.get("gems") or {}).values(), key=lambda g: (0 if not g.get("basic") else 1, g["name"]))
        shown = []

        def _show(gem):
            for c in right.winfo_children():
                c.destroy()
            a = gem_analyse("", {"name": gem["name"], "rarity": "Gem", "cls": f"{gem['kind'].title()} Gems"}, prof)
            tk.Label(right, text=a["name"] + (f"  [{tr('Basic')}]" if a.get("basic") else ""),
                     fg="#1ba29b", bg=UI_BUTTON, font=(self.font_title, 13), anchor="w").pack(fill="x")
            if a.get("reqs"):
                tk.Label(right, text=a["reqs"], fg=UI_GREY, bg=UI_BUTTON, font=(self.font_body, 8), anchor="w").pack(fill="x", pady=(0, 4))
            tk.Label(right, text=a["verdict"], fg="#f3ead6", bg=UI_EDGE, font=(self.font_body, 10),
                     anchor="w", justify="left", wraplength=480, padx=8, pady=5).pack(fill="x", pady=(0, 5))

            def _line(hdr, val, fg="#cfc6b4"):
                if not val:
                    return
                tk.Label(right, text=hdr, fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_title, 9), anchor="w").pack(fill="x", pady=(3, 0))
                tk.Label(right, text=val, fg=fg, bg=UI_BUTTON, font=(self.font_body, 9), anchor="w", justify="left", wraplength=490).pack(fill="x")

            _line(tr("ROLE"), a.get("role"))
            if a.get("supports"):
                _line(tr("BEST 3 SUPPORTS"), "  •  ".join(a["supports"]), fg="#5aff82")
            if a.get("combos"):
                _line(tr("COMBO PARTNERS"), ", ".join(a["combos"]), fg="#88b8ff")
            p_all = [f"[{tr('Saved')}] {p}" for p in a.get("saved_passives") or []] + list(a.get("passives") or [])
            if p_all:
                _line(tr("MATCHING PASSIVES"), "  •  ".join(p_all))
            _line(tr("THE CATCH"), a.get("catch"), fg="#ff9628")
            if a.get("titan_notes"):
                _line(tr("BUILD NOTES (TITAN)"), "\n".join(f"• {n}" for n in a["titan_notes"][:3]), fg="#dfbc80")
            _line(tr("COST OF SWITCHING"), a.get("switch_cost"), fg=UI_GREY)

            brow = tk.Frame(right, bg=UI_BUTTON)
            brow.pack(fill="x", pady=(6, 0))
            already = a["name"].lower() in build_profile()["skill_low"]
            sb = self._button(brow, tr("Saved in My Build") if already else tr("Save To My Build"), lambda: None)
            sb.bind("<Button-1>", lambda _e, n=a["name"]: (save_to_build("skill", n), sb.config(text=tr("Saved in My Build"), fg="#5aff82")))
            sb.pack(side="left")

        def _refresh(*_):
            q = q_var.get().strip().lower()
            k = k_var.get()
            shown.clear()
            lb.delete(0, "end")
            for g in all_gems:
                if k != "all" and g["kind"] != k:
                    continue
                if q and q not in g["name"].lower() and q not in " ".join(g.get("tags") or []).lower():
                    continue
                shown.append(g)
                lb.insert("end", g["name"] + (f" [{tr('Basic')}]" if g.get("basic") else ""))
            if shown:
                lb.selection_set(0)
                _show(shown[0])

        lb.bind("<<ListboxSelect>>", lambda _e: lb.curselection() and _show(shown[lb.curselection()[0]]))
        q_var.trace_add("write", _refresh)
        k_var.trace_add("write", _refresh)
        _refresh()

    def _guide_tab_uncut(self, parent, data, prof):
        ctrl = tk.Frame(parent, bg=UI_BUTTON, padx=10, pady=8, highlightthickness=1, highlightbackground=UI_EDGE)
        ctrl.pack(fill="x", pady=(0, 8))
        k_var = tk.StringVar(value="uncut_skill")
        lvl_var = tk.IntVar(value=max(1, min(20, (prof.get("level") or 10) // 3 or 5)))

        tk.Label(ctrl, text=tr("Uncut gem type:"), fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_body, 10)).pack(side="left", padx=(0, 6))
        for k, lbl in (("uncut_skill", tr("Skill Gem")), ("uncut_support", tr("Support Gem")), ("uncut_spirit", tr("Spirit Gem"))):
            tk.Radiobutton(ctrl, text=lbl, variable=k_var, value=k, bg=UI_BUTTON, fg="#cfc6b4",
                           selectcolor=UI_EDGE, activebackground=UI_BUTTON, activeforeground=UI_GOLD,
                           font=(self.font_body, 9), indicatoron=False, padx=7, pady=2, relief="flat").pack(side="left", padx=(0, 5))
        tk.Label(ctrl, text=tr("Gem Level:"), fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_body, 10)).pack(side="left", padx=(12, 4))
        lvl_lbl = tk.Label(ctrl, text=str(lvl_var.get()), fg="#f3ead6", bg=UI_BUTTON, font=(self.font_title, 11), width=3)
        lvl_lbl.pack(side="left")
        tk.Scale(ctrl, from_=1, to=20, orient="horizontal", variable=lvl_var, showvalue=False,
                 bg=UI_BUTTON, fg=UI_GOLD, troughcolor=UI_EDGE, highlightthickness=0, length=150).pack(side="left")

        out = tk.Frame(parent, bg=UI_BUTTON, padx=12, pady=10, highlightthickness=1, highlightbackground=UI_EDGE)
        out.pack(fill="both", expand=True)

        def _render(*_):
            lvl_lbl.config(text=str(lvl_var.get()))
            for c in out.winfo_children():
                c.destroy()
            res = uncut_gem_picks(k_var.get(), lvl_var.get(), prof)
            tk.Label(out, text=res["title"], fg="#1ba29b", bg=UI_BUTTON, font=(self.font_title, 13), anchor="w").pack(fill="x")
            tk.Label(out, text=res["verdict"], fg="#f3ead6", bg=UI_EDGE, font=(self.font_body, 10),
                     anchor="w", justify="left", wraplength=740, padx=8, pady=5).pack(fill="x", pady=(5, 8))
            tk.Label(out, text=tr("BEST CUTS FOR YOUR BUILD"), fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_title, 9), anchor="w").pack(fill="x")
            for i, p in enumerate(res.get("picks") or [], 1):
                card = tk.Frame(out, bg=UI_BG, padx=8, pady=5, highlightthickness=1, highlightbackground=UI_EDGE)
                card.pack(fill="x", pady=(4, 0))
                tk.Label(card, text=f"{i}. {p['name']}  ·  Tier {p['tier']} (Lv {p['req_level']}+)",
                         fg="#5aff82" if i == 1 else "#f3ead6", bg=UI_BG, font=(self.font_body, 10), anchor="w").pack(fill="x")
                tk.Label(card, text=p["verdict"], fg="#cfc6b4", bg=UI_BG, font=(self.font_body, 9), anchor="w", justify="left", wraplength=720).pack(fill="x")
            tk.Label(out, text=tr("CUT NOW OR SAVE?"), fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_title, 9), anchor="w").pack(fill="x", pady=(8, 0))
            tk.Label(out, text=res["save_note"], fg="#88b8ff", bg=UI_BUTTON, font=(self.font_body, 9), anchor="w", justify="left", wraplength=740).pack(fill="x")
            tk.Label(out, text=tr("THE CATCH"), fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_title, 9), anchor="w").pack(fill="x", pady=(5, 0))
            tk.Label(out, text=res["catch"], fg="#ff9628", bg=UI_BUTTON, font=(self.font_body, 9), anchor="w", justify="left", wraplength=740).pack(fill="x")

        k_var.trace_add("write", _render)
        lvl_var.trace_add("write", _render)
        _render()

    def _guide_tab_compare(self, parent, data, prof):
        comps = data.get("comparisons") or []
        left = tk.Frame(parent, bg=UI_BG, width=250)
        left.pack(side="left", fill="y", padx=(0, 10))
        left.pack_propagate(False)
        right = tk.Frame(parent, bg=UI_BUTTON, padx=12, pady=10, highlightthickness=1, highlightbackground=UI_EDGE)
        right.pack(side="left", fill="both", expand=True)

        lb = tk.Listbox(left, bg=UI_BUTTON, fg="#cfc6b4", selectbackground=UI_EDGE, selectforeground=UI_GOLD,
                        font=(self.font_body, 10), relief="flat", highlightthickness=1, highlightbackground=UI_EDGE, activestyle="none")
        lb.pack(fill="both", expand=True)
        for c in comps:
            lb.insert("end", c["title"])

        def _show(cid):
            for ch in right.winfo_children():
                ch.destroy()
            res = compare_choices(cid, prof)
            if not res:
                return
            tk.Label(right, text=res["title"], fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_title, 13), anchor="w", wraplength=480).pack(fill="x")
            tk.Label(right, text=res["verdict"], fg="#f3ead6", bg=UI_EDGE, font=(self.font_body, 10),
                     anchor="w", justify="left", wraplength=475, padx=8, pady=6).pack(fill="x", pady=(6, 8))
            tk.Label(right, text=tr("KEY POINTS"), fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_title, 9), anchor="w").pack(fill="x")
            for pt in res["points"]:
                tk.Label(right, text=f"• {pt}", fg="#cfc6b4", bg=UI_BUTTON, font=(self.font_body, 9), anchor="w", justify="left", wraplength=485).pack(fill="x", pady=(2, 0))
            if res.get("profile_notes"):
                tk.Label(right, text=tr("FOR YOUR TITAN PROFILE"), fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_title, 9), anchor="w").pack(fill="x", pady=(8, 0))
                for n in res["profile_notes"]:
                    tk.Label(right, text=f"• {n}", fg="#dfbc80", bg=UI_BUTTON, font=(self.font_body, 9), anchor="w", justify="left", wraplength=485).pack(fill="x", pady=(2, 0))
            tk.Label(right, text=tr("WHAT CHANGES THIS"), fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_title, 9), anchor="w").pack(fill="x", pady=(8, 0))
            tk.Label(right, text=res["changes_if"], fg="#ff9628", bg=UI_BUTTON, font=(self.font_body, 9), anchor="w", justify="left", wraplength=485).pack(fill="x")

        lb.bind("<<ListboxSelect>>", lambda _e: lb.curselection() and _show(comps[lb.curselection()[0]]["id"]))
        if comps:
            default_c = compare_choices(None, prof)
            idx = next((i for i, c in enumerate(comps) if default_c and c["id"] == default_c["id"]), 0)
            lb.selection_set(idx)
            _show(comps[idx]["id"])

    def _guide_tab_roadmap(self, parent, data, prof):
        roadmaps = data.get("roadmaps") or []
        top = tk.Frame(parent, bg=UI_BG)
        top.pack(fill="x", pady=(0, 6))
        tk.Label(top, text=tr("Archetype:"), fg=UI_GOLD, bg=UI_BG, font=(self.font_body, 10)).pack(side="left", padx=(0, 8))
        default_rm = roadmap_for_profile(prof) or (roadmaps[0] if roadmaps else None)
        lbl_to_id = {r["title"] + (f" [{tr('Basic')}]" if r.get("basic") else ""): r["id"] for r in roadmaps}
        id_to_lbl = {v: k for k, v in lbl_to_id.items()}
        rm_var = tk.StringVar(value=id_to_lbl.get(default_rm["id"], "") if default_rm else "")
        cb = ttk.Combobox(top, textvariable=rm_var, values=list(lbl_to_id.keys()), state="readonly", width=46)
        cb.pack(side="left")

        box = tk.Frame(parent, bg=UI_BUTTON, padx=12, pady=8, highlightthickness=1, highlightbackground=UI_EDGE)
        box.pack(fill="both", expand=True)

        def _render(_=None):
            for c in box.winfo_children():
                c.destroy()
            rm = roadmap_for_profile(prof, lbl_to_id.get(rm_var.get()))
            if not rm:
                return
            hdr = rm["title"] + (f"  [{tr('Basic guide')}]" if rm.get("basic") else "")
            tk.Label(box, text=hdr, fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_title, 13), anchor="w").pack(fill="x")
            if rm.get("summary"):
                tk.Label(box, text=rm["summary"], fg="#cfc6b4", bg=UI_BUTTON, font=(self.font_body, 9), anchor="w", justify="left", wraplength=740).pack(fill="x", pady=(2, 6))
            for st in rm.get("stages") or []:
                card = tk.Frame(box, bg=UI_BG, padx=10, pady=5, highlightthickness=1, highlightbackground=UI_EDGE)
                card.pack(fill="x", pady=(0, 5))
                sk_txt = ", ".join(st["skills"]) if isinstance(st.get("skills"), list) else str(st.get("skills") or "")
                tk.Label(card, text=f"{st['stage']}  —  {sk_txt}", fg="#5aff82", bg=UI_BG, font=(self.font_body, 10), anchor="w", justify="left", wraplength=720).pack(fill="x")
                tk.Label(card, text=f"{tr('Swap trigger')}: {st.get('swap_when', '')}", fg="#cfc6b4", bg=UI_BG, font=(self.font_body, 9), anchor="w", justify="left", wraplength=720).pack(fill="x")
                tk.Label(card, text=f"{tr('Must be ready')}: {st.get('ready_first') or st.get('must_have', '')}", fg="#ff9628", bg=UI_BG, font=(self.font_body, 8), anchor="w", justify="left", wraplength=720).pack(fill="x")
            jw = rm.get("jeweller_warning") or "Reshaping a gem with the Hooded One resets added Jeweller's Orb sockets — wait until your endgame skill before 4- or 5-linking."
            tk.Label(box, text=jw, fg=UI_GREY, bg=UI_BUTTON, font=(self.font_body, 8), anchor="w", justify="left", wraplength=740).pack(fill="x", pady=(3, 5))
            links = rm.get("guides") or rm.get("links") or []
            if links:
                lrow = tk.Frame(box, bg=UI_BUTTON)
                lrow.pack(fill="x")
                tk.Label(lrow, text=tr("External guides:"), fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_body, 8)).pack(side="left", padx=(0, 6))
                for item in links:
                    label, url = (item["label"], item["url"]) if isinstance(item, dict) and "label" in item else ((item["name"], item["url"]) if isinstance(item, dict) else (item[0], item[1]))
                    lk = self._button(lrow, label, lambda u=url: webbrowser.open(u))
                    lk.pack(side="left", padx=(0, 5))
        cb.bind("<<ComboboxSelected>>", _render)
        _render()

    def _guide_tab_passives(self, parent, data, prof):
        rec = passive_recommendations(prof)
        top_box = tk.Frame(parent, bg=UI_BUTTON, padx=12, pady=6, highlightthickness=1, highlightbackground=UI_EDGE)
        top_box.pack(fill="x", pady=(0, 6))
        if rec.get("titan_notes"):
            tk.Label(top_box, text=tr("FOR YOUR TITAN PROFILE"), fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_title, 9), anchor="w").pack(fill="x")
            for n in rec["titan_notes"][:3]:
                tk.Label(top_box, text=f"• {n}", fg="#dfbc80", bg=UI_BUTTON, font=(self.font_body, 9), anchor="w", justify="left", wraplength=740).pack(fill="x")
        else:
            tk.Label(top_box, text=tr("Verified notables from GGG's official Patch 1.0 passive tree export, ranked for your My Build goal."),
                     fg="#cfc6b4", bg=UI_BUTTON, font=(self.font_body, 9), anchor="w", justify="left", wraplength=740).pack(fill="x")

        cols = tk.Frame(parent, bg=UI_BG)
        cols.pack(fill="both", expand=True)
        left = tk.Frame(cols, bg=UI_BUTTON, padx=10, pady=6, highlightthickness=1, highlightbackground=UI_EDGE)
        left.pack(side="left", fill="both", expand=True, padx=(0, 8))
        tk.Label(left, text=tr("RECOMMENDED NEXT NOTABLES"), fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_title, 9), anchor="w").pack(fill="x", pady=(0, 4))
        for p in rec["recommended"][:5]:
            card = tk.Frame(left, bg=UI_BG, padx=8, pady=4, highlightthickness=1, highlightbackground=UI_EDGE)
            card.pack(fill="x", pady=(0, 4))
            hdr = tk.Frame(card, bg=UI_BG)
            hdr.pack(fill="x")
            asc_tag = f"  [{p['ascendancy']}]" if p.get("ascendancy") else ""
            tk.Label(hdr, text=p["name"] + asc_tag, fg="#5aff82", bg=UI_BG, font=(self.font_body, 10), anchor="w").pack(side="left")
            ab = self._button(hdr, tr("Save"), lambda nm=p["name"]: (save_to_build("passive", nm), self._render_skill_guide()))
            ab.pack(side="right")
            tk.Label(card, text="  ·  ".join(p.get("stats") or [])[:150], fg="#cfc6b4", bg=UI_BG,
                     font=(self.font_body, 8), anchor="w", justify="left", wraplength=440).pack(fill="x")
            if p.get("why"):
                tk.Label(card, text=p["why"], fg=UI_GREY, bg=UI_BG, font=(self.font_body, 8), anchor="w", justify="left", wraplength=440).pack(fill="x")

        right = tk.Frame(cols, bg=UI_BUTTON, padx=10, pady=6, width=250, highlightthickness=1, highlightbackground=UI_EDGE)
        right.pack(side="left", fill="y")
        right.pack_propagate(False)
        tk.Label(right, text=tr("SAVED IN MY BUILD"), fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_title, 9), anchor="w").pack(fill="x", pady=(0, 4))
        if rec["saved"]:
            for p in rec["saved"]:
                tk.Label(right, text=f"✓ {p['name']}", fg="#5aff82", bg=UI_BUTTON, font=(self.font_body, 9), anchor="w").pack(fill="x")
                tk.Label(right, text="  ·  ".join(p.get("stats") or [])[:105], fg=UI_GREY, bg=UI_BUTTON,
                         font=(self.font_body, 8), anchor="w", justify="left", wraplength=225).pack(fill="x", pady=(0, 3))
        else:
            tk.Label(right, text=tr("None saved yet"), fg=UI_GREY, bg=UI_BUTTON, font=(self.font_body, 9), anchor="w").pack(fill="x", pady=(0, 6))

        if rec["avoid"]:
            tk.Label(right, text=tr("SKIP FOR YOUR BUILD"), fg="#ff4646", bg=UI_BUTTON, font=(self.font_title, 9), anchor="w").pack(fill="x", pady=(6, 4))
            for p in rec["avoid"]:
                tk.Label(right, text=f"✗ {p['name']}", fg="#ff9628", bg=UI_BUTTON, font=(self.font_body, 9), anchor="w").pack(fill="x")
                if p.get("why"):
                    tk.Label(right, text=p["why"], fg=UI_GREY, bg=UI_BUTTON, font=(self.font_body, 8), anchor="w", justify="left", wraplength=225).pack(fill="x", pady=(0, 3))



    def _poll_client_log_if_enabled(self):
        if not SETTINGS.get("feat_client_log", False):
            return
        now = time.time()
        if now - getattr(self, "_last_log_poll", 0.0) < 1.5:
            return
        self._last_log_poll = now
        self.client_tailer.set_path(SETTINGS.get("client_log_path") or "")
        for ev in self.client_tailer.poll_events():
            if ev["type"] == "zone" and SETTINGS.get("feat_map_tracker", True):
                self.map_tracker.enter_zone(ev["zone"], now=now)
            elif ev["type"] == "whisper":
                if SETTINGS.get("feat_whisper_ledger", True):
                    LEDGER.rows.insert(0, {
                        "name": ev["item"], "unit_ex": 0.0, "stack": 1,
                        "status": "listed", "note": f"Whisper from {ev['buyer']} ({ev['price']})",
                        "ts": now, "listed_at": now,
                    })
                    LEDGER.save()
                if SETTINGS.get("feat_whisper_alerts", True):
                    self._show_whisper_toast(ev)

    def _show_whisper_toast(self, ev):
        if SETTINGS.get("feat_whisper_sound", True):
            try:
                if os.name == "nt":
                    import winsound
                    winsound.MessageBeep(winsound.MB_ICONASTERISK)
                else:
                    self.r.bell()
            except Exception:
                pass
        t = tk.Toplevel(self._main_root())
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        t.configure(bg=UI_BG, highlightthickness=1, highlightbackground=UI_GOLD)
        tk.Label(t, text=f"{tr('Trade Whisper')} — {ev['buyer']}", fg=UI_GOLD, bg=UI_EDGE,
                 font=(self.font_title, 10), padx=10, pady=4, anchor="w").pack(fill="x")
        tk.Label(t, text=f"{ev['item']}  ({ev['price']})", fg="#5aff82", bg=UI_BG,
                 font=(self.font_body, 10), padx=10, pady=6, anchor="w").pack(fill="x")
        sw = t.winfo_screenwidth() or 1920
        t.update_idletasks()
        tw = max(280, t.winfo_reqwidth())
        t.geometry(f"{tw}x{t.winfo_reqheight()}+{sw - tw - 20}+20")
        self._set_panel_noactivate(t)
        t.after(7000, lambda: t.winfo_exists() and t.destroy())

    # ---- Waystone Danger Check Tooltip (F3) ----
    def _render_waystone_tooltip(self, raw, it):
        prof = build_profile()
        ws = pf.waystone_analyse(raw, it, prof)
        v_col = WAYSTONE_COLOURS.get(ws["verdict"], UI_GOLD)
        title = (it.get("name") or it.get("base") or "Waystone")
        sub = f"Tier {ws['tier']}"
        if ws["quant"]: sub += f"  |  +{ws['quant']}% Quant"
        if ws["rarity_pct"]: sub += f"  |  +{ws['rarity_pct']}% Rarity"
        self.header_art.set(title, sub, v_col, "#211a13")
        self.tier_label.config(text=f"{tr('WAYSTONE CHECK')}:  {ws['verdict']}", fg=v_col, bg=UI_BG)
        self.tier_range.config(text="")
        self.tier_range.pack_forget()
        _ui_set_line(self.tier_line, v_col)

        self._craft_text(ws["reason"], "#f3ead6", 12, self.font_body)
        if ws["dangers"]:
            self._craft_text(tr("DEADLY FOR YOUR BUILD"), "#ff4646", 10, self.font_title)
            for name, note in ws["dangers"]:
                self._craft_text(f"✗ {name}: {note}", WAYSTONE_COLOURS["SELL"], 10)
        if ws["warnings"]:
            self._craft_text(tr("WATCH OUT"), WAYSTONE_COLOURS["RUN CAREFULLY"], 10, self.font_title)
            for name, note in ws["warnings"][:6]:
                self._craft_text(f"! {name}: {note}", WAYSTONE_COLOURS["RUN CAREFULLY"], 10)
        if not ws["dangers"] and not ws["warnings"]:
            self._craft_text(tr("No dangerous mods detected for your saved build profile."), "#5aff82", 11)
        self._append_translated_mods_to_craft(raw, it)
        apply_fonts(self.craft_frame)

    # ---- Gear Upgrade Check + Translated Item View inside F3 Craft Helper ----
    def _append_gear_and_translation_to_craft(self, raw, it):
        if SETTINGS.get("feat_gear_upgrade", True):
            slot = pf.gear_slot_for(it)
            if slot:
                new_s = pf.extract_gear_stats(raw, it)
                eq_map = SETTINGS.get("equipped_gear") or {}
                eq_s = eq_map.get(slot)
                if eq_s:
                    cmp = pf.gear_upgrade_compare(new_s, eq_s, build_profile())
                    if cmp:
                        vc = "#5aff82" if cmp["verdict"] == "CLEAR UPGRADE" else ("#ff4646" if cmp["verdict"] == "DOWNGRADE" else "#dfbc80")
                        self._craft_text(f"{tr('GEAR UPGRADE CHECK')} ({slot} vs {cmp['equipped_name'][:24]})", UI_GOLD, 10, self.font_title)
                        self._craft_text(cmp["verdict"], vc, 12, self.font_title)
                        if cmp["deltas"]:
                            delta_txt = "   •   ".join(t for t, _ in cmp["deltas"][:6])
                            self._craft_text(delta_txt, "#cfc6b4", 10)
                brow = tk.Frame(self.craft_frame, bg=UI_BG)
                brow.pack(fill="x", pady=(4, 2))
                sb = self._button(brow, f"{tr('Save as equipped')} ({slot})", lambda: None)
                def _save_eq(_e=None):
                    eq = dict(SETTINGS.get("equipped_gear") or {})
                    eq[slot] = new_s
                    SETTINGS["equipped_gear"] = eq
                    save_settings()
                    sb.config(text=f"{tr('Saved as equipped')} ✓", fg="#5aff82")
                sb.bind("<Button-1>", _save_eq)
                sb.pack(side="left")
        self._append_translated_mods_to_craft(raw, it)

    def _append_translated_mods_to_craft(self, raw, it):
        if not SETTINGS.get("feat_translated_items", True) or CURRENT_LANG == "en":
            return
        show_en = bool(SETTINGS.get("feat_show_english_orig", True))
        tv = pf.translate_item_view(it, raw, CURRENT_LANG, show_english=show_en)
        if not tv["mods"]:
            return
        self._craft_text(tr("TRANSLATED ITEM VIEW"), "#1ba29b", 10, self.font_title)
        if tv["cls"] or tv["base"]:
            self._craft_text(f"{tv['base']}  —  {tv['cls']}", UI_GOLD, 10)
        for m in tv["mods"][:10]:
            self._craft_text(m["translated"], "#88b8ff", 10)
            if m["explanation"]:
                self._craft_text("  ↳ " + m["explanation"], "#cfc6b4", 9)
            if show_en and m["english"] and m["translated"] != m["english"]:
                self._craft_text("  " + m["english"], UI_GREY, 8)

    # ---- "Why Am I Stuck?" Diagnostic Tab ----
    def _guide_tab_stuck(self, parent, prof):
        eq = SETTINGS.get("equipped_gear") or {}
        issues = pf.stuck_diagnostic(prof, eq)
        tk.Label(parent, text=tr("WHY AM I STUCK? — BUILD CHECKLIST"), fg=UI_GOLD, bg=UI_BG, font=(self.font_title, 12), anchor="w").pack(fill="x", pady=(0, 6))
        col_map = {"critical": "#ff4646", "warn": "#ff9628", "ok": "#5aff82"}
        tag_map = {"critical": "CRITICAL", "warn": "CHECK", "ok": "OK"}
        for sev, title, desc in issues:
            card = tk.Frame(parent, bg=UI_BUTTON, padx=10, pady=6, highlightthickness=1, highlightbackground=UI_EDGE)
            card.pack(fill="x", pady=(0, 6))
            tk.Label(card, text=f"[{tag_map.get(sev, 'INFO')}]  {title}", fg=col_map.get(sev, UI_GOLD), bg=UI_BUTTON, font=(self.font_title, 10), anchor="w").pack(fill="x")
            tk.Label(card, text=desc, fg="#cfc6b4", bg=UI_BUTTON, font=(self.font_body, 9), anchor="w", justify="left", wraplength=740).pack(fill="x", pady=(2, 0))

    # ---- Currency Exchange Panel (Ctrl+F6) ----
    def open_currency_exchange(self):
        if getattr(self, "exchange_win", None) is not None and self.exchange_win.winfo_exists():
            self.exchange_win.lift()
            return
        self._track_foreground_focus()
        w = tk.Toplevel(self._main_root())
        w.withdraw()
        w.overrideredirect(True)
        self.exchange_win = w
        w.title(tr("Currency Exchange"))
        w.configure(bg=UI_BG)
        w.attributes("-topmost", True)
        _ui_transparency(w)
        w.geometry("640x480")
        body = tk.Frame(w, bg=UI_BG, bd=0)
        body.pack(fill="both", expand=True)
        self.exchange_body = body

        hdr = _GameHeader(body, self.font_title)
        hdr.canvas.pack(fill="x")
        hdr.set(tr("Currency Exchange"), tr("Live cached rates · Converter · Trade fairness check"), "#aa9e82", "#211e17")

        rates = pf.currency_rates_ex(DB.prices)
        cur_names = list(rates.keys())
        main = tk.Frame(body, bg=UI_BG, padx=14, pady=8)
        main.pack(fill="both", expand=True)

        # Live Rates Grid
        tk.Label(main, text=tr("LIVE RATES (IN EXALTED ORBS)"), fg=UI_GOLD, bg=UI_BG, font=(self.font_title, 10), anchor="w").pack(fill="x")
        grid = tk.Frame(main, bg=UI_BUTTON, padx=8, pady=6, highlightthickness=1, highlightbackground=UI_EDGE)
        grid.pack(fill="x", pady=(3, 10))
        for i, (cn, val) in enumerate(list(rates.items())[:8]):
            r_idx, c_idx = divmod(i, 2)
            disp_n = pf.translate_term(cn, CURRENT_LANG, include_english=False) if CURRENT_LANG != "en" else cn
            tk.Label(grid, text=f"{disp_n}:  {val:.2f} ex", fg="#f0e6cf", bg=UI_BUTTON, font=(self.font_body, 9), anchor="w").grid(row=r_idx, column=c_idx, sticky="w", padx=10, pady=2)

        # Converter
        tk.Label(main, text=tr("CONVERTER"), fg=UI_GOLD, bg=UI_BG, font=(self.font_title, 10), anchor="w").pack(fill="x")
        crow = tk.Frame(main, bg=UI_BG)
        crow.pack(fill="x", pady=(3, 10))
        amt_v = tk.StringVar(value="1")
        from_v = tk.StringVar(value="Divine Orb" if "Divine Orb" in cur_names else cur_names[0])
        to_v = tk.StringVar(value="Exalted Orb")
        conv_out = tk.StringVar(value="")
        tk.Entry(crow, textvariable=amt_v, width=7, bg=UI_BUTTON, fg=UI_GOLD, insertbackground=UI_GOLD, relief="flat", highlightthickness=1, highlightbackground=UI_BORDER).pack(side="left", padx=(0, 6))
        ttk.Combobox(crow, textvariable=from_v, values=cur_names, state="readonly", width=18).pack(side="left", padx=(0, 6))
        tk.Label(crow, text="→", fg=UI_GOLD, bg=UI_BG).pack(side="left", padx=4)
        ttk.Combobox(crow, textvariable=to_v, values=cur_names, state="readonly", width=18).pack(side="left", padx=(0, 8))
        tk.Label(crow, textvariable=conv_out, fg="#5aff82", bg=UI_BG, font=(self.font_title, 11)).pack(side="left")
        def _upd_conv(*_):
            try:
                res = pf.convert_currency(float(amt_v.get()), from_v.get(), to_v.get(), DB.prices)
                conv_out.set(f"= {res:,.2f}" if res is not None else "—")
            except ValueError:
                conv_out.set("—")
        for v in (amt_v, from_v, to_v): v.trace_add("write", _upd_conv)
        _upd_conv()

        # Is this trade fair?
        tk.Label(main, text=tr("IS THIS TRADE FAIR?"), fg=UI_GOLD, bg=UI_BG, font=(self.font_title, 10), anchor="w").pack(fill="x")
        frow = tk.Frame(main, bg=UI_BG)
        frow.pack(fill="x", pady=(3, 4))
        g_amt = tk.StringVar(value="1")
        g_cur = tk.StringVar(value="Divine Orb" if "Divine Orb" in cur_names else cur_names[0])
        r_amt = tk.StringVar(value="350")
        r_cur = tk.StringVar(value="Exalted Orb")
        tk.Label(frow, text=tr("Give"), fg=UI_GREY, bg=UI_BG, font=(self.font_body, 9)).pack(side="left", padx=(0, 4))
        tk.Entry(frow, textvariable=g_amt, width=6, bg=UI_BUTTON, fg=UI_GOLD, insertbackground=UI_GOLD, relief="flat", highlightthickness=1, highlightbackground=UI_BORDER).pack(side="left", padx=(0, 4))
        ttk.Combobox(frow, textvariable=g_cur, values=cur_names, state="readonly", width=16).pack(side="left", padx=(0, 8))
        tk.Label(frow, text=tr("Get"), fg=UI_GREY, bg=UI_BG, font=(self.font_body, 9)).pack(side="left", padx=(0, 4))
        tk.Entry(frow, textvariable=r_amt, width=6, bg=UI_BUTTON, fg=UI_GOLD, insertbackground=UI_GOLD, relief="flat", highlightthickness=1, highlightbackground=UI_BORDER).pack(side="left", padx=(0, 4))
        ttk.Combobox(frow, textvariable=r_cur, values=cur_names, state="readonly", width=16).pack(side="left")

        fair_lbl = tk.Label(main, text="", fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_title, 11), padx=10, pady=6, anchor="w", justify="left")
        fair_lbl.pack(fill="x", pady=(6, 0))
        def _upd_fair(*_):
            try:
                ev = pf.evaluate_trade_fairness(float(g_amt.get()), g_cur.get(), float(r_amt.get()), r_cur.get(), DB.prices)
                col = "#5aff82" if ev["verdict"] in ("GREAT DEAL", "FAIR") else ("#ff9628" if ev["verdict"] == "SLIGHT LOSS" else "#ff4646")
                fair_lbl.config(text=f"{ev['verdict']}  —  {ev['detail']}", fg=col)
            except ValueError:
                fair_lbl.config(text=tr("Enter valid numbers above."), fg=UI_GREY)
        for v in (g_amt, g_cur, r_amt, r_cur): v.trace_add("write", _upd_fair)
        _upd_fair()

        self._ensure_chrome("exchange")
        w.bind("<Escape>", lambda e: self._close_panel("exchange"))
        sw, sh = w.winfo_screenwidth() or 1920, w.winfo_screenheight() or 1080
        w.geometry(f"640x480+{max(20, (sw-640)//2)}+{max(20, (sh-480)//2)}")
        w.deiconify()
        self._set_panel_noactivate(w)
        apply_fonts(w)

    # ---- Map Run Tracker (Ctrl+F7) ----
    def open_map_tracker(self):
        if getattr(self, "tracker_win", None) is not None and self.tracker_win.winfo_exists():
            self.tracker_win.lift()
            return
        w = tk.Toplevel(self._main_root())
        w.withdraw()
        w.overrideredirect(True)
        self.tracker_win = w
        w.title(tr("Map Run Tracker"))
        w.configure(bg=UI_BG)
        w.attributes("-topmost", True)
        _ui_transparency(w)
        w.geometry("580x420")
        body = tk.Frame(w, bg=UI_BG, bd=0)
        body.pack(fill="both", expand=True)
        self.tracker_body = body

        hdr = _GameHeader(body, self.font_title)
        hdr.canvas.pack(fill="x")
        hdr.set(tr("Map Run Tracker"), tr("Read-only Client.txt zone timer + manual loot notes"), "#aa9e82", "#211e17")

        main = tk.Frame(body, bg=UI_BG, padx=12, pady=8)
        main.pack(fill="both", expand=True)
        cur_z = self.map_tracker.current_zone or tr("No zone recorded yet (enable Client.txt reader in Settings > Tools)")
        tk.Label(main, text=f"{tr('Current Zone')}: {cur_z}", fg=UI_GOLD, bg=UI_BG, font=(self.font_body, 10), anchor="w").pack(fill="x", pady=(0, 6))

        lb = tk.Listbox(main, bg=UI_BUTTON, fg="#cfc6b4", selectbackground=UI_EDGE, selectforeground=UI_GOLD,
                        font=(self.font_body, 10), relief="flat", highlightthickness=1, highlightbackground=UI_EDGE)
        lb.pack(fill="both", expand=True)
        if not self.map_tracker.runs:
            lb.insert("end", tr("No completed runs yet — enter a map with Client.txt reader enabled."))
        else:
            for r_item in self.map_tracker.runs[:25]:
                mins, secs = divmod(int(r_item["duration_s"]), 60)
                lb.insert("end", f"{r_item['zone']}   •   {mins}m {secs:02d}s   •   {r_item['loot_ex']} ex   {r_item['note']}")

        self._ensure_chrome("tracker")
        w.bind("<Escape>", lambda e: self._close_panel("tracker"))
        sw, sh = w.winfo_screenwidth() or 1920, w.winfo_screenheight() or 1080
        w.geometry(f"580x420+{max(20, (sw-580)//2)}+{max(20, (sh-420)//2)}")
        w.deiconify()
        self._set_panel_noactivate(w)
        apply_fonts(w)

    # ---- "?" Live Hotkey Help Overlay (reads LIVE SETTINGS["hotkeys"], never defaults) ----
    def open_help_overlay(self):
        if getattr(self, "help_win", None) is not None and self.help_win.winfo_exists():
            self.help_win.destroy()
            self.help_win = None
            return
        w = tk.Toplevel(self._main_root())
        self.help_win = w
        w.title(tr("Hotkey Help"))
        w.configure(bg=UI_BG)
        w.attributes("-topmost", True)
        w.geometry("540x480")
        hdr = _GameHeader(w, self.font_title)
        hdr.canvas.pack(fill="x")
        hdr.set(tr("Hotkey Help"), tr("Your live keybindings (updates automatically when remapped)"), "#aa9e82", "#211e17")

        body = tk.Frame(w, bg=UI_BG, padx=16, pady=10)
        body.pack(fill="both", expand=True)
        self.help_rows = {}
        for action, label in HOTKEY_ACTIONS:
            live_key = (hotkey_for(action) or "—").upper()
            r = tk.Frame(body, bg=UI_BG)
            r.pack(fill="x", pady=2)
            tk.Label(r, text=tr(label), fg="#cfc6b4", bg=UI_BG, font=(self.font_body, 10), anchor="w").pack(side="left")
            kl = tk.Label(r, text=live_key, fg=UI_GOLD, bg=UI_BUTTON, font=(self.font_title, 10), padx=8, pady=1)
            kl.pack(side="right")
            self.help_rows[action] = live_key
        tk.Label(body, text=tr(
            "Click the buttons on the Hotkey Strip to use them; click an open panel's button again to close it. "
            "Drag the dotted grip to move the strip, or the end grip to resize it. "
            "Price, Craft and Trade clicks read the item already on the clipboard."
        ), fg=UI_GREY, bg=UI_BG,
                 font=(self.font_body, 9), anchor="center", justify="center", wraplength=490).pack(fill="x", pady=(8, 2))
        help_feedback = self._button(w, tr("Send feedback"), open_feedback_page)
        help_feedback.pack(side="bottom", pady=(0, 2), before=body)
        self.help_feedback_button = help_feedback
        close_help = self._button(w, tr("Close"), lambda: (w.destroy(), setattr(self, "help_win", None)))
        close_help.pack(side="bottom", pady=8, before=body)
        w.bind("<Escape>", lambda _e: (w.destroy(), setattr(self, "help_win", None)))
        apply_fonts(w)
        w.update_idletasks()
        w.geometry(f"{max(540, w.winfo_reqwidth())}x{min(w.winfo_screenheight() - 40, max(480, w.winfo_reqheight()))}")

    # ---- Always-On Hotkey Strip Mini Panel (live bindings, clickable, movable) ----
    _STRIP_PANELS = {
        "skill_guide": "guide", "stuck_diag": "guide", "currency_exchange": "exchange",
        "map_tracker": "tracker", "help_overlay": "help", "ledger": "ledger", "settings": "settings",
    }

    def toggle_hotkey_strip(self):
        SETTINGS["feat_hotkey_strip"] = not bool(SETTINGS.get("feat_hotkey_strip", False))
        save_settings()
        self.sync_hotkey_strip()

    def _set_strip_window_style(self, w):
        """Accept clicks without activating the strip or adding it to the taskbar."""
        self._set_panel_noactivate(w, strip=True)

    def _clear_strip_hint(self):
        timer = getattr(self, "_strip_hint_timer", None)
        hint = getattr(self, "_strip_hint", None)
        self._strip_hint_timer = self._strip_hint = None
        if timer is not None:
            try:
                self._main_root().after_cancel(timer)
            except tk.TclError:
                pass
        if hint is not None:
            try:
                hint.destroy()
            except tk.TclError:
                pass

    def sync_hotkey_strip(self):
        if SETTINGS.get("feat_hotkey_strip", False):
            self.open_hotkey_strip()
            return
        self._clear_strip_hint()
        w = getattr(self, "strip_win", None)
        if w is not None:
            try:
                timer = getattr(self, "_strip_timer", None)
                if timer is not None:
                    w.after_cancel(timer)
            except tk.TclError:
                pass
            try:
                w.destroy()
            except tk.TclError:
                pass
        self.strip_win = self._strip_timer = None

    def open_hotkey_strip(self):
        w = getattr(self, "strip_win", None)
        if w is not None and w.winfo_exists():
            self._render_hotkey_strip()
            self._set_strip_window_style(w)
            return
        w = self.strip_win = tk.Toplevel(self._main_root())
        w.withdraw()
        w.overrideredirect(True)
        w.configure(bg=UI_BG, takefocus=0)
        w.attributes("-topmost", True)
        try:
            w.attributes("-alpha", float(SETTINGS.get("strip_alpha", 0.85)))
        except tk.TclError:
            pass
        body = self.strip_body = tk.Frame(w, bg=UI_BG, padx=6, pady=3,
                                          highlightthickness=1, highlightbackground=UI_BORDER)
        body.pack(fill="both", expand=True)
        self._bind_strip_drag(body)
        self._render_hotkey_strip()
        w.update_idletasks()
        self._place_strip_on_screen(w, keep_position=False)
        w.bind("<Map>", lambda e: self._set_strip_window_style(w) if e.widget is w else None, add="+")
        w.deiconify()
        w.update_idletasks()
        self._set_strip_window_style(w)

        def poll():
            if getattr(self, "strip_win", None) is w and w.winfo_exists():
                self._update_strip_states()
                self._strip_timer = w.after(150, poll)

        self._strip_timer = w.after(150, poll)


    def _strip_monitor(self, w):
        """Monitor rectangle (left, top, right, bottom) that the strip belongs on."""
        try:
            monitors = list_monitors(w)
        except Exception:
            monitors = []
        if not monitors:
            return (0, 0, max(1, w.winfo_screenwidth() or 1920), max(1, w.winfo_screenheight() or 1080))
        sx, sy = SETTINGS.get("strip_x"), SETTINGS.get("strip_y")
        if sx is None:
            return monitors[0]
        try:
            return monitor_for_rect(int(sx), int(sy if sy is not None else 8), 1, 1, monitors)
        except Exception:
            return monitors[0]

    def _fit_strip_layout(self):
        """Wrap a horizontal strip onto extra rows when one row would be wider than the monitor."""
        body = getattr(self, "strip_body", None)
        w = getattr(self, "strip_win", None)
        if body is None or w is None or not body.winfo_exists():
            return
        horiz = (SETTINGS.get("strip_orientation") or "horizontal") == "horizontal"
        if not horiz:
            return
        body.update_idletasks()
        left, top, right, bottom = self._strip_monitor(w)
        avail = max(220, right - left)
        if w.winfo_reqwidth() <= avail:
            return
        rtl = is_rtl()
        move = getattr(self, "strip_move_grip", None)
        resize = getattr(self, "strip_resize_grip", None)
        chips = [chip for chip in self.strip_buttons.values() if chip.winfo_exists()]
        ordered = ([move] if move is not None else []) + chips + ([resize] if resize is not None else [])
        for widget in ordered:
            widget.pack_forget()
        # Each row is its own frame. A shared grid would size every column to the
        # widest button in that column on any row, which can stay wider than the screen.
        chrome = (body.winfo_reqwidth() - sum(widget.winfo_reqwidth() for widget in ordered))
        limit = max(180, avail - max(0, chrome) - 2)
        rows = [[]]
        used = 0
        for widget in ordered:
            widget.update_idletasks()
            need = widget.winfo_reqwidth() + 6
            if rows[-1] and used + need > limit:
                rows.append([])
                used = 0
            rows[-1].append(widget)
            used += need
        side = "right" if rtl else "left"
        self.strip_rows = []
        for row in rows:
            line = tk.Frame(body, bg=UI_BG, bd=0, highlightthickness=0)
            line.pack(side="top", anchor="e" if rtl else "w", pady=1)
            self.strip_rows.append(line)
            for widget in row:
                widget.pack(in_=line, side=side, padx=2 if widget in chips else ((0, 3) if widget is move else (3, 0)), fill="both", expand=True)
        body.update_idletasks()

    def _place_strip_on_screen(self, w, keep_position=False):
        """Size the strip and keep the whole window inside its monitor."""
        w.update_idletasks()
        left, top, right, bottom = self._strip_monitor(w)
        mon_w, mon_h = max(1, right - left), max(1, bottom - top)
        width = max(220, w.winfo_reqwidth(), int(SETTINGS.get("strip_width") or 0))
        height = max(32, w.winfo_reqheight(), int(SETTINGS.get("strip_height") or 0))
        width = min(width, mon_w)
        height = min(height, mon_h)
        if keep_position:
            x, y = w.winfo_x(), w.winfo_y()
        else:
            sx, sy = SETTINGS.get("strip_x"), SETTINGS.get("strip_y")
            if sx is None:
                x = left + max(0, (mon_w - width) // 2)
            else:
                x = int(sx)
            y = 8 if sy is None else int(sy)
            if sy is None:
                y = top + 8
        x = min(max(left, int(x)), left + max(0, mon_w - width))
        y = min(max(top, int(y)), top + max(0, mon_h - height))
        w.geometry(_geometry(x, y, width, height))

    def _bind_strip_drag(self, widget, resize=False):
        w = self.strip_win
        drag = {}

        def start(e):
            drag.update(x=e.x_root, y=e.y_root, wx=w.winfo_x(), wy=w.winfo_y(),
                        width=w.winfo_width(), height=w.winfo_height(), moved=False, active=True)
            return "break"

        def move(e):
            if not drag.get("active"):
                return "break"
            dx, dy = e.x_root - drag["x"], e.y_root - drag["y"]
            drag["moved"] = drag["moved"] or abs(dx) + abs(dy) >= 3
            if not drag["moved"]:
                return "break"
            if not resize:
                w.geometry(_geometry(drag["wx"] + dx, drag["wy"] + dy))
                return "break"
            rtl = is_rtl() and (SETTINGS.get("strip_orientation") or "horizontal") == "horizontal"
            width = max(220, w.winfo_reqwidth(), min(w.winfo_screenwidth(), drag["width"] + (-dx if rtl else dx)))
            height = max(32, w.winfo_reqheight(), min(w.winfo_screenheight(), drag["height"] + dy))
            x = drag["wx"] + drag["width"] - width if rtl else drag["wx"]
            w.geometry(_geometry(x, drag["wy"], width, height))
            return "break"

        def end(_e):
            if drag.get("moved"):
                w.update_idletasks()
                SETTINGS["strip_x"], SETTINGS["strip_y"] = w.winfo_x(), w.winfo_y()
                if resize:
                    SETTINGS["strip_width"], SETTINGS["strip_height"] = w.winfo_width(), w.winfo_height()
                save_settings()
            drag.clear()
            return "break"

        if not resize:
            widget.configure(cursor="fleur")
        for event, handler in (("<ButtonPress-1>", start), ("<B1-Motion>", move), ("<ButtonRelease-1>", end)):
            widget.bind(event, handler)

    def _strip_button_event(self, event, action, e):
        if event == "<Enter>":
            self._strip_hover = action
        elif event == "<Leave>":
            if self._strip_hover == action:
                self._strip_hover = None
        elif event == "<ButtonPress-1>":
            self._strip_pressed = action
        elif event == "<ButtonRelease-1>":
            chip = e.widget
            activate = (self._strip_pressed == action
                        and 0 <= e.x < chip.winfo_width() and 0 <= e.y < chip.winfo_height())
            self._strip_pressed = None
            if activate:
                self._click_hotkey_strip(action)
        self._update_strip_states()
        if event not in ("<Enter>", "<Leave>"):
            return "break"

    def _render_hotkey_strip(self):
        body = getattr(self, "strip_body", None)
        if body is None or not body.winfo_exists():
            return
        for child in body.winfo_children():
            child.destroy()
        actions = SETTINGS.get("strip_actions") or ["price_copy", "craft", "skill_guide", "ledger", "help_overlay"]
        labels = {
            "price_copy": "Price", "price_only": "Check", "craft": "Craft/Gem",
            "skill_guide": "Guide", "currency_exchange": "Rates", "stuck_diag": "Stuck?",
            "map_tracker": "Maps", "ledger": "Shop", "help_overlay": "Help", "settings": "Settings",
            "trade": "Trade", "refresh": "Refresh", "undercut": "Undercut", "hide": "Hide",
            "hotkey_strip": "Hide strip",
        }
        horiz = (SETTINGS.get("strip_orientation") or "horizontal") == "horizontal"
        rtl = horiz and is_rtl()
        side = ("right" if rtl else "left") if horiz else "top"
        self.strip_live_items = []
        self.strip_buttons = {}
        self._strip_hover = self._strip_pressed = None

        move = self.strip_move_grip = tk.Canvas(body, width=12 if horiz else 24, height=22 if horiz else 10,
                                               bg=UI_BG, bd=0, highlightthickness=0, takefocus=0)
        move.pack(side=side, padx=(0, 3) if horiz else 0, pady=0 if horiz else (0, 2))
        xs, ys = ((4, 8), (5, 11, 17)) if horiz else ((6, 12, 18), (3, 7))
        for x in xs:
            for y in ys:
                move.create_rectangle(x, y, x + 1, y + 1, fill=UI_BRONZE, outline=UI_BRONZE)
        self._bind_strip_drag(move)

        for action in actions:
            hk = (hotkey_for(action) or "").upper()
            if not hk:
                continue
            label = tr(labels.get(action, action))
            chip = tk.Label(body, text=f"[{hk}] {label}", fg=UI_GOLD, bg=UI_BUTTON,
                            font=(self.font_body, 8), padx=6, pady=2, cursor="hand2",
                            bd=0, relief="flat", highlightthickness=1,
                            highlightbackground=UI_BUTTON, highlightcolor=UI_BUTTON, takefocus=0)
            chip.pack(side=side, padx=2 if horiz else 0, pady=0 if horiz else 1, fill="both", expand=True)
            for event in ("<Enter>", "<Leave>", "<ButtonPress-1>", "<B1-Motion>", "<ButtonRelease-1>"):
                chip.bind(event, lambda e, ev=event, a=action: self._strip_button_event(ev, a, e))
            self.strip_buttons[action] = chip
            self.strip_live_items.append((action, hk, label))

        resize = self.strip_resize_grip = tk.Canvas(
            body, width=12, height=12, bg=UI_BG, bd=0, highlightthickness=0, takefocus=0,
            cursor="bottom_left_corner" if rtl else "bottom_right_corner")
        resize.pack(side=side, padx=(3, 0) if horiz else 0, pady=0 if horiz else (2, 0))
        for n in (3, 6, 9):
            start, end = (1, 1 + n) if rtl else (11 - n, 11)
            resize.create_line(start, 11 - n if rtl else 11, end, 11 if rtl else 11 - n, fill=UI_BRONZE)
        self._bind_strip_drag(resize, resize=True)
        apply_fonts(body)
        self._update_strip_states()
        self._fit_strip_layout()
        w = getattr(self, "strip_win", None)
        if w is not None and w.winfo_ismapped():
            self._place_strip_on_screen(w, keep_position=True)

    def _strip_is_active(self, action):
        panel = self._STRIP_PANELS.get(action)
        try:
            if panel == "settings":
                w = getattr(getattr(self, "settings_win", None), "win", None)
            elif panel:
                w = getattr(self, panel + "_win", None)
            elif action in ("price_copy", "price_only", "trade", "craft"):
                target = "craft" if action == "craft" else "popup"
                contexts = getattr(self, "_contexts", None)
                states = ([self.__dict__ if i == self._active_context else state
                           for i, state in contexts.items()] if contexts else [self.__dict__])
                for state in states:
                    w = state.get("r")
                    role = "craft" if state.get("craft_mode", False) else "popup"
                    if (role == target and state.get("visible") and w is not None
                            and w.winfo_exists() and w.state() != "withdrawn"):
                        return getattr(self, "_strip_item_actions", {}).get(target, action) == action
                return False
            else:
                return False
            if w is None or not w.winfo_exists() or w.state() == "withdrawn":
                return False
            if panel == "guide":
                return (getattr(self, "_guide_tab", "gems") == "stuck") == (action == "stuck_diag")
            return True
        except (tk.TclError, AttributeError):
            return False

    def _update_strip_states(self):
        for action, chip in getattr(self, "strip_buttons", {}).items():
            try:
                if self._strip_is_active(action) or self._strip_pressed == action:
                    bg, fg, border = "#382b1b", "#fff0c2", "#c7a66a"
                elif self._strip_hover == action:
                    bg, fg, border = "#211a13", "#f3e6c7", UI_BORDER
                else:
                    bg, fg, border = UI_BUTTON, UI_GOLD, UI_BUTTON
                if chip.cget("bg") != bg or chip.cget("fg") != fg or chip.cget("highlightbackground") != border:
                    chip.configure(bg=bg, fg=fg, highlightbackground=border, highlightcolor=border)
            except tk.TclError:
                pass

    def _show_strip_clipboard_hint(self):
        self._clear_strip_hint()
        w = getattr(self, "strip_win", None)
        if w is None or not w.winfo_exists():
            return
        hint = self._strip_hint = tk.Toplevel(self._main_root())
        hint.withdraw()
        hint.overrideredirect(True)
        hint.configure(bg=UI_BG, takefocus=0)
        hint.attributes("-topmost", True)
        tk.Label(hint, text=tr("No item on the clipboard. In the game, hover over an item and press Ctrl+C, then click again."),
                 fg=UI_GOLD, bg=UI_BG, font=(self.font_body, 10), padx=12, pady=8,
                 highlightthickness=1, highlightbackground=UI_BORDER,
                 wraplength=420, justify="center", takefocus=0).pack()
        apply_fonts(hint)
        hint.update_idletasks()
        x = w.winfo_x() + (w.winfo_width() - hint.winfo_reqwidth()) // 2
        y = w.winfo_y() + w.winfo_height() + 4
        if y + hint.winfo_reqheight() > w.winfo_screenheight():
            y = max(0, w.winfo_y() - hint.winfo_reqheight() - 4)
        hint.geometry(_geometry(x, y))
        hint.bind("<Map>", lambda e: self._set_strip_window_style(hint) if e.widget is hint else None, add="+")
        hint.deiconify()
        hint.update_idletasks()
        self._set_strip_window_style(hint)
        self._strip_hint_timer = self._main_root().after(3500, self._clear_strip_hint)

    def _strip_clipboard_action(self, action):
        """Use the existing clipboard only; a strip click never sends input to the game."""
        if action == "trade" and self.busy:
            return
        with self._capture_lock:
            try:
                raw = pyperclip.paste() or ""
            except Exception:
                raw = ""
            cached = getattr(self, "_strip_note_item", None)
            # Price + copy note replaces the item with a shop note.
            if cached and raw == cached[0]:
                raw = cached[1]
            if not isinstance(raw, str) or not parse(raw):
                self.q.put(self._show_strip_clipboard_hint)
                return
            self.q.put(self._clear_strip_hint)
            if action == "craft":
                self.trig_craft(clipboard_item=raw)
            elif action != "trade":
                self.trig(action == "price_copy", clipboard_item=raw)
        if action == "trade":
            self.live(clipboard_item=raw)

    def _click_hotkey_strip(self, action):
        panel = self._STRIP_PANELS.get(action)
        if action in ("price_copy", "price_only", "craft", "trade"):
            if action != "trade":
                self._track_foreground_focus()
            if not hasattr(self, "_strip_item_actions"):
                self._strip_item_actions = {}
            self._strip_item_actions["craft" if action == "craft" else "popup"] = action
            threading.Thread(target=self._strip_clipboard_action, args=(action,), daemon=True).start()
        else:
            handlers = {
                "skill_guide": self.open_skill_guide,
                "stuck_diag": lambda: self.open_skill_guide("stuck"),
                "currency_exchange": self.open_currency_exchange,
                "map_tracker": self.open_map_tracker,
                "help_overlay": self.open_help_overlay,
                "ledger": self.open_ledger,
                "settings": self.open_settings,
                "hotkey_strip": self.toggle_hotkey_strip,
                "refresh": self.refresh,
                "undercut": self.toggle_undercut,
                "hide": self.hide_if_visible,
            }
            if panel and panel not in ("help", "settings") and self._strip_is_active(action):
                self._close_panel(panel)
            elif action in handlers:
                handlers[action]()
        self._update_strip_states()


    # ---- shop ledger window ----
    def open_ledger(self):
        if self.ledger_win is not None and self.ledger_win.winfo_exists():
            self.ledger_win.lift()
            self.refresh_ledger()
            return
        self._track_foreground_focus()
        w = tk.Toplevel(self._main_root())
        w.withdraw()
        w.overrideredirect(True)
        self.ledger_win = w
        w.title("Wraeclast Companion Shop Ledger")
        w.configure(bg=UI_BG)
        w.attributes("-topmost", True)
        _ui_transparency(w)
        w.bind("<Map>", lambda e: _ui_transparency(w) if e.widget is w else None, add="+")
        w.geometry("840x460")
        body = tk.Frame(w, bg=UI_BG, bd=0)
        body.pack(fill="both", expand=True)
        self.ledger_body = body
        self._layout_grips = getattr(self, "_layout_grips", {})
        self._layout_grips.pop("ledger", None)
        ledger_header = _GameHeader(body, self.font_title)
        self.ledger_header = ledger_header
        ledger_header.canvas.pack(fill="x")
        ledger_header.set("Shop Ledger", "", "#aa9e82", "#211e17")
        self.ledger_total = tk.Label(body, text="", fg=UI_GOLD, bg=UI_BG,
                                     font=(self.font_body, 11), anchor="center", justify="center")
        self.ledger_total.pack(fill="x", pady=(6, 1))
        _ui_divider(body)

        bb = tk.Frame(body, bg=UI_BG, padx=10, pady=7)
        bb.pack(side="bottom", fill="x")
        bbc = tk.Frame(bb, bg=UI_BG)
        bbc.pack(anchor="center")
        for text, cmd in (("COPY NOTE", self.ledger_copy),
                          ("MARK SOLD / LISTED", self.ledger_toggle_sold),
                          ("REPRICE LISTED", self.ledger_reprice),
                          ("REMOVE", self.ledger_remove),
                          ("CLOSE", lambda: self._close_panel("ledger"))):
            self._button(bbc, text, cmd).pack(side="left", padx=3)
        lower = _ui_divider(body)
        lower.pack_forget()
        lower.pack(side="bottom", fill="x", pady=1)

        self.ledger_list = tk.Listbox(body, bg=UI_BG, fg=UI_GOLD, selectbackground="#3b2e1e",
                                      selectforeground="#f0e6cf", activestyle="none",
                                      font=(self.font_body, 12), justify="center", relief="flat", bd=0, highlightthickness=0)
        self.ledger_list.pack(fill="both", expand=True, padx=10, pady=4)
        self.refresh_ledger()
        self._position_ledger()
        w.bind("<Escape>", lambda e: self._close_panel("ledger"))
        w.protocol("WM_DELETE_WINDOW", lambda: self._close_panel("ledger"))
        w.deiconify()
        self._set_panel_noactivate(w)
        w.lift()
        self._schedule_focus_return()

    def refresh_ledger(self):
        if self.ledger_win is None or not self.ledger_win.winfo_exists():
            return
        lb = self.ledger_list
        sel = lb.curselection()
        lb.delete(0, "end")
        listed_ex, sold_ex = 0.0, 0.0
        for row in LEDGER.rows:
            if row.get("status") == "sold" and not SETTINGS.get("ledger_show_sold", True):
                stack = row.get("stack", 1)
                sold_ex += (row.get("unit_ex") or 0) * stack
                continue
            stack = row.get("stack", 1)
            val = (row.get("unit_ex") or 0) * stack
            if row.get("status") == "sold":
                sold_ex += val
            else:
                listed_ex += val
            price = natural_price(val)["text"] if val else "-"
            name = row.get("name", "?")
            tier = value_tier(row.get("unit_ex"))
            if tier in ("red", "orange", "purple", "green"):
                row_fg = tier_colour(tier)
                marker = "◆"
            else:
                row_fg = "#8a8780"
                marker = "·"
            lb.insert("end", f"{marker}  {tr(row.get('status', 'listed').title())}   \u2022   {name[:40]}   \u2022   x{stack}   \u2022   {price}   \u2022   {row.get('note', '')}")
            lb.itemconfig("end", fg=row_fg, selectforeground=row_fg)
        if sel:
            try:
                lb.selection_set(sel[0])
            except Exception:
                pass
        if SETTINGS.get("ledger_show_totals", True):
            self.ledger_total.config(text=tr("Listed: {0}    Sold: {1}").format(natural_price(listed_ex)["text"], natural_price(sold_ex)["text"]))
            self.ledger_total.pack(fill="x", pady=(6, 1))
        else:
            self.ledger_total.pack_forget()

    def _ledger_sel(self):
        sel = self.ledger_list.curselection()
        if not sel or sel[0] >= len(LEDGER.rows):
            return None
        return sel[0]

    def ledger_copy(self):
        i = self._ledger_sel()
        if i is not None and LEDGER.rows[i].get("note"):
            pyperclip.copy(LEDGER.rows[i]["note"])

    def ledger_toggle_sold(self):
        i = self._ledger_sel()
        if i is not None:
            was_sold = LEDGER.rows[i].get("status") == "sold"
            LEDGER.rows[i]["status"] = "listed" if was_sold else "sold"
            if not was_sold:
                LEDGER.rows[i]["sold_at"] = time.time()
            else:
                LEDGER.rows[i].pop("sold_at", None)
            LEDGER.save()
            self.refresh_ledger()

    def ledger_remove(self):
        i = self._ledger_sel()
        if i is not None:
            del LEDGER.rows[i]
            LEDGER.save()
            self.refresh_ledger()

    def ledger_reprice(self):
        n = LEDGER.reprice()
        self.refresh_ledger()
        print(f"[Ledger] repriced {n} listed items from today's prices")


    def bind_hotkeys(self):
        for handle in getattr(self, "_hotkey_handles", []):
            try:
                keyboard.remove_hotkey(handle)
            except Exception:
                pass
        self._hotkey_handles = []
        actions = {
            "price_copy": lambda: self.debounce("f5") and threading.Thread(target=self.trig, args=(True,), daemon=True).start(),
            "price_only": lambda: self.debounce("f11") and threading.Thread(target=self.trig, args=(False,), daemon=True).start(),
            "craft": lambda: self.debounce("f3") and threading.Thread(target=self.trig_craft, daemon=True).start(),
            "trade": lambda: self.debounce("f7") and threading.Thread(target=self.live, daemon=True).start(),
            "skill_guide": lambda: self.debounce("f2") and self.q.put(self.open_skill_guide),
            "currency_exchange": lambda: self.q.put(self.open_currency_exchange),
            "stuck_diag": lambda: self.q.put(lambda: self.open_skill_guide("stuck")),
            "map_tracker": lambda: self.q.put(self.open_map_tracker),
            "hotkey_strip": lambda: self.q.put(self.toggle_hotkey_strip),
            "help_overlay": lambda: self.q.put(self.open_help_overlay),
            "ledger": lambda: self.q.put(self.open_ledger),
            "refresh": self.refresh,
            "undercut": self.toggle_undercut,
            "hide": self.hide_if_visible,
            "settings": lambda: self.q.put(self.open_settings),
        }
        for action, fn in actions.items():
            hk = hotkey_for(action)
            if not hk:
                continue
            try:
                handle = keyboard.add_hotkey(hk, fn, suppress=False)
                self._hotkey_handles.append(handle)
            except Exception as e:
                print("[Hotkeys] could not bind", hk, e)
        try:
            self.q.put(self.sync_hotkey_strip)
        except Exception:
            pass

    def open_settings(self):
        if not hasattr(self, "settings_win") or self.settings_win is None:
            self.settings_win = SettingsWindow(self)
        self.settings_win.toggle_window()

    def refresh_language_ui(self):
        """Re-render every open window in the current language."""
        roots = [self._main_root()]
        contexts = getattr(self, "_contexts", None)
        if contexts:
            for state in contexts.values():
                win = state.get("r")
                if win is not None:
                    roots.append(win)
        for name in ("ledger_win", "guide_win", "exchange_win", "tracker_win", "help_win", "strip_win"):
            win = getattr(self, name, None)
            if win is not None:
                roots.append(win)
        sw = getattr(self, "settings_win", None)
        if sw is not None and getattr(sw, "win", None) is not None:
            roots.append(sw.win)
        seen = set()
        for win in roots:
            try:
                if win is None or not win.winfo_exists():
                    continue
                key = str(win)
                if key in seen:
                    continue
                seen.add(key)
                retranslate(win)
            except Exception:
                continue

        def refresh_status():
            try:
                if getattr(self, "fl", None) is not None:
                    self.footer()
            except Exception:
                pass
        try:
            self._each_overlay_context(refresh_status)
        except Exception:
            refresh_status()

        try:
            if self.ledger_win is not None and self.ledger_win.winfo_exists():
                self.refresh_ledger()
        except Exception:
            pass
        try:
            if getattr(self, "guide_win", None) is not None and self.guide_win.winfo_exists():
                self._render_skill_guide()
        except Exception:
            pass
        try:
            if getattr(self, "strip_win", None) is not None and self.strip_win.winfo_exists():
                self._render_hotkey_strip()
                retranslate(self.strip_win)
        except Exception:
            pass
        try:
            hw = getattr(self, "help_win", None)
            if hw is not None and hw.winfo_exists():
                hw.destroy()
                self.help_win = None
                self.open_help_overlay()
        except Exception:
            pass
        try:
            if sw is not None and sw.win is not None and sw.win.winfo_exists():
                sw.draw()
                sw.header.set("Settings", "", "#aa9e82", "#211e17")
                retranslate(sw.win)
        except Exception:
            pass

    def apply_live_settings(self):
        try:
            self._popup_alpha()
        except Exception:
            pass
        try:
            if self.ledger_win is not None and self.ledger_win.winfo_exists():
                _ui_transparency(self.ledger_win)
                self.refresh_ledger()
        except Exception:
            pass
        try:
            if getattr(self, "settings_win", None) and self.settings_win.win is not None and self.settings_win.win.winfo_exists():
                self.settings_win.win.attributes("-alpha", float(SETTINGS.get("ledger_alpha", 0.92)))
        except Exception:
            pass
        self._global_fonts_applied = True
        try:
            if getattr(self, "strip_win", None) is not None and self.strip_win.winfo_exists():
                self.sync_hotkey_strip()
        except Exception:
            pass
        lang_now = SETTINGS.get("language", "en")
        if getattr(self, "_applied_language", None) != lang_now:
            # Only a language change needs every window re-rendered; doing it for
            # every setting made sliders stutter and the windows flash.
            self._applied_language = lang_now
            try:
                self.refresh_language_ui()
            except Exception:
                pass
        try:
            apply_fonts(self._main_root())
            if self.ledger_win is not None and self.ledger_win.winfo_exists():
                apply_fonts(self.ledger_win)
            sw = getattr(self, "settings_win", None)
            if sw is not None and sw.win is not None and sw.win.winfo_exists():
                apply_fonts(sw.win)
                sw._fit_text_size()
        except Exception:
            pass
        try:
            self._refresh_panel_layout()
            def update_timer():
                if self.visible and not self.hover:
                    self.schedule_hide()
            self._each_overlay_context(update_timer)
        except Exception as e:
            print("[Overlay] layout error:", e)

    # ---- independent panel layout ----
    def _current_panel(self):
        return "craft" if getattr(self, "craft_mode", False) else "popup"

    def _panel_window(self, panel):
        if panel not in ("ledger", "guide", "exchange", "tracker", "strip") and getattr(self, "_contexts", None):
            for idx, role in self._context_roles.items():
                if role == panel:
                    return self.r if idx == self._active_context else self._contexts[idx]["r"]
        if panel == "ledger":
            w = self.ledger_win
            return w if w is not None and w.winfo_exists() else None
        if panel in ("guide", "exchange", "tracker", "strip"):
            w = getattr(self, f"{panel}_win", None)
            return w if w is not None and w.winfo_exists() else None
        return self.r

    def _scale_widgets(self, win, panel):
        """Scale one panel's widgets from their original sizes, without touching child windows."""
        scale = panel_scale(panel)
        global_scale = _text_scale("popup" if panel in ("popup", "craft") else "menu")
        previous = getattr(win, "_layout_applied_scale", None)
        win._layout_panel = panel
        win._layout_scale = scale
        if scale == 1.0 and (previous is None or previous == 1.0):
            # Preserve the original appearance and avoid rebuilding default panels.
            if panel != "ledger":
                if getattr(self.header_art, "scale", 1.0) != 1.0:
                    self.header_art.scale = 1.0
                    self.header_art.draw()
            return
        if not getattr(self, "_global_fonts_applied", False):
            global_scale = 1.0
        factor = scale * global_scale
        font_cache = {}
        import tkinter.font as tkfont
        try:
            available = {f.lower(): f for f in tkfont.families(win)} if CURRENT_LANG in _FONT_FALLBACKS else {}
        except Exception:
            available = {}

        def family_for(base):
            if base not in font_cache:
                chosen = base
                for name in _FONT_FALLBACKS.get(CURRENT_LANG, []):
                    if name.lower() in available:
                        chosen = available[name.lower()]
                        break
                font_cache[base] = chosen
            return font_cache[base]

        def scaled_padding(value, f, minimum=0):
            try:
                parts = win.tk.splitlist(value) if isinstance(value, str) else value
                if isinstance(parts, (tuple, list)):
                    vals = [max(minimum, int(round(float(win.winfo_pixels(str(p))) * f))) for p in parts]
                    return tuple(vals)
                return max(minimum, int(round(float(value) * f)))
            except Exception:
                return value

        stack = [win]
        while stack:
            w = stack.pop()
            try:
                stack.extend(c for c in w.winfo_children() if not isinstance(c, tk.Toplevel))
            except Exception:
                pass
            try:
                keys = w.keys()
                if "font" in keys and not getattr(w, "_layout_skip", False):
                    if not hasattr(w, "_base_font"):
                        w._base_font = w.cget("font")
                    base = w._base_font
                    parts = list(base) if isinstance(base, (tuple, list)) else list(win.tk.splitlist(base))
                    if factor == 1.0 and not getattr(self, "_global_fonts_applied", False):
                        w.configure(font=base)
                        parts = []
                    if len(parts) >= 2:
                        try:
                            size = int(parts[1])
                        except (TypeError, ValueError):
                            f = tkfont.Font(root=win, font=base)
                            parts = [f.actual("family"), f.actual("size")]
                            size = int(parts[1])
                        scope = "popup" if panel in ("popup", "craft") else "menu"
                        size = _normalised_font_size(parts[0], size, scope)
                        new_size = int(round(abs(size) * factor)) or abs(size)
                        if size < 0:
                            new_size = -new_size
                        w.configure(font=tuple([family_for(parts[0]), new_size] + parts[2:]))
                if "wraplength" in keys:
                    if not hasattr(w, "_layout_wrap"):
                        w._layout_wrap = int(float(w.cget("wraplength") or 0))
                    if w._layout_wrap:
                        w.configure(wraplength=max(1, int(round(w._layout_wrap * scale))))
                if isinstance(w, tk.Frame):
                    if not hasattr(w, "_layout_frame_size"):
                        w._layout_frame_size = {k: w.cget(k) for k in ("width", "height")}
                    for k, v in w._layout_frame_size.items():
                        try:
                            n = int(float(v))
                            if n:
                                w.configure(**{k: max(1, int(round(n * scale)))})
                        except (TypeError, ValueError):
                            pass
                if isinstance(w, (tk.Frame, tk.Label, tk.Button)):
                    if not hasattr(w, "_layout_padding"):
                        w._layout_padding = {k: w.cget(k) for k in ("padx", "pady") if k in keys}
                    for k, v in w._layout_padding.items():
                        try:
                            n = float(v)
                        except (TypeError, ValueError):
                            continue
                        value = int(round(n * scale))
                        if panel == "craft" and w.master == self.craft_frame and k == "pady":
                            value = max(1, int(round(1 * scale)))
                        w.configure(**{k: value})
                if w.winfo_manager() == "pack":
                    info = w.pack_info()
                    if not hasattr(w, "_layout_pack"):
                        w._layout_pack = {k: info.get(k, 0) for k in ("padx", "pady")}
                    padding = {}
                    for k, v in w._layout_pack.items():
                        padding[k] = scaled_padding(v, scale)
                    if panel == "craft" and w.master == self.craft_frame:
                        base_pad = w._layout_pack["pady"]
                        parts = list(win.tk.splitlist(base_pad)) if isinstance(base_pad, str) else (
                            list(base_pad) if isinstance(base_pad, (tuple, list)) else [base_pad])
                        parts = parts or [0]
                        if len(parts) == 1:
                            parts *= 2
                        padding["pady"] = tuple(int(round((float(v) + 1.5) * scale)) for v in parts)
                    w.pack_configure(**padding)
            except (tk.TclError, AttributeError, ValueError):
                continue
        win._layout_applied_scale = scale
        if panel == "popup" and win is self.r:
            self._draw_trend_arrow(self.verdict_frame)
        header = getattr(self, "ledger_header", None) if panel == "ledger" else self.header_art
        if header is not None and getattr(header, "scale", 1.0) != factor:
            header.scale = factor
            header.draw()

    # ---- movable, resizable panel windows ----
    def _win32_handle(self, win):
        import ctypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        u.GetAncestor.restype = ctypes.c_void_p
        hwnd = int(win.winfo_id())
        return u.GetAncestor(hwnd, 2) or hwnd

    def _win32_api(self):
        if getattr(self, "_cached_user32", None) is not None:
            return self._cached_user32
        import ctypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        H = ctypes.c_void_p
        u.GetForegroundWindow.restype = H
        u.GetAncestor.argtypes = [H, ctypes.c_uint]
        u.GetAncestor.restype = H
        u.SetForegroundWindow.argtypes = [H]
        u.SetForegroundWindow.restype = ctypes.c_int
        u.IsWindow.argtypes = [H]
        u.IsWindow.restype = ctypes.c_int
        self._cached_user32 = u
        return u

    def _own_panel_hwnds(self):
        result = []
        windows = [self.r, self._panel_window("ledger")]
        for idx, state in getattr(self, "_contexts", {}).items():
            if idx != self._active_context:
                windows.append(state.get("r"))
        for win in windows:
            if win is not None:
                try:
                    result.append(self._win32_handle(win))
                except Exception:
                    pass
        return result

    def _track_foreground_focus(self):
        if os.name != "nt":
            return
        try:
            u = self._win32_api()
            fg = u.GetForegroundWindow()
            if fg and fg not in self._own_panel_hwnds():
                self._previous_focus = fg
        except Exception:
            pass

    def _set_panel_noactivate(self, win, disabled=False, strip=False):
        if os.name != "nt":
            return
        try:
            import ctypes
            u = self._win32_api()
            hwnd = self._win32_handle(win)
            get = getattr(u, "GetWindowLongPtrW", None) or u.GetWindowLongW
            put = getattr(u, "SetWindowLongPtrW", None) or u.SetWindowLongW
            get.argtypes = [ctypes.c_void_p, ctypes.c_int]
            get.restype = ctypes.c_ssize_t
            put.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
            put.restype = ctypes.c_ssize_t
            style = get(hwnd, -20)
            new = (style & ~0x08000000) if disabled else (style | 0x08000000)
            if strip:
                # WS_EX_TOOLWINDOW; clear WS_EX_TRANSPARENT so the strip receives clicks.
                new = (new | 0x00000080) & ~0x00000020
            if new != style:
                put(hwnd, -20, new)
        except Exception:
            pass

    def _return_game_focus(self):
        """Return focus to the previous desktop window if an overlay panel took it."""
        if os.name != "nt":
            return
        try:
            u = self._win32_api()
            fg = u.GetForegroundWindow()
            own = self._own_panel_hwnds()
            if fg not in own:
                return
            if getattr(self, "_editing_panel", None) is not None:
                return
            target = getattr(self, "_previous_focus", None)
            if not target or not u.IsWindow(target):
                import ctypes
                u.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
                u.FindWindowW.restype = ctypes.c_void_p
                target = u.FindWindowW("POEWindowClass", None)
            if target and u.IsWindow(target):
                u.SetForegroundWindow(target)
        except Exception:
            pass

    def _schedule_focus_return(self):
        if os.name == "nt":
            try:
                self.r.after(30, self._return_game_focus)
            except tk.TclError:
                pass

    def _ensure_chrome(self, panel):
        win = self._panel_window(panel)
        if win is None:
            return None
        if not hasattr(self, "_chrome"):
            self._chrome = {}
        key = panel if panel in ("ledger", "guide", "exchange", "tracker", "strip") else "main"
        ch = self._chrome.get(key)
        if ch is not None:
            try:
                if ch["win"] is win and win.winfo_exists() and ch["bar"].winfo_exists():
                    self._update_chrome(panel)
                    return ch
            except tk.TclError:
                pass

        def current():
            return key if key in ("ledger", "guide", "exchange", "tracker", "strip") else self._current_panel()

        bg = "#15120e"
        bar = tk.Frame(win, bg=bg, bd=0, highlightthickness=0, cursor="fleur")
        bar._layout_skip = True
        title = tk.Label(bar, text="", fg="#9c8764", bg=bg, anchor="w",
                         font=(self.font_title, 9), padx=9, pady=2, bd=0, cursor="fleur")
        title._layout_skip = True
        title.pack(side="left", fill="x", expand=True)
        close = tk.Label(bar, text="×", fg="#a58a61", bg=bg, font=(self.font_body, 11),
                         padx=8, pady=0, bd=0, cursor="hand2")
        close._layout_skip = True
        close.pack(side="right")
        qbtn = tk.Label(bar, text="?", fg="#9c8764", bg=bg, font=(self.font_title, 9),
                        padx=6, pady=0, bd=0, cursor="hand2")
        qbtn._layout_skip = True
        qbtn.pack(side="right")
        qbtn.bind("<Button-1>", lambda _e: self.open_help_overlay())
        pin = tk.Label(bar, text="", fg=UI_GOLD, bg=bg, font=(self.font_body, 8),
                       padx=4, pady=0, bd=0)
        pin._layout_skip = True

        content = getattr(self, f"{key}_body", self.outer_border) if key in ("ledger", "guide", "exchange", "tracker", "strip") else self.outer_border
        if content.winfo_manager() == "pack":
            bar.pack(side="top", fill="x", before=content)
        else:
            bar.pack(side="top", fill="x")

        ch = {"win": win, "bar": bar, "title": title, "close": close, "pin": pin,
              "handles": {}, "panel": panel}
        self._chrome[key] = ch
        if key == "ledger":
            win._ledger_chrome = ch

        def drag_start(e):
            self.drag = None
            self._panel_drag_start(current(), e)
            return "break"

        def drag_move(e):
            self._panel_drag_move(current(), e)
            return "break"

        def drag_end(e):
            self._panel_drag_end(current(), e)
            return "break"

        for w in (bar, title, pin):
            w.bind("<ButtonPress-1>", drag_start)
            w.bind("<B1-Motion>", drag_move)
            w.bind("<ButtonRelease-1>", drag_end)

        def close_press(e):
            self._track_foreground_focus()
            return "break"

        def close_release(e):
            self._close_panel(current())
            return "break"

        close.bind("<ButtonPress-1>", close_press)
        close.bind("<ButtonRelease-1>", close_release)
        close.bind("<Enter>", lambda e: close.config(fg="#f0dfb8", bg="#39251d"))
        close.bind("<Leave>", lambda e: close.config(fg=UI_BRONZE, bg=bg))

        horizontal = ["size_we", "sb_h_double_arrow", "left_side"] if os.name == "nt" else ["sb_h_double_arrow", "left_side"]
        vertical = ["size_ns", "sb_v_double_arrow", "top_side"] if os.name == "nt" else ["sb_v_double_arrow", "top_side"]
        cursors = {
            "n": vertical, "s": vertical, "e": horizontal, "w": horizontal,
            "nw": ["size_nw_se", "top_left_corner", "crosshair"] if os.name == "nt" else ["top_left_corner", "crosshair"],
            "se": ["size_nw_se", "bottom_right_corner", "crosshair"] if os.name == "nt" else ["bottom_right_corner", "crosshair"],
            "ne": ["size_ne_sw", "top_right_corner", "crosshair"] if os.name == "nt" else ["top_right_corner", "crosshair"],
            "sw": ["size_ne_sw", "bottom_left_corner", "crosshair"] if os.name == "nt" else ["bottom_left_corner", "crosshair"],
        }
        b, c = 5, 12
        positions = {
            "n": dict(x=c, y=0, relwidth=1, width=-2*c, height=b),
            "s": dict(x=c, rely=1, y=-b, relwidth=1, width=-2*c, height=b),
            "w": dict(x=0, y=c, relheight=1, height=-2*c, width=b),
            "e": dict(relx=1, x=-b, y=c, relheight=1, height=-2*c, width=b),
            "nw": dict(x=0, y=0, width=c, height=c),
            "ne": dict(relx=1, x=-c, y=0, width=c, height=c),
            "sw": dict(x=0, rely=1, y=-c, width=c, height=c),
            "se": dict(relx=1, x=-c, rely=1, y=-c, width=c, height=c),
        }
        for edge, pos in positions.items():
            handle = tk.Frame(win, bg="#211a13", bd=0, highlightthickness=0)
            for cursor in cursors[edge]:
                try:
                    handle.configure(cursor=cursor)
                    break
                except tk.TclError:
                    continue
            handle.place(**pos)
            handle._layout_skip = True
            ch["handles"][edge] = handle

            def press(e, edge=edge):
                p = current()
                self._pin_panel(p)
                self._panel_resize_start(p, edge, e)
                return "break"

            handle.bind("<ButtonPress-1>", press)
            handle.bind("<B1-Motion>", lambda e: (self._panel_resize_move(current(), e), "break")[1])
            handle.bind("<ButtonRelease-1>", lambda e: (self._panel_drag_end(current(), e), "break")[1])
            handle.bind("<Enter>", lambda e, h=handle: h.config(bg="#6a5539"))
            handle.bind("<Leave>", lambda e, h=handle: h.config(bg="#211a13"))

        def clicked(e):
            try:
                if str(e.widget.winfo_toplevel()) != str(win):
                    return
            except Exception:
                return
            p = current()
            self._pin_panel(p)
            if isinstance(e.widget, (tk.Entry, tk.Text)):
                self._editing_panel = p
                self._set_panel_noactivate(win, disabled=True)
                try:
                    if os.name == "nt":
                        u = self._win32_api()
                        u.SetForegroundWindow(self._win32_handle(win))
                    e.widget.focus_set()
                except Exception:
                    pass
            else:
                self._editing_panel = None
                self._set_panel_noactivate(win)

        for button in ("<ButtonPress-1>", "<ButtonPress-2>", "<ButtonPress-3>"):
            win.bind(button, clicked, add="+")
        for button in ("<ButtonRelease-1>", "<ButtonRelease-2>", "<ButtonRelease-3>"):
            win.bind(button, lambda e: self._schedule_focus_return(), add="+")
        win.bind("<Enter>", lambda e: self._track_foreground_focus(), add="+")
        win.bind("<Map>", lambda e: self._set_panel_noactivate(win) if e.widget is win else None, add="+")
        self._set_panel_noactivate(win)
        self._update_chrome(panel)
        return ch

    def _is_pinned(self, panel=None):
        panel = panel or self._current_panel()
        return panel in getattr(self, "_pinned_panels", set())

    def _pin_panel(self, panel):
        if panel != "ledger" and (not self.visible or panel != self._current_panel()):
            return
        if panel == "ledger" and self._panel_window("ledger") is None:
            return
        self._track_foreground_focus()
        if not hasattr(self, "_pinned_panels"):
            self._pinned_panels = set()
        self._pinned_panels.add(panel)
        if panel != "ledger" and self.tmr:
            try:
                self.r.after_cancel(self.tmr)
            except tk.TclError:
                pass
            self.tmr = None
        self._update_chrome(panel)

    def _update_chrome(self, panel):
        key = panel if panel in ("ledger", "guide", "exchange", "tracker", "strip") else "main"
        ch = getattr(self, "_chrome", {}).get(key)
        if not ch:
            return
        names = {"popup": tr("Price popup"), "craft": tr("Crafting helper"), "ledger": tr("Shop Ledger"), "guide": tr("Skill Guide"), "exchange": tr("Currency Exchange"), "tracker": tr("Map Run Tracker"), "strip": tr("Hotkeys")}
        try:
            ch["panel"] = panel
            ch["title"].config(text=names[panel])
            font = language_font(self.font_body, self.r)
            title_font = language_font(self.font_title, self.r)
            if CURRENT_LANG != getattr(ch["title"], "_chrome_lang", None):
                ch["title"].config(font=(title_font, 9))
                ch["pin"].config(font=(font, 8))
                ch["title"]._chrome_lang = CURRENT_LANG
            if self._is_pinned(panel):
                ch["pin"].config(text=tr("Pinned"))
                if ch["pin"].winfo_manager() != "pack":
                    ch["pin"].pack(side="right", before=ch["close"])
            else:
                ch["pin"].pack_forget()
            for h in ch["handles"].values():
                h.lift()
        except tk.TclError:
            pass

    def _close_panel(self, panel):
        getattr(self, "_pinned_panels", set()).discard(panel)
        if getattr(self, "_editing_panel", None) == panel:
            self._editing_panel = None
        win = self._panel_window(panel)
        # Return focus before hiding so the foreground window can still be identified.
        self._return_game_focus()
        if panel == "ledger":
            if win is not None:
                win.destroy()
            self.ledger_win = None
            getattr(self, "_chrome", {}).pop("ledger", None)
        elif panel in ("guide", "exchange", "tracker", "strip"):
            if win is not None:
                win.destroy()
            setattr(self, f"{panel}_win", None)
            getattr(self, "_chrome", {}).pop(panel, None)
        elif panel == self._current_panel():
            self.hide()
        self._schedule_focus_return()

    def _auto_hide(self):
        self.tmr = None
        if not SETTINGS.get("hold_to_show", False) and not SETTINGS.get("tap_auto_hide", False):
            return
        if not self._is_pinned() and not getattr(self, "_panel_drag", None):
            self.hide()

    def _sync_grip(self, panel):
        """Keep the panel's title bar and resize handles in sync."""
        self._ensure_chrome(panel)

    def _sync_layout_controls(self, panel):
        sw = getattr(self, "settings_win", None)
        try:
            if sw is not None and sw.win is not None and sw.win.winfo_exists() and sw.tab == "Layout":
                control = getattr(sw, "layout_controls", {}).get(panel, {})
                if "position_var" in control:
                    control["position_var"].set(tr(dict(PANEL_POSITIONS)[panel_position(panel)]))
        except (tk.TclError, AttributeError):
            pass

    def _panel_drag_start(self, panel, e):
        win = self._panel_window(panel)
        if win is None:
            return
        self._cancel_panel_motion(win)
        self._track_foreground_focus()
        self._pin_panel(panel)
        self._panel_drag = {
            "panel": panel, "dx": e.x_root - win.winfo_x(),
            "dy": e.y_root - win.winfo_y(), "moved": False,
            "start": (e.x_root, e.y_root),
            "rect": (win.winfo_x(), win.winfo_y(), win.winfo_width(), win.winfo_height()),
        }
        if panel != "ledger" and self.tmr:
            self.r.after_cancel(self.tmr)
            self.tmr = None

    def _panel_drag_move(self, panel, e):
        d = getattr(self, "_panel_drag", None)
        win = self._panel_window(panel)
        if not d or d["panel"] != panel or win is None:
            return
        if not d["moved"]:
            sx, sy = d["start"]
            if abs(e.x_root - sx) < 3 and abs(e.y_root - sy) < 3:
                return
        monitors = list_monitors(self.r)
        w, h = win.winfo_width(), win.winfo_height()
        x, y = e.x_root - d["dx"], e.y_root - d["dy"]
        target = next((m for m in monitors if m[0] <= e.x_root < m[2] and m[1] <= e.y_root < m[3]), None)
        if target is None:
            target = monitor_for_rect(x, y, w, h, monitors)
        nw, nh = min(w, target[2] - target[0]), min(h, target[3] - target[1])
        x, y = clamp_panel(x, y, nw, nh, [target])
        d["moved"] = True
        d["xy"] = (x, y)
        if (nw, nh) != (w, h):
            d["size"] = (nw, nh)
            win.geometry(_geometry(x, y, nw, nh))
        else:
            win.geometry(_geometry(x, y))

    def _panel_resize_start(self, panel, edge, e):
        self._panel_drag_start(panel, e)
        d = getattr(self, "_panel_drag", None)
        if d:
            d["resize"] = edge
            d["monitor"] = monitor_for_rect(*d["rect"], list_monitors(self.r))

    def _panel_resize_move(self, panel, e):
        d = getattr(self, "_panel_drag", None)
        win = self._panel_window(panel)
        if not d or d["panel"] != panel or "resize" not in d or win is None:
            return
        x, y, w, h = d["rect"]
        left, top, right, bottom = x, y, x + w, y + h
        dx, dy = e.x_root - d["start"][0], e.y_root - d["start"][1]
        ml, mt, mr, mb = d["monitor"]
        minw, minh = PANEL_MIN_SIZE[panel]
        minw, minh = min(minw, mr - ml), min(minh, mb - mt)
        edge = d["resize"]
        if "w" in edge:
            left = max(ml, min(left + dx, right - minw))
        if "e" in edge:
            right = min(mr, max(right + dx, left + minw))
        if "n" in edge:
            top = max(mt, min(top + dy, bottom - minh))
        if "s" in edge:
            bottom = min(mb, max(bottom + dy, top + minh))
        nw, nh = int(right - left), int(bottom - top)
        d["moved"] = True
        d["xy"] = (int(left), int(top))
        d["size"] = (nw, nh)
        win.geometry(_geometry(left, top, nw, nh))
        self._reflow_panel(panel, nw)
        if panel != "ledger":
            self._fit_panel_viewport(nw, nh)

    def _panel_drag_end(self, panel, e):
        d = getattr(self, "_panel_drag", None)
        self._panel_drag = None
        if not d or d["panel"] != panel:
            self._schedule_focus_return()
            return
        if d.get("moved"):
            x, y = d["xy"]
            SETTINGS[panel + "_position"] = "custom"
            SETTINGS[panel + "_x"] = int(x)
            SETTINGS[panel + "_y"] = int(y)
            if "size" in d:
                SETTINGS[panel + "_width"], SETTINGS[panel + "_height"] = map(int, d["size"])
            save_settings()
            self._sync_layout_controls(panel)
        if panel != "ledger" and self.visible and not self.hover:
            self.schedule_hide()
        win = self._panel_window(panel)
        if win is not None:
            self._set_panel_noactivate(win)
        self._schedule_focus_return()

    def reset_panel_position(self, panel):
        """Restore one panel's default position and size."""
        for suffix in ("position", "x", "y", "width", "height", "scale"):
            key = panel + "_" + suffix
            SETTINGS[key] = SETTINGS_DEFAULTS[key]
        save_settings()
        self._refresh_panel_layout()

    def _reflow_panel(self, panel, width):
        win = self._panel_window(panel)
        if win is None:
            return
        scale = panel_scale(panel)
        base_width = int(round((840 if panel == "ledger" else BOX_W) * scale))
        ratio = width / float(840 if panel == "ledger" else BOX_W)
        ch = getattr(self, "_chrome", {}).get("ledger" if panel == "ledger" else "main", {})
        chrome_widgets = set()
        if ch:
            chrome_widgets.update([ch["bar"], ch["title"], ch["close"], ch["pin"]])
            chrome_widgets.update(ch["handles"].values())
        stack = [win]
        while stack:
            w = stack.pop()
            if w in chrome_widgets:
                continue
            try:
                stack.extend(c for c in w.winfo_children() if not isinstance(c, tk.Toplevel))
                if not isinstance(w, tk.Label):
                    continue
                if not hasattr(w, "_layout_wrap"):
                    w._layout_wrap = int(float(w.cget("wraplength") or 0))
                original = w._layout_wrap
                if original:
                    value = max(40, int(round(original * ratio)))
                elif width < base_width or (panel == "ledger" and w is self.ledger_total):
                    # Single-line footer and summary labels should wrap in narrower windows.
                    if w is self.fl or (panel == "ledger" and w is self.ledger_total):
                        value = max(40, width - 32)
                    else:
                        value = 0
                else:
                    value = 0
                if int(float(w.cget("wraplength") or 0)) != value:
                    w.configure(wraplength=value)
            except (tk.TclError, ValueError, AttributeError):
                continue

        # Preserve the original row layout at automatic sizes.
        available = max(80, width - 28)
        rows = []
        if panel == "ledger":
            for child in self.ledger_body.winfo_children():
                if isinstance(child, tk.Frame):
                    for inner in child.winfo_children():
                        if isinstance(inner, tk.Frame) and any(isinstance(c, tk.Button) for c in inner.winfo_children()):
                            rows.append(inner)
        else:
            rows.append(self.mod_legend.master)
            rows.append(self.note_controls)
            for prop in self.props.winfo_children():
                if isinstance(prop, tk.Frame):
                    rows.extend(c for c in prop.winfo_children() if isinstance(c, tk.Frame))
        for row in rows:
            if width < base_width:
                self._flow_row(row, available)
            else:
                self._flow_row(row, 100000)

    def _flow_row(self, container, available):
        """Wrap a horizontal row of controls or text into centred lines when needed."""
        try:
            children = []
            for c in container.winfo_children():
                manager = c.winfo_manager()
                flowed = getattr(c, "_flow_active", False)
                if manager == "pack":
                    c._flow_pack = dict(c.pack_info())
                    c._flow_active = False
                    children.append(c)
                elif manager == "place" and flowed:
                    children.append(c)
                elif flowed:
                    c._flow_active = False
            if not children:
                return

            def padding(c):
                info = c._flow_pack
                result = []
                for key in ("padx", "pady"):
                    value = info.get(key, 0)
                    parts = container.tk.splitlist(value) if isinstance(value, str) else (
                        value if isinstance(value, (tuple, list)) else (value,))
                    nums = [int(float(v)) for v in parts] or [0]
                    result.append(nums[0] * 2 if len(nums) == 1 else sum(nums))
                return result

            widths = [c.winfo_reqwidth() + padding(c)[0] for c in children]
            if sum(widths) <= available:
                if any(getattr(c, "_flow_active", False) for c in children):
                    for c in children:
                        if getattr(c, "_flow_active", False):
                            c.place_forget()
                            info = dict(c._flow_pack)
                            info.pop("in", None)
                            c.pack(**info)
                            c._flow_active = False
                    size = getattr(container, "_flow_original_size", None)
                    if size:
                        container.configure(width=size[0], height=size[1])
                return

            if not getattr(container, "_flow_original_size", None):
                container._flow_original_size = (container.cget("width"), container.cget("height"))
            rows, row, used = [], [], 0
            for c, width in zip(children, widths):
                if row and used + width > available:
                    rows.append(row)
                    row, used = [], 0
                row.append(c)
                used += width
            if row:
                rows.append(row)

            # Remove insignificant spacing created by rich text when wrapping.
            clean = []
            for row in rows:
                while row and isinstance(row[0], tk.Label) and not str(row[0].cget("text")).strip():
                    row[0].place(x=0, y=0, width=0, height=0)
                    row[0]._flow_active = True
                    row = row[1:]
                if row:
                    clean.append(row)
            rows = clean
            total = max((sum(c.winfo_reqwidth() + padding(c)[0] for c in row) for row in rows), default=1)
            total = min(available, total)
            y = 0
            for row in rows:
                rw = sum(c.winfo_reqwidth() + padding(c)[0] for c in row)
                rh = max(c.winfo_reqheight() + padding(c)[1] for c in row)
                x = max(0, (total - rw) // 2)
                for c in row:
                    px, py = padding(c)
                    cw = min(c.winfo_reqwidth(), available)
                    c.pack_forget()
                    c.place(x=x + px // 2, y=y + py // 2, width=cw, height=c.winfo_reqheight())
                    c._flow_active = True
                    x += cw + px
                y += rh
            container.configure(width=max(1, total), height=max(1, y))
        except (tk.TclError, ValueError, KeyError):
            return

    def _fit_panel_viewport(self, width, height=None):
        pc = getattr(self, "panel_canvas", None)
        if pc is None:
            return self.r.winfo_reqheight()
        pc.itemconfigure(self.panel_content_window, width=width)
        if self.craft_mode:
            self.craft_canvas.itemconfigure(self.craft_scroll_window, width=width)
            self.r.update_idletasks()
            content = max(1, self.craft_frame.winfo_reqheight())
            self.craft_canvas.configure(width=width, height=content)
            self.craft_canvas.configure(scrollregion=(0, 0, width, content))
            self.craft_canvas.yview_moveto(0)
            self._craft_scrollable = False
        self.r.update_idletasks()
        content = max(1, self.panel_content.winfo_reqheight())
        ch = getattr(self, "_chrome", {}).get("main")
        bar_h = ch["bar"].winfo_reqheight() if ch else 0
        viewport = max(1, height - bar_h) if height is not None else content
        if int(float(pc.cget("width"))) != width:
            pc.configure(width=width)
        requested = min(content, viewport) if height is not None else content
        if int(float(pc.cget("height"))) != requested:
            pc.configure(height=requested)
        pc.itemconfigure(self.panel_content_window, height=max(content, viewport))
        pc.configure(scrollregion=(0, 0, width, max(content, viewport)))
        self._panel_scrollable = content > viewport
        if not self._panel_scrollable:
            pc.yview_moveto(0)
        self.r.update_idletasks()
        return self.r.winfo_reqheight()

    def _cursor_position(self):
        try:
            x, y = self.r.winfo_pointerxy()
            return int(x), int(y)
        except Exception:
            return getattr(self, "_last_place", (200, 200))

    def _craft_wheel(self, e):
        if not getattr(self, "_panel_scrollable", False):
            return
        try:
            if e.widget.winfo_toplevel() is not self.r:
                return
        except Exception:
            return
        num = getattr(e, "num", None)
        if num == 4:
            step = -1
        elif num == 5:
            step = 1
        else:
            step = -1 if getattr(e, "delta", 0) > 0 else 1
        self.panel_canvas.yview_scroll(step * 2, "units")
        return "break"

    def _position_ledger(self):
        w = self._panel_window("ledger")
        if w is None:
            return
        self._sync_grip("ledger")
        self._scale_widgets(w, "ledger")
        x, y = getattr(self, "_last_place", None) or self._cursor_position()
        monitor = game_monitor(self.r, x, y)
        mode = panel_position("ledger")
        scale = panel_scale("ledger")
        manual = panel_custom_size("ledger")
        width, height = manual or (int(round(840 * scale)), int(round(460 * scale)))
        if mode == "custom":
            saved = custom_panel_position("ledger")
            if saved is not None:
                monitor = monitor_for_rect(saved[0], saved[1], width, height, list_monitors(self.r))
        margin = 0 if mode == "custom" else PANEL_MARGIN
        width = min(width, max(1, monitor[2] - monitor[0] - 2 * margin))
        height = min(height, max(1, monitor[3] - monitor[1] - 2 * margin))
        px, py = resolve_panel_position("ledger", self.r, x, y, width, height)
        w.geometry(_geometry(px, py, width, height))
        self._reflow_panel("ledger", width)

    def _refresh_panel_layout(self):
        def refresh():
            if self.visible:
                x, y = getattr(self, "_last_place", None) or self._cursor_position()
                self.place(x, y)
                if getattr(self, "_layout_editing", False) and self.tmr:
                    self.r.after_cancel(self.tmr)
                    self.tmr = None
        self._each_overlay_context(refresh)
        self._position_ledger()

    def show_panel_for_positioning(self, panel):
        """Open a panel so the user can drag it after choosing Custom."""
        if panel == "ledger":
            self.open_ledger()
            self._position_ledger()
            return True
        last = getattr(self, "_last_panels", {})
        x, y = getattr(self, "_last_place", None) or self._cursor_position()
        if panel in last:
            data = last[panel]
        elif self._current_panel() in last:
            data = last[self._current_panel()]
        else:
            return False
        if panel == "craft":
            raw = data[2] if len(data) > 2 else getattr(self, "last_raw", "") or ""
            self.show_craft(x, y, data[0], data[1], raw)
        else:
            self.show(x, y, data[0], data[1])
        self._layout_editing = True
        if self.tmr:
            self.r.after_cancel(self.tmr)
            self.tmr = None
        sw = getattr(self, "settings_win", None)
        if sw is not None and sw.win is not None and sw.win.winfo_exists():
            try:
                sw.win.lift()
            except tk.TclError:
                pass
        return True

    def _check_monitor_changes(self):
        """Reposition visible panels if the monitor layout changes."""
        now = time.monotonic()
        if now - getattr(self, "_monitor_checked", 0.0) < 2.0:
            return
        self._monitor_checked = now
        any_visible = self.visible or any(
            state.get("visible", False)
            for idx, state in getattr(self, "_contexts", {}).items()
            if idx != self._active_context)
        if not any_visible and self._panel_window("ledger") is None:
            return
        monitors = tuple(list_monitors(self.r))
        previous = getattr(self, "_previous_monitors", None)
        self._previous_monitors = monitors
        if previous is not None and previous != monitors and not getattr(self, "_panel_drag", None):
            self._refresh_panel_layout()

    def _keep_custom_panel(self):
        """Pinned panels ignore hotkey release."""
        return self._is_pinned()

    def _bind_craft_dragging(self):
        """Allow the crafting panel to be moved by dragging its background or text."""
        stack = [self.craft_host]
        while stack:
            w = stack.pop()
            stack.extend(w.winfo_children())
            if getattr(w, "_craft_drag_bound", False):
                continue
            if not isinstance(w, (tk.Frame, tk.Label, tk.Canvas)):
                continue
            w._craft_drag_bound = True

            def start(e):
                if self._current_panel() == "craft":
                    self.drag_start(e)

            def move(e):
                if self._current_panel() == "craft":
                    self.drag_move(e)

            def end(e):
                if self._current_panel() == "craft" and getattr(self, "_panel_drag", None):
                    self._panel_drag_end("craft", e)

            w.bind("<ButtonPress-1>", start, add="+")
            w.bind("<B1-Motion>", move, add="+")
            w.bind("<ButtonRelease-1>", end, add="+")

    def _release_panel(self):
        """Hide a held panel unless the user has pinned it."""
        if not SETTINGS.get("hold_to_show", False):
            return
        if getattr(self, "_contexts", None):
            self._select_panel_context(getattr(self, "_hotkey_panel", self._current_panel()))
        if not self._is_pinned():
            self.hide()

    def _main_root(self):
        return getattr(self, "_base_root", self.r)

    def _capture_context(self):
        missing = object()
        state = {}
        for key in _OVERLAY_CONTEXT_FIELDS:
            if key in self.__dict__:
                state[key] = self.__dict__[key]
        state["_main_chrome"] = getattr(self, "_chrome", {}).get("main")
        return state

    def _context_for_window(self, win):
        for idx, state in getattr(self, "_contexts", {}).items():
            w = self.r if idx == self._active_context else state.get("r")
            if w is win:
                return idx
        return None

    def _activate_context(self, idx):
        contexts = getattr(self, "_contexts", None)
        if not contexts or idx == self._active_context:
            return
        contexts[self._active_context] = self._capture_context()
        state = contexts[idx]
        ledger = getattr(self, "_chrome", {}).get("ledger")
        for key in _OVERLAY_CONTEXT_FIELDS:
            if key in state:
                self.__dict__[key] = state[key]
            else:
                self.__dict__.pop(key, None)
        self._chrome = {}
        if state.get("_main_chrome"):
            self._chrome["main"] = state["_main_chrome"]
        if ledger:
            self._chrome["ledger"] = ledger
        self._active_context = idx

    def _context_panel(self, idx):
        return self._context_roles[idx]

    def _select_panel_context(self, panel):
        if not getattr(self, "_contexts", None):
            return False
        for idx, role in self._context_roles.items():
            if role == panel:
                self._activate_context(idx)
                return True
        return False

    def _prepare_panel_window(self, panel):
        if not getattr(self, "_contexts", None):
            if self.visible and self._current_panel() != panel:
                self._base_root = self.r
                self._active_context = 0
                self._contexts = {0: self._capture_context()}
                self._context_roles = {0: self._current_panel(), 1: panel}
                secondary = tk.Toplevel(self._main_root())
                secondary.withdraw()
                secondary.overrideredirect(True)
                secondary.attributes("-topmost", True)
                secondary.configure(bg=UI_BG)
                self._base_root._overlay_owner = self
                secondary._overlay_owner = self
                secondary._overlay_context = True
                for key in _OVERLAY_CONTEXT_FIELDS:
                    self.__dict__.pop(key, None)
                self.r = secondary
                self.visible = False
                self.tmr = None
                self.hover = False
                self.drag = None
                self._chrome = {}
                ledger_chrome = getattr(self.ledger_win, "_ledger_chrome", None)
                if self.ledger_win is not None and ledger_chrome is not None:
                    self._chrome["ledger"] = ledger_chrome
                self._build_panel_ui()
                self._active_context = 1
                self._contexts[1] = self._capture_context()
                _install_overlay_event_routing()
            self._hotkey_panel = panel
            return

        for idx in list(self._contexts):
            if self._context_roles[idx] != panel:
                self._activate_context(idx)
        self._select_panel_context(panel)
        self._hotkey_panel = panel

    def _each_overlay_context(self, callback):
        if not getattr(self, "_contexts", None):
            callback()
            return
        previous = self._active_context
        try:
            for idx in list(self._contexts):
                self._activate_context(idx)
                callback()
        finally:
            self._activate_context(previous)

    def _panel_after(self, ms, callback):
        contexts = getattr(self, "_contexts", None)
        if not contexts:
            # Routing can begin later, while this timer is still pending.
            idx = 0
        else:
            idx = self._active_context

        def run():
            if getattr(self, "_contexts", None):
                previous = self._active_context
                self._activate_context(idx)
                try:
                    callback()
                finally:
                    self._activate_context(previous)
            else:
                callback()
        return self.r.after(ms, run)

    def run(self):
        print("Wraeclast Companion ready!")
        print("  F5 = price + copy note | F11 = price only | F3 = crafting helper | F7 = live trade check")
        print("  F6 = shop ledger | F10 = refresh prices | F9 = undercut on/off | Esc = hide")
        self.bind_hotkeys()
        keyboard.on_release(self._key_released)
        self.r.mainloop()



def _content_update_wrapper(fn):
    def wrapped(self, *args, **kwargs):
        panel = "craft" if fn.__name__ == "show_craft" else "popup"
        self._prepare_panel_window(panel)
        win = self.r
        updating = bool(self.visible and self._current_panel() == panel)
        self._updating_window = win if updating else None
        try:
            return fn(self, *args, **kwargs)
        finally:
            self._updating_window = None
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


App.show = _content_update_wrapper(App.show)
App.show_craft = _content_update_wrapper(App.show_craft)


def _serialize_capture(fn):
    def wrapped(self, *args, **kwargs):
        lock = getattr(self, "_capture_lock", None)
        if lock is None:
            with self._hotkey_lock():
                lock = getattr(self, "_capture_lock", None)
                if lock is None:
                    lock = self._capture_lock = threading.RLock()
        with lock:
            return fn(self, *args, **kwargs)
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


App.trig = _serialize_capture(App.trig)
App.trig_craft = _serialize_capture(App.trig_craft)


# ================================== MAIN ====================================
if __name__ == "__main__":
    App().run()
