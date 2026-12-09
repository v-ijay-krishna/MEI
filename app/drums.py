# ==========================================================================
# drums.py  -  BRIEF PART 1: CHORDS + TEXT PROMPT -> DRUM MIDI
# ==========================================================================
# WHAT TO SAY: "Three jobs. (1) Understand the prompt with keyword matching:
# style, energy, tempo, options. (2) Pick that style's one-bar groove from a
# table. (3) Bend the groove to the chords: crash at each new cycle, fill
# before the loop, kick where a chord changes off the beat, more notes when
# energy is high, swing, and small random variation per bar."
#
# No AI model here: it's rules, on purpose, so every choice can be explained
# (the 'explain' list) and tested. A trained model could later replace
# generate_drums() with the same inputs and outputs.
"""Prompt + chords -> drum MIDI.

Rule-based (no trained model): the prompt is parsed into a style, energy, tempo
and options; a style template (16 steps per bar) is chosen; then the pattern is
made aware of the chord progression (crash on phrase starts, fills before the
progression loops, kick anticipations where a chord changes off the beat), and
varied with seeded randomness so bars are not copy-pasted.

Every decision is recorded in plain English in `explain` so the UI can show it.
"""
from __future__ import annotations

import random
import re

from .midi_io import GM_DRUM
from .theory import Chord

# 16-step patterns per lane, values = velocity (0 = rest). One bar of 4/4.
# Lanes: kick, snare, hat, open_hat, ride, clap, shaker, rim
STYLES: dict[str, dict] = {
    # THE GROOVE TABLE. Each style = one bar of 4/4 split into 16 steps (16th notes).
    # Read a row like a drum machine:   1 e & a | 2 e & a | 3 e & a | 4 e & a
    # Each number is a VELOCITY (how hard, 1-127); 0 = no hit on that step.
    # Also per style: label, typical BPM, swing amount (0 = straight), description.
    "pop": {
        "label": "Pop", "bpm": 110, "swing": 0.0,
        "kick":  [110,0,0,0, 0,0,0,0, 105,0,90,0, 0,0,0,0],
        "snare": [0,0,0,0, 110,0,0,0, 0,0,0,0, 110,0,0,0],
        "hat":   [80,0,60,0, 80,0,60,0, 80,0,60,0, 80,0,60,0],
        "desc": "steady kick on 1 and 3, snare on 2 and 4, eighth-note hi-hats",
    },
    "rock": {
        "label": "Rock", "bpm": 120, "swing": 0.0,
        "kick":  [115,0,0,0, 0,0,0,0, 110,0,110,0, 0,0,0,0],
        "snare": [0,0,0,0, 120,0,0,0, 0,0,0,0, 120,0,0,0],
        "hat":   [95,0,75,0, 95,0,75,0, 95,0,75,0, 95,0,75,0],
        "desc": "driving straight eighths with a hard backbeat",
    },
    "hiphop": {
        "label": "Hip-hop / boom bap", "bpm": 90, "swing": 0.55,
        "kick":  [115,0,0,0, 0,0,0,90, 0,0,110,0, 0,0,0,0],
        "snare": [0,0,0,0, 115,0,0,0, 0,0,0,0, 115,0,0,0],
        "hat":   [85,0,65,0, 85,0,65,0, 85,0,65,0, 85,0,65,70],
        "desc": "boom-bap: syncopated kick, heavy snare on 2 and 4, swung hats",
    },
    "lofi": {
        "label": "Lo-fi", "bpm": 80, "swing": 0.6,
        "kick":  [100,0,0,0, 0,0,0,0, 0,0,95,0, 0,0,0,0],
        "snare": [0,0,0,0, 95,0,0,0, 0,0,0,0, 95,0,0,0],
        "hat":   [60,0,45,0, 60,0,45,0, 60,0,45,0, 60,0,45,0],
        "rim":   [0,0,0,0, 0,0,0,0, 0,0,0,0, 0,0,0,40],
        "desc": "lazy, soft and swung: sparse kick, gentle snare, quiet hats",
    },
    "trap": {
        "label": "Trap", "bpm": 140, "swing": 0.0, "halftime": True,
        "kick":  [120,0,0,0, 0,0,0,100, 0,0,0,0, 0,0,110,0],
        "snare": [0,0,0,0, 0,0,0,0, 120,0,0,0, 0,0,0,0],
        "clap":  [0,0,0,0, 0,0,0,0, 100,0,0,0, 0,0,0,0],
        "hat":   [85,0,70,0, 85,0,70,0, 85,0,70,0, 85,0,70,0],
        "desc": "half-time feel: snare + clap only on beat 3, 808-style kick, hi-hat rolls",
    },
    "house": {
        "label": "House / EDM", "bpm": 124, "swing": 0.0,
        "kick":  [120,0,0,0, 120,0,0,0, 120,0,0,0, 120,0,0,0],
        "clap":  [0,0,0,0, 110,0,0,0, 0,0,0,0, 110,0,0,0],
        "hat":   [0,0,80,0, 0,0,80,0, 0,0,80,0, 0,0,80,0],
        "open_hat": [0,0,70,0, 0,0,70,0, 0,0,70,0, 0,0,70,0],
        "desc": "four-on-the-floor kick, clap on 2 and 4, off-beat open hats",
    },
    "funk": {
        "label": "Funk", "bpm": 105, "swing": 0.0,
        "kick":  [115,0,0,85, 0,0,100,0, 0,0,105,0, 0,85,0,0],
        "snare": [0,0,0,0, 115,0,0,35, 0,35,0,0, 115,0,0,35],
        "hat":   [80,60,80,60, 80,60,80,60, 80,60,80,60, 80,60,80,60],
        "desc": "busy syncopated kick, ghost notes on the snare, sixteenth hats",
    },
    "jazz": {
        "label": "Jazz swing", "bpm": 130, "swing": 0.66, "kit": 40,
        "kick":  [55,0,0,0, 0,0,0,0, 55,0,0,0, 0,0,0,0],
        "ride":  [90,0,0,0, 85,0,70,0, 90,0,0,0, 85,0,70,0],
        "pedal_hat": [0,0,0,0, 75,0,0,0, 0,0,0,0, 75,0,0,0],
        "snare": [0,0,0,0, 0,0,0,0, 0,0,0,0, 0,0,0,30],
        "desc": "ride-cymbal 'ding ding-a ding' swing, hi-hat pedal on 2 and 4, feathered kick",
    },
    "reggae": {
        "label": "Reggae one-drop", "bpm": 75, "swing": 0.2,
        "kick":  [0,0,0,0, 0,0,0,0, 115,0,0,0, 0,0,0,0],
        "rim":   [0,0,0,0, 0,0,0,0, 105,0,0,0, 0,0,0,0],
        "hat":   [0,0,75,0, 0,0,75,0, 0,0,75,0, 0,0,75,0],
        "desc": "one-drop: kick and rim click together on beat 3 only, off-beat hats",
    },
    "dnb": {
        "label": "Drum & bass", "bpm": 172, "swing": 0.0,
        "kick":  [120,0,0,0, 0,0,0,0, 0,0,110,0, 0,0,0,0],
        "snare": [0,0,0,0, 120,0,0,0, 0,0,0,0, 120,0,0,0],
        "hat":   [80,0,70,0, 80,0,70,0, 80,0,70,0, 80,0,70,0],
        "desc": "fast two-step: kick on 1 and the 'and' of 3, snare on 2 and 4",
    },
    "ballad": {
        "label": "Ballad", "bpm": 70, "swing": 0.0,
        "kick":  [95,0,0,0, 0,0,0,0, 85,0,0,0, 0,0,0,0],
        "rim":   [0,0,0,0, 85,0,0,0, 0,0,0,0, 85,0,0,0],
        "hat":   [55,0,45,0, 55,0,45,0, 55,0,45,0, 55,0,45,0],
        "desc": "soft and spacious: rim click instead of snare, light hats",
    },
}

# PROMPT UNDERSTANDING, part 1: words that select each style. The first style
# in this dictionary's order that has a matching word wins (so "lofi hip hop"
# -> lofi, because lofi is checked before hiphop).
STYLE_KEYWORDS = {
    "lofi": ["lofi", "lo-fi", "lo fi", "chillhop", "study"],
    "hiphop": ["hiphop", "hip hop", "hip-hop", "boom bap", "boombap", "rap"],
    "trap": ["trap", "drill", "808"],
    "house": ["house", "edm", "techno", "dance", "club", "disco", "four on the floor"],
    "funk": ["funk", "funky", "groove", "neo soul", "r&b", "rnb"],
    "jazz": ["jazz", "swing", "bebop", "brush"],
    "reggae": ["reggae", "dub", "ska"],
    "dnb": ["dnb", "drum and bass", "drum & bass", "jungle", "breakbeat"],
    "rock": ["rock", "punk", "metal", "grunge", "indie"],
    "ballad": ["ballad", "slow", "love song", "acoustic", "piano ballad"],
    "pop": ["pop"],
}
# PROMPT UNDERSTANDING, part 2: each low word lowers energy by 0.2, each high
# word raises it by 0.2, starting from 0.5 (neutral).
LOW_ENERGY = ["chill", "soft", "calm", "laid back", "laid-back", "mellow", "gentle", "sad", "minimal", "sparse", "relaxed", "quiet", "dreamy"]
HIGH_ENERGY = ["energetic", "aggressive", "hard", "heavy", "driving", "intense", "hype", "loud", "busy", "fast", "powerful", "epic", "upbeat"]

# Drum kits a user can "choose as instrument" -> GM drum kit program
KITS = {
    "acoustic": (0, "Acoustic kit"),
    "room": (8, "Room kit"),
    "power": (16, "Power rock kit"),
    "electronic": (24, "Electronic kit"),
    "808": (25, "TR-808 kit"),
    "jazz": (32, "Jazz kit"),
    "brush": (40, "Brush kit"),
}
# When the kit is on "Auto", pick the kit that suits the style.
STYLE_DEFAULT_KIT = {"trap": "808", "house": "electronic", "dnb": "electronic", "jazz": "brush",
                     "rock": "power", "lofi": "room"}


# TURN FREE TEXT INTO SETTINGS. Example:
#   "lofi hip hop, chill, laid back"
#    -> style "lofi", energy 0.5 - 0.2 (chill) - 0.2 (laid back) = 0.1, bpm None
# The regex (?<![a-z])word(?![a-z]) matches whole words only, so "rap" does
# not match inside "trap" or "grape".
def parse_prompt(prompt: str) -> dict:
    p = (prompt or "").lower()
    found = []
    for style, kws in STYLE_KEYWORDS.items():
        for kw in kws:
            if re.search(r"(?<![a-z])" + re.escape(kw) + r"(?![a-z])", p):
                found.append((style, kw))
                break
    style = found[0][0] if found else "pop"
    lo = [w for w in LOW_ENERGY if w in p]
    hi = [w for w in HIGH_ENERGY if w in p]
    energy = 0.5 + 0.2 * len(hi) - 0.2 * len(lo)
    # Clamp energy between 0.1 and 1.0.
    energy = max(0.1, min(1.0, energy))
    # Find a tempo written in the prompt: 2-3 digits followed by "bpm" or "beats".
    m = re.search(r"(\d{2,3})\s*(?:bpm|beats)", p)
    bpm = float(m.group(1)) if m else None
    return {
        "style": style,
        "matched": found[0][1] if found else None,
        "energy": round(energy, 2),
        "energy_words": lo + hi,
        "bpm": bpm,
        "swing": True if "swing" in p or "shuffle" in p else (False if "straight" in p else None),
        "no_fills": "no fill" in p,
        "halftime": "half time" in p or "half-time" in p or "halftime" in p,
        "busy": "busy" in p or "complex" in p,
        "minimal": "minimal" in p or "sparse" in p or "simple" in p,
    }


# How many bars the chord progression lasts (end of the last chord / beats per bar).
def _bars(chords: list[Chord], bpb: int) -> int:
    if not chords:
        return 4
    end = max(c.start + c.dur for c in chords)
    return max(1, int(round(end / bpb)))


# How many bars until the progression REPEATS (used to place crashes and fills).
# Tries period 1, 2, 3... chords and checks if the whole name list is that chunk
# repeated. "C G Am F C G Am F" -> chunk of 4 chords -> 4 bars.
# If it never repeats: use 4 bars when the length is a multiple of 4, else all of it.
def _progression_period(chords: list[Chord], bpb: int) -> int:
    """How many bars until the chord progression repeats (used to place fills)."""
    names = [c.name for c in chords]
    for period in range(1, len(names)):
        if len(names) % period == 0 and names == names[:period] * (len(names) // period):
            bars = int(round(sum(c.dur for c in chords[:period]) / bpb))
            return max(1, bars)
    total = _bars(chords, bpb)
    return 4 if total > 4 and total % 4 == 0 else total


# MAIN FUNCTION: chords + prompt -> drum track + plain-English explanation.
def generate_drums(chords: list[Chord], prompt: str, bpm: float | None = None, kit: str | None = None,
                   beats_per_bar: int = 4, seed: int = 7, bars: int | None = None, bpm_source: str = "you set it") -> dict:
    # A private random generator with a fixed seed: same inputs + same seed =
    # exactly the same drums (there's a test for this). "Another variation" in
    # the UI just sends a new seed.
    rng = random.Random(seed)
    cfg = parse_prompt(prompt)
    st = STYLES[cfg["style"]]
    # Every decision gets one sentence in 'explain'; the UI shows them in the 💡 box.
    explain = []

    if cfg["matched"]:
        explain.append(f"Style: **{st['label']}**, because your prompt said “{cfg['matched']}”. Pattern: {st['desc']}.")
    else:
        explain.append(f"Style: **{st['label']}** (no style word found in the prompt, so I used a safe default). Pattern: {st['desc']}.")

    # priority: tempo written in the prompt > tempo you set / from your file > typical tempo for the style
    tempo = cfg["bpm"] or bpm or st["bpm"]
    src = "it was in your prompt" if cfg["bpm"] else (bpm_source if bpm else f"typical tempo for {st['label']}")
    explain.append(f"Tempo: **{tempo:g} BPM** ({src}).")

    e = cfg["energy"]
    if cfg["energy_words"]:
        explain.append(f"Energy: **{int(e*100)}%**, from the words: {', '.join(cfg['energy_words'])}. Energy sets how hard the hits are and how many extra notes get added.")
    else:
        explain.append(f"Energy: **{int(e*100)}%** (neutral). Add words like “chill” or “aggressive” to change it.")

    # Swing: start from the style's default; "swing"/"shuffle" in the prompt forces
    # at least 60%, "straight" forces 0. (0.5 = straight, 0.66 = full triplet feel.)
    swing = st["swing"]
    if cfg["swing"] is True:
        swing = max(swing, 0.6)
    elif cfg["swing"] is False:
        swing = 0.0
    if swing:
        explain.append(f"Swing: **{int(swing*100)}%**, so every second sixteenth note is pushed late for a bouncy feel.")

    # Jazz and reggae swing 8th notes (0.5 beat); everything else swings 16ths (0.25 beat).
    swing_grid = 0.5 if cfg["style"] in ("jazz", "reggae") else 0.25
    halftime = cfg["halftime"] or st.get("halftime", False)

    # Use the kit the user picked, or the style's default kit, or acoustic.
    # kit_prog is the General MIDI drum-kit number written into the MIDI file.
    kit_key = kit if kit in KITS else STYLE_DEFAULT_KIT.get(cfg["style"], "acoustic")
    kit_prog, kit_label = KITS[kit_key]
    explain.append(f"Kit: **{kit_label}**" + (" (your choice)." if kit in KITS else " (matched to the style; you can change it)."))

    # Grid maths: 4 steps per beat, so 16 steps per bar in 4/4, each step 0.25 beats.
    n_bars = bars or _bars(chords, beats_per_bar)
    period = _progression_period(chords, beats_per_bar) if chords else 4
    steps_per_beat = 4
    steps_per_bar = beats_per_bar * steps_per_beat
    step = 1.0 / steps_per_beat

    # Lanes = the drum instruments this style actually uses.
    # Half-time (from the prompt): move the snare to beat 3 only (step 8 of 16).
    lanes = [k for k in ("kick", "snare", "clap", "rim", "hat", "open_hat", "pedal_hat", "ride", "shaker") if k in st]
    if halftime and cfg["style"] != "trap":
        st = dict(st)
        st["snare"] = [0] * 8 + [115] + [0] * 7
        explain.append("Half-time: snare moved to beat 3 only, so the groove feels half as fast.")

    # chord change positions (in beats) that are NOT on a downbeat -> kick anticipation
    change_points = sorted({round(c.start, 3) for c in chords})

    # Repeat/crop the 16-step pattern to the bar length (so 3/4 works roughly too).
    def tile(pattern: list[int]) -> list[int]:
        # stretch/crop a 16-step pattern to the bar length (handles 3/4, 6/8 roughly)
        return [pattern[i % 16] for i in range(steps_per_bar)]

    notes = []
    # THE WORKING GRID: grid[lane][bar][step] = velocity (0 = silent).
    # Toms and crash lanes exist for fills/phrase starts even if the style lacks them.
    grid = {lane: [[0] * steps_per_bar for _ in range(n_bars)] for lane in lanes + ["crash", "tom_high", "tom_mid", "tom_low"]}

    # FILLS: in the last bar of every progression cycle (bar 4, 8, 12... when the
    # period is 4), plus always the very last bar so the loop restarts cleanly.
    # Skipped if the prompt says "no fills".
    fills_at = set()
    if not cfg["no_fills"] and n_bars > 1:
        for b in range(n_bars):
            if (b + 1) % period == 0 and b != n_bars - 1:
                fills_at.add(b)
        if n_bars >= 2:
            fills_at.add(n_bars - 1)  # turnaround fill at the very end so the loop restarts cleanly

    # Higher energy = harder hits: velocity x0.785 at energy 0.1 up to x1.1 at 1.0.
    vel_scale = 0.75 + 0.35 * e
    # BUILD EVERY BAR. Copy the style pattern into each bar, with each hit's velocity
    # x a random 0.92-1.05 so no two bars are identical (sounds less copy-pasted).
    # "minimal"/"sparse" in the prompt keeps only hi-hats that fall on the beat.
    for b in range(n_bars):
        for lane in lanes:
            pat = tile(st[lane])
            for s in range(steps_per_bar):
                v = pat[s]
                if v and cfg["minimal"] and lane in ("hat", "shaker") and s % 4 != 0:
                    v = 0
                if v:
                    grid[lane][b][s] = int(min(127, v * vel_scale * rng.uniform(0.92, 1.05)))
        # High energy (>= 0.65) or "busy": randomly add 16th-note hi-hats in the gaps,
        # and sometimes an extra kick on step 6, 7, 14 or 15.
        # energy-driven additions
        if e >= 0.65 or cfg["busy"]:
            for s in range(1, steps_per_bar, 2):  # sixteenth hats
                if "hat" in grid and grid["hat"][b][s] == 0 and rng.random() < (e - 0.4):
                    grid["hat"][b][s] = int(45 * vel_scale)
            if "kick" in grid and rng.random() < e - 0.3:
                s = rng.choice([6, 7, 14, 15]) % steps_per_bar
                if grid["kick"][b][s] == 0:
                    grid["kick"][b][s] = int(85 * vel_scale)
        # Ghost notes: very quiet snare taps (velocity 25-40) between the main hits,
        # for styles where drummers do that (funk, hip-hop, pop, rock, lo-fi).
        if e >= 0.45 and "snare" in grid and cfg["style"] in ("funk", "hiphop", "pop", "rock", "lofi"):
            for s in (7, 9, 15):  # ghost notes
                if s < steps_per_bar and grid["snare"][b][s] == 0 and rng.random() < 0.35 * e:
                    grid["snare"][b][s] = rng.randint(25, 40)
        # Trap: a 4-note hi-hat roll at 32nd-note speed, getting louder, once per bar.
        if cfg["style"] == "trap" and "hat" in grid:  # hi-hat rolls
            s0 = rng.choice([10, 14, 6])
            grid.setdefault("hat_roll", [[0] * (steps_per_bar * 2) for _ in range(n_bars)])
            for k in range(4):
                idx = s0 * 2 + k
                if idx < steps_per_bar * 2:
                    grid["hat_roll"][b][idx] = 60 + k * 10
        # Crash cymbal on beat 1 of every new progression cycle (skipped on the very
        # first bar when energy is low, so a chill track doesn't start with a crash).
        # phrase starts: crash
        if b % period == 0:
            grid["crash"][b][0] = int(110 * vel_scale) if b > 0 or e > 0.4 else 0
        # fills
        if b in fills_at:
            _fill(grid, b, steps_per_bar, cfg["style"], e, rng)

    # FOLLOW THE CHORDS: if a chord changes between beats (not on a beat), put a kick
    # right there. divmod splits the change time into (bar, position in bar).
    # kick anticipations on off-beat chord changes
    antic = 0
    for cp in change_points:
        b, within = divmod(cp, beats_per_bar)
        b = int(b)
        s = int(round(within * steps_per_beat))
        if 0 <= b < n_bars and s % steps_per_beat != 0 and "kick" in grid:
            grid["kick"][b][s] = max(grid["kick"][b][s], int(100 * vel_scale))
            antic += 1

    explain.append(f"Your progression repeats every **{period} bar{'s' if period > 1 else ''}**, so a crash cymbal marks each new cycle"
                   + (f" and there's a **drum fill** at the end of each cycle ({'bars' if len(fills_at) > 1 else 'bar'} {', '.join(str(b+1) for b in sorted(fills_at))})." if fills_at else "."))
    if antic:
        explain.append(f"{antic} chord change{'s land' if antic > 1 else ' lands'} between beats, so I added a kick there to push the change.")
    explain.append("Each bar has small random differences in loudness and extra notes, so it doesn't sound copy-pasted.")

    # GRID -> NOTES. Every non-zero cell becomes a note: pitch from GM_DRUM,
    # start time = bar x beats_per_bar + step x 0.25 (in beats).
    for lane, bars_ in grid.items():
        if lane == "hat_roll":
            for b, row in enumerate(bars_):
                for i, v in enumerate(row):
                    if v:
                        notes.append({"p": GM_DRUM["hat"], "s": b * beats_per_bar + i * step / 2, "d": step / 2, "v": v})
            continue
        pitch = GM_DRUM[lane]
        for b, row in enumerate(bars_):
            for s, v in enumerate(row):
                if v:
                    # SWING: every second note on the swing grid (the off-beat of each pair) is
                    # delayed by grid x (2 x swing - 1). At 66% swing on 16ths: 0.25 x 0.32 = 0.08 beats late.
                    t = b * beats_per_bar + s * step
                    if swing > 0.5:
                        # 0.5 = straight, 0.66 = triplet. Off-beats move to pair_start + 2*grid*swing.
                        g = swing_grid
                        pos = (s * step) / g
                        if abs(pos - round(pos)) < 1e-6 and int(round(pos)) % 2 == 1:
                            t += g * (2 * swing - 1)
                    notes.append({"p": pitch, "s": round(t, 4), "d": step, "v": int(v)})

    # Return the track in the same shape as every other track in the app, plus the
    # settings and the explanation. grid_lanes lets the UI draw the drum grid rows.
    notes.sort(key=lambda n: (n["s"], n["p"]))
    track = {"name": f"Drums – {st['label']}", "role": "drums", "program": kit_prog, "is_drum": True,
             "notes": notes, "swing": swing, "swing_grid": swing_grid}
    return {"track": track, "bpm": tempo, "style": cfg["style"], "style_label": st["label"], "energy": e,
            "swing": swing, "kit": kit_key, "bars": n_bars, "explain": explain,
            "grid_lanes": [l for l in grid if l != "hat_roll"]}


# DRUM FILL in bar b: clear the cymbals for the last beat (4 steps), or the last
# 2 beats when energy > 0.7, then:
#   house/trap -> a snare roll that gets louder (build-up)
#   others     -> snare, high tom, mid tom, low tom going down, getting louder,
#                 with a few hits randomly skipped (85% chance each) so it's not robotic.
def _fill(grid, b, spb, style, e, rng):
    """Replace the last beat (or two, at high energy) with a tom/snare fill."""
    length = 8 if e > 0.7 else 4
    start = spb - length
    for lane in ("hat", "open_hat", "ride", "shaker"):
        if lane in grid:
            for s in range(start, spb):
                grid[lane][b][s] = 0
    if style in ("house", "trap"):
        # build-up snare roll for electronic styles
        lane = "snare" if "snare" in grid else "clap"
        for i, s in enumerate(range(start, spb)):
            grid[lane][b][s] = int(60 + 60 * i / length)
        return
    seq = ["snare", "snare", "tom_high", "tom_high", "tom_mid", "tom_mid", "tom_low", "tom_low"][-length:]
    for i, s in enumerate(range(start, spb)):
        lane = seq[i]
        if lane not in grid:
            grid[lane] = [[0] * spb for _ in range(len(grid["kick"]))]
        if rng.random() < 0.85 or i == 0:
            grid[lane][b][s] = int(75 + 40 * i / length)
