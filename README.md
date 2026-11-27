# MEI

MEI is a small web app for sketching music ideas. You give it chords (from a MIDI file, a MIDI keyboard, the on-screen piano, or an audio clip) and it writes drums, bass, pads, arpeggios and a melody that fit them. Everything comes out as MIDI, so you can drag it straight into your DAW and keep working.

I built it as a prototype for a music-tech internship task. The brief had four parts: turn chord MIDI into drums from a text prompt, generate MIDI stems from project data, extract chords from audio, and humanise MIDI.

![Studio view with chords, drums, bass, pad and melody](docs/screenshots/studio.png)

## What you can do with it

**Start from chords → get drums.** Upload a chord MIDI file, type chords (`C G Am F`), or pick a key and click the chords that fit it. If you have a USB MIDI keyboard, you can play chords into it live and MEI names them as you play. Then describe the drums in plain words, like "lofi hip hop, chill" or "energetic rock with big fills", and pick a kit.

![Chord input with piano picker and live MIDI](docs/screenshots/chords.png)

The drums follow your progression. There's a crash where the progression starts again, a fill right before it loops, and an extra kick when a chord changes between beats. Every hit is shown on a step grid, and you can click it to edit.

![Drum grid](docs/screenshots/drums.png)

**Existing project → missing parts.** Load a project as JSON (tempo, key, sections with chords) or as a multi-track MIDI file. MEI works out the key and the chord progression, notices which parts are missing, and generates them as separate stems.

![Loading a half-finished MIDI project](docs/screenshots/project.png)

**Audio → chords.** Drop in a sample or a song. MEI finds the tempo, key and chord timeline (which follows along while the audio plays), shows which chords dominate, and lets you generate new parts in the same key.

![Chords detected from an audio clip](docs/screenshots/audio.png)

**Studio.** Everything you generate lands in one place: a piano roll, the drum grid, mute/solo/volume per track, transpose, a 3-band EQ, reverb, and humanise with an A/B switch. You can export a single MIDI file, a zip with one MIDI per stem, or a WAV of what you hear.

After every step there's a short "what I did and why" note, so it's always clear why the drums or bass came out the way they did.

![The explanation panel after generating drums](docs/screenshots/explain.png)

## Running it

You need Python 3.10–3.13. (3.14 is too new for some of the audio libraries.)

```bash
python -m venv .venv
source .venv/bin/activate        # on Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Then open http://localhost:8000. On Windows you can also just double-click `run.bat`. It finds a suitable Python, installs everything the first time, and opens the browser.

Live MIDI input needs Chrome or Edge. Sound starts after your first click on the page, since browsers block audio until you interact with them.

## How it works

There's no trained model in here yet. Generation is rule-based music theory working on MIDI notes, and the audio side is signal processing. That kept every decision explainable and easy to tweak, which mattered more to me for a first version than raw variety.

**Drums** (`app/drums.py`). The prompt is scanned for a style (11 of them), energy words ("chill", "aggressive"…), a tempo, and a few options ("half-time", "no fills", "minimal"). Each style is a one-bar pattern on a 16-step grid. The generator then reads the chords: it works out how many bars the progression takes before it repeats, and places crashes and fills around that cycle. It adds kick anticipations on off-beat chord changes, plus ghost notes and extra hats depending on energy. Swing is applied to the off-beats, and a seeded random generator varies each bar slightly.

**Stems** (`app/stems.py`):
- **Bass** plays chord roots with a style-dependent rhythm (walking for jazz, off-beat for house, and so on).
- **Chords and pads** use voice leading: each chord takes the inversion closest to the one before.
- **Melody** stays in the key's scale, lands on chord tones on strong beats, moves in small steps in between, repeats a rhythmic motif across the phrase, and resolves near the tonic every four bars.

**Chords from audio** (`app/chords_audio.py`). Harmonic/percussive separation (HPSS) strips out the drums first. A constant-Q chroma then measures how strong each of the 12 pitch classes is, and that gets averaged between detected beats. Each beat is compared with 24 major/minor chord templates (plus "no chord") by cosine similarity. An HMM with Viterbi decoding smooths the result so the chord only changes when the music clearly does. The key comes from Krumhansl–Schmuckler key profiles.

**Humanise** (`app/humanize.py`). Gaussian timing offsets (tighter on the kick, looser on cymbals), velocity variation, swing, a laid-back or pushed backbeat, accents on the downbeat, and a slight strum on chords. It always works from the original notes, so you can re-apply it or undo it.

**Playback** (`static/js/audio.js`). A small Web Audio synth: oscillators, noise-based drums, filters, envelopes, a biquad EQ, convolution reverb and a compressor. There are no samples, so it runs offline. The same graph renders the WAV export.

## Project layout

```
app/
  core.py          everything the app does, as plain functions
  main.py          FastAPI server around core.py
  theory.py        chord parsing and naming, key detection, voice leading
  midi_io.py       MIDI in/out, recognising chords from notes
  drums.py         prompt → drum pattern that follows the chords
  stems.py         bass, chords, pad, arpeggio, melody
  chords_audio.py  audio → chords, key, tempo
  humanize.py      timing/velocity/swing humanisation
static/            the web UI (plain HTML/CSS/JS, no build step)
docs/screenshots/  images used in this README
samples/           demo MIDI, project and audio files
tests/             pytest suite
tools/             script that generates the files in samples/
```

## Tests

```bash
pip install pytest httpx
pytest -q
```

There are 24 tests. Among other things they check that chords survive a MIDI round trip by name (including 7ths and slash chords), that drums follow the prompt's style, that the melody never leaves the key, and that the audio pipeline recovers the exact progression and tempo from the clips in `samples/`.

## Known limitations

- Audio chord detection only knows major and minor triads, so a Cmaj7 shows up as C. I've only measured it on synthesised clips with known answers (`samples/audio_ground_truth.json`). Real mixes, especially dense or distorted ones, will be harder.
- Tempo is assumed constant. Songs above about 150 BPM get reported at half speed.
- MIDI files with tempo changes use the first tempo.
- The melody repeats rhythm, not pitch, so it can wander instead of forming a hook.
- The built-in synth is for sketching, not for final sound.

## What I'd do next

- Train a drum model (for example a Transformer on the Groove MIDI Dataset) conditioned on chords and a text embedding of the prompt, and compare it against the current rule-based generator as a baseline.
- Swap the chord templates for a trained recogniser (CNN/CRNN) that handles sevenths and inversions.
- Make melodies with real motifs: repeat and vary pitch shapes, not only rhythms.
- Learn humanisation from recorded drummer timing instead of random offsets.
