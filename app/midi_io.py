# ==========================================================================
# midi_io.py  -  MIDI FILES IN AND OUT
# ==========================================================================
# WHAT TO SAY: "MIDI isn't sound, it's a list of note instructions. This file
# converts between .mid files and our simple internal track format, and works
# out chords and track roles from raw notes."
#
# pretty_midi (a library) reads/writes .mid files and gives times in SECONDS.
# We convert to BEATS: beats = seconds / seconds_per_beat, where
# seconds_per_beat = 60 / BPM (at 120 BPM one beat = 0.5 s).
"""MIDI <-> internal track format.

Track dict:
  {"name": str, "role": "drums|bass|chords|pad|arp|melody|other",
   "program": int (GM program, or GM drum-kit number for drums),
   "is_drum": bool,
   "notes": [{"p": pitch, "s": start_beats, "d": dur_beats, "v": velocity}]}
"""
from __future__ import annotations

import io

import numpy as np
import pretty_midi

from .theory import Chord, name_chord_from_pcs

# General MIDI drum map: on the drum channel, the note number picks the drum.
# 36 = kick, 38 = snare, 42 = closed hi-hat, 46 = open hat, 49 = crash, 51 = ride...
# Every DAW and drum plugin understands these numbers.
GM_DRUM = {"kick": 36, "snare": 38, "rim": 37, "clap": 39, "hat": 42, "pedal_hat": 44, "open_hat": 46,
           "tom_low": 45, "tom_mid": 47, "tom_high": 50, "crash": 49, "ride": 51, "ride_bell": 53,
           "shaker": 70, "cowbell": 56}


# Read a .mid file (as bytes) -> (tracks, bpm, beats_per_bar).
# io.BytesIO wraps the bytes so pretty_midi can read them like a file.
# Known limitation: only the FIRST tempo is used (tempo changes are ignored).
def read_midi(data: bytes) -> tuple[list[dict], float, int]:
    """Return (tracks, bpm, beats_per_bar). Uses the first tempo; tempo changes are ignored
    (fine for loops / chord files; stated limitation)."""
    pm = pretty_midi.PrettyMIDI(io.BytesIO(data))
    tempi = pm.get_tempo_changes()[1]
    bpm = float(tempi[0]) if len(tempi) else 120.0
    bpb = pm.time_signature_changes[0].numerator if pm.time_signature_changes else 4
    # spb = seconds per beat. Dividing a time in seconds by spb gives beats.
    spb = 60.0 / bpm
    tracks = []
    # Each instrument (track) becomes our track dict, skipping empty ones.
    # Notes are sorted by time then pitch; times rounded to 4 decimals.
    for inst in pm.instruments:
        if not inst.notes:
            continue
        notes = [{"p": n.pitch, "s": round(n.start / spb, 4), "d": round((n.end - n.start) / spb, 4),
                  "v": n.velocity} for n in sorted(inst.notes, key=lambda n: (n.start, n.pitch))]
        tracks.append({"name": inst.name or ("Drums" if inst.is_drum else pretty_midi.program_to_instrument_name(inst.program)),
                       "role": guess_role(inst.is_drum, notes), "program": inst.program,
                       "is_drum": inst.is_drum, "notes": notes})
    return tracks, round(bpm, 2), bpb


# Guess what a track IS, so a half-finished project knows what's missing:
#   drum channel                                   -> "drums"
#   poly = notes / distinct start times >= 2.2     -> "chords" (many notes at once)
#   median pitch below 50 (about D3)               -> "bass"
#   otherwise                                      -> "melody"
def guess_role(is_drum: bool, notes: list[dict]) -> str:
    if is_drum:
        return "drums"
    if not notes:
        return "other"
    pitches = np.array([n["p"] for n in notes])
    starts = np.array([n["s"] for n in notes])
    poly = len(notes) / max(1, len(np.unique(np.round(starts, 2))))
    if poly >= 2.2:
        return "chords"
    if np.median(pitches) < 50:
        return "bass"
    return "melody"


# WORK OUT THE CHORD PROGRESSION FROM RAW NOTES.
# 1. Ignore drums. Prefer chords/pad/bass tracks, because melody notes passing
#    by would add "wrong" notes. If there's no chord track, use everything.
# 2. Slice time into half-beat pieces (grid = 0.5 beats).
# 3. For each slice, add up which pitch classes sound, weighted by how long they
#    overlap the slice and how hard they're played (velocity / 127).
# 4. Name each slice with theory.name_chord_from_pcs.
# 5. Merge neighbouring slices with the same name; absorb anything shorter than
#    1 beat (min_len) into its neighbour, so passing notes don't become chords.
def chords_from_tracks(tracks: list[dict], grid: float = 0.5, min_len: float = 1.0) -> list[Chord]:
    """Infer a chord timeline from (non-drum) notes. Slices time on a grid, names each slice
    by template matching, merges equal neighbours and absorbs very short blips."""
    pitched = [t for t in tracks if not t["is_drum"]]
    harmonic = [t for t in pitched if t["role"] in ("chords", "pad", "bass")]
    # Prefer chord/pad/bass parts for naming: melody notes passing through would add wrong tones.
    use = harmonic if any(t["role"] in ("chords", "pad") for t in harmonic) else pitched
    notes = [n for t in use for n in t["notes"]]
    if not notes:
        return []
    end = max(n["s"] + n["d"] for n in notes)
    n_slices = int(np.ceil(end / grid))
    names: list[tuple[int, str, int | None]] = []
    for i in range(n_slices):
        a, b = i * grid, (i + 1) * grid
        w = np.zeros(12)
        sounding = []
        for n in notes:
            # ov = overlap between this note and the slice [a, b) in beats (<= 0 = not sounding).
            ov = min(b, n["s"] + n["d"]) - max(a, n["s"])
            if ov > 1e-6:
                w[n["p"] % 12] += ov * (n["v"] / 127)
                sounding.append(n["p"])
        if w.sum() == 0:
            names.append((-1, "", None))
            continue
        ps = sorted(set(sounding))
        # A separate bass note (>= a 4th below the rest) counts as the bass; otherwise it's just an inversion.
        # Slash-chord check: only count a separate bass note if it's clearly below the
        # rest (gap of 8+ semitones, or 5+ when the bass is low, under MIDI 50).
        # Otherwise it's just an inversion and we name the chord normally.
        gap = ps[1] - ps[0] if len(ps) > 1 else 0
        sep_bass = ps[0] % 12 if gap >= 8 or (gap >= 5 and ps[0] < 50) else None
        root, q, _ = name_chord_from_pcs(w, sep_bass)
        names.append((root, q, sep_bass))
    # segs entries are [root, quality, start, duration, bass].
    # merge runs
    segs = []
    for i, (r, q, lo) in enumerate(names):
        if segs and segs[-1][0] == r and segs[-1][1] == q:
            segs[-1][3] += grid
        else:
            segs.append([r, q, i * grid, grid, lo])
    # root == -1 means silence in that slice: extend the previous chord over it.
    # absorb short segments into the previous one (or next if first)
    cleaned = []
    for s in segs:
        if s[0] == -1:
            if cleaned:
                cleaned[-1][3] += s[3]
            continue
        if s[3] < min_len and cleaned:
            cleaned[-1][3] += s[3]
            continue
        if cleaned and cleaned[-1][0] == s[0] and cleaned[-1][1] == s[1]:
            cleaned[-1][3] += s[3]
            continue
        cleaned.append(s)
    out = []
    # Keep the slash bass only if it's a chord-ish note (3rd, 5th or 7th of the root).
    for r, q, st, du, lo in cleaned:
        bass = lo if lo is not None and lo != r and lo in [(r + i) % 12 for i in (3, 4, 7, 10)] else None
        out.append(Chord(r, q, round(st, 3), round(du, 3), bass))
    return out


# Turn a chord list into a playable "Chords" track, using voice leading so each
# chord flows smoothly into the next. Slash bass notes are added low (octave 2/3).
# All notes velocity 80, held for the whole chord.
def chord_track(chords: list[Chord], name: str = "Chords") -> dict:
    from .theory import voice_chord
    notes, prev = [], None
    for c in chords:
        v = c.pitches or voice_chord(c, prev)
        prev = v
        for p in v:
            notes.append({"p": p, "s": c.start, "d": c.dur, "v": 80})
        if c.bass is not None:
            notes.append({"p": 36 + c.bass if 36 + c.bass < min(v) else 24 + c.bass, "s": c.start, "d": c.dur, "v": 80})
    return {"name": name, "role": "chords", "program": 0, "is_drum": False, "notes": notes}


# Our tracks -> .mid file bytes. Converts beats back to seconds (x spb),
# writes the tempo and time signature, and clips values into MIDI's legal
# ranges (pitch and velocity 0/1-127, program 0-127). Minimum note length 20 ms.
# Track names are forced to latin-1 because the MIDI format can't store all
# Unicode characters (e.g. the en dash in "Drums – Lo-fi" becomes "-").
def write_midi(tracks: list[dict], bpm: float, beats_per_bar: int = 4) -> bytes:
    pm = pretty_midi.PrettyMIDI(initial_tempo=float(bpm))
    pm.time_signature_changes.append(pretty_midi.TimeSignature(beats_per_bar, 4, 0))
    spb = 60.0 / float(bpm)
    for t in tracks:
        inst = pretty_midi.Instrument(program=int(t.get("program", 0)) % 128, is_drum=bool(t.get("is_drum")),
                                      name=t.get("name", "Track").replace("\u2013", "-").encode("latin-1", "replace").decode("latin-1"))
        for n in t["notes"]:
            s = max(0.0, float(n["s"])) * spb
            e = s + max(0.02, float(n["d"]) * spb)
            inst.notes.append(pretty_midi.Note(velocity=int(np.clip(n["v"], 1, 127)),
                                               pitch=int(np.clip(n["p"], 0, 127)), start=s, end=e))
        pm.instruments.append(inst)
    buf = io.BytesIO()
    pm.write(buf)
    return buf.getvalue()
