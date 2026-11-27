"""Generate the demo files in samples/ (run: python tools/make_samples.py).

The audio file is SYNTHESISED from a known chord list, so it can be used as an
honest test of the chord extractor: we know the right answer.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import theory  # noqa: E402
from app.midi_io import chord_track, write_midi  # noqa: E402
from app.stems import generate_stems  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "samples"
OUT.mkdir(exist_ok=True)


def synth_progression(prog: str, bpm: float, sr: int = 22050, drums: bool = True, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    chords = theory.parse_progression(prog)
    spb = 60 / bpm
    total = sum(c.dur for c in chords) * spb
    y = np.zeros(int(total * sr) + sr)
    prev = None
    for c in chords:
        v = theory.voice_chord(c, prev, 52, 76)
        prev = v
        a, n = int(c.start * spb * sr), int(c.dur * spb * sr)
        t = np.arange(n) / sr
        env = np.minimum(1, t / 0.02) * np.exp(-t * 0.8)
        seg = np.zeros(n)
        for p in v + [36 + c.root if c.root <= 7 else 24 + c.root]:
            f = 440 * 2 ** ((p - 69) / 12)
            for h, amp in ((1, 1.0), (2, 0.45), (3, 0.25), (4, 0.12)):  # piano-ish harmonics
                seg += amp * np.sin(2 * np.pi * f * h * t + rng.uniform(0, 6.28))
        y[a:a + n] += 0.08 * env * seg
    if drums:
        beat = int(spb * sr)
        for b in range(int(total / spb)):
            i = b * beat
            k = np.arange(int(0.15 * sr)) / sr
            kick = np.sin(2 * np.pi * (50 + 80 * np.exp(-k * 30)) * k) * np.exp(-k * 18)
            y[i:i + len(kick)] += 0.5 * kick
            if b % 2 == 1:
                sn = rng.normal(0, 1, int(0.12 * sr)) * np.exp(-np.arange(int(0.12 * sr)) / sr * 30)
                y[i:i + len(sn)] += 0.25 * sn
            h = rng.normal(0, 1, int(0.03 * sr)) * np.exp(-np.arange(int(0.03 * sr)) / sr * 120)
            j = i + beat // 2
            y[j:j + len(h)] += 0.08 * h
    return (y / np.max(np.abs(y)) * 0.9).astype(np.float32)


TEST_SONGS = {
    "audio_pop_C_major.wav": ("C G Am F C G Am F", 100),
    "audio_minor_ballad.wav": ("Am F C G Am Dm E Am", 76),
    "audio_jazzy_ii_V_I.wav": ("Dm7 G7 Cmaj7 Cmaj7 Fmaj7 Bm7b5 E7 Am", 90),
}

if __name__ == "__main__":
    # 1. chord MIDI for the "Chords -> Drums" flow
    for fname, prog, bpm in (("chords_pop.mid", "C G Am F C G Am F", 100),
                             ("chords_lofi.mid", "Fmaj7 Em7 Dm7 Cmaj7 Fmaj7 Em7 Dm7 G7", 80),
                             ("chords_minor.mid", "Am F C G Am F E E", 120)):
        ch = theory.parse_progression(prog)
        (OUT / fname).write_bytes(write_midi([chord_track(ch, "Chords")], bpm))
    # 2. project JSON for the "Existing project -> stems" flow
    proj = {
        "name": "Late Night Drive",
        "bpm": 92, "key": "A minor", "time_signature": "4/4", "style": "lofi hip hop, laid back",
        "sections": [
            {"name": "intro", "chords": "Am Fmaj7", "repeat": 1},
            {"name": "verse", "chords": "Am F C G", "repeat": 2},
            {"name": "chorus", "chords": "F G Em Am", "repeat": 2},
        ],
    }
    (OUT / "project_late_night_drive.json").write_text(json.dumps(proj, indent=2))
    # 3. a multi-track MIDI project that only has chords + melody (so drums/bass are 'missing')
    ch = theory.parse_progression("Dm Bb F C Dm Bb F C")
    st = generate_stems(ch, (2, "minor"), 96, ["chords", "melody"], "pop", seed=5)
    (OUT / "project_half_finished.mid").write_bytes(write_midi(st["tracks"], 96))
    # 4. synthesised audio with known chords
    truth = {}
    for fname, (prog, bpm) in TEST_SONGS.items():
        sf.write(OUT / fname, synth_progression(prog, bpm), 22050)
        truth[fname] = {"chords": prog, "bpm": bpm}
    (OUT / "audio_ground_truth.json").write_text(json.dumps(truth, indent=2))
    print("wrote", sorted(p.name for p in OUT.iterdir()))
