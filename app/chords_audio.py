"""Audio -> chords.

Pipeline (classic chroma + template + HMM approach, no trained model):
  1. Load audio (mono, 22.05 kHz).
  2. Split into harmonic + percussive parts (HPSS) so drums don't smear the chords.
  3. Chroma (CQT): how much energy each of the 12 note names has, frame by frame.
  4. Beat tracking on the original audio; average chroma between beats, so we get
     one 12-number vector per beat.
  5. Compare each beat's vector with 24 chord templates (12 major + 12 minor) plus
     'no chord', using cosine similarity.
  6. Viterbi smoothing (an HMM that prefers staying on the same chord), which
     removes one-beat flickers.
  7. Merge equal neighbours -> chord segments in beats + seconds; estimate key.

Limitations (say these out loud in the demo): only major/minor triads, assumes a
steady tempo, struggles with heavy distortion, dense mixes and modulations.
"""
from __future__ import annotations

import io

import librosa
import numpy as np

from .theory import NOTE_NAMES, Chord, detect_key


def _templates() -> tuple[np.ndarray, list[tuple[int, str]]]:
    labels, rows = [], []
    for q, ivs in (("", [0, 4, 7]), ("m", [0, 3, 7])):
        for r in range(12):
            t = np.zeros(12)
            t[[(r + i) % 12 for i in ivs]] = [1.0, 0.8, 0.9]
            rows.append(t / np.linalg.norm(t))
            labels.append((r, q))
    return np.array(rows), labels


def extract_chords(data: bytes, max_seconds: float = 240.0, self_prob: float = 0.85) -> dict:
    y, sr = librosa.load(io.BytesIO(data), sr=22050, mono=True, duration=max_seconds)
    if len(y) < sr:
        raise ValueError("Audio is shorter than 1 second.")
    duration = len(y) / sr
    y_harm, _ = librosa.effects.hpss(y)
    hop = 512
    chroma = librosa.feature.chroma_cqt(y=y_harm, sr=sr, hop_length=hop, bins_per_octave=36)
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr, hop_length=hop, units="frames")
    tempo = float(np.atleast_1d(tempo)[0])
    # Beat trackers often lock onto double time (8th notes). Most songs sit in 70-150 BPM,
    # so fold fast tempos down by keeping every second beat. (Real 170+ BPM music like DnB
    # will be reported at half speed: a known, stated limitation.)
    while tempo > 150 and len(beats) >= 8:
        beats = beats[::2]
        tempo /= 2
    if len(beats) < 4:  # no clear beat (e.g. a sustained pad) -> fixed half-second frames
        step = max(1, int(0.5 * sr / hop))
        beats = np.arange(0, chroma.shape[1], step)
        tempo = 120.0
    beats = librosa.util.fix_frames(beats, x_min=0, x_max=chroma.shape[1])
    sync = librosa.util.sync(chroma, beats, aggregate=np.median)  # 12 x n_beats
    beat_times = librosa.frames_to_time(beats, sr=sr, hop_length=hop)

    T, labels = _templates()
    norms = np.linalg.norm(sync, axis=0) + 1e-9
    energy = librosa.util.sync(librosa.feature.rms(y=y_harm, hop_length=hop), beats)[0]
    sims = T @ (sync / norms)                                   # 24 x n
    no_chord = np.full((1, sims.shape[1]), 0.55)
    no_chord[0, energy < 0.1 * np.median(energy)] = 1.0          # silence -> N
    sims = np.vstack([sims, no_chord])
    probs = np.exp(sims * 12)
    probs /= probs.sum(axis=0, keepdims=True)

    n_states = probs.shape[0]
    trans = np.full((n_states, n_states), (1 - self_prob) / (n_states - 1))
    np.fill_diagonal(trans, self_prob)
    path = librosa.sequence.viterbi(probs, trans)

    # merge runs; one sync frame = one beat
    segs = []
    for i, s in enumerate(path):
        if segs and segs[-1][0] == s:
            segs[-1][2] += 1
        else:
            segs.append([s, i, 1])

    chords, timeline = [], []
    first_beat_offset = 0
    for s, b0, nb in segs:
        t0 = float(beat_times[b0]) if b0 < len(beat_times) else duration
        b_end = b0 + nb
        t1 = float(beat_times[b_end]) if b_end < len(beat_times) else duration
        conf = float(np.mean(probs[s, b0:b_end]))
        if s == n_states - 1:
            timeline.append({"name": "N", "start_sec": round(t0, 2), "end_sec": round(t1, 2), "beats": nb, "confidence": round(conf, 2)})
            continue
        r, q = labels[s]
        c = Chord(r, q, float(b0 - first_beat_offset), float(nb))
        chords.append(c)
        timeline.append({"name": c.name, "start_sec": round(t0, 2), "end_sec": round(t1, 2), "beats": nb,
                         "confidence": round(conf, 2)})

    # shift so the first chord starts at beat 0
    if chords:
        off = chords[0].start
        for c in chords:
            c.start -= off

    tonic, mode, kconf = detect_key(chroma.mean(axis=1))
    # "dominant" chords = most time spent
    totals: dict[str, float] = {}
    for c in chords:
        totals[c.name] = totals.get(c.name, 0) + c.dur
    dominant = sorted(totals.items(), key=lambda kv: -kv[1])[:6]
    total_beats = sum(totals.values()) or 1

    explain = [
        f"Listened to **{duration:.1f} s** of audio and found a steady beat at about **{tempo:.0f} BPM** ({len(beats)} beats).",
        "Separated the drums from the instruments first, so drum hits don't confuse the chord detection.",
        "For every beat, measured how strong each of the 12 notes (C, C#, D …) is and compared that with major and minor chord shapes.",
        "Smoothed the result so the chord only changes when the music clearly changes (removes one-beat flickers).",
        f"Likely key: **{NOTE_NAMES[tonic]} {mode}**.",
        "Dominant chords: " + ", ".join(f"**{n}** ({100*b/total_beats:.0f}% of the time)" for n, b in dominant) + ".",
        "Note: this detects major and minor chords only. 7ths and other extended chords show up as their basic triad.",
    ]
    return {"chords": [c.to_dict() for c in chords], "timeline": timeline, "bpm": round(tempo, 1),
            "key": f"{NOTE_NAMES[tonic]} {mode}", "key_tuple": [tonic, mode], "duration": round(duration, 2),
            "dominant": [{"name": n, "share": round(b / total_beats, 3)} for n, b in dominant],
            "chroma_mean": [round(float(x), 3) for x in chroma.mean(axis=1)], "explain": explain}
