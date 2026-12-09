# ==========================================================================
# stems.py  -  BRIEF PART 2: PROJECT DATA -> MIDI STEMS
# ==========================================================================
# WHAT TO SAY: "Given a chord timeline, key, tempo and style, each function
# here writes one instrument part: bass, chords, pad, arpeggio, melody (and
# drums via drums.py). Each part comes out as its own track = a 'stem', so a
# producer can drag each one into a DAW separately."
#
# Every generator has the same shape:
#    gen_x(chords, style, rng, beats_per_bar) -> (list of notes, one-sentence explanation)
# All randomness comes from a seeded rng, so results are repeatable.
"""Project data -> MIDI stems (bass, chords, pad, arpeggio, melody, drums).

'Project data' = tempo, key, time signature and a chord timeline. It can come
from a JSON file, an uploaded multi-track MIDI project, typed chords, or chords
extracted from audio. All generators are rule-based and seeded (same input +
same seed = same output), and each one explains itself in plain English.
"""
from __future__ import annotations

import random

from .drums import generate_drums, parse_prompt
from .theory import NOTE_NAMES, Chord, key_name, scale_pcs, voice_chord

# Default General MIDI instrument for each part: (program number, label).
# GM program numbers are standard: 0 piano, 33 electric bass, 89 warm pad...
INSTRUMENTS = {  # role -> (GM program, label)
    "bass": (33, "Electric bass"),
    "chords": (0, "Piano"),
    "pad": (89, "Warm pad"),
    "arp": (46, "Harp / pluck"),
    "melody": (80, "Lead synth"),
}
# The sound options shown in the UI dropdown for each part.
INSTRUMENT_CHOICES = {
    "bass": {"Electric bass": 33, "Synth bass": 38, "Upright bass": 32, "808 sub": 39},
    "chords": {"Piano": 0, "Electric piano": 4, "Organ": 16, "Guitar": 25, "Strings": 48},
    "pad": {"Warm pad": 89, "Strings": 48, "Choir": 52, "Halo pad": 94},
    "arp": {"Harp / pluck": 46, "Bell": 14, "Marimba": 12, "Synth pluck": 84},
    "melody": {"Lead synth": 80, "Flute": 73, "Violin": 40, "Trumpet": 56, "Piano": 0},
}

# How the bass plays in each style: (rhythm mode, description for the 💡 box).
STYLE_BASS = {
    "pop": ("eighths", "steady eighth notes on the root"),
    "rock": ("eighths", "driving eighth notes on the root"),
    "house": ("offbeat", "off-beat bass notes between the kicks (classic house)"),
    "dnb": ("long", "long sub-bass notes"),
    "trap": ("long", "long 808-style sub notes that slide with the chords"),
    "hiphop": ("synco", "syncopated root/octave pattern that locks with the kick"),
    "lofi": ("synco", "relaxed root/fifth pattern"),
    "funk": ("funk", "busy sixteenth-note octave pops"),
    "jazz": ("walking", "walking bass: one note per beat, stepping toward the next chord"),
    "reggae": ("reggae", "sparse, melodic bass leaving beat 1 empty"),
    "ballad": ("whole", "one long root note per chord"),
}


# Which chord is playing at time t (in beats)? Used by the melody.
def _chord_at(chords: list[Chord], t: float) -> Chord:
    for c in chords:
        if c.start <= t < c.start + c.dur:
            return c
    return chords[-1]


# BASS: plays the root of each chord (or the slash bass, e.g. the E in C/E),
# with a rhythm chosen by the style. a = chord start, d = chord length (beats).
def gen_bass(chords: list[Chord], style: str, rng: random.Random, bpb: int) -> tuple[list[dict], str]:
    mode, desc = STYLE_BASS.get(style, STYLE_BASS["pop"])
    notes = []

    # Put the bass note in a low but clear range: MIDI 36-43 (C2-G2) for C..G,
    # and 24 + pc for Ab..B (an octave lower, so it never goes too high).
    def root_pitch(c: Chord) -> int:
        pc = c.bass if c.bass is not None else c.root
        return 36 + pc if pc <= 7 else 24 + pc  # keep in E1..G2 range

    for i, c in enumerate(chords):
        r = root_pitch(c)
        fifth = r + 7
        nxt = chords[(i + 1) % len(chords)]
        a, d = c.start, c.dur
        # The rhythm modes:
        #   whole   - one long note per chord (ballad)
        #   long    - long sub notes (trap, drum & bass)
        #   eighths - root on every 8th note, louder on the beat (pop, rock)
        #   offbeat - notes between the kicks, on the "and" (classic house)
        #   synco   - syncopated root / octave (or 5th for lo-fi) pattern (hip-hop)
        #   funk    - busy 16ths, 60% chance each, octave pops
        #   walking - jazz walking bass, one note per beat (see below)
        #   reggae  - leaves beat 1 empty, melodic root/5th/octave
        if mode == "whole":
            notes.append({"p": r, "s": a, "d": d * 0.95, "v": 90})
        elif mode == "long":
            notes.append({"p": r, "s": a, "d": d * 0.9, "v": 105})
        elif mode == "eighths":
            t = a
            while t < a + d - 1e-6:
                notes.append({"p": r, "s": t, "d": 0.45, "v": 100 if (t - a) % 1 == 0 else 80})
                t += 0.5
        elif mode == "offbeat":
            t = a + 0.5
            while t < a + d:
                notes.append({"p": r, "s": t, "d": 0.4, "v": 100})
                t += 1.0
        elif mode == "synco":
            pat = [(0, r, 1.2), (1.5, r, 0.4), (2.5, fifth if style == "lofi" else r + 12, 0.4), (3.0, r, 0.8)]
            for off, p, du in pat:
                if off < d:
                    notes.append({"p": p, "s": a + off, "d": min(du, d - off), "v": 95})
        elif mode == "funk":
            t, k = a, 0
            while t < a + d - 1e-6:
                if rng.random() < 0.6 or k % 4 == 0:
                    p = r + 12 if k % 4 == 2 else r
                    notes.append({"p": p, "s": t, "d": 0.2, "v": 110 if k % 4 == 0 else 85})
                t += 0.25
                k += 1
        # WALKING BASS (jazz): beat 1 = root, middle beats = random 3rd / 5th / octave,
        # last beat = one semitone above or below the NEXT chord's root (a "chromatic
        # approach note"), which is exactly what jazz bassists do to lead into a chord.
        elif mode == "walking":
            beats = int(round(d))
            target = root_pitch(nxt)
            third = r + (c.pcs[1] - c.root) % 12 if len(c.pcs) > 1 else r + 4
            tones = [r, third, fifth, r + 12]
            for k in range(beats):
                if k == 0:
                    p = r
                elif k == beats - 1:
                    p = target + (1 if rng.random() < 0.5 else -1)  # chromatic approach
                else:
                    p = rng.choice(tones[1:])
                notes.append({"p": p, "s": a + k, "d": 0.9, "v": 90})
        elif mode == "reggae":
            for off, p in ((1.0, r), (1.5, fifth), (2.5, r + 12), (3.0, fifth)):
                if off < d:
                    notes.append({"p": p, "s": a + off, "d": 0.45, "v": 95})
    return notes, f"Bass follows the root of each chord, {desc}."


# CHORDS: plays each chord using voice leading (theory.voice_chord picks the
# inversion nearest the previous chord, range MIDI 55-76), so the "hand"
# barely moves. Rhythm by style:
#   sustain - held for the whole chord      pulse - one hit per beat (pop, rock)
#   skank   - short off-beat hits (reggae)  stabs - short rhythmic stabs (house, funk)
def gen_chords(chords: list[Chord], style: str, rng: random.Random, bpb: int) -> tuple[list[dict], str]:
    notes, prev = [], None
    rhythm = {"house": "stabs", "funk": "stabs", "reggae": "skank", "pop": "pulse", "rock": "pulse"}.get(style, "sustain")
    for c in chords:
        v = voice_chord(c, prev, 55, 76)
        prev = v
        if rhythm == "sustain":
            hits = [(0, c.dur)]
        elif rhythm == "pulse":
            hits = [(k, 0.9) for k in range(int(c.dur))]
        elif rhythm == "skank":
            hits = [(k + 0.5, 0.3) for k in range(int(c.dur))]
        else:
            hits = [(o, 0.35) for o in (0, 0.75, 1.5, 2.5, 3.25) if o < c.dur]
        for off, du in hits:
            for p in v:
                notes.append({"p": p, "s": c.start + off, "d": du, "v": 72})
    words = {"sustain": "held for the whole chord", "pulse": "played on every beat",
             "skank": "short off-beat 'skank' hits", "stabs": "short rhythmic stabs"}[rhythm]
    return notes, f"Chords use smooth voice leading: each chord picks the inversion closest to the last one, so the hand barely moves. Rhythm: {words}."


# PAD: the same chords held quietly (velocity 60) a bit higher (MIDI 60-84),
# as a soft background layer.
def gen_pad(chords: list[Chord], style: str, rng: random.Random, bpb: int) -> tuple[list[dict], str]:
    notes, prev = [], None
    for c in chords:
        v = voice_chord(c, prev, 60, 84)
        prev = v
        for p in v:
            notes.append({"p": p, "s": c.start, "d": c.dur, "v": 60})
    return notes, "Pad holds each chord a little higher up, quietly, to fill the background."


# ARPEGGIO: plays the chord's notes one at a time: 16ths for house/trap/dnb/pop,
# 8ths otherwise. Pattern "up" (low to high, plus the octave) or "updown".
# Every 4th note is a bit louder to give it a pulse.
def gen_arp(chords: list[Chord], style: str, rng: random.Random, bpb: int) -> tuple[list[dict], str]:
    notes, prev = [], None
    rate = 0.25 if style in ("house", "trap", "dnb", "pop") else 0.5
    shape = rng.choice(["up", "updown", "up"])
    for c in chords:
        v = voice_chord(c, prev, 60, 79)
        prev = v
        seq = v + [v[0] + 12]
        if shape == "updown":
            seq = seq + seq[-2:0:-1]
        t, k = c.start, 0
        while t < c.start + c.dur - 1e-6:
            notes.append({"p": seq[k % len(seq)], "s": t, "d": rate * 0.9, "v": 78 if k % 4 == 0 else 62})
            t += rate
            k += 1
    return notes, f"Arpeggio plays the chord notes one at a time ({'sixteenth' if rate == 0.25 else 'eighth'} notes, pattern: {shape})."


# MELODY: a "guided random walk" that sounds intentional.
# 1. pool = every note of the key's scale between MIDI 60 and 85 (C4 to C#6).
# 2. Pick a 1-bar RHYTHM MOTIF (from 4 templates) and an alternate one.
#    In each 4-bar phrase, bars 1 and 3 use the motif, bars 2 and 4 the alternate.
#    Repeating rhythm is what makes it sound like a phrase, not noise.
# 3. STRONG beats (1 and 3): must be a note of the chord playing right then.
# 4. WEAK beats: move to a scale note within 3 semitones (small steps = singable).
# 5. Last note of every 4-bar phrase: resolve to a chord note near the tonic.
# Known limit: it repeats rhythm, not pitch, so there's no strong "hook" yet.
def gen_melody(chords: list[Chord], key: tuple[int, str], style: str, rng: random.Random, bpb: int) -> tuple[list[dict], str]:
    """Motif-based melody: write a 1-bar rhythm motif, repeat it with variation.
    Strong beats land on chord tones, weak beats move stepwise through the key's scale."""
    tonic, mode = key
    scale = scale_pcs(tonic, mode)
    pool = [p for p in range(60, 86) if p % 12 in scale]
    end = max(c.start + c.dur for c in chords)
    # Each motif = list of (offset in the bar in beats, duration in beats).
    motifs = [
        [(0, 1), (1, 0.5), (1.5, 0.5), (2, 1.5)],
        [(0, 0.5), (0.5, 0.5), (1, 1), (2.5, 0.5), (3, 1)],
        [(0, 1.5), (1.5, 0.5), (2, 0.5), (2.5, 0.5), (3, 1)],
        [(0.5, 0.5), (1, 0.5), (1.5, 1), (3, 1)],
    ]
    motif = rng.choice(motifs)
    alt = rng.choice(motifs)
    notes = []
    # cur = the current melody note; start somewhere around E4-C5 (MIDI 64-72).
    cur = rng.choice([p for p in pool if 64 <= p <= 72])
    bar = 0
    while bar * bpb < end - 1e-6:
        phrase_pos = bar % 4
        rhythm = motif if phrase_pos in (0, 2) else alt
        for off, du in rhythm:
            t = bar * bpb + off
            if t >= end:
                break
            c = _chord_at(chords, t)
            strong = abs(off - round(off)) < 1e-6 and int(off) % 2 == 0
            if strong:
                cands = [p for p in pool if p % 12 in c.pcs]
            else:
                cands = [p for p in pool if abs(p - cur) <= 3 and p != cur] or pool
            # Prefer the closest candidate note, with a bit of randomness (+0..2.5) so it
            # isn't always the same choice.
            cands.sort(key=lambda p: abs(p - cur) + rng.random() * 2.5)
            cur = cands[0]
            last_in_phrase = phrase_pos == 3 and off == rhythm[-1][0]
            if last_in_phrase:  # resolve phrase ends to a chord tone near the tonic
                tones = [p for p in pool if p % 12 in c.pcs]
                cur = min(tones, key=lambda p: abs(p - cur) + (0 if p % 12 == tonic else 2))
            notes.append({"p": cur, "s": round(t, 3), "d": du * 0.92, "v": 92 if strong else 78})
        bar += 1
    return notes, (f"Melody stays in **{key_name(tonic, mode)}**. It repeats a short rhythm idea (a motif) so it sounds intentional, "
                   "lands on chord notes on strong beats, moves step by step in between, and settles at the end of every 4 bars.")


# MAIN FUNCTION: generate every part the user ticked ("roles").
# The prompt only picks the STYLE here (rhythm of bass/chords); drums reuse
# drums.generate_drums with the same prompt and seed. Each part becomes a track
# dict with name, role, GM program and notes, plus its explanation sentence.
def generate_stems(chords: list[Chord], key: tuple[int, str], bpm: float, roles: list[str], prompt: str = "",
                   instruments: dict | None = None, kit: str | None = None, bpb: int = 4, seed: int = 11) -> dict:
    rng = random.Random(seed)
    cfg = parse_prompt(prompt)
    style = cfg["style"]
    instruments = instruments or {}
    tracks, explain = [], []
    explain.append(f"Key: **{key_name(*key)}**. Chords: {' → '.join(c.name for c in chords[:16])}{' …' if len(chords) > 16 else ''}.")
    if prompt.strip():
        explain.append(f"Style from your prompt: **{style}**. It changes the rhythm of the bass and chords.")
    for role in roles:
        if role == "drums":
            d = generate_drums(chords, prompt, bpm, kit, bpb, seed)
            tracks.append(d["track"])
            explain.append("**Drums:** " + " ".join(d["explain"][:1] + d["explain"][4:5]))
            continue
        fn = {"bass": gen_bass, "chords": gen_chords, "pad": gen_pad, "arp": gen_arp}.get(role)
        if role == "melody":
            notes, why = gen_melody(chords, key, style, rng, bpb)
        elif fn:
            notes, why = fn(chords, style, rng, bpb)
        else:
            continue
        label = instruments.get(role) or INSTRUMENTS[role][1]
        program = INSTRUMENT_CHOICES.get(role, {}).get(label, INSTRUMENTS[role][0])
        tracks.append({"name": f"{role.capitalize()} – {label}", "role": role, "program": program,
                       "is_drum": False, "notes": notes})
        explain.append(f"**{role.capitalize()}:** {why}")
    return {"tracks": tracks, "explain": explain, "key": key_name(*key)}
