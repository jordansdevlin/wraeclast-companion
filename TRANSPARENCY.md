# Transparency & Technical Architecture ("How It Works")

This document explains — in plain, verifiable detail — everything **Wraeclast Companion** reads, writes, and sends over the network. It is written so both players and Grinding Gear Games can verify compliance with the [Path of Exile Terms of Use](https://www.pathofexile.com/legal/terms-of-use-and-privacy-policy) and [Developer Documentation](https://www.pathofexile.com/developer/docs) without guessing.

---

## 1. Compliance Summary (What It Does & Never Does)

### What It Does
- Runs as a standalone desktop window completely separate from the Path of Exile 2 process.
- Performs **at most one action per manual keypress or mouse click**, with physical-key autorepeat debouncing.
- Reads the Windows clipboard **only** immediately after you manually press an item hotkey (`F5`, `F11`, `F3`, `F7`) or click an item button on the Hotkey Strip.
  - **Keyboard hotkey path (`F5`, `F11`, `F3`, `F7`):** sends a single `Ctrl+C` (or `Ctrl+Alt+C` for `F3`) to copy the hovered item's tooltip text, parses it locally, and restores your previous clipboard (unless `F5` was pressed, in which case the formatted `~price` shop note is placed on the clipboard as requested).
  - **Clickable Hotkey Strip path:** reads **only** the item text already on your clipboard and **never sends any keystroke** to the game.
- Optionally tails Path of Exile 2's `Client.txt` log file **only if you explicitly turn it on** in Settings → Tools (default: **OFF**), strictly in read-only mode, to time map runs and show local whisper alerts.

### What It NEVER Does
- **Never reads or writes game memory** (no `ReadProcessMemory`, no DLL injection, no hooks into `PathOfExile.exe`).
- **Never modifies, extracts, or touches game client files** (no GGPK reading, no asset extraction).
- **Never automates gameplay or chat** (no flask macros, no auto-clickers, no auto-reply, no auto-invite, no stash-search typing into the game).
- **Never runs timers or screen-readers that trigger game inputs** (no OCR, no pixel reading, no automated reactions to `Client.txt`).
- **Never sends telemetry, analytics, or crash reports** to any author server.
- **Never bundles Grinding Gear Games artwork, audio, or official game localisation strings.**

---

## 2. Network Calls (Complete Endpoint List)

All network calls are plain HTTPS requests made via Python's `requests` library with an identifiable User-Agent header:  
`User-Agent: WraeclastCompanion/0.9.0-beta (desktop price & skill guide overlay)`

| Service | Endpoints Called | Trigger & Frequency | Data Sent |
| --- | --- | --- | --- |
| **poe2scout** | `GET https://api.poe2scout.com/poe2/Leagues`<br>`GET https://api.poe2scout.com/poe2/Leagues/{league}/Items/Categories`<br>`GET https://api.poe2scout.com/poe2/Leagues/{league}/{kind}/ByCategory?category=...` | Startup (only if local cache is missing or older than `price_refresh_hours`, default **24 h**) or manual `F10` refresh. | None (public read-only economy data). |
| **poe.ninja** (economy only) | `GET https://poe.ninja/poe2/api/economy/leagues`<br>`GET https://poe.ninja/poe2/api/economy/exchange/current/overview?league=...&type=...`<br>`GET https://poe.ninja/poe2/api/economy/stash/current/item/overview?league=...&type=...` | Same 24 h cache / manual `F10` refresh (fills any gaps not covered by poe2scout). **Never calls poe.ninja's private builds/profiles API.** | None (public read-only economy data). |
| **Official PoE 2 Trade API** | `GET https://www.pathofexile.com/api/trade2/data/stats` (cached locally)<br>`POST https://www.pathofexile.com/api/trade2/search/poe2/{league}`<br>`GET https://www.pathofexile.com/api/trade2/fetch/{ids}?query={id}` | **Only** when you manually press `F7` (or click **Trade** on the Hotkey Strip). Rate-limited locally by `RateLimiter` respecting GGG's `X-Rate-Limit-*` headers. | Item stat query JSON (+ optional `POESESSID` cookie **only** if the user manually entered it in Settings; empty by default). |


**Send feedback.** The **Send feedback** button in Settings → About and in the **?** help window only opens your web browser on the GitHub new-issue page. The address includes the overlay version and the current language so the report form can be filled in. The overlay does not send settings, item text, or any other data when you click it.

No other domains are contacted. No background update checks, ad networks, or tracking endpoints exist.

---

## 3. Data Sources & Provenance

| Bundled Data | Source | Licence / Terms | How It Is Used |
| --- | --- | --- | --- |
| `skill_guide_data.json` (passives) | [grindinggear/poe2-skilltree-export](https://github.com/grindinggear/poe2-skilltree-export) | Official GGG data export | Verified passive notable names and stats for build recommendations. |
| `skill_guide_data.json` (gem metadata) | Cross-checked against [poe2db.tw](https://poe2db.tw/) | CC BY-NC-SA 3.0 | Gem tiers, requirements, tags, and mechanics; all verdicts and summaries are original writing. |
| `lang/*.json` & `lang/items/*.json` | Original English UI strings. Translations were made for Wraeclast Companion with Grok Bot; more languages are coming soon. Community fixes welcome | Project data (no GGG client strings) | 38-language UI and translated item-mod display. |
| Fonts | Windows installed system fonts | User's OS / Fontin if user-installed | Fontin is **not** bundled; used only if already installed by the user. |

---

## 4. Local File Storage

When running the standalone Windows executable (`Wraeclast-Companion.exe`), all writable files are stored in one folder:

- **Windows:** `%APPDATA%\WraeclastCompanion\`
- **Running from Python source:** the same folder as `poe2_overlay.py`.

Files created at runtime:
1. `shop_overlay_settings.json` — your preferences, hotkeys, build profile, and panel positions.
2. `shop_ledger.json` — your local list of shop items and sales.
3. `daily_prices.json` — cached economy snapshot from poe2scout / poe.ninja.
4. `price_history.json` — rolling 7–10 day local price history for trend arrows.
5. `trade_stats_cache.json` — cached stat IDs from the official PoE 2 trade API (created on first `F7` live trade check).

No files are written to the Path of Exile 2 installation directory, Windows Registry, or Startup folder.

---

## 5. How to Uninstall

1. Close the overlay (press `Esc` or close via Taskbar / Settings).
2. Delete `Wraeclast-Companion.exe`.
3. Optionally delete `%APPDATA%\WraeclastCompanion\` to remove your saved settings, ledger, and caches.

That's it — nothing is left behind.
