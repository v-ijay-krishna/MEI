# MEI

MEI is a web app for sketching music ideas. You give it chords (from a MIDI file, the on-screen piano, a MIDI keyboard, typed text, or an audio clip) and it writes drums, bass, pads, arpeggios and a melody that fit them. Everything comes out as MIDI, so you can drag it into your DAW and keep going.

I built it as a prototype for a music-tech internship task. The brief had four parts:

1. Take chord MIDI as input and generate drum MIDI from a text prompt
2. Generate MIDI stems from project data
3. Extract chords from audio
4. Humanise the MIDI

Everything in this README is a real screenshot of the app.

![The studio with chords, drums, bass, pad and melody](docs/screenshots/studio.png)

**Contents:** [Features](#features) · [Running it](#running-it) · [How it works](#how-it-works) · [Project layout](#project-layout) · [Tests](#tests) · [Known limitations](#known-limitations) · [What I'd do next](#what-id-do-next)

---

## Features

### 1. Pick a starting point

The home screen has three entry points, one for each situation a producer is usually in: you already have chords, you have a half-finished project, or you have a sample you want to build on.

![Three starting points](docs/screenshots/start.png)

### 2. Get your chords in

Set the tempo first. You can type it or use **Tap tempo** and tap along with the beat in your head. Then choose one of three ways to give MEI your chords.

**Upload a chord MIDI file.** MEI reads the notes, groups the ones that sound together, and names each chord by comparing it with chord shapes (major, minor, 7ths, sus, dim, slash chords and so on). It also picks up the tempo from the file and guesses the key. You can try one of the bundled samples instead of your own file.

![Uploading a chord MIDI file](docs/screenshots/upload.png)

**Pick chords on a piano.** Choose a key and MEI lists the chords that belong to it, with their Roman numerals, so even someone who doesn't know theory gets a progression that works. You can also click notes on the piano to build any chord and it's named as you go. If a **USB MIDI keyboard** is plugged in (Chrome or Edge), click *Connect MIDI keyboard* and play: the keys light up, the chord name updates live, and *Auto-add* drops each chord into the progression as soon as you lift your hands.

![Piano picker with live MIDI keyboard](docs/screenshots/piano.png)

**Type them.** Write chords the way musicians do (`C G Am F`, `Dm7 G7 Cmaj7`, `Am/E`). One chord is one bar by default, `C*2` makes it two bars, and `C:2` makes it two beats.

![Typing a chord progression](docs/screenshots/typed.png)

Whichever way you use, the progression shows up as chips you can click to hear or remove.

### 3. Describe the drums in plain words

Write what you want, like *"lofi hip hop, chill, laid back"*, *"energetic rock with big fills"* or *"house groove 124 bpm"*, and pick a kit (acoustic, room, power rock, electronic, TR-808, jazz, brush), or leave it on Auto.

![Prompt and kit selection](docs/screenshots/prompt.png)

MEI picks out three things from the prompt: a **style** (11 of them), an **energy** level from words like "chill" or "aggressive", and a **tempo** if you wrote one. The pattern then follows your chords:

- a crash where the progression starts over
- a fill right before it loops
- an extra kick when a chord changes between beats
- ghost notes and busier hi-hats as the energy goes up
- swing for styles like lo-fi, hip-hop and jazz

Every bar varies a little so it doesn't sound copy-pasted. *Another variation* gives a new take with the same settings.

### 4. See and edit every hit

The drum grid shows one bar at a time. Each row is a drum (labelled in plain words: kick is "the boom", snare is "the crack") and each column is a sixteenth note, counted the way drummers count (1 e & a 2 e & a…). Click a square to add or remove a hit, or tick *Edit all bars at once* to change the whole pattern. The column under the playhead lights up while it plays.

![Drum grid](docs/screenshots/drumgrid.png)

### 5. It explains itself

I wanted it to be usable by someone who isn't a theory nerd. After every step, a short panel explains what MEI did and why:

![What I did, and why](docs/screenshots/explain.png)

Anything technical has a hover tooltip:

![A tooltip explaining the prompt field](docs/screenshots/tooltip.png)

A short guide with a glossary (MIDI, key, stem, swing, velocity, fill…) opens on the first visit, and you can bring it back any time with *How it works*.

![The built-in guide](docs/screenshots/guide.png)

### 6. Add bass, pads, arpeggios and a melody

Once the drums are in, tick the other parts you want and pick a sound for each. Every part comes out as its own MIDI stem.

![Choosing parts to add](docs/screenshots/moreparts.png)

- **Bass** follows the root of each chord. Its rhythm depends on the style: steady eighths for pop, a walking line for jazz, off-beat for house.
- **Chords** use voice leading: each chord takes the inversion closest to the previous one, so it sounds smooth instead of jumping around.
- **Pad** holds the chords quietly in the background.
- **Arpeggio** plays the chord notes one at a time.
- **Melody** stays in the key, lands on chord notes on strong beats, moves in small steps in between, repeats a short rhythm so it sounds like a phrase, and settles every four bars.

### 7. Work on an existing project

Load a project and MEI fills in what's missing.

A **JSON project** can describe tempo, key, style and sections (intro, verse, chorus…) with their chords and repeats. MEI expands the sections into a full timeline.

![Project JSON with sections](docs/screenshots/project_json.png)

A **multi-track MIDI project** works too. MEI finds the key and the chord progression from the tracks that are already there, works out what each track is (drums, bass, chords, melody), and pre-ticks the parts that are missing. Here the project only had chords and a melody, so drums and bass are ticked.

![A half-finished MIDI project](docs/screenshots/project_midi.png)

### 8. Find the chords in an audio sample

Producers who work with samples often can't tell what chords are in them. Drop in an audio file and MEI shows the key, the tempo, a chord timeline that follows the audio as it plays (click a chord to jump there), and how much of the clip each chord takes up.

![Chords detected from audio](docs/screenshots/audio.png)

You can then generate new drums, bass and melody on the detected chords, in the same key, so they fit the sample.

![Building new parts on top of the sample](docs/screenshots/audio_parts.png)

The bundled test clips come with their correct answers, so you can check the detection yourself.

### 9. The studio: listen and mix

Everything you generate lands in one place. You can play or loop it, change the tempo, transpose everything up or down (drums stay put), and mute, solo, adjust or download any track on its own. The piano roll shows every note with the chord names along the top. Click a track to highlight it.

![Transport, tracks and piano roll](docs/screenshots/mixer.png)

### 10. Humanise, shape the sound, export

**Humanise** makes programmed MIDI feel played. It adds small random timing shifts (the kick stays tight and the hi-hats get looser, like a real drummer), variation in how hard each note is hit, swing, a laid-back or pushed backbeat, accents on beat 1, and a slight strum on chords. *A/B* switches between before and after so you can hear the difference, and *Undo* puts it back.

**EQ and reverb** shape what you hear: a 3-band EQ (boom, body, sparkle) and a room reverb.

**Export** gives you one MIDI file with everything, a zip with one MIDI per part ready for a DAW, or a WAV of exactly what you're hearing.

![Humanise, EQ and export](docs/screenshots/tools.png)

---

## Running it

You need Python 3.10–3.13. (3.14 is too new for some of the audio libraries.)

```bash
python -m venv .venv
source .venv/bin/activate        # on Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Then open http://localhost:8000.

On Windows you can just double-click **`run.bat`**. It finds a suitable Python, installs everything the first time, and opens the browser.

Sound starts after your first click on the page, because browsers block audio until you interact. Live MIDI input needs Chrome or Edge.

## How it works

There's no trained model here yet. Generation is rule-based music theory working on MIDI notes, and the audio side is signal processing. That kept every decision explainable and easy to tweak, which mattered more to me for a first version than variety.

**Drums** (`app/drums.py`). The prompt is scanned for a style, energy words, a tempo and a few options ("half-time", "no fills", "minimal"). Each style is a one-bar pattern on a 16-step grid. The generator then reads the chords: it finds how many bars the progression takes before it repeats and places crashes and fills around that cycle. It adds kick anticipations on off-beat chord changes, plus ghost notes and extra hats depending on energy. Swing is applied to the off-beats, and a seeded random generator varies each bar slightly.

**Stems** (`app/stems.py`). Bass follows chord roots with a style-dependent rhythm. Chords and pads use voice leading. The melody is a guided random walk: notes come from the key's scale, strong beats land on chord tones, weak beats move by small steps, a rhythmic motif repeats across the phrase, and every four bars resolve near the tonic.

**Chords from audio** (`app/chords_audio.py`). Harmonic/percussive separation (HPSS) removes the drums first. A constant-Q chroma then measures how strong each of the 12 pitch classes is, and that gets averaged between detected beats. Each beat is compared with 24 major/minor chord templates (plus "no chord") using cosine similarity. An HMM with Viterbi decoding smooths the result so the chord only changes when the music clearly does. The key comes from Krumhansl–Schmuckler key profiles.

**Chords from MIDI** (`app/midi_io.py`, `app/theory.py`). Notes are sliced on a half-beat grid and each slice is named against chord templates. Short blips get absorbed, and slash chords are only reported when there's a clearly separate bass note. The key is chosen by scoring all 24 keys on how well the chords fit the scale and where the tonic and dominant chords fall.

**Humanise** (`app/humanize.py`). Gaussian timing offsets (tighter on the kick, looser on cymbals), velocity variation, swing, a laid-back or pushed backbeat, accents, and a small strum on chords. It always starts from the original notes, so you can re-apply it or undo it.

**Playback** (`static/js/audio.js`). A small Web Audio synth: oscillators, noise-based drums, filters, envelopes, a biquad EQ, convolution reverb and a compressor. There are no samples, so it works offline. The same audio graph renders the WAV export.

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
samples/           demo MIDI, project and audio files
docs/screenshots/  images used in this README
tests/             pytest suite
tools/             script that generates the files in samples/
run.bat            one-click start on Windows
```

## Tests

```bash
pip install pytest httpx
pytest -q
```

There are 24 tests. Among other things they check that:
- chords survive a MIDI round trip by name (including 7ths and slash chords)
- key detection gets common progressions right
- the drums follow the prompt's style
- the melody never leaves the key
- humanise keeps every note and stays within a natural timing range
- the audio pipeline recovers the exact progression and tempo from the clips in `samples/`

## Known limitations

- Audio chord detection only knows major and minor triads, so a Cmaj7 shows up as C. I've only measured it on synthesised clips with known answers (`samples/audio_ground_truth.json`). Real mixes, especially dense or distorted ones, will be harder.
- Tempo is assumed constant, and songs above about 150 BPM get reported at half speed.
- MIDI files with tempo changes use the first tempo.
- The melody repeats rhythm, not pitch, so it can wander instead of forming a hook.
- The built-in synth is for sketching, not for final sound.

## What I'd do next

- Train a drum model (for example a Transformer on the Groove MIDI Dataset) conditioned on the chords and a text embedding of the prompt, and compare it against the current rule-based generator as a baseline.
- Swap the chord templates for a trained recogniser (CNN/CRNN) that handles sevenths and inversions.
- Make melodies with real motifs: repeat and vary pitch shapes, not only rhythms.
- Learn humanisation from recorded drummer timing instead of random offsets.
