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

GM_DRUM = {"kick": 36, "snare": 38, "rim": 37, "clap": 39, "hat": 42, "pedal_hat": 44, "open_hat": 46,
           "tom_low": 45, "tom_mid": 47, "tom_high": 50, "crash": 49, "ride": 51, "ride_bell": 53,
           "shaker": 70, "cowbell": 56}


def read_midi(data: bytes) -> tuple[list[dict], float, int]:
    """Return (tracks, bpm, beats_per_bar). Uses the first tempo; tempo changes are ignored
    (fine for loops / chord files; stated limitation)."""
    pm = pretty_midi.PrettyMIDI(io.BytesIO(data))
    tempi = pm.get_tempo_changes()[1]
    bpm = float(tempi[0]) if len(tempi) else 120.0
    bpb = pm.time_signature_changes[0].numerator if pm.time_signature_changes else 4
    spb = 60.0 / bpm
    tracks = []
    for inst in pm.instruments:
        if not inst.notes:
            continue
        notes = [{"p": n.pitch, "s": round(n.start / spb, 4), "d": round((n.end - n.start) / spb, 4),
                  "v": n.velocity} for n in sorted(inst.notes, key=lambda n: (n.start, n.pitch))]
        tracks.append({"name": inst.name or ("Drums" if inst.is_drum else pretty_midi.program_to_instrument_name(inst.program)),
                       "role": guess_role(inst.is_drum, notes), "program": inst.program,
                       "is_drum": inst.is_drum, "notes": notes})
    return tracks, round(bpm, 2), bpb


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
            ov = min(b, n["s"] + n["d"]) - max(a, n["s"])
            if ov > 1e-6:
                w[n["p"] % 12] += ov * (n["v"] / 127)
                sounding.append(n["p"])
        if w.sum() == 0:
            names.append((-1, "", None))
            continue
        ps = sorted(set(sounding))
        # A separate bass note (>= a 4th below the rest) counts as the bass; otherwise it's just an inversion.
        gap = ps[1] - ps[0] if len(ps) > 1 else 0
        sep_bass = ps[0] % 12 if gap >= 8 or (gap >= 5 and ps[0] < 50) else None
        root, q, _ = name_chord_from_pcs(w, sep_bass)
        names.append((root, q, sep_bass))
    # merge runs
    segs = []
    for i, (r, q, lo) in enumerate(names):
        if segs and segs[-1][0] == r and segs[-1][1] == q:
            segs[-1][3] += grid
        else:
            segs.append([r, q, i * grid, grid, lo])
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
    for r, q, st, du, lo in cleaned:
        bass = lo if lo is not None and lo != r and lo in [(r + i) % 12 for i in (3, 4, 7, 10)] else None
        out.append(Chord(r, q, round(st, 3), round(du, 3), bass))
    return out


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
