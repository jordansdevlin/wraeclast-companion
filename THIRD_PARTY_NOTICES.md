# Third-Party Notices & Licences

**Wraeclast Companion** uses the following open-source Python packages, build tools, and community data sources.

---

## 1. Data Sources & Community Projects

### Grinding Gear Games — Official PoE 2 Passive Skill Tree Export
- Source: https://github.com/grindinggear/poe2-skilltree-export
- Used for: Verified passive notable names and stats in `skill_guide_data.json`.
- Notice: *Path of Exile 2* and its passive tree export are copyright © Grinding Gear Games. This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

### poe2db.tw (CC BY-NC-SA 3.0)
- Source: https://poe2db.tw/
- Licence: Creative Commons Attribution-NonCommercial-ShareAlike 3.0 Unported (https://creativecommons.org/licenses/by-nc-sa/3.0/)
- Used for: Cross-checking gem tiers, requirements, tags, and mechanics in `skill_guide_data.json`. All curated verdicts, summaries, and UI copy are original writing.
- Share-Alike scope: Any portions of `skill_guide_data.json` derived from poe2db.tw wiki content remain subject to CC BY-NC-SA 3.0 (non-commercial, attribution required, share-alike for derivative data).

### poe2scout & poe.ninja (Runtime Economy APIs)
- **poe2scout:** https://poe2scout.com/ (codebase MIT, https://github.com/poe2scout/poe2scout) — runtime economy pricing API.
- **poe.ninja:** https://poe.ninja/ (API docs: https://poe.ninja/docs/api) — public economy overview endpoints only (builds/profiles endpoints are never called).

### NeverSink's Path of Exile 2 Filter (MIT License)
- Source: https://github.com/NeverSinkDev/NeverSink-Filter-for-PoE2
- Relevance: `filter-addon/value-tiers-addon.filter` is an optional add-on designed to sit above NeverSink's filter; NeverSink's filter itself is not redistributed here.
- Licence: MIT License, Copyright © 2026 NeverSink.

### Fontin Font (exljbris Font Foundry) — NOT Bundled
- Author: Jos Buivenga, exljbris Font Foundry (https://www.exljbris.com/fontin.html)
- EULA: https://www.exljbris.com/eula.html — forbids redistribution of the font files without permission.
- Usage: **Fontin is NOT bundled in this repository or executable.** The overlay uses Fontin only if already installed on the user's PC, falling back cleanly to Windows system fonts.

---

### UI and Item Translations
- The 38 languages included in this beta start from the project's original English text. Translations were made for Wraeclast Companion with Grok Bot, and more languages are coming soon.
- These translations are project data and are not taken from Grinding Gear Games' game localisation files.

## 2. Python Runtime Dependencies & Build Tools

### requests (Apache License 2.0)
Copyright 2019 Kenneth Reitz.
Licensed under the Apache License, Version 2.0 (the "License"); you may not use this file except in compliance with the License. You may obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0.
Unless required by applicable law or agreed to in writing, software distributed under the License is distributed on an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the License for the specific language governing permissions and limitations under the License.
*(Transitive dependencies: `urllib3` (MIT), `certifi` (MPL-2.0), `charset-normalizer` (MIT), `idna` (BSD-3-Clause).)*

### pyperclip (BSD 3-Clause License)
Copyright (c) 2014, Al Sweigart. All rights reserved.
Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met:
1. Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.
2. Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution.
3. Neither the name of the copyright holder nor the names of its contributors may be used to endorse or promote products derived from this software without specific prior written permission.
THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED.

### keyboard (MIT License)
Copyright (c) 2016 BoppreH.
Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:
The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.

### arabic-reshaper (MIT License)
Copyright (c) Abdullah Diab (mpcabd).
Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:
The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.

### python-bidi (GNU Lesser General Public License v3.0 — LGPL-3.0)
Copyright (c) Meir Kriheli (https://github.com/MeirKriheli/python-bidi).
`python-bidi` is licensed under the GNU Lesser General Public License, version 3 (LGPL-3.0; full text at https://www.gnu.org/licenses/lgpl-3.0.en.html and https://www.gnu.org/licenses/gpl-3.0.en.html).
In accordance with LGPL-3.0, the full source code and build script (`build/build_exe.bat` and `build/Wraeclast-Companion.spec`) are provided so any user can rebuild the executable with a modified or updated version of `python-bidi`.

### PyInstaller (GPL-2.0 with Bootloader Exception / Apache-2.0)
- Source: https://pyinstaller.org/en/stable/license.html
- PyInstaller is used to build `Wraeclast-Companion.exe`. Under PyInstaller's Bootloader Exception, executables built with an unmodified PyInstaller bootloader may be distributed under any licence compatible with the bundled application's dependencies.

## Source code licence

The original source code of Wraeclast Companion is under the MIT License. Copyright (c) 2026 Jordan Devlin and contributors. See `LICENSE`.

The MIT License does not cover bundled data. Portions of `skill_guide_data.json` derived from poe2db.tw remain under CC BY-NC-SA 3.0.

## Data carve-out

The MIT License applies to the original source code of Wraeclast Companion.

It does not relicense bundled data:

- Portions of skill_guide_data.json that are derived from poe2db.tw gem
  metadata remain under Creative Commons Attribution-NonCommercial-ShareAlike
  3.0 Unported (CC BY-NC-SA 3.0). Those portions may not be used commercially,
  and derivative data must keep the same licence. See THIRD_PARTY_NOTICES.md.
- Passive skill tree data derived from Grinding Gear Games' official
  poe2-skilltree-export remains subject to Grinding Gear Games' terms.
- This product isn't affiliated with or endorsed by Grinding Gear Games in
  any way.
