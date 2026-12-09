# ==========================================================================
# core.py  -  EVERY FEATURE OF THE APP, AS PLAIN PYTHON FUNCTIONS
# ==========================================================================
# WHAT TO SAY: "This is the heart of the backend. One function per feature.
# It has no web code at all, so the tests call these functions directly, and
# the same functions could run in a command-line tool, a worker queue, or a
# notebook. main.py is just a thin HTTP wrapper around this file."
#
# Each function: takes plain data (dicts/lists/bytes) -> calls the music
# modules (theory, drums, stems, midi_io, humanize, chords_audio) -> returns
# a dict that becomes JSON for the browser.
"""Everything the app can do, as plain Python functions (no web framework).

main.py exposes these over HTTP with FastAPI. Keeping them framework-free makes them
easy to test and to reuse elsewhere.
"""
from __future__ import annotations

import io
import json
import re
import zipfile

import numpy as np

# Our own music modules (the "." means "from this same app/ package").
from . import theory
from .drums import KITS, STYLES, generate_drums
from .humanize import humanize_track
from .midi_io import chord_track, chords_from_tracks, read_midi, write_midi
from .stems import INSTRUMENT_CHOICES, generate_stems
from .theory import Chord

# Clickable example prompts shown under the prompt box in the UI.
EXAMPLE_PROMPTS = ["lofi hip hop, chill, laid back", "energetic rock with big fills", "house groove 124 bpm",
                   "dark trap, hard, half-time", "jazz swing with brushes", "funky and busy", "slow piano ballad, soft"]


# A custom exception for "your input is wrong" (empty file, no chords, bad MIDI).
# main.run() turns it into HTTP 400 with this exact message for the user.
# Real bugs are NOT UserError, so they still show up as crashes we can fix.
class UserError(Exception):
    """A problem with the user's input. The message is shown to them as-is."""


# JSON can only hold plain numbers, strings, lists and dicts. numpy uses its own
# number types (np.int64, np.float32...), which FastAPI can't turn into JSON.
# clean() walks through any nested dict/list and converts numpy values into
# normal Python int/float/list. Every function below returns clean(result).
def clean(o):
    """Convert numpy scalars/arrays to plain Python so the result is JSON-friendly."""
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    return o


# The browser sends chords as JSON dicts; this converts them to Chord objects.
def _chords(raw: list[dict]) -> list[Chord]:
    return [Chord.from_dict(c) for c in raw or []]


# Builds the standard "chords answer" sent to the browser: the chord list,
# the detected key (e.g. "A minor"), how sure we are, the 7 chords of that key,
# and the length in bars (total beats / beats per bar).
def chords_out(chords: list[Chord], bpb: int) -> dict:
    tonic, mode, conf = theory.key_from_chords(chords) if chords else (0, "major", 0)
    return {"chords": [c.to_dict() for c in chords], "key": theory.key_name(tonic, mode), "key_tuple": [tonic, mode],
            "key_confidence": round(conf, 2), "diatonic": theory.diatonic_chords(tonic, mode),
            "bars": round(sum(c.dur for c in chords) / bpb, 2) if chords else 0}


# If the project file gives a key like "A minor" or "F#m", read it with a regex.
#   group(1) = the note (A, F#, Bb...), group(2) = optional mode word.
# If no key was given (or it can't be read), detect it from the chords instead.
def parse_key(text: str | None, chords: list[Chord]) -> tuple[int, str]:
    if text:
        m = re.match(r"^\s*([A-Ga-g][#b]?)\s*(m|min|minor|maj|major)?\s*$", text)
        if m:
            mode = "minor" if (m.group(2) or "").startswith("m") and m.group(2) not in ("maj", "major") else "major"
            return theory.note_to_pc(m.group(1)), mode
    t, mo, _ = theory.key_from_chords(chords)
    return t, mo


# ---------- info ----------
# For GET /api/meta: tells the UI what the backend supports (11 styles, 7 kits,
# instruments per part, chord types). The UI builds its menus from this.
def meta(max_audio_seconds: float) -> dict:
    return {
        "styles": [{"id": k, "label": v["label"], "bpm": v["bpm"], "desc": v["desc"]} for k, v in STYLES.items()],
        "kits": [{"id": k, "label": v[1]} for k, v in KITS.items()],
        "instruments": {r: list(v.keys()) for r, v in INSTRUMENT_CHOICES.items()},
        "qualities": list(theory.CHORD_QUALITIES.keys()),
        "max_audio_seconds": max_audio_seconds,
        "example_prompts": EXAMPLE_PROMPTS,
    }


# For the quick-pick buttons: the 7 chords that naturally belong to a key.
def diatonic(key: str = "C", mode: str = "major") -> dict:
    t = theory.note_to_pc(key)
    return {"key": theory.key_name(t, mode), "chords": theory.diatonic_chords(t, mode)}


# ---------- chords ----------
# TYPED CHORDS: "C G Am F" -> Chord objects (theory.parse_progression)
# -> key detection -> plus a playable chord track with smooth voicings.
# A ValueError from the parser (e.g. "Unknown chord") becomes a UserError.
def parse_chords(text: str, beats_per_bar: int = 4) -> dict:
    try:
        chords = theory.parse_progression(text, beats_per_bar)
    except ValueError as e:
        raise UserError(str(e))
    out = chords_out(chords, beats_per_bar)
    out["track"] = chord_track(chords)
    return clean(out)


# PIANO / MIDI KEYBOARD: name the chord for the keys being held.
# Step 1: build a 12-number "pitch class" vector: w[0] = how many Cs, w[1] = C#s ...
#         (p % 12 throws away the octave: 60, 72 and 48 are all C = 0).
# Step 2: theory.name_chord_from_pcs scores every possible chord against it.
# Step 3: if the lowest note isn't the root, it's a slash chord (e.g. C/E).
def name_chord(pitches: list[int]) -> dict:
    if not pitches:
        return {"name": ""}
    w = np.zeros(12)
    for p in pitches:
        w[p % 12] += 1
    r, q, _ = theory.name_chord_from_pcs(w, min(pitches) % 12)
    c = Chord(r, q, 0, 4, min(pitches) % 12 if min(pitches) % 12 != r else None)
    return clean({"name": c.name, "root": r, "quality": q, "bass": c.bass})


# UPLOADED CHORD MIDI: read the file -> tracks, tempo, time signature
# -> work out the chord progression from the notes -> key.
# "explain" is the list of plain-English sentences shown in the UI's 💡 box
# (** ** marks bold text there).
def chords_from_midi(data: bytes) -> dict:
    try:
        tracks, bpm, bpb = read_midi(data)
    except Exception:
        raise UserError("Couldn't read that file as MIDI. Please upload a .mid or .midi file.")
    chords = chords_from_tracks(tracks)
    if not chords:
        raise UserError("No notes found in this MIDI file.")
    out = chords_out(chords, bpb)
    out.update({"bpm": bpm, "beats_per_bar": bpb, "source_tracks": tracks,
                "explain": [f"Read **{sum(len(t['notes']) for t in tracks)} notes** at **{bpm:g} BPM** in {bpb}/4.",
                            "Grouped notes that sound together and matched each group against chord shapes to name it.",
                            f"Found **{len(chords)} chords**: " + " → ".join(c.name for c in chords[:16]) + (" …" if len(chords) > 16 else "")]})
    return clean(out)


# ---------- drums ----------
# BRIEF PART 1: chords + text prompt -> drum track.
# All the real work is in drums.generate_drums(). Defaults: 4/4, seed 7.
# The seed makes randomness repeatable: same input + same seed = same drums.
def drums(req: dict) -> dict:
    chords = _chords(req.get("chords"))
    if not chords:
        raise UserError("Add some chords first.")
    return clean(generate_drums(chords, req.get("prompt", ""), req.get("bpm"), req.get("kit"),
                                int(req.get("beats_per_bar", 4)), int(req.get("seed", 7)),
                                bpm_source=req.get("bpm_source") or "you set it"))


# ---------- project -> stems ----------
# BRIEF PART 2 (JSON input). A project JSON can have "sections" like
# intro/verse/chorus, each with a chord string and a repeat count.
# We lay every section end to end on ONE timeline (variable t, in beats),
# shifting each chord's start by t, and remember where each section starts/ends.
# Example: intro 2 bars + verse 4 bars x2 + chorus 4 bars x2 = 18 bars.
# Or the JSON can just have "chords": "C G Am F".
def project_from_json(obj: dict) -> dict:
    bpb = int(str(obj.get("time_signature", "4/4")).split("/")[0])
    chords: list[Chord] = []
    sections = []
    if "sections" in obj:
        t = 0.0
        for sec in obj["sections"]:
            prog = theory.parse_progression(sec["chords"], bpb)
            for _ in range(int(sec.get("repeat", 1))):
                start = t
                for c in prog:
                    chords.append(Chord(c.root, c.quality, t + c.start, c.dur, c.bass))
                t += sum(c.dur for c in prog)
                sections.append({"name": sec.get("name", "section"), "start": start, "end": t})
    elif "chords" in obj:
        if isinstance(obj["chords"], str):
            chords = theory.parse_progression(obj["chords"], bpb)
        else:
            chords = _chords(obj["chords"])
    else:
        raise UserError("Project JSON needs a 'chords' string or a 'sections' list.")
    key = parse_key(obj.get("key"), chords)
    return {"name": obj.get("name", "Untitled project"), "bpm": float(obj.get("bpm", 100)), "beats_per_bar": bpb,
            "chords": chords, "key": key, "sections": sections, "tracks": [], "prompt": obj.get("style", "")}


# Load a project from an uploaded file, either:
#   .json -> project_from_json above
#   .mid  -> read every track, guess each track's role, recover the chords.
# Then compare which roles exist with drums/bass/chords/melody and list the
# MISSING ones as "suggested_roles", so the UI pre-ticks exactly what the
# song is missing. That's the "it notices what your song needs" feature.
def project_load(data: bytes, filename: str) -> dict:
    name = (filename or "").lower()
    explain = []
    if name.endswith(".json"):
        try:
            proj = project_from_json(json.loads(data))
        except UserError:
            raise
        except (ValueError, KeyError, json.JSONDecodeError) as e:
            raise UserError(f"Couldn't read project JSON: {e}")
        explain.append(f"Loaded project **{proj['name']}** from JSON.")
        if proj["sections"]:
            explain.append("Sections: " + ", ".join(f"{s['name']} (bars {int(s['start']/proj['beats_per_bar'])+1}–{int(s['end']/proj['beats_per_bar'])})" for s in proj["sections"]) + ".")
    elif name.endswith((".mid", ".midi")):
        try:
            tracks, bpm, bpb = read_midi(data)
        except Exception:
            raise UserError("Couldn't read that MIDI file.")
        chords = chords_from_tracks(tracks)
        if not chords:
            raise UserError("No pitched notes found in this MIDI project.")
        t, mo, _ = theory.key_from_chords(chords)
        proj = {"name": filename, "bpm": bpm, "beats_per_bar": bpb, "chords": chords, "key": (t, mo),
                "sections": [], "tracks": tracks, "prompt": ""}
        explain.append(f"Loaded MIDI project with **{len(tracks)} track(s)**: " + ", ".join(f"{tr['name']} ({tr['role']})" for tr in tracks) + ".")
        explain.append("Worked out the chord progression from the notes in the existing tracks.")
    else:
        raise UserError("Upload a project as .json or .mid")
    has = sorted({tr["role"] for tr in proj["tracks"]})
    missing = [r for r in ("drums", "bass", "chords", "melody") if r not in has]
    explain.append(f"Key: **{theory.key_name(*proj['key'])}**, tempo **{proj['bpm']:g} BPM**, **{len(proj['chords'])} chords**.")
    if has:
        explain.append(f"Your project already has: {', '.join(has)}. It's missing: {', '.join(missing) or 'nothing'}, so I've ticked those for you below.")
    return clean({"name": proj["name"], "bpm": proj["bpm"], "beats_per_bar": proj["beats_per_bar"],
                  "chords": [c.to_dict() for c in proj["chords"]], "key": theory.key_name(*proj["key"]),
                  "key_tuple": list(proj["key"]), "sections": proj["sections"], "tracks": proj["tracks"],
                  "suggested_roles": missing if has else ["drums", "bass", "chords", "melody"],
                  "prompt": proj["prompt"], "explain": explain})


# BRIEF PART 2 (generation): chords + key + tempo + the parts you ticked
# -> stems.generate_stems() writes each part as its own track.
# If the browser didn't send a key, detect it from the chords.
def stems(req: dict) -> dict:
    chords = _chords(req.get("chords"))
    if not chords:
        raise UserError("No chords to build stems from.")
    roles = req.get("roles", ["drums", "bass", "chords", "melody"])
    if not roles:
        raise UserError("Pick at least one part to generate.")
    k = req.get("key")
    key = (int(k[0]), str(k[1])) if k else theory.key_from_chords(chords)[:2]
    return clean(generate_stems(chords, key, float(req.get("bpm", 100)), roles, req.get("prompt", ""),
                                req.get("instruments") or {}, req.get("kit"), int(req.get("beats_per_bar", 4)),
                                int(req.get("seed", 11))))


# ---------- audio -> chords ----------
# Shared final step for audio results: turn the detected chords into a playable
# chord track and add the 7 chords of the detected key.
def finish_audio(res: dict) -> dict:
    chords = _chords(res["chords"])
    res["track"] = chord_track(chords, "Detected chords") if chords else None
    res["diatonic"] = theory.diatonic_chords(*res["key_tuple"])
    return clean(res)


# BRIEF PART 3: audio file -> chords. librosa is imported here (inside the
# function, "lazy import") because importing it takes a few seconds; this way
# the app starts fast and only pays that cost when someone uploads audio.
# Decode failures become a friendly message (MP3 needs ffmpeg installed).
def audio_chords_from_file(data: bytes, max_seconds: float) -> dict:
    """Server version: decodes the file and uses librosa."""
    from .chords_audio import extract_chords  # lazy: librosa import is slow
    try:
        res = extract_chords(data, max_seconds=max_seconds)
    except ValueError as e:
        raise UserError(str(e))
    except Exception as e:
        raise UserError(f"Couldn't decode that audio. WAV, FLAC and OGG always work. MP3 needs ffmpeg installed. ({type(e).__name__})")
    return finish_audio(res)


# ---------- humanize ----------
# BRIEF PART 4: humanise each track with the slider values from the UI.
# Defaults: 12 ms timing, 10 velocity, no swing, accents 0.5, strum 8 ms.
# The explanations from all tracks are merged, skipping near-duplicates
# (same text before the ":"), so the 💡 box doesn't repeat itself.
def humanize(req: dict) -> dict:
    out, explain = [], []
    for t in req.get("tracks", []):
        nt, ex = humanize_track(t, float(req["bpm"]), float(req.get("timing_ms", 12)), float(req.get("velocity", 10)),
                                float(req.get("swing", 0.5)), float(req.get("swing_grid", 0.25)), req.get("feel", "none"),
                                float(req.get("accents", 0.5)), float(req.get("strum_ms", 8)), int(req.get("seed", 3)))
        out.append(nt)
        for e in ex:  # union of explanations, keep order, drop near-duplicates
            if e not in explain and not any(e.split(":")[0] == x.split(":")[0] for x in explain):
                explain.append(e)
    return clean({"tracks": out, "explain": explain})


# ---------- export ----------
# Transpose = move every note up/down by N semitones. Drum tracks are skipped,
# because a drum "note number" chooses the instrument (36 kick, 38 snare):
# transposing it would turn kicks into other drums.
def _transposed(tracks: list[dict], semis: int) -> list[dict]:
    if not semis:
        return tracks
    return [t if t.get("is_drum") else {**t, "notes": [{**n, "p": n["p"] + semis} for n in t["notes"]]} for t in tracks]


# Keep only letters, digits, _ and - in filenames, max 60 characters.
def safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_")[:60] or "track"


# EXPORT: all tracks -> one .mid file (bytes), via midi_io.write_midi.
def export_midi(req: dict) -> bytes:
    return write_midi(_transposed(req["tracks"], int(req.get("transpose", 0))), float(req["bpm"]), int(req.get("beats_per_bar", 4)))


# EXPORT: a zip built in memory (io.BytesIO = a "file" that lives in RAM):
#   <name>_full.mid            all parts together
#   stems/01_Drums....mid      one file per part, numbered in order
def export_zip(req: dict) -> bytes:
    tracks = _transposed(req["tracks"], int(req.get("transpose", 0)))
    bpm, bpb, fname = float(req["bpm"]), int(req.get("beats_per_bar", 4)), safe_name(req.get("filename", "mei"))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{fname}_full.mid", write_midi(tracks, bpm, bpb))
        for i, t in enumerate(tracks, 1):
            z.writestr(f"stems/{i:02d}_{safe_name(t.get('name', 'track'))}.mid", write_midi([t], bpm, bpb))
    return buf.getvalue()
