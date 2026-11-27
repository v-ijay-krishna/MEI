"""Humanise MIDI: make quantised, robotic MIDI feel played by a person.

What it does (each is a slider in the UI):
  timing   - small random timing offsets (Gaussian, in milliseconds)
  velocity - small random loudness changes
  swing    - delays every second 8th or 16th note (the 'bounce' in hip-hop/jazz)
  feel     - 'laid back' (slightly late snares/backbeats) or 'pushed' (slightly early)
  accents  - beat 1 louder, off-beats softer, like a real player's dynamics

Drum-aware: kicks stay tighter than hi-hats, because real drummers anchor the
kick and are loosest on cymbals. Chord notes struck together get a tiny strum
spread instead of all landing at the exact same tick.
"""
from __future__ import annotations

import random

KICK, SNARES, HATS = {35, 36}, {37, 38, 39, 40}, {42, 44, 46, 49, 51, 53, 57, 59}


def humanize_track(track: dict, bpm: float, timing_ms: float = 12, velocity: float = 10, swing: float = 0.0,
                   swing_grid: float = 0.5, feel: str = "none", accents: float = 0.5, strum_ms: float = 8,
                   seed: int = 3) -> tuple[dict, list[str]]:
    rng = random.Random(seed)
    ms_to_beats = bpm / 60000.0
    out = []
    drum = track.get("is_drum", False)

    # group chord notes by onset for strum spread
    onset_groups: dict[float, list[int]] = {}
    for i, n in enumerate(track["notes"]):
        onset_groups.setdefault(round(n["s"], 3), []).append(i)

    for i, n in enumerate(track["notes"]):
        s, d, v, p = float(n["s"]), float(n["d"]), float(n["v"]), int(n["p"])
        # swing: an off-grid position of the swing grid gets pushed toward the triplet
        pos = s / swing_grid
        # swing 0.5 = straight, 0.66 = triplet feel; the off-beat moves to pair_start + 2*grid*swing
        if swing > 0.5 and abs(pos - round(pos)) < 1e-3 and int(round(pos)) % 2 == 1:
            s += swing_grid * (2 * swing - 1)
        # timing jitter
        tight = 0.35 if (drum and p in KICK) else (1.3 if drum and p in HATS else 1.0)
        s += rng.gauss(0, timing_ms * tight) * ms_to_beats
        # feel: only the backbeat (snare on drums, beats 2 and 4 otherwise) is shifted
        on_backbeat = abs(float(n["s"]) % 1) < 1e-3 and int(float(n["s"])) % 2 == 1
        if feel != "none" and ((drum and p in SNARES) or (not drum and on_backbeat)):
            shift = 18 if feel == "laid back" else -12
            s += shift * ms_to_beats * (1.0 if drum else 0.6)
        # strum spread for chords
        grp = onset_groups[round(float(n["s"]), 3)]
        if not drum and len(grp) >= 3:
            order = sorted(grp, key=lambda j: track["notes"][j]["p"])
            s += order.index(i) * strum_ms * ms_to_beats
        # accents
        sub = float(n["s"]) % 4
        if accents > 0:
            if abs(sub) < 1e-3:
                v *= 1 + 0.12 * accents
            elif abs(float(n["s"]) % 1) > 1e-3:
                v *= 1 - 0.12 * accents
        v += rng.gauss(0, velocity)
        out.append({"p": p, "s": round(max(0.0, s), 4), "d": round(d * rng.uniform(0.92, 1.0), 4),
                    "v": int(max(1, min(127, v)))})

    explain = []
    if timing_ms:
        explain.append(f"Timing: notes moved by about ±{timing_ms:g} ms at random" + (" (kick kept tighter, hi-hats looser, like a real drummer)." if drum else "."))
    if velocity:
        explain.append(f"Loudness: each note varies by about ±{velocity:g} (out of 127).")
    if swing > 0.5:
        explain.append(f"Swing {int(swing*100)}%: every second {'8th' if swing_grid == 0.5 else '16th'} note comes in late for a bouncy feel.")
    if feel != "none":
        explain.append(f"Feel: **{feel}**. The backbeat sits slightly {'behind' if feel == 'laid back' else 'ahead of'} the beat.")
    if accents:
        explain.append("Accents: beat 1 a bit louder, in-between notes a bit softer.")
    if not drum and strum_ms:
        explain.append(f"Chords are rolled by {strum_ms:g} ms per note, low to high, so they aren't hit like a machine.")
    new = dict(track)
    new["notes"] = sorted(out, key=lambda n: (n["s"], n["p"]))
    new["humanized"] = True
    return new, explain
