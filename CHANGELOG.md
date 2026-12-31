# Changelog

All notable changes to **Wraeclast Companion** are documented here.

## [0.9.0-beta] - 2026-12-31

### Added
- **Single-file Windows executable build (`Wraeclast-Companion.exe`)** via PyInstaller with embedded language packs, skill guide data, original app icon, and Windows version metadata.
- **Writable user data directory (`%APPDATA%\WraeclastCompanion`)** for frozen builds, with automatic first-run migration if existing settings/ledger files sit beside the `.exe`.
- **Clickable Always-On Hotkey Strip (`Ctrl+F9`):** every button triggers its live hotkey action, toggles open panels on a second click, never steals focus (`WS_EX_NOACTIVATE` / `WS_EX_TOOLWINDOW`), supports drag-to-move and edge-resize grips, and reads the existing clipboard without sending keystrokes to the game.
- **In-app About tab (Settings → About):** displays version, Grinding Gear Games disclaimer, transparency/privacy summary, local data path, and third-party credits in all 38 languages.
- **Price Trend Arrows & Waystone Danger Colours:** colour-coded 7-day trend arrows (green ▲ / red ▼ / grey →) and colour-coded Waystone verdicts (`RUN`, `RUN CAREFULLY`, `SKIP`, `SELL`).
- **38 Languages + RTL Support:** externalised `lang/*.json` packs (527 keys each with full placeholder parity), Arabic/Hebrew/Persian RTL layout & shaping, and Translated Item View for non-English players.
- **Skill Guide & Companion Tools:** Gem Guide (`F3`/`F2`), Uncut Gem Picker, "Why Am I Stuck?" diagnostic (`Ctrl+F2`), Currency Exchange (`Ctrl+E`), Shop Ledger with Profit Summary (`F6`), opt-in read-only `Client.txt` Map Run Tracker (`Ctrl+F7`), and Live Hotkey Help (`Ctrl+H`).
- **Optional Four Value Tiers Loot-Filter Add-On** (`filter-addon/value-tiers-addon.filter`) for NeverSink's PoE 2 filter.
- **Full Transparency & Legal Documentation:** `TRANSPARENCY.md`, `DISCLAIMER.md`, `THIRD_PARTY_NOTICES.md`, `CONTRIBUTING.md`, and GitHub issue templates.

### Changed
- **Beta language selection:** the public beta includes 38 languages. Translations were made for Wraeclast Companion with Grok Bot, and more languages are coming soon. Saved settings for an unavailable language now fall back to English.

### Fixed
- **Hotkey Strip on smaller screens:** when every strip button is shown, the horizontal strip wraps onto extra rows so it stays fully on screen on 1024, 1280 and 1366 pixel-wide displays. The strip is also kept inside the screen if a saved position would place it past the edge.
