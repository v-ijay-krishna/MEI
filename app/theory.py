# ==========================================================================
# theory.py  -  MUSIC THEORY TOOLBOX
# ==========================================================================
# WHAT TO SAY: "Everything the app knows about harmony lives here: reading
# chord symbols, naming a chord from notes, finding the key, and choosing
# smooth voicings. It's pure Python + numpy, no audio, no web."
#
# Two ideas used everywhere in this file:
#  1. PITCH CLASS = a note name ignoring the octave, as a number 0-11:
#     C=0 C#=1 D=2 Eb=3 E=4 F=5 F#=6 G=7 Ab=8 A=9 Bb=10 B=11.
#     For a MIDI note number, pitch class = note % 12 (middle C 60 % 12 = 0).
#  2. TIME IS IN BEATS (quarter notes), never seconds, inside the app.
"""Music theory helpers: chord parsing/naming, scales, key detection, voice leading.

Time unit everywhere in this project is BEATS (quarter notes). Seconds only
appear at the audio boundary (chords_audio.py) and in the MIDI writer.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict

import numpy as np

# Display spelling: the most common pop/jazz spelling of each pitch class.
# Index in this list = pitch class. We spell black keys the most common way
# in pop/jazz (Eb, Ab, Bb rather than D#, G#, A#).
NOTE_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
# Same key on the piano, different name (Db and C# are the same note).
# Converts any spelling to the one used in NOTE_NAMES.
ENHARMONIC = {"Db": "C#", "D#": "Eb", "Gb": "F#", "G#": "Ab", "A#": "Bb", "Cb": "B", "Fb": "E", "E#": "F", "B#": "C"}

# Chord qualities as intervals (semitones above root). Order matters for naming ties:
# simpler chords first so a plain triad is not named as an extended chord.
# THE CHORD DICTIONARY. Each chord type = the semitone distances from its root.
#   major ""  = [0, 4, 7]  -> root, major 3rd (+4), perfect 5th (+7)
#   minor "m" = [0, 3, 7]  -> the 3rd is one semitone lower (+3)
#   "7"       = major + a minor 7th (+10);  "maj7" = major + major 7th (+11)
# So C major = 0,4,7 = C,E,G and A minor = 9,12,16 -> pitch classes 9,0,4 = A,C,E.
# This one table drives parsing, naming and voicing of all 18 chord types.
CHORD_QUALITIES: dict[str, list[int]] = {
    "": [0, 4, 7],
    "m": [0, 3, 7],
    "5": [0, 7],
    "dim": [0, 3, 6],
    "aug": [0, 4, 8],
    "sus2": [0, 2, 7],
    "sus4": [0, 5, 7],
    "7": [0, 4, 7, 10],
    "maj7": [0, 4, 7, 11],
    "m7": [0, 3, 7, 10],
    "m7b5": [0, 3, 6, 10],
    "dim7": [0, 3, 6, 9],
    "6": [0, 4, 7, 9],
    "m6": [0, 3, 7, 9],
    "add9": [0, 2, 4, 7],
    "9": [0, 2, 4, 7, 10],
    "maj9": [0, 2, 4, 7, 11],
    "m9": [0, 2, 3, 7, 10],
}
# Musicians write the same chord many ways (Cmaj7 = CM7 = CΔ, Cm = Cmin = C-).
# This maps every alternative spelling to our standard name.
QUALITY_ALIASES = {
    "maj": "", "M": "", "min": "m", "-": "m", "mi": "m", "M7": "maj7", "Δ": "maj7", "Δ7": "maj7",
    "min7": "m7", "-7": "m7", "ø": "m7b5", "ø7": "m7b5", "o": "dim", "°": "dim", "o7": "dim7",
    "°7": "dim7", "+": "aug", "sus": "sus4", "dom7": "7", "min6": "m6", "min9": "m9",
}

# Major and natural-minor scales as semitone steps from the tonic.
# C major = C D E F G A B; A minor = A B C D E F G (same notes, different home).
SCALES = {
    "major": [0, 2, 4, 5, 7, 9, 11],
    "minor": [0, 2, 3, 5, 7, 8, 10],
}

# Krumhansl-Kessler key profiles
# Krumhansl-Kessler key profiles (from 1980s music-psychology listening tests):
# how strongly each of the 12 notes "belongs" to a major / minor key, starting
# from the tonic. The tonic (6.35) and the 5th (5.19) score highest.
# Correlating a song's note counts with these, rotated to all 24 keys, is the
# classic way to guess the key.
KK_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KK_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


# THE CHORD OBJECT used across the whole app. @dataclass auto-writes the
# __init__ for us, so Chord(9, "m", 0, 4) = A minor, starting at beat 0, 4 beats long.
@dataclass
class Chord:
    root: int                 # pitch class 0-11
    quality: str              # key into CHORD_QUALITIES
    start: float              # beats
    dur: float                # beats
    bass: int | None = None   # pitch class of slash bass, if any
    pitches: list[int] = field(default_factory=list)  # concrete MIDI pitches if known

    @property
    # Human-readable name: root letter + quality (+ "/bass" for slash chords).
    # Chord(9, "m", ..., bass=4).name -> "Am/E"
    def name(self) -> str:
        n = NOTE_NAMES[self.root] + self.quality
        if self.bass is not None and self.bass != self.root:
            n += "/" + NOTE_NAMES[self.bass]
        return n

    @property
    # The chord's pitch classes: add each interval to the root, wrap around 12.
    # Am -> 9+0, 9+3, 9+7 = 9, 12, 16 -> % 12 -> [9, 0, 4] (A, C, E)
    def pcs(self) -> list[int]:
        return [(self.root + i) % 12 for i in CHORD_QUALITIES[self.quality]]

    # Chord -> dict for JSON (adds "name" so the browser doesn't need theory code).
    def to_dict(self) -> dict:
        d = asdict(self)
        d["name"] = self.name
        return d

    @staticmethod
    # dict from the browser's JSON -> Chord object.
    def from_dict(d: dict) -> "Chord":
        return Chord(root=int(d["root"]), quality=d.get("quality", ""), start=float(d["start"]),
                     dur=float(d["dur"]), bass=d.get("bass"), pitches=list(d.get("pitches") or []))


# "F#" / "Gb" / "f#" -> 6. Capitalises, fixes enharmonic spelling, looks it up.
def note_to_pc(name: str) -> int:
    name = name.strip()
    name = name[0].upper() + name[1:]
    name = ENHARMONIC.get(name, name)
    if name not in NOTE_NAMES:
        raise ValueError(f"Unknown note name: {name}")
    return NOTE_NAMES.index(name)


# Regular expression that splits a chord symbol into 4 parts:
#   ([A-Ga-g])        the root letter            e.g. F
#   ([#b]?)           optional sharp/flat        e.g. #
#   ([^/]*?)          the quality text           e.g. m7
#   (?:/([A-Ga-g][#b]?))?  optional "/bass"      e.g. /C#
# So "F#m7/C#" -> ("F", "#", "m7", "C#").
_CHORD_RE = re.compile(r"^([A-Ga-g])([#b]?)([^/]*?)(?:/([A-Ga-g][#b]?))?$")


# Chord symbol text -> (root pitch class, quality, bass pitch class or None).
# Raises ValueError with a readable message if the symbol isn't understood.
def parse_chord_symbol(sym: str) -> tuple[int, str, int | None]:
    """'F#m7/C#' -> (6, 'm7', 1)."""
    m = _CHORD_RE.match(sym.strip())
    if not m:
        raise ValueError(f"Can't read chord '{sym}'")
    root = note_to_pc(m.group(1) + m.group(2))
    q = m.group(3).strip()
    q = QUALITY_ALIASES.get(q, q)
    if q not in CHORD_QUALITIES:
        raise ValueError(f"Unknown chord quality '{m.group(3)}' in '{sym}'")
    bass = note_to_pc(m.group(4)) if m.group(4) else None
    return root, q, bass


# TYPED PROGRESSION -> list of Chord with start times.
# Splits on spaces, | or commas. Duration rules:
#   "C"    = 1 bar (beats_per_bar beats, usually 4)
#   "C*2"  = 2 bars        "C:2" = 2 beats
# t is a running clock in beats: each chord starts where the previous ended.
def parse_progression(text: str, beats_per_bar: int = 4) -> list[Chord]:
    """Parse text like 'C G Am F', 'C | G/B | Am7 | Fmaj7', 'C*2 G Am F' (x2 = two bars),
    or 'C:2 G:2' (':2' = two beats). Default: one chord per bar."""
    tokens = [t for t in re.split(r"[\s|,]+", text.strip()) if t]
    chords, t = [], 0.0
    for tok in tokens:
        dur = float(beats_per_bar)
        if "*" in tok:
            tok, mult = tok.split("*", 1)
            dur = beats_per_bar * float(mult)
        elif ":" in tok:
            tok, beats = tok.split(":", 1)
            dur = float(beats)
        root, q, bass = parse_chord_symbol(tok)
        chords.append(Chord(root, q, t, dur, bass))
        t += dur
    if not chords:
        raise ValueError("No chords found")
    return chords


# NAME A CHORD FROM NOTES  (template matching / brute-force scoring)
# weights = 12 numbers: how much of each pitch class is sounding.
# We try EVERY root (12) x EVERY chord type (18) = 216 candidates and keep the
# best score. For each candidate "template" (1 where the chord has a note):
#   inside  = played notes that ARE in the chord       -> reward
#   outside = played notes that are NOT in the chord   -> penalty x1.2
#   missing = chord notes you did NOT play             -> penalty x0.9
#   -0.05 per chord note  -> prefer the simpler name (C, not C6 or Cadd9)
#   +0.35 if the lowest note is this root (bass note is usually the root)
# WHAT TO SAY: "It's a scoring function: reward notes that fit, punish notes
# that don't, punish missing ones, and prefer simple names."
def name_chord_from_pcs(weights: np.ndarray, lowest_pc: int | None = None) -> tuple[int, str, float]:
    """Best (root, quality, score) for a 12-dim pitch-class weight vector.
    Score = template match minus a penalty for template notes that are missing and
    for energy outside the template. The lowest note gets a small root bonus."""
    w = np.asarray(weights, float)
    if w.sum() <= 0:
        return 0, "", 0.0
    # Normalise so the loudest pitch class = 1.0 (makes scores comparable).
    w = w / w.max()
    best = (0, "", -1e9)
    for root in range(12):
        for q, ivs in CHORD_QUALITIES.items():
            tpl = np.zeros(12)
            tpl[[(root + i) % 12 for i in ivs]] = 1
            inside = (w * tpl).sum()
            outside = (w * (1 - tpl)).sum()
            missing = ((tpl == 1) & (w < 0.15)).sum()
            score = inside - 1.2 * outside - 0.9 * missing - 0.05 * len(ivs)
            # C6 (C E G A) has the same notes as Am7 (A C E G). Prefer the more common name.
            if q in ("6", "m6"):  # same notes as a m7 / m7b5 inversion; prefer the more common name
                score -= 0.1
            if lowest_pc is not None and lowest_pc == root:
                score += 0.35
            if score > best[2]:
                best = (root, q, score)
    return best


# KEY FROM A NOTE HISTOGRAM (Krumhansl-Schmuckler algorithm), used for audio.
# For each of 24 keys: rotate the profile so it starts on that tonic
# (np.roll), and measure the correlation with the song's 12 note amounts.
# Highest correlation = most likely key. Returns (tonic, mode, correlation).
def detect_key(pc_hist: np.ndarray) -> tuple[int, str, float]:
    """Krumhansl-Schmuckler. Returns (tonic_pc, 'major'|'minor', correlation)."""
    h = np.asarray(pc_hist, float)
    if h.sum() == 0:
        return 0, "major", 0.0
    best = (0, "major", -2.0)
    for tonic in range(12):
        for mode, prof in (("major", KK_MAJOR), ("minor", KK_MINOR)):
            r = np.corrcoef(h, np.roll(prof, tonic))[0, 1]
            if r > best[2]:
                best = (tonic, mode, float(r))
    return best


# KEY FROM A CHORD LIST (used for MIDI / typed chords). Smarter than just
# counting notes, because C major and A minor use EXACTLY the same notes; only
# musical context tells them apart. So for each of the 24 keys we score:
#   3.0 x fit          share of chord notes that are inside the key's scale
#   1.0 x tonic_share  how much of the time the home chord (I or i) plays
#   0.5 if the FIRST chord is the home chord, 0.4 if the LAST one is
#   0.15 if there's a V (dominant) chord, which "pulls" home to the tonic
#   0.2 x Krumhansl correlation, as a tie-breaker
# Tests check "C G Am F" -> C major and "Am F C G" -> A minor.
def key_from_chords(chords: list[Chord]) -> tuple[int, str, float]:
    """Key from a chord list. Score every major/minor key by (a) how many chord notes fit
    its scale, (b) whether the tonic chord appears, especially first or last, (c) whether a
    dominant (V) chord leads home. Pitch-class correlation (Krumhansl) breaks ties."""
    if not chords:
        return 0, "major", 0.0
    # Note histogram: for each chord, add its duration to each of its pitch classes.
    h = np.zeros(12)
    for c in chords:
        for pc in c.pcs:
            h[pc] += c.dur
    total = sum(c.dur for c in chords)
    best = (0, "major", -1e9)
    for tonic in range(12):
        for mode in ("major", "minor"):
            # The 7 notes of this candidate key, and what fraction of chord notes fit it
            # (weighted by how long each chord lasts).
            sc = set(scale_pcs(tonic, mode))
            fit = sum(c.dur * sum(pc in sc for pc in c.pcs) / len(c.pcs) for c in chords) / total
            # Which chord types count as the "home" chord for major vs minor keys.
            tonic_q = ("", "maj7", "6", "add9", "maj9", "5") if mode == "major" else ("m", "m7", "m9", "m6", "5")
            is_tonic = [c.root == tonic and c.quality in tonic_q for c in chords]
            tonic_share = sum(c.dur for c, t in zip(chords, is_tonic) if t) / total
            score = 3.0 * fit + 1.0 * tonic_share + 0.5 * is_tonic[0] + 0.4 * is_tonic[-1]
            # The dominant (V) is 7 semitones above the tonic (G in C major, E in A minor).
            dom = (tonic + 7) % 12
            if any(c.root == dom and c.quality in ("", "7", "9") for c in chords):
                score += 0.15
            r = np.corrcoef(h, np.roll(KK_MAJOR if mode == "major" else KK_MINOR, tonic))[0, 1]
            score += 0.2 * r
            if score > best[2]:
                best = (tonic, mode, float(score))
    return best


# (9, "minor") -> "A minor"
def key_name(tonic: int, mode: str) -> str:
    return f"{NOTE_NAMES[tonic]} {mode}"


# The 7 pitch classes of a key: C major -> [0, 2, 4, 5, 7, 9, 11].
def scale_pcs(tonic: int, mode: str) -> list[int]:
    return [(tonic + i) % 12 for i in SCALES[mode]]


# The 7 chords built on each step of the scale, by stacking every other scale
# note (1-3-5). The distances decide the type: (4,7)=major, (3,7)=minor,
# (3,6)=diminished. C major -> C, Dm, Em, F, G, Am, Bdim (I ii iii IV V vi vii°).
def diatonic_chords(tonic: int, mode: str) -> list[str]:
    """Triads built on each scale degree (used by the UI's quick-chord buttons)."""
    sc = scale_pcs(tonic, mode)
    out = []
    for d in range(7):
        r, third, fifth = sc[d], sc[(d + 2) % 7], sc[(d + 4) % 7]
        iv = ((third - r) % 12, (fifth - r) % 12)
        q = {(4, 7): "", (3, 7): "m", (3, 6): "dim", (4, 8): "aug"}.get(iv, "")
        out.append(NOTE_NAMES[r] + q)
    return out


# VOICE LEADING: choose WHICH exact notes to play for a chord so it moves
# smoothly from the previous one, like a pianist who keeps their hand in place.
# 1. Drop the 5th from 5-note chords (keeps pads clean, max 4 notes).
# 2. Build every inversion (root position, 1st, 2nd...) in every octave 3-6,
#    stacking notes upward, and keep those inside the range [low, high].
# 3. If there was a previous chord, pick the candidate where each note moves
#    the least to its nearest previous note, plus a small penalty for drifting
#    up or down overall (0.3 x change in average pitch).
# 4. For the first chord, pick the one centred nearest MIDI 62 (around D4).
def voice_chord(chord: Chord, prev: list[int] | None, low: int = 52, high: int = 76) -> list[int]:
    """Pick a close-position voicing within [low, high] that moves least from prev."""
    pcs = chord.pcs
    if len(pcs) > 4:  # drop the 5th from 5-note chords to keep pads clean
        pcs = [p for i, p in enumerate(pcs) if i != 2][:4]
    candidates = []
    for inv in range(len(pcs)):
        order = pcs[inv:] + pcs[:inv]
        for base_oct in range(3, 7):
            notes, last = [], None
            for pc in order:
                n = base_oct * 12 + pc
                while last is not None and n <= last:
                    n += 12
                notes.append(n)
                last = n
            if notes[0] >= low and notes[-1] <= high:
                candidates.append(notes)
    # Fallback that should rarely happen: plain root-position notes around middle C.
    if not candidates:
        candidates = [[60 + ((pc - 0) % 12) for pc in sorted(pcs)]]
    if prev:
        pm = np.mean(prev)
        return min(candidates, key=lambda v: sum(min(abs(n - p) for p in prev) for n in v) + 0.3 * abs(np.mean(v) - pm))
    return min(candidates, key=lambda v: abs(np.mean(v) - 62))
