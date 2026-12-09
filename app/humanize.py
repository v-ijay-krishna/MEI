# ==========================================================================
# humanize.py  -  BRIEF PART 4: MAKE PROGRAMMED MIDI FEEL PLAYED
# ==========================================================================
# WHAT TO SAY: "Computer MIDI sounds robotic because every note is exactly on
# the grid at the same loudness. Humanise adds small, controlled imperfections
# the way a real player would: timing, loudness, swing, feel, accents, strum.
# It's drum-aware: the kick stays tight and hi-hats get looser."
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

# GM drum note numbers grouped by type (see GM_DRUM in midi_io.py).
KICK, SNARES, HATS = {35, 36}, {37, 38, 39, 40}, {42, 44, 46, 49, 51, 53, 57, 59}


# Inputs are the UI sliders. Timing and strum are in MILLISECONDS, because
# human timing error is roughly constant in real time (~10 ms) whatever the BPM.
# ms_to_beats converts ms to beats at this tempo: beats = ms x BPM / 60000.
def humanize_track(track: dict, bpm: float, timing_ms: float = 12, velocity: float = 10, swing: float = 0.0,
                   swing_grid: float = 0.5, feel: str = "none", accents: float = 0.5, strum_ms: float = 8,
                   seed: int = 3) -> tuple[dict, list[str]]:
    rng = random.Random(seed)
    ms_to_beats = bpm / 60000.0
    out = []
    drum = track.get("is_drum", False)

    # group chord notes by onset for strum spread
    # Group notes that start at the same moment (chords), for the strum effect.
    onset_groups: dict[float, list[int]] = {}
    for i, n in enumerate(track["notes"]):
        onset_groups.setdefault(round(n["s"], 3), []).append(i)

    # Go through every note: s = start, d = duration, v = velocity, p = pitch.
    for i, n in enumerate(track["notes"]):
        s, d, v, p = float(n["s"]), float(n["d"]), float(n["v"]), int(n["p"])
        # swing: an off-grid position of the swing grid gets pushed toward the triplet
        # SWING: notes on every second position of the swing grid are delayed by
        # swing_grid x (2 x swing - 1). 0.5 = no change, 0.66 = triplet shuffle.
        pos = s / swing_grid
        # swing 0.5 = straight, 0.66 = triplet feel; the off-beat moves to pair_start + 2*grid*swing
        if swing > 0.5 and abs(pos - round(pos)) < 1e-3 and int(round(pos)) % 2 == 1:
            s += swing_grid * (2 * swing - 1)
        # timing jitter
        # TIMING: a random shift from a Gaussian (bell curve, most shifts small).
        # Kick x0.35 (tight, it's the anchor), hi-hats/cymbals x1.3 (looser), others x1.
        tight = 0.35 if (drum and p in KICK) else (1.3 if drum and p in HATS else 1.0)
        s += rng.gauss(0, timing_ms * tight) * ms_to_beats
        # feel: only the backbeat (snare on drums, beats 2 and 4 otherwise) is shifted
        # FEEL: "laid back" moves the backbeat (snare, or beats 2 and 4) 18 ms late;
        # "pushed" moves it 12 ms early. Pitched instruments get 60% of that shift.
        on_backbeat = abs(float(n["s"]) % 1) < 1e-3 and int(float(n["s"])) % 2 == 1
        if feel != "none" and ((drum and p in SNARES) or (not drum and on_backbeat)):
            shift = 18 if feel == "laid back" else -12
            s += shift * ms_to_beats * (1.0 if drum else 0.6)
        # strum spread for chords
        # STRUM: in a chord of 3+ notes, each higher note starts strum_ms later
        # (low to high), like a guitar strum or rolled piano chord.
        grp = onset_groups[round(float(n["s"]), 3)]
        if not drum and len(grp) >= 3:
            order = sorted(grp, key=lambda j: track["notes"][j]["p"])
            s += order.index(i) * strum_ms * ms_to_beats
        # accents
        # ACCENTS: beat 1 of the bar up to 12% louder, notes between beats up to 12%
        # softer. Then add random loudness variation and clamp velocity to 1-127.
        # Durations shrink randomly to 92-100% so notes don't all end identically.
        sub = float(n["s"]) % 4
        if accents > 0:
            if abs(sub) < 1e-3:
                v *= 1 + 0.12 * accents
            elif abs(float(n["s"]) % 1) > 1e-3:
                v *= 1 - 0.12 * accents
        v += rng.gauss(0, velocity)
        out.append({"p": p, "s": round(max(0.0, s), 4), "d": round(d * rng.uniform(0.92, 1.0), 4),
                    "v": int(max(1, min(127, v)))})

    # Build the plain-English explanation for the 💡 box from the settings used.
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
    # Return a COPY of the track (the original is never modified) with notes
    # re-sorted by time. The browser keeps the original notes, so humanise can be
    # re-applied, compared (A/B) or undone.
    new = dict(track)
    new["notes"] = sorted(out, key=lambda n: (n["s"], n["p"]))
    new["humanized"] = True
    return new, explain
