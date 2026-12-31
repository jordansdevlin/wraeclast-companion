"""PoE 2 Overlay Companion Features (Phase 2 + Translated Item View).

All features strictly follow Grinding Gear Games' official API Policies & Overlay Rules
(https://www.pathofexile.com/developer/docs):
- Read-only clipboard (once per manual keypress) and opt-in read-only Client.txt log tailing.
- Zero game memory reading, zero file modification, zero input/chat/invite automation.
"""
import json
import os
import re
import sys
import time


def _bundle_dir():
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


def _user_data_dir():
    if getattr(sys, "frozen", False):
        if os.name == "nt":
            base = os.environ.get("APPDATA") or os.path.dirname(sys.executable)
            d = os.path.join(base, "WraeclastCompanion")
            old = os.path.join(base, "PoE2ShopOverlay")
        else:
            d = os.path.join(os.path.expanduser("~"), ".wraeclast_companion")
            old = os.path.join(os.path.expanduser("~"), ".poe2_shop_overlay")
        os.makedirs(d, exist_ok=True)
        if os.path.isdir(old) and os.path.normcase(os.path.abspath(old)) != os.path.normcase(os.path.abspath(d)):
            for name in ("shop_overlay_settings.json", "shop_ledger.json", "daily_prices.json", "price_history.json", "trade_stats_cache.json"):
                src = os.path.join(old, name)
                dst = os.path.join(d, name)
                if os.path.isfile(src) and not os.path.exists(dst):
                    try:
                        import shutil
                        shutil.copy2(src, dst)
                    except Exception:
                        pass
        return d
    return os.path.dirname(os.path.abspath(__file__))


BUNDLE_DIR = _bundle_dir()
DATA_DIR = _user_data_dir()
HERE = BUNDLE_DIR
ITEMS_LANG_DIR = os.path.join(BUNDLE_DIR, "lang", "items")
PRICE_HISTORY_FILE = os.path.join(DATA_DIR, "price_history.json")

# ========================== 1. WAYSTONE DANGER CHECK ========================
def is_waystone_item(raw, it):
    if not it and not raw:
        return False
    cls = ((it or {}).get("cls") or "").lower()
    name = ((it or {}).get("name") or (it or {}).get("base") or "").lower()
    if "waystone" in cls or "waystone" in name:
        return True
    if raw and re.search(r"Waystone\s+Tier\s*:", raw, re.I):
        return True
    return False


def waystone_analyse(raw, it, prof=None):
    """Evaluate Waystone mods against the user's saved My Build profile."""
    prof = prof or {}
    text = raw or ""
    tier = 1
    m_t = re.search(r"Waystone\s+Tier\s*:\s*(\d+)", text, re.I)
    if m_t:
        tier = int(m_t.group(1))
    quant = 0
    m_q = re.search(r"(?:Item\s+Quantity|Quantity\s+of\s+Items)[^0-9+-]*\+?(\d+)%", text, re.I)
    if m_q:
        quant = int(m_q.group(1))
    rarity_pct = 0
    m_r = re.search(r"(?:Item\s+Rarity|Rarity\s+of\s+Items)[^0-9+-]*\+?(\d+)%", text, re.I)
    if m_r:
        rarity_pct = int(m_r.group(1))

    mods = list((it or {}).get("mods") or [])
    if not mods and text:
        for ln in text.splitlines():
            s = ln.strip()
            if s and not s.startswith(("Item Class:", "Rarity:", "Waystone Tier:", "--------", "Item Level:")):
                mods.append(s)

    goal = (prof.get("goal") or "balanced").lower()
    weapon = (prof.get("weapon") or "").lower()
    is_titan = bool(prof.get("is_titan"))
    has_fissure = bool(prof.get("has_fissure"))
    uses_ele = has_fissure or goal in ("fire_fissure", "freeze", "crit") or weapon in ("bow", "quarterstaff", "wand", "staff")
    uses_phys = is_titan or weapon in ("mace_2h", "mace_1h", "bow", "crossbow")
    uses_stun = is_titan or goal == "stun"

    dangers = []
    warnings = []
    score = 0
    damage_mods = 0
    curse_mods = 0

    for mod in mods:
        low = mod.lower()
        if "reflect" in low and "elemental" in low:
            if uses_ele:
                dangers.append(("Elemental Reflect", "Lethal for your Fire/Elemental damage — do not run."))
                score += 10
            else:
                warnings.append(("Elemental Reflect", "Check if you have any elemental conversion or Herald explosions."))
                score += 2
        elif "reflect" in low and "physical" in low:
            if uses_phys:
                dangers.append(("Physical Reflect", "Lethal for Physical attacks/slams — skip or sell."))
                score += 10
            else:
                warnings.append(("Physical Reflect", "Low risk if you deal pure elemental/spell damage."))
                score += 1
        elif "cannot regenerate" in low:
            dangers.append(("No Regeneration", "Disables Life, Mana and ES regen — brutal without strong leech/flasks."))
            score += 6
        elif "less recovery rate" in low:
            warnings.append(("Less Recovery", "Cuts regen and leech heavily — play slow and watch flasks."))
            score += 3
        elif "maximum resistances" in low and "-" in low:
            dangers.append(("-Max Resistances", "Massive incoming elemental burst damage — one-shot risk!"))
            score += 6
        elif "cannot be stunned" in low:
            if uses_stun:
                dangers.append(("Stun Immunity", "Bricks your Titan Heavy Stun engine (Skullcrusher + Crushing Impacts disabled)!"))
                score += 9
            else:
                warnings.append(("Stun Immunity", "Monsters cannot be stunned."))
                score += 1
        elif "stun threshold" in low and "increased" in low and uses_stun:
            warnings.append(("High Stun Threshold", "Harder to Heavy Stun bosses on your Titan."))
            score += 3
        elif "cursed with elemental weakness" in low:
            curse_mods += 1
            warnings.append(("Elemental Weakness Curse", "Drops your resistances — overcap or bring curse flask."))
            score += 3
        elif "cursed with vulnerability" in low:
            curse_mods += 1
            warnings.append(("Vulnerability Curse", "Increased Physical damage taken and Bleed risk."))
            score += 3
        elif "cursed with temporal chains" in low:
            curse_mods += 1
            warnings.append(("Temporal Chains", "Slows movement and slam/attack speed — feels sluggish."))
            score += 2
        elif "increased monster damage" in low or "extra fire" in low or "extra cold" in low or "extra lightning" in low or "extra chaos" in low:
            damage_mods += 1
            warnings.append((mod, "Stacks incoming burst damage."))
            score += 2
        elif "monster critical" in low or "critical hit chance" in low:
            damage_mods += 1
            warnings.append((mod, "Crit spikes can one-shot when paired with extra damage."))
            score += 3
        elif "less armour" in low and (is_titan or goal in ("tanky", "thorns")):
            warnings.append(("Less Armour", "Cuts your main physical mitigation layer."))
            score += 3
        elif "reduced block" in low and weapon == "mace_1h":
            warnings.append(("Reduced Block", "Weakens your shield defence."))
            score += 3
        elif "shocked ground" in low:
            warnings.append(("Shocked Ground", "Makes you take increased damage while standing on it."))
            score += 2

    if damage_mods >= 3:
        dangers.append(("Stacked Damage Combo", f"{damage_mods} monster damage/crit mods stacked — high one-shot risk."))
        score += 5
    if curse_mods >= 2:
        dangers.append(("Multi-Curse Combo", "Multiple curses active — bring curse mitigation or reroll."))
        score += 4

    # Verdict: RUN / RUN CAREFULLY / SKIP / SELL
    valuable = tier >= 11 or quant >= 60 or rarity_pct >= 80
    if score >= 9:
        verdict = "SELL" if valuable else "SKIP"
        reason = (
            f"Tier {tier} waystone bricks your build — sell it to another build instead of dying."
            if verdict == "SELL"
            else "Deadly mod combo for your build — skip, scour, or Vaal it."
        )
    elif score >= 4:
        verdict = "RUN CAREFULLY"
        reason = "Manageable, but watch the flagged mods and keep flasks ready."
    else:
        verdict = "RUN"
        reason = "Clean mods for your build — safe to blast."

    return {
        "kind": "waystone",
        "tier": tier, "quant": quant, "rarity_pct": rarity_pct,
        "verdict": verdict, "reason": reason, "score": score,
        "dangers": dangers, "warnings": warnings, "mods": mods,
    }


# ========================== 2. PRICE TREND ARROWS ===========================
def record_price_snapshot(prices, history_path=PRICE_HISTORY_FILE):
    """Append today's price snapshot (at most once per 6 hours) into rolling 7-day history."""
    if not prices:
        return
    now = int(time.time())
    day_key = time.strftime("%Y-%m-%d", time.gmtime(now))
    data = {"last_ts": 0, "days": {}}
    if os.path.exists(history_path):
        try:
            with open(history_path, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {"last_ts": 0, "days": {}}
    if now - int(data.get("last_ts") or 0) < 6 * 3600 and day_key in (data.get("days") or {}):
        return
    days = dict(data.get("days") or {})
    # Keep top ~400 liquid items/currencies to keep file small and fast
    snap = {}
    for k, v in prices.items():
        try:
            fv = float(v)
            if 0 < fv < 1e9:
                snap[k.lower()] = round(fv, 4)
        except (TypeError, ValueError):
            pass
    days[day_key] = snap
    # Prune to last 10 days
    for old_k in sorted(days.keys())[:-10]:
        del days[old_k]
    data = {"last_ts": now, "days": days}
    try:
        with open(history_path, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass


def price_trend(item_name, current_ex, history_path=PRICE_HISTORY_FILE):
    """Return 7-day price trend arrow, percentage, and blunt 'Sell now / Hold' hint."""
    if not item_name or not current_ex or current_ex <= 0:
        return None
    key = item_name.strip().lower()
    if not os.path.exists(history_path):
        return {"arrow": "→", "pct": 0.0, "hint": "Stable", "label": "→ 0% (7d) · Stable", "days": 0}
    try:
        with open(history_path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None
    days = data.get("days") or {}
    sorted_days = sorted(days.keys())[-7:]
    hist = [float(days[d][key]) for d in sorted_days if key in days[d] and float(days[d][key]) > 0]
    if not hist:
        return {"arrow": "→", "pct": 0.0, "hint": "Stable", "label": "→ 0% (7d) · Stable", "days": 0}
    baseline = hist[0]
    pct = ((float(current_ex) - baseline) / baseline) * 100.0
    if pct >= 8.0:
        arrow, hint = "▲", "Sell now (spiking)"
    elif pct <= -8.0:
        arrow, hint = "▼", "Hold if not urgent"
    else:
        arrow, hint = "→", "Stable"
    sign = "+" if pct > 0 else ""
    return {
        "arrow": arrow,
        "pct": round(pct, 1),
        "hint": hint,
        "label": f"{arrow} {sign}{pct:.0f}% (7d) · {hint}",
        "days": len(hist),
    }


# ========================== 3. CURRENCY EXCHANGE ============================
MAIN_CURRENCIES = [
    "Exalted Orb", "Divine Orb", "Chaos Orb", "Orb of Annulment",
    "Vaal Orb", "Regal Orb", "Orb of Alchemy", "Gemcutter's Prism",
    "Greater Jeweller's Orb", "Perfect Jeweller's Orb", "Mirror of Kalandra",
]


def currency_rates_ex(prices):
    """Return dict of main currency -> value in Exalted Orbs."""
    rates = {"Exalted Orb": 1.0}
    p_low = {k.lower(): float(v) for k, v in (prices or {}).items() if isinstance(v, (int, float)) and v > 0}
    for name in MAIN_CURRENCIES:
        if name == "Exalted Orb":
            continue
        val = p_low.get(name.lower())
        if val:
            rates[name] = val
    return rates


def convert_currency(amount, from_cur, to_cur, prices):
    rates = currency_rates_ex(prices)
    r_from = rates.get(from_cur)
    r_to = rates.get(to_cur)
    if not r_from or not r_to:
        return None
    ex_val = float(amount) * r_from
    return ex_val / r_to


def evaluate_trade_fairness(give_amt, give_cur, get_amt, get_cur, prices):
    """Check whether a currency-for-currency trade is fair using live cached rates."""
    rates = currency_rates_ex(prices)
    r_give = rates.get(give_cur)
    r_get = rates.get(get_cur)
    if not r_give or not r_get or give_amt <= 0 or get_amt <= 0:
        return {"verdict": "UNKNOWN", "diff_ex": 0.0, "diff_pct": 0.0, "detail": "Missing rate or zero amount."}
    give_ex = float(give_amt) * r_give
    get_ex = float(get_amt) * r_get
    diff_ex = get_ex - give_ex
    diff_pct = (diff_ex / give_ex) * 100.0 if give_ex else 0.0
    if diff_pct >= 5.0:
        verdict = "GREAT DEAL"
    elif diff_pct >= -5.0:
        verdict = "FAIR"
    elif diff_pct >= -15.0:
        verdict = "SLIGHT LOSS"
    else:
        verdict = "BAD DEAL — DON'T TAKE"
    sign = "+" if diff_ex >= 0 else ""
    detail = f"You give ~{give_ex:.1f} ex, you get ~{get_ex:.1f} ex ({sign}{diff_ex:.1f} ex / {sign}{diff_pct:.1f}%)."
    return {"verdict": verdict, "diff_ex": round(diff_ex, 2), "diff_pct": round(diff_pct, 1), "detail": detail}


# ========================== 4. LEDGER PROFIT SUMMARY ========================
def ledger_profit_summary(rows, now=None):
    """Compute today/7d/all-time profit, best sellers, and average time to sell."""
    now = time.time() if now is None else float(now)
    day_cut = now - 86400
    week_cut = now - 7 * 86400
    today_ex = 0.0
    week_ex = 0.0
    total_ex = 0.0
    sold_count = 0
    by_item = {}
    sell_durations = []

    for r in rows or []:
        if r.get("status") != "sold":
            continue
        val = float(r.get("unit_ex") or 0.0) * max(1, int(r.get("stack") or 1))
        total_ex += val
        sold_count += 1
        nm = r.get("name") or "Unknown"
        by_item[nm] = by_item.get(nm, 0.0) + val
        sold_at = float(r.get("sold_at") or r.get("ts") or 0)
        listed_at = float(r.get("listed_at") or r.get("ts") or 0)
        if sold_at >= day_cut:
            today_ex += val
        if sold_at >= week_cut:
            week_ex += val
        if sold_at > listed_at > 0:
            sell_durations.append(sold_at - listed_at)

    best_sellers = sorted(by_item.items(), key=lambda x: -x[1])[:3]
    avg_sec = (sum(sell_durations) / len(sell_durations)) if sell_durations else None
    if avg_sec is None:
        avg_txt = "—"
    elif avg_sec < 3600:
        avg_txt = f"{avg_sec / 60.0:.0f}m"
    else:
        avg_txt = f"{avg_sec / 3600.0:.1f}h"

    return {
        "today_ex": round(today_ex, 1),
        "week_ex": round(week_ex, 1),
        "total_ex": round(total_ex, 1),
        "sold_count": sold_count,
        "best_sellers": [(n, round(v, 1)) for n, v in best_sellers],
        "avg_sell_sec": avg_sec,
        "avg_sell_text": avg_txt,
    }


# ========================== 5. GEAR UPGRADE CHECK ===========================
SLOT_MAP = {
    "two hand maces": "Weapon", "one hand maces": "Weapon", "bows": "Weapon",
    "crossbows": "Weapon", "quarterstaves": "Weapon", "wands": "Weapon",
    "staves": "Weapon", "sceptres": "Weapon", "spears": "Weapon",
    "shields": "Offhand", "quivers": "Offhand", "foci": "Offhand",
    "helmets": "Helmet", "body armours": "Body Armour", "gloves": "Gloves",
    "boots": "Boots", "belts": "Belt", "amulets": "Amulet", "rings": "Ring",
}


def gear_slot_for(it):
    cls = ((it or {}).get("cls") or "").strip().lower()
    return SLOT_MAP.get(cls)


def extract_gear_stats(raw, it):
    """Extract comparable numeric stats from an item's clipboard text."""
    text = raw or ""
    stats = {
        "name": (it or {}).get("name") or (it or {}).get("base") or "Item",
        "slot": gear_slot_for(it) or "Unknown",
        "ilvl": int((it or {}).get("ilvl") or 0),
        "dps": 0.0, "life": 0, "es": 0, "armour": 0, "evasion": 0,
        "ele_res": 0, "chaos_res": 0, "ms": 0, "spirit": 0, "gem_levels": 0,
    }
    # Weapon DPS calculation
    aps = 1.0
    m_aps = re.search(r"Attacks per Second:\s*([\d.]+)", text, re.I)
    if m_aps:
        aps = float(m_aps.group(1))
    dmg_sum = 0.0
    for pat in (r"Physical Damage:\s*(\d+)-(\d+)", r"Elemental Damage:\s*(\d+)-(\d+)",
                r"Fire Damage:\s*(\d+)-(\d+)", r"Cold Damage:\s*(\d+)-(\d+)", r"Lightning Damage:\s*(\d+)-(\d+)"):
        for lo, hi in re.findall(pat, text, re.I):
            dmg_sum += (float(lo) + float(hi)) / 2.0
    stats["dps"] = round(dmg_sum * aps, 1)

    for m in re.finditer(r"Armour:\s*(\d+)", text, re.I):
        stats["armour"] = max(stats["armour"], int(m.group(1)))
    for m in re.finditer(r"Evasion Rating:\s*(\d+)", text, re.I):
        stats["evasion"] = max(stats["evasion"], int(m.group(1)))
    for m in re.finditer(r"Energy Shield:\s*(\d+)", text, re.I):
        stats["es"] = max(stats["es"], int(m.group(1)))

    for ln in text.splitlines():
        s = ln.strip()
        m = re.search(r"\+(\d+)\s+to maximum Life", s, re.I)
        if m: stats["life"] += int(m.group(1))
        m = re.search(r"\+(\d+)\s+to Spirit", s, re.I)
        if m: stats["spirit"] += int(m.group(1))
        m = re.search(r"(\d+)%\s+increased Movement Speed", s, re.I)
        if m: stats["ms"] += int(m.group(1))
        m = re.search(r"\+(\d+)%\s+to (?:Fire|Cold|Lightning) Resistance", s, re.I)
        if m: stats["ele_res"] += int(m.group(1))
        m = re.search(r"\+(\d+)%\s+to all Elemental Resistances", s, re.I)
        if m: stats["ele_res"] += int(m.group(1)) * 3
        m = re.search(r"\+(\d+)%\s+to Chaos Resistance", s, re.I)
        if m: stats["chaos_res"] += int(m.group(1))
        m = re.search(r"\+(\d+)\s+to Level of all .+ Skills", s, re.I)
        if m: stats["gem_levels"] += int(m.group(1))
    return stats


def gear_upgrade_compare(new_stats, eq_stats, prof=None):
    """Compare a copied item against the saved equipped item in the same slot."""
    if not eq_stats:
        return None
    prof = prof or {}
    goal = (prof.get("goal") or "balanced").lower()
    deltas = []
    score = 0.0

    def _add(key, label, weight, suffix=""):
        nonlocal score
        d = new_stats.get(key, 0) - eq_stats.get(key, 0)
        if abs(d) >= 0.5:
            sign = "+" if d > 0 else ""
            val_txt = f"{sign}{d:.0f}{suffix}" if isinstance(d, int) or d == int(d) else f"{sign}{d:.1f}{suffix}"
            deltas.append((val_txt + " " + label, d > 0))
            score += d * weight

    _add("dps", "DPS", 0.45 if goal in ("max_dps", "fire_fissure", "bossing", "stun") else 0.30)
    _add("life", "Life", 0.50 if goal in ("tanky", "thorns") else 0.35)
    _add("ele_res", "Ele Res", 0.45, "%")
    _add("chaos_res", "Chaos Res", 0.55, "%")
    _add("armour", "Armour", 0.04 if goal in ("tanky", "thorns") else 0.02)
    _add("es", "ES", 0.12)
    _add("ms", "Move Speed", 1.8, "%")
    _add("spirit", "Spirit", 1.2)
    _add("gem_levels", "Gem Lv", 18.0)

    if score >= 12.0:
        verdict = "CLEAR UPGRADE"
    elif score <= -12.0:
        verdict = "DOWNGRADE"
    else:
        verdict = "SIDEGRADE"
    return {
        "slot": new_stats["slot"],
        "equipped_name": eq_stats.get("name", "Equipped"),
        "verdict": verdict,
        "score": round(score, 1),
        "deltas": deltas,
    }


# ========================== 6. "WHY AM I STUCK?" DIAGNOSTIC =================
def stuck_diagnostic(prof, equipped_gear=None):
    """Profile-based checklist explaining why a character feels weak or squishy."""
    prof = prof or {}
    eq = equipped_gear or {}
    lvl = int(prof.get("level") or 1)
    issues = []

    # 1. Campaign resistance penalty check
    penalty = 0 if lvl < 16 else (10 if lvl < 30 else (30 if lvl < 48 else (50 if lvl < 65 else 60)))
    total_ele = sum(int(g.get("ele_res") or 0) for g in eq.values())
    avg_res = (total_ele / 3.0) - penalty
    if eq:
        if avg_res < 50:
            issues.append(("critical", "Elemental Resistances", f"Estimated ~{avg_res:.0f}% avg Ele Res after -{penalty}% campaign penalty. Cap is 75% — craft/buy res on rings, belt and boots first."))
        elif avg_res < 70:
            issues.append(("warn", "Elemental Resistances", f"Estimated ~{avg_res:.0f}% avg Ele Res (target 75%). Top up your lowest resistance."))
        else:
            issues.append(("ok", "Elemental Resistances", f"Looking solid (~{avg_res:.0f}% avg after -{penalty}% penalty)."))
    else:
        issues.append(("warn", "No Equipped Gear Saved", "Use 'Save as equipped' on F3/F5 to let the checklist check your Resistances and Weapon DPS vs level."))

    # 2. Weapon age / DPS vs character level
    wep = eq.get("Weapon")
    if wep:
        w_ilvl = int(wep.get("ilvl") or 0)
        if w_ilvl and lvl - w_ilvl >= 12:
            issues.append(("critical", "Outdated Weapon", f"Your weapon is ilvl {w_ilvl} at character level {lvl} ({lvl - w_ilvl} levels behind!). Attack builds live and die by weapon base DPS — upgrade immediately."))
        else:
            issues.append(("ok", "Weapon Level", f"Weapon ({wep.get('name', 'Saved')}, ilvl {w_ilvl or '?'}) is keeping pace with level {lvl}."))
    elif lvl >= 10:
        issues.append(("warn", "Weapon Check", "Save your equipped weapon on F3/F5 so we can flag if it falls 10+ levels behind."))

    # 3. Spirit check
    skills_low = prof.get("skill_low") or set()
    spirit_gems = {"herald of ash", "herald of ice", "herald of thunder", "scavenged plating", "wind dancer", "grim feast", "blasphemy"}
    if lvl >= 12 and not (skills_low & spirit_gems):
        issues.append(("warn", "Unused Spirit", "You have no Spirit gem saved (e.g. Herald of Ash / Ice / Thunder, 30 Spirit). Free clear speed and DPS sitting unused."))

    # 4. Saved skills / supports check
    if len(prof.get("skills") or []) < 2 and lvl >= 15:
        issues.append(("warn", "Missing Combo / Utility Skills", "Only 0–1 main skills saved. Add your combo/utility skills (e.g. Armour Breaker, Seismic Cry, Lightning Rod) in Settings > My Build."))

    # 5. Titan-specific checks
    if prof.get("is_titan"):
        pl = prof.get("passive_low") or set()
        if prof.get("has_fissure") and "mountain splitter" in pl:
            issues.append(("critical", "Mountain Splitter Trap", "Mountain Splitter does NOT count fissure skills (Volcanic Fissure / Forge Hammer). Respec those points into Devastation or Splitting Ground."))
        if "the molten one's gift" in pl and "armour breaker" not in skills_low:
            issues.append(("warn", "Armour Break Enabler", "You have The Molten One's Gift — make sure you run Armour Breaker or Devastate support so enemies actually get Fully Broken Armour."))
        if "skullcrusher" in pl and "crushing impacts" not in pl:
            issues.append(("warn", "Missing 1.50x Stun Multiplier", "Pair Skullcrusher with Titan's Crushing Impacts ascendancy for 1.50x (50% more) damage during Heavy Stun."))

    return issues


# ========================== 7. CLIENT.TXT READ-ONLY TAILER ==================
WHISPER_RE = re.compile(
    r"@From\s+(?:<[^>]+>\s+)?([^:]+):\s*(Hi,\s*I\s+(?:would\s+like|want)\s+to\s+buy\s+your\s+(.+?)\s+listed\s+for\s+([^\s]+(?:\s+[^\s]+)?)\s+in\s+.+)",
    re.I
)
ZONE_RE = re.compile(r"You have entered\s+([^.\r\n]+)\.?", re.I)


def parse_client_log_line(line):
    """Parse one line from PoE 2 Client.txt (strictly read-only)."""
    if not line:
        return None
    m_w = WHISPER_RE.search(line)
    if m_w:
        return {
            "type": "whisper",
            "buyer": m_w.group(1).strip(),
            "message": m_w.group(2).strip(),
            "item": m_w.group(3).strip(),
            "price": m_w.group(4).strip(),
        }
    m_z = ZONE_RE.search(line)
    if m_z:
        return {"type": "zone", "zone": m_z.group(1).strip()}
    return None


class MapRunTracker:
    """Tracks zone entry times and user's manual loot value notes (read-only)."""
    def __init__(self):
        self.current_zone = None
        self.current_start = None
        self.runs = []  # newest first: {zone, started_at, duration_s, loot_ex, note}

    def enter_zone(self, zone, now=None):
        now = time.time() if now is None else float(now)
        if self.current_zone and self.current_start:
            dur = max(0.0, now - self.current_start)
            if dur >= 3.0:
                self.runs.insert(0, {
                    "zone": self.current_zone,
                    "started_at": self.current_start,
                    "duration_s": round(dur, 1),
                    "loot_ex": 0.0,
                    "note": "",
                })
                del self.runs[50:]
        self.current_zone = zone
        self.current_start = now

    def set_run_loot(self, index, loot_ex, note=""):
        if 0 <= index < len(self.runs):
            self.runs[index]["loot_ex"] = float(loot_ex or 0.0)
            self.runs[index]["note"] = str(note or "")


class ClientLogTailer:
    """Strictly read-only tailer for Client.txt. Never modifies game files or sends input."""
    def __init__(self, path=""):
        self.path = path
        self._offset = 0
        self._initialized = False

    def set_path(self, path):
        if path != self.path:
            self.path = path or ""
            self._offset = 0
            self._initialized = False

    def poll_events(self):
        """Read any newly appended lines since last poll and return parsed events."""
        if not self.path or not os.path.isfile(self.path):
            return []
        events = []
        try:
            size = os.path.getsize(self.path)
            if not self._initialized:
                self._offset = size
                self._initialized = True
                return []
            if size < self._offset:
                self._offset = 0
            if size == self._offset:
                return []
            with open(self.path, "r", encoding="utf-8", errors="ignore") as f:
                f.seek(self._offset)
                chunk = f.read(65536)
                self._offset = f.tell()
            for ln in chunk.splitlines():
                ev = parse_client_log_line(ln)
                if ev:
                    events.append(ev)
        except Exception:
            pass
        return events


# ========================== 8. TRANSLATED ITEM VIEW =========================
_ITEM_LANG_CACHE = {}
_NUM_RE = re.compile(r"(?<![A-Za-z])(\d+(?:\.\d+)?)")


def load_item_lang(lang):
    code = lang or "en"
    if code in _ITEM_LANG_CACHE:
        return _ITEM_LANG_CACHE[code]
    p = os.path.join(ITEMS_LANG_DIR, f"{code}.json")
    if not os.path.exists(p):
        p = os.path.join(ITEMS_LANG_DIR, "en.json")
    data = {"mods": {}, "explanations": {}, "terms": {}}
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            pass
    # Build lowercase lookup maps for fast matching
    data["_mods_low"] = {k.lower(): (k, v) for k, v in (data.get("mods") or {}).items()}
    data["_exp_low"] = {k.lower(): v for k, v in (data.get("explanations") or {}).items()}
    data["_terms_low"] = {k.lower(): v for k, v in (data.get("terms") or {}).items()}
    _ITEM_LANG_CACHE[code] = data
    return data


def translate_term(term, lang="en", include_english=True):
    """Translate an item class, currency, base, or game term; show small English name for trade."""
    if not term or lang == "en":
        return term or ""
    d = load_item_lang(lang)
    loc = d["_terms_low"].get(term.strip().lower())
    if not loc or loc.strip().lower() == term.strip().lower():
        return term
    return f"{loc} ({term})" if include_english else loc


def translate_mod_line(line, lang="en"):
    """Translate one PoE 2 mod line via # placeholder substitution + return plain-language explanation."""
    raw_line = (line or "").strip()
    if not raw_line:
        return {"translated": "", "english": "", "explanation": "", "matched": False}
    # Strip trailing tags like (implicit), (crafted), (fractured)
    tag_m = re.search(r"\s*(\((?:implicit|crafted|fractured|enchant|rune)\))\s*$", raw_line, re.I)
    tag = (" " + tag_m.group(1)) if tag_m else ""
    core = raw_line[:tag_m.start()].strip() if tag_m else raw_line

    nums = _NUM_RE.findall(core)
    tpl_key = _NUM_RE.sub("#", core).lower()

    d = load_item_lang(lang)
    en_d = load_item_lang("en")
    hit = d["_mods_low"].get(tpl_key)
    if hit:
        orig_tpl, loc_tpl = hit
        exp = d["_exp_low"].get(tpl_key) or en_d["_exp_low"].get(tpl_key) or ""
        # Substitute captured numbers back in order
        it_nums = iter(nums)
        translated = re.sub(r"#", lambda _m: next(it_nums, "#"), loc_tpl) + tag
        return {"translated": translated, "english": raw_line, "explanation": exp, "matched": True}
    # Fallback to English explanation if available
    exp = en_d["_exp_low"].get(tpl_key) or ""
    return {"translated": raw_line, "english": raw_line, "explanation": exp, "matched": False}


def translate_item_view(it, raw, lang="en", show_english=True):
    """Build a full translated item breakdown (name/base/class + every mod + plain explanation)."""
    it = it or {}
    cls_en = it.get("cls") or ""
    base_en = it.get("base") or ""
    name_en = it.get("name") or base_en
    mods_in = list(it.get("mods") or [])
    translated_mods = [translate_mod_line(m, lang) for m in mods_in]
    return {
        "lang": lang,
        "name": translate_term(name_en, lang, include_english=show_english),
        "base": translate_term(base_en, lang, include_english=show_english),
        "cls": translate_term(cls_en, lang, include_english=show_english),
        "mods": translated_mods,
    }


def item_translation_coverage(lang):
    """Return coverage stats (% of mod templates and game terms translated) for a language."""
    en = load_item_lang("en")
    en_mods = en.get("mods") or {}
    en_terms = en.get("terms") or {}
    p = os.path.join(ITEMS_LANG_DIR, f"{lang}.json")
    if lang == "en":
        return {"lang": "en", "mods_translated": len(en_mods), "mods_total": len(en_mods), "mods_pct": 100.0,
                "terms_translated": len(en_terms), "terms_total": len(en_terms), "terms_pct": 100.0}
    if not os.path.exists(p):
        return {"lang": lang, "mods_translated": 0, "mods_total": len(en_mods), "mods_pct": 0.0,
                "terms_translated": 0, "terms_total": len(en_terms), "terms_pct": 0.0}
    d = load_item_lang(lang)
    m_tr = sum(1 for k, v in (d.get("mods") or {}).items() if v and v.strip().lower() != k.strip().lower())
    t_tr = sum(1 for k, v in (d.get("terms") or {}).items() if v and v.strip().lower() != k.strip().lower())
    return {
        "lang": lang,
        "mods_translated": m_tr, "mods_total": len(en_mods),
        "mods_pct": round(100.0 * m_tr / max(1, len(en_mods)), 1),
        "terms_translated": t_tr, "terms_total": len(en_terms),
        "terms_pct": round(100.0 * t_tr / max(1, len(en_terms)), 1),
    }


# ========================== 9. SETTINGS MIGRATION ===========================
def merge_settings_safely(defaults, user_data):
    """Merge defaults with user_data, preserving EVERY user setting (including remapped hotkeys)."""
    out = {}
    for k, v in defaults.items():
        if isinstance(v, dict):
            out[k] = dict(v)
        elif isinstance(v, list):
            out[k] = list(v)
        else:
            out[k] = v
    if not isinstance(user_data, dict):
        return out
    for k, v in user_data.items():
        if k == "hotkeys" and isinstance(v, dict):
            merged_hk = dict(defaults.get("hotkeys") or {})
            for hk_action, hk_val in v.items():
                merged_hk[hk_action] = hk_val
            out["hotkeys"] = merged_hk
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            merged_d = dict(out[k])
            merged_d.update(v)
            out[k] = merged_d
        else:
            out[k] = v
    return out
