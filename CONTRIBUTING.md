# Contributing to Wraeclast Companion

Contributions — especially **translation improvements** and **bug reports** — are very welcome!

## Improving Translations (38 Languages)

All UI text lives in `lang/<code>.json`, and translated item-mod patterns live in `lang/items/<code>.json`.

### Quick way (no Git needed)
Open a **[Translation Fix issue](../../issues/new?template=translation_fix.yml)** listing the language code, the English key, and your suggested phrasing.

### Pull Request way
1. Fork the repository and edit `lang/<code>.json` (or `lang/items/<code>.json`).
2. **Rules for language JSON files:**
   - Keep **every key** identical to `lang/en.json` (do not add, remove, or rename keys).
   - Preserve all placeholders such as `{0}`, `{1}`, `{n}`, and `#` exactly.
   - Keep English Path of Exile 2 trade/currency names where players in your region commonly use them.
   - Save as UTF-8 with 2-space indentation.
3. Verify parity before opening your PR:
   ```bash
   python tests/test_release.py
   ```

## Reporting Bugs
Use the **[Bug Report template](../../issues/new?template=bug_report.yml)** and include your Windows version, overlay version (from **Settings → About**), language, and the copied item text (`Ctrl+C`) if an item parsed or priced unexpectedly.

## Code Contributions
- Every feature must strictly comply with Grinding Gear Games' Third-Party Application & Overlay Rules (see [TRANSPARENCY.md](TRANSPARENCY.md)): one action per manual keypress/click, no memory reading, no input automation, no GGG assets.
- Run the full test suite before submitting:
  ```bash
  python tests/test_release.py
  python tests/test_skill_guide.py
  python tests/test_phase2.py
  python tests/test_clickable_strip.py
  ```
