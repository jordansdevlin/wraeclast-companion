<h1 align="center">
  <img src="docs/assets/banner.jpg" alt="Wraeclast Companion — free Path of Exile 2 companion overlay, with a burning diamond emblem" width="100%">
</h1>

<p align="center">
  <a href="../../releases"><img src="https://img.shields.io/github/v/release/jordansdevlin/wraeclast-companion.svg?style=flat&amp;label=release&amp;labelColor=110e0c&amp;color=8F4D20&amp;include_prereleases" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/jordansdevlin/wraeclast-companion.svg?style=flat&amp;label=licence&amp;labelColor=110e0c&amp;color=6B5536" alt="MIT licence"></a>
  <a href="../../releases"><img src="https://img.shields.io/github/downloads/jordansdevlin/wraeclast-companion/total.svg?style=flat&amp;label=downloads&amp;labelColor=110e0c&amp;color=8F4D20" alt="Downloads"></a>
  <a href="../../actions/workflows/release-build.yml"><img src="https://img.shields.io/github/actions/workflow/status/jordansdevlin/wraeclast-companion/release-build.yml.svg?style=flat&amp;label=build&amp;labelColor=110e0c&amp;color=4D4A35" alt="CI build status"></a>
  <a href="#quick-start"><img src="https://img.shields.io/static/v1?style=flat&amp;label=platform&amp;message=Windows&amp;labelColor=110e0c&amp;color=6B5536" alt="Platform: Windows"></a>
</p>

<p align="center">
  <a href="../../releases"><img src="docs/assets/download.png" alt="Download Wraeclast Companion for Windows — free public beta, latest release" width="440"></a>
</p>

Wraeclast Companion started as one person's idea: an overlay so my missus, a complete newcomer to Path of Exile 2, could get some guidance while playing. It then massively expanded into a set of tools for prices, crafting, skills, and waystones, still meant to be easy to use. Built with Grok Bot.

An offline-first, Terms-of-Use-safe **Path of Exile 2** companion overlay for players who want fast price checks, plain-English crafting advice, a built-in Skill & Gem Guide, Waystone Danger Check, and full support for **38 languages** — in a single double-click Windows download.

Translations were made for Wraeclast Companion with Grok Bot, and more languages are coming soon.

> **Disclaimer:** This product isn't affiliated with or endorsed by Grinding Gear Games in any way.  
> **Built with Grok Bot.**

> [!WARNING]
> **Known bugs (31 Dec 2026):** there are a couple of bugs we know about. The menu dropdown can spawn multiple pages, and the whole Skills section (Skill Guide and gem selector) isn't working at the moment and is being rebuilt. We've taken note and both will be fixed in a future update. Thanks for your patience!

<p align="center"><strong>Contents</strong></p>

<p align="center">
<a href="#quick-start">Quick Start</a> · <a href="#features">Features</a> · <a href="#screenshots">Screenshots</a> · <a href="#hotkeys">Hotkeys</a> · <a href="#safety">Safety</a> · <a href="#faq">FAQ</a> · <a href="#feedback">Feedback</a> · <a href="#translate">Translations</a> · <a href="#licence">Licence</a>
</p>

<p align="center"><img src="docs/assets/divider.png" alt="" width="100%"></p>

<a id="quick-start"></a><a id="quick-start-3-steps--no-python-needed"></a>

<h2 align="center"><img src="docs/assets/heading-quick-start.png" alt="Quick Start (3 Steps — No Python Needed)" width="100%"></h2>

1. **Download** [Wraeclast-Companion.exe](https://github.com/jordansdevlin/wraeclast-companion/releases/download/v0.9.0-beta/Wraeclast-Companion.exe) from the [Releases](../../releases) page.
2. **Double-click** `Wraeclast-Companion.exe` (put it anywhere you like — Desktop, Downloads, or its own folder).
   - **Windows SmartScreen notice:** Because this is a free, unsigned community release, Windows Defender SmartScreen may show *"Windows protected your PC"*. Click **More info** → **Run anyway**. You can also verify the file's SHA-256 checksum published on the Releases page, or inspect/build from the open source code in this repository.
3. **Play Path of Exile 2 in Windowed Fullscreen (or Windowed) mode**, hover over any item, and press **F5** to price-check it — or turn on the **Hotkey Strip** (**Ctrl+F9**) to click any tool with your mouse!

> **Where are my settings saved?**  
> Your settings, shop ledger, and price cache are stored locally in `%APPDATA%\WraeclastCompanion` (so your Downloads/Desktop folder stays clean). If you used the earlier PoE 2 Shop Overlay, the first launch copies settings and the shop ledger from `%APPDATA%\PoE2ShopOverlay`, or from beside the `.exe` if those files are there, into `%APPDATA%\WraeclastCompanion` when the new folder does not already have them.

<p align="center"><img src="docs/assets/divider.png" alt="" width="100%"></p>

<a id="features"></a><a id="what-it-does"></a>

<h2 align="center"><img src="docs/assets/heading-features.png" alt="What It Does" width="100%"></h2>

- <img src="docs/assets/icon-price.png" alt="" width="24" height="24" align="absmiddle"> **Instant Price Check & 7-Day Trend Arrows (`F5` / `F11`)** — Hover any currency, unique, rare, jewel, tablet, or waystone to see its estimated value, a colour-coded 7-day trend arrow (**▲ rising / ▼ falling / → steady**), and a one-click shop note (`~price ...`).
- <img src="docs/assets/icon-helper.png" alt="" width="24" height="24" align="absmiddle"> **Smart Context Helper (`F3`)**:
  - **Skill / Support / Spirit / Uncut Gems:** Blunt verdict, role, best 3 support gems for your stage, combo partners, verified matching passives, switching cost, and one-click *Save to My Build*.
  - **Waystones:** Colour-coded **Waystone Danger Check** (`RUN`, `RUN CAREFULLY`, `SKIP`, `SELL`) tailored to your build.
  - **Equipment:** Plain-English crafting helper, **Gear Upgrade Check** against your saved equipped item, and **Translated Item View** when playing in another language.
- <img src="docs/assets/icon-strip.png" alt="" width="24" height="24" align="absmiddle"> **Clickable Always-On Hotkey Strip (`Ctrl+F9`)** — A compact, movable, resizable mini-bar that never steals game focus. Click any button to open or close its panel. Clicking **Price**, **Craft**, or **Trade** reads the item already on your clipboard and never sends keystrokes to the game.
- <img src="docs/assets/icon-guide.png" alt="" width="24" height="24" align="absmiddle"> **Skill Guide & "Why Am I Stuck?" (`F2` / `Ctrl+F2`)** — Searchable Gem list, Uncut Gem Picker, build-aware comparisons, levelling roadmaps, verified passives, and a boss/mapping diagnostic checklist.
- <img src="docs/assets/icon-exchange.png" alt="" width="24" height="24" align="absmiddle"> **Currency Exchange (`Ctrl+E`)** — Live cached rates, quick converter, and *"Is this trade fair?"* calculator.
- <img src="docs/assets/icon-ledger.png" alt="" width="24" height="24" align="absmiddle"> **Shop Ledger & Profit Summary (`F6`)** — Track listed and sold items with today / 7-day / all-time Exalted totals.
- <img src="docs/assets/icon-map.png" alt="" width="24" height="24" align="absmiddle"> **Map Run Tracker (`Ctrl+F7`)** — Optional, **off-by-default**, strictly read-only `Client.txt` zone timer and manual loot notes.
- <img src="docs/assets/icon-language.png" alt="" width="24" height="24" align="absmiddle"> **38 Languages + RTL Support** — Switch language right at the top of **Settings > Look** (`F4`), including Arabic, Hebrew, and Persian (with proper RTL layout & shaping), CJK, Thai, Indic, Cyrillic, and European scripts.

<p align="center"><img src="docs/assets/divider.png" alt="" width="100%"></p>

<a id="screenshots"></a>

<h2 align="center"><img src="docs/assets/heading-screenshots.png" alt="Screenshots" width="100%"></h2>

### Clickable Hotkey Strip (Horizontal, Arabic RTL, and Vertical)
![Clickable Hotkey Strip](assets/screenshots/hotkey_strip_clickable.png)

### Price Check with Trend Arrows & Waystone Danger Check
| Price Check & 7-Day Trend | Waystone Danger Check |
| --- | --- |
| ![Price Trend Rising](assets/screenshots/price_trend_rising.png) | ![Waystone Check](assets/screenshots/waystone_check.png) |

### Skill & Gem Guide & Currency Exchange
| Gem Tooltip (F3) | Skill Guide Panel (F2) | Currency Exchange (Ctrl+E) |
| --- | --- | --- |
| ![Gem Tooltip](assets/screenshots/gem_skill.png) | ![Skill Guide](assets/screenshots/guide_gems.png) | ![Currency Exchange](assets/screenshots/currency_exchange.png) |

### 38 Languages & Translated Item View
![Translated Item View](assets/screenshots/rare_translated_3langs.png)

| Language Selector (Settings > Look) | Live Hotkey Help (Ctrl+H) |
| --- | --- |
| ![Settings Language](assets/screenshots/settings_look_lang.png) | ![Hotkey Help](assets/screenshots/help_overlay.png) |

<p align="center"><img src="docs/assets/divider.png" alt="" width="100%"></p>

<a id="hotkeys"></a><a id="default-hotkeys"></a>

<h2 align="center"><img src="docs/assets/heading-hotkeys.png" alt="Default Hotkeys" width="100%"></h2>

Every hotkey can be remapped in **Settings (`F4`) → Hotkeys** (reserved keys `F1`, `F8`, `F12` are protected).

| Key | Action |
| --- | --- |
| `F5` | Price hovered item + copy shop note |
| `F11` | Price hovered item (do not change clipboard) |
| `F3` | Smart Helper (Gem Guide / Waystone Check / Crafting & Upgrade Check) |
| `F7` | Live check on the official PoE 2 trade site |
| `F2` | Open Skill Guide panel |
| `Ctrl+F2` | Open "Why Am I Stuck?" diagnostic |
| `Ctrl+E` | Currency Exchange & trade fairness check |
| `F6` | Shop Ledger & profit summary |
| `Ctrl+F7` | Map Run Tracker (opt-in read-only `Client.txt`) |
| `Ctrl+F9` | Toggle always-on clickable Hotkey Strip |
| `Ctrl+H` | Live Hotkey Help overlay |
| `F4` | Settings (Language, Layout, My Build, Tools, Hotkeys, Pricing, Tiers, About) |
| `F10` | Refresh daily price snapshot |
| `F9` | Toggle undercut mode on/off |
| `Esc` | Hide overlay |

<p align="center"><img src="docs/assets/divider.png" alt="" width="100%"></p>

<a id="safety"></a><a id="safe--transparent-by-design"></a>

<h2 align="center"><img src="docs/assets/heading-safety.png" alt="Safe & Transparent by Design" width="100%"></h2>

Read **[TRANSPARENCY.md](TRANSPARENCY.md)** for the full technical breakdown (including every network endpoint, file path, and rule). In short:

- **One action per manual keypress or click.** Never sends automated inputs, macros, chat messages, or invites.
- **Clipboard is read only when you press a hotkey or click a strip button** (and strip clicks never send `Ctrl+C` to the game).
- **Zero game memory reading, zero game file modification, zero Grinding Gear Games art.**
- **`Client.txt` log reading is OFF by default** and strictly read-only if you enable it.

<p align="center"><img src="docs/assets/divider.png" alt="" width="100%"></p>

<a id="source"></a><a id="running-from-source-optional"></a>

<h2 align="center"><img src="docs/assets/heading-source.png" alt="Running from Source (Optional)" width="100%"></h2>

If you prefer to run the Python script directly (Python 3.11–3.15 on Windows):

```bat
pip install -r requirements.txt
python poe2_overlay.py
```

To build `Wraeclast-Companion.exe` yourself, run `build\build_exe.bat`.

<p align="center"><img src="docs/assets/divider.png" alt="" width="100%"></p>

<a id="loot-filter"></a><a id="optional-four-value-tiers-loot-filter-add-on"></a>

<h2 align="center"><img src="docs/assets/heading-loot-filter.png" alt="Optional: Four Value Tiers Loot-Filter Add-On" width="100%"></h2>

Looking for colour-coded ground drops that match the overlay's value tiers? Check out **[filter-addon/README.md](filter-addon/README.md)** for `value-tiers-addon.filter` (designed to paste at the top of NeverSink's PoE 2 filter).

<p align="center"><img src="docs/assets/divider.png" alt="" width="100%"></p>

<a id="faq"></a><a id="faq--troubleshooting"></a>

<h2 align="center"><img src="docs/assets/heading-faq.png" alt="FAQ & Troubleshooting" width="100%"></h2>

- **The overlay doesn't show over Path of Exile 2.**  
  Set PoE 2 to **Windowed Fullscreen** (or **Windowed**). Exclusive Fullscreen blocks desktop overlays on Windows.
- **Pressing F5 / F3 does nothing.**  
  Make sure your cursor is hovering over an item in-game so `Ctrl+C` copies its text. If PoE 2 is running as Administrator, Windows blocks non-admin apps from seeing global hotkeys — either run PoE 2 without Administrator or run the overlay with the same privilege level.
- **Windows SmartScreen popped up.**  
  Unsigned independent `.exe` files trigger SmartScreen until they build reputation. Click **More info → Run anyway**, or build the `.exe` yourself with `build\build_exe.bat`.
- **The font looks different from the in-game font.**  
  We do not redistribute the Fontin font (its licence forbids redistribution). If Fontin is already installed on your PC, the overlay uses it automatically; otherwise it falls back cleanly to system fonts (and script-specific Windows fonts for non-Latin languages). If you want Fontin, you can download it directly from [exljbris.com/fontin.html](https://www.exljbris.com/fontin.html).
- **How do I uninstall?**  
  Delete `Wraeclast-Companion.exe` and (optionally) delete the `%APPDATA%\WraeclastCompanion` folder. No registry entries or background services are installed.

<p align="center"><img src="docs/assets/divider.png" alt="" width="100%"></p>

<a id="feedback"></a><a id="feedback--bug-reports"></a>

<h2 align="center"><img src="docs/assets/heading-feedback.png" alt="Feedback & bug reports" width="100%"></h2>

You can tell us about a bug, an idea, a translation, or a price that looks wrong.

1. Open **Settings → About** or the **?** help window and click **Send feedback**. Your browser opens the GitHub page where you choose the kind of report.
2. Pick **Bug report**, **Feedback & ideas**, **Translation fix**, or **Price looks wrong**.
3. Choose the **Area** (which part of the tool), check the version and language, and describe what happened.

Posting on GitHub needs a **free GitHub account**. If you do not have one, you can create it at [github.com/signup](https://github.com/signup).

A feedback form that does **not** need an account is planned, but it is not available yet.

You can also use [Discussions](https://github.com/jordansdevlin/wraeclast-companion/discussions) for general chat.

<p align="center"><img src="docs/assets/divider.png" alt="" width="100%"></p>

<a id="translate"></a><a id="help-translate-38-languages"></a>

<h2 align="center"><img src="docs/assets/heading-translate.png" alt="Help Translate (38 Languages)" width="100%"></h2>

All UI strings live in `lang/<code>.json` and item mod translations live in `lang/items/<code>.json`. Translations were made for Wraeclast Companion with Grok Bot, more languages are coming soon, and community fixes are welcome.  
Spot an awkward phrase or gaming term in your language? Open a **[Translation Fix issue](../../issues/new?template=translation_fix.yml)** or submit a pull request — see **[CONTRIBUTING.md](CONTRIBUTING.md)** for guidelines.

<p align="center"><img src="docs/assets/divider.png" alt="" width="100%"></p>

<a id="credits"></a>

<h2 align="center"><img src="docs/assets/heading-credits.png" alt="Credits" width="100%"></h2>

- **Built with Grok Bot.**
- Passive tree notables verified against Grinding Gear Games' official [poe2-skilltree-export](https://github.com/grindinggear/poe2-skilltree-export).
- Gem metadata cross-checked with [poe2db.tw](https://poe2db.tw/) (CC BY-NC-SA 3.0; original curated summaries).
- Economy price snapshots from [poe2scout](https://poe2scout.com/) and [poe.ninja](https://poe.ninja/) (public economy endpoints only).
- Loot-filter value tier concepts inspired by [NeverSink's PoE 2 Filter](https://github.com/NeverSinkDev/NeverSink-Filter-for-PoE2) (MIT).
- Full third-party licences: **[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)** | Legal notice: **[DISCLAIMER.md](DISCLAIMER.md)**.

<p align="center"><img src="docs/assets/divider.png" alt="" width="100%"></p>

<a id="licence"></a>

<h2 align="center"><img src="docs/assets/heading-licence.png" alt="Licence" width="100%"></h2>

The source code is released under the [MIT Licence](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for third-party licences and [DISCLAIMER.md](DISCLAIMER.md) for the legal notice.

<p align="center"><img src="docs/assets/footer.jpg" alt="Wraeclast Companion — Built with Grok Bot — MIT Licence" width="100%"></p>
