# MEI: AI music prototype

A dark-mode web app that turns chords into drums, turns a project into MIDI stems, finds chords in audio, and humanises MIDI. Every step explains what it did, in plain English.

| Requirement | Where it lives |
|---|---|
| Chord MIDI in → drum MIDI out, from a text prompt | **Start from chords** → step 3 · `app/drums.py` |
| MIDI stems from project data | **Existing project** (JSON or multi-track MIDI) · `app/stems.py` |
| Extract chords from audio | **From audio** · `app/chords_audio.py` |
| Humanise the MIDI | **Studio → Humanise** · `app/humanize.py` |

It also has live MIDI keyboard input (play chords on a USB keyboard and they're named live, in Chrome/Edge), a piano chord picker, typed chords, tap tempo, a clickable drum grid, a piano roll, a mixer (mute/solo/volume), transpose, 3-band EQ, reverb, and export to MIDI, stems (.zip) and WAV.

## Run it

Requires Python 3.10+.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open **http://localhost:8000**. To regenerate the demo files: `python tools/make_samples.py`. To run the tests: `pip install pytest httpx && pytest -q` (24 tests).

MP3 upload needs `ffmpeg` installed. WAV, FLAC and OGG work without it.

## How it works

```
Browser (static/)                         FastAPI (app/)
 ├─ 3 entry flows (chords/project/audio)  ├─ theory.py       chord parsing, naming, key detection, voice leading
 ├─ piano picker, chord chips             ├─ midi_io.py      MIDI <-> tracks, chord recognition from notes
 ├─ Studio: piano roll + drum grid        ├─ drums.py        prompt -> style/energy/tempo -> chord-aware drums
 ├─ Web Audio synth + sequencer (audio.js)├─ stems.py        bass / chords / pad / arp / melody / drums
 └─ EQ, reverb, transpose, WAV render     ├─ chords_audio.py HPSS -> chroma -> beat sync -> templates -> Viterbi
                                          └─ humanize.py     timing, velocity, swing, feel, accents, strum
```

**Drums from a prompt.** The prompt is parsed for a style (11 styles, e.g. lofi, rock, trap, house, jazz), energy words, a tempo, and options (half-time, no fills, minimal). A 16-step template is then adapted to the chords:
- a crash cymbal where the progression starts again
- fills at the end of each cycle
- kick anticipations where a chord changes between beats
- energy-based ghost notes and extra hi-hats
- seeded randomness, so bars aren't identical and the same seed gives the same output

**Stems.** The bass follows chord roots with a rhythm set by the style (walking bass for jazz, off-beat for house, and so on). Chords use voice leading: each chord picks the inversion closest to the previous one. The melody is motif-based: on-scale notes, chord tones on strong beats, stepwise movement in between, and resolution at the end of each phrase.

**Audio → chords.** The audio is split into harmonic and percussive parts (HPSS). A CQT chroma is taken from the harmonic part, then averaged per beat. Each beat is matched with cosine similarity against 24 major/minor templates plus a "no chord" state, then smoothed with an HMM (Viterbi). Double-tempo readings are folded down. The key comes from Krumhansl-Schmuckler.

**Humanise.** Adds Gaussian timing jitter (the kick stays tighter, hi-hats looser), velocity variation, swing (50% = straight, 66% = triplet), a laid-back or pushed backbeat, accents, and a small strum on chords. It always starts from the original notes, so you can A/B compare or undo.

## What's tested

- Chord → MIDI → chord round trip recovers the exact names, including 7ths, slash chords and m7b5.
- Key detection is correct on 5 test progressions.
- Drums match the prompt style and are deterministic for a given seed.
- Melody notes stay in the key's scale, and bass notes stay in the low register.
- Humanise keeps every note and moves each one by less than 120 ms.
- The API works end to end, including zip export and friendly error messages.
- Audio → chords recovers the exact progression and tempo (±5 BPM) on synthesized clips with known chords (`samples/audio_*.wav`, answer key in `audio_ground_truth.json`).

## Honest limitations

- All generation is **rule-based music theory, not a trained model**. That makes every decision explainable, but output is less varied than an ML model's would be.
- Chord detection is only checked on **synthetic** clips. On real mixes, expect more errors: it only detects major and minor triads (7ths come out as triads), and dense, distorted or modulating music is harder.
- Tempo is assumed constant. Very fast music (170+ BPM) is reported at half speed.
- MIDI files with tempo changes use the first tempo.
- Playback uses a simple built-in synth so it works offline. It's a sketch, not a production sound.

## Next steps

- Train a drum model (e.g. a Transformer on the Groove MIDI Dataset) conditioned on chords plus a text embedding of the prompt.
- Learned humanisation from real drummer timing.
- A better chord recogniser (CNN/CRNN trained on a labelled chord dataset) with 7th chords and inversions.
- Section detection for audio.
- DAW plugin or VST export.
