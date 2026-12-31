# Four Value Tiers Add-On for NeverSink (Path of Exile 2)

An optional loot-filter add-on block that highlights valuable drops by **estimated market value** (4 colour tiers) while letting everything else fall through to your NeverSink filter unchanged.

## Colour Legend (Value, Not Rarity)

| Tier | Colour | Estimated Value | Beam / Sound / Icon |
| --- | --- | --- | --- |
| **RED** | `255 70 70` | 1 Divine Orb or more | Font 45, loud alert, permanent red beam, red cross |
| **ORANGE** | `255 150 40` | 1 Chaos Orb up to 1 Divine Orb | Font 42, quieter alert, temporary orange beam, orange raindrop |
| **PURPLE** | `210 100 255` | > 1 Exalted Orb up to 1 Chaos Orb | Font 39, temporary purple beam, purple moon |
| **GREEN** | `90 255 130` | ~1 Orb of Augmentation up to 1 Exalted Orb | Font 32, no sound/beam/icon |

Items below Orb of Augmentation fall through to NeverSink.

## How to Install

1. Download your preferred NeverSink PoE 2 `.filter` file (from [FilterBlade](https://www.filterblade.xyz/) or [NeverSink-Filter-for-PoE2](https://github.com/NeverSinkDev/NeverSink-Filter-for-PoE2)).
2. Open your NeverSink `.filter` file in Notepad.
3. Paste the **entire contents** of `value-tiers-addon.filter` at the very **top** of the file, above NeverSink's first `Show`/`Hide` rule. (PoE 2 applies the first matching rule.)
4. Save the file into your Path of Exile 2 filters folder (`%USERPROFILE%\Documents\My Games\Path of Exile 2`) and select it in-game under **Options > Game > Item Filter**.
   - Alternatively, upload the combined filter to the official Path of Exile Item Filter page on your account so it syncs automatically.

> **Tip:** All rules in this add-on are `Show` rules. If you run a very strict NeverSink filter and do not want cheap items shown, delete the **GREEN** section.

## Notes
- Prices in this file are a fixed snapshot (poe.ninja, Conquerors of Wraeclast, 30 Dec 2026) and do not auto-update inside the filter file.
- Filters cannot read unidentified rare mods; unidentified rares use base type and item level, while identified magic/rare drops also check `HasExplicitMod`.
- When multiple Uniques share a base type, the base uses the highest known Unique value — always check shared bases with the overlay!

## Credits & Licence
- Designed as an add-on for **NeverSink's Path of Exile 2 Filter** ([NeverSinkDev/NeverSink-Filter-for-PoE2](https://github.com/NeverSinkDev/NeverSink-Filter-for-PoE2)), which is licensed under the **MIT License** (Copyright © 2026 NeverSink). This add-on is an original rule block and does not redistribute NeverSink's filter file.
- Price snapshot data: [poe.ninja](https://poe.ninja/) economy API.
- Not affiliated with or endorsed by Grinding Gear Games. Built with Grok Bot.
