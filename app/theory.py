"""Music theory helpers: chord parsing/naming, scales, key detection, voice leading.

Time unit everywhere in this project is BEATS (quarter notes). Seconds only
appear at the audio boundary (chords_audio.py) and in the MIDI writer.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict

import numpy as np

# Display spelling: the most common pop/jazz spelling of each pitch class.
NOTE_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
ENHARMONIC = {"Db": "C#", "D#": "Eb", "Gb": "F#", "G#": "Ab", "A#": "Bb", "Cb": "B", "Fb": "E", "E#": "F", "B#": "C"}

# Chord qualities as intervals (semitones above root). Order matters for naming ties:
# simpler chords first so a plain triad is not named as an extended chord.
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
QUALITY_ALIASES = {
    "maj": "", "M": "", "min": "m", "-": "m", "mi": "m", "M7": "maj7", "Δ": "maj7", "Δ7": "maj7",
    "min7": "m7", "-7": "m7", "ø": "m7b5", "ø7": "m7b5", "o": "dim", "°": "dim", "o7": "dim7",
    "°7": "dim7", "+": "aug", "sus": "sus4", "dom7": "7", "min6": "m6", "min9": "m9",
}

SCALES = {
    "major": [0, 2, 4, 5, 7, 9, 11],
    "minor": [0, 2, 3, 5, 7, 8, 10],
}

# Krumhansl-Kessler key profiles
KK_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KK_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


@dataclass
class Chord:
    root: int                 # pitch class 0-11
    quality: str              # key into CHORD_QUALITIES
    start: float              # beats
    dur: float                # beats
    bass: int | None = None   # pitch class of slash bass, if any
    pitches: list[int] = field(default_factory=list)  # concrete MIDI pitches if known

    @property
    def name(self) -> str:
        n = NOTE_NAMES[self.root] + self.quality
        if self.bass is not None and self.bass != self.root:
            n += "/" + NOTE_NAMES[self.bass]
        return n

    @property
    def pcs(self) -> list[int]:
        return [(self.root + i) % 12 for i in CHORD_QUALITIES[self.quality]]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["name"] = self.name
        return d

    @staticmethod
    def from_dict(d: dict) -> "Chord":
        return Chord(root=int(d["root"]), quality=d.get("quality", ""), start=float(d["start"]),
                     dur=float(d["dur"]), bass=d.get("bass"), pitches=list(d.get("pitches") or []))


def note_to_pc(name: str) -> int:
    name = name.strip()
    name = name[0].upper() + name[1:]
    name = ENHARMONIC.get(name, name)
    if name not in NOTE_NAMES:
        raise ValueError(f"Unknown note name: {name}")
    return NOTE_NAMES.index(name)


_CHORD_RE = re.compile(r"^([A-Ga-g])([#b]?)([^/]*?)(?:/([A-Ga-g][#b]?))?$")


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


def name_chord_from_pcs(weights: np.ndarray, lowest_pc: int | None = None) -> tuple[int, str, float]:
    """Best (root, quality, score) for a 12-dim pitch-class weight vector.
    Score = template match minus a penalty for template notes that are missing and
    for energy outside the template. The lowest note gets a small root bonus."""
    w = np.asarray(weights, float)
    if w.sum() <= 0:
        return 0, "", 0.0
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
            if q in ("6", "m6"):  # same notes as a m7 / m7b5 inversion; prefer the more common name
                score -= 0.1
            if lowest_pc is not None and lowest_pc == root:
                score += 0.35
            if score > best[2]:
                best = (root, q, score)
    return best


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


def key_from_chords(chords: list[Chord]) -> tuple[int, str, float]:
    """Key from a chord list. Score every major/minor key by (a) how many chord notes fit
    its scale, (b) whether the tonic chord appears, especially first or last, (c) whether a
    dominant (V) chord leads home. Pitch-class correlation (Krumhansl) breaks ties."""
    if not chords:
        return 0, "major", 0.0
    h = np.zeros(12)
    for c in chords:
        for pc in c.pcs:
            h[pc] += c.dur
    total = sum(c.dur for c in chords)
    best = (0, "major", -1e9)
    for tonic in range(12):
        for mode in ("major", "minor"):
            sc = set(scale_pcs(tonic, mode))
            fit = sum(c.dur * sum(pc in sc for pc in c.pcs) / len(c.pcs) for c in chords) / total
            tonic_q = ("", "maj7", "6", "add9", "maj9", "5") if mode == "major" else ("m", "m7", "m9", "m6", "5")
            is_tonic = [c.root == tonic and c.quality in tonic_q for c in chords]
            tonic_share = sum(c.dur for c, t in zip(chords, is_tonic) if t) / total
            score = 3.0 * fit + 1.0 * tonic_share + 0.5 * is_tonic[0] + 0.4 * is_tonic[-1]
            dom = (tonic + 7) % 12
            if any(c.root == dom and c.quality in ("", "7", "9") for c in chords):
                score += 0.15
            r = np.corrcoef(h, np.roll(KK_MAJOR if mode == "major" else KK_MINOR, tonic))[0, 1]
            score += 0.2 * r
            if score > best[2]:
                best = (tonic, mode, float(score))
    return best


def key_name(tonic: int, mode: str) -> str:
    return f"{NOTE_NAMES[tonic]} {mode}"


def scale_pcs(tonic: int, mode: str) -> list[int]:
    return [(tonic + i) % 12 for i in SCALES[mode]]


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
    if not candidates:
        candidates = [[60 + ((pc - 0) % 12) for pc in sorted(pcs)]]
    if prev:
        pm = np.mean(prev)
        return min(candidates, key=lambda v: sum(min(abs(n - p) for p in prev) for n in v) + 0.3 * abs(np.mean(v) - pm))
    return min(candidates, key=lambda v: abs(np.mean(v) - 62))
