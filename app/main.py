"""MEI API (FastAPI). Run:  uvicorn app.main:app --reload  then open http://localhost:8000"""
from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import theory
from .drums import KITS, STYLES, generate_drums
from .humanize import humanize_track
from .midi_io import chord_track, chords_from_tracks, read_midi, write_midi
from .stems import INSTRUMENT_CHOICES, generate_stems
from .theory import Chord

ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="MEI", version="0.1")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
app.mount("/samples", StaticFiles(directory=ROOT / "samples"), name="samples")

MAX_UPLOAD = 40 * 1024 * 1024


def clean(o):
    """Convert numpy scalars/arrays to plain Python so FastAPI can serialise them."""
    import numpy as np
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


def bad(msg: str, code: int = 400):
    raise HTTPException(status_code=code, detail=msg)


async def read_upload(f: UploadFile) -> bytes:
    data = await f.read()
    if not data:
        bad("The uploaded file is empty.")
    if len(data) > MAX_UPLOAD:
        bad("File is larger than 40 MB.")
    return data


def chords_out(chords: list[Chord], bpb: int) -> dict:
    tonic, mode, conf = theory.key_from_chords(chords) if chords else (0, "major", 0)
    return {"chords": [c.to_dict() for c in chords], "key": theory.key_name(tonic, mode), "key_tuple": [tonic, mode],
            "key_confidence": round(conf, 2), "diatonic": theory.diatonic_chords(tonic, mode),
            "bars": round(sum(c.dur for c in chords) / bpb, 2) if chords else 0}


def parse_key(text: str | None, chords: list[Chord]) -> tuple[int, str]:
    if text:
        m = re.match(r"^\s*([A-Ga-g][#b]?)\s*(m|min|minor|maj|major)?\s*$", text)
        if m:
            mode = "minor" if (m.group(2) or "").startswith("m") and m.group(2) not in ("maj", "major") else "major"
            return theory.note_to_pc(m.group(1)), mode
    t, mo, _ = theory.key_from_chords(chords)
    return t, mo


# ---------- pages ----------
@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="#7c5cff"/><path d="M16 6l10 10-10 10L6 16z" fill="#fff"/></svg>'
    return Response(svg, media_type="image/svg+xml")


@app.get("/api/meta")
def meta():
    return {
        "styles": [{"id": k, "label": v["label"], "bpm": v["bpm"], "desc": v["desc"]} for k, v in STYLES.items()],
        "kits": [{"id": k, "label": v[1]} for k, v in KITS.items()],
        "instruments": {r: list(v.keys()) for r, v in INSTRUMENT_CHOICES.items()},
        "qualities": list(theory.CHORD_QUALITIES.keys()),
        "example_prompts": ["lofi hip hop, chill, laid back", "energetic rock with big fills", "house groove 124 bpm",
                            "dark trap, hard, half-time", "jazz swing with brushes", "funky and busy", "slow piano ballad, soft"],
    }


# ---------- chords ----------
class ParseReq(BaseModel):
    text: str
    beats_per_bar: int = 4


@app.post("/api/chords/parse")
def parse_chords(req: ParseReq):
    try:
        chords = theory.parse_progression(req.text, req.beats_per_bar)
    except ValueError as e:
        bad(str(e))
    out = chords_out(chords, req.beats_per_bar)
    out["track"] = chord_track(chords)
    return clean(out)


@app.get("/api/diatonic")
def diatonic(key: str = "C", mode: str = "major"):
    t = theory.note_to_pc(key)
    return {"key": theory.key_name(t, mode), "chords": theory.diatonic_chords(t, mode)}


class NameReq(BaseModel):
    pitches: list[int]


@app.post("/api/chords/name")
def name_chord(req: NameReq):
    import numpy as np
    if not req.pitches:
        return {"name": ""}
    w = np.zeros(12)
    for p in req.pitches:
        w[p % 12] += 1
    r, q, _ = theory.name_chord_from_pcs(w, min(req.pitches) % 12)
    c = Chord(r, q, 0, 4, min(req.pitches) % 12 if min(req.pitches) % 12 != r else None)
    return {"name": c.name, "root": r, "quality": q, "bass": c.bass}


@app.post("/api/chords/from-midi")
async def chords_from_midi(file: UploadFile = File(...)):
    data = await read_upload(file)
    try:
        tracks, bpm, bpb = read_midi(data)
    except Exception:
        bad("Couldn't read that file as MIDI. Please upload a .mid or .midi file.")
    chords = chords_from_tracks(tracks)
    if not chords:
        bad("No notes found in this MIDI file.")
    out = chords_out(chords, bpb)
    out.update({"bpm": bpm, "beats_per_bar": bpb, "source_tracks": tracks,
                "explain": [f"Read **{sum(len(t['notes']) for t in tracks)} notes** at **{bpm:g} BPM** in {bpb}/4.",
                            "Grouped notes that sound together and matched each group against chord shapes to name it.",
                            f"Found **{len(chords)} chords**: " + " → ".join(c.name for c in chords[:16]) + (" …" if len(chords) > 16 else "")]})
    return clean(out)


# ---------- drums ----------
class DrumReq(BaseModel):
    chords: list[dict]
    prompt: str = ""
    bpm: float | None = None
    kit: str | None = None
    beats_per_bar: int = 4
    seed: int = 7
    bpm_source: str = "you set it"


@app.post("/api/drums")
def drums(req: DrumReq):
    chords = [Chord.from_dict(c) for c in req.chords]
    if not chords:
        bad("Add some chords first.")
    return clean(generate_drums(chords, req.prompt, req.bpm, req.kit, req.beats_per_bar, req.seed, bpm_source=req.bpm_source))


# ---------- project -> stems ----------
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
            chords = [Chord.from_dict(c) for c in obj["chords"]]
    else:
        bad("Project JSON needs a 'chords' string or a 'sections' list.")
    key = parse_key(obj.get("key"), chords)
    return {"name": obj.get("name", "Untitled project"), "bpm": float(obj.get("bpm", 100)), "beats_per_bar": bpb,
            "chords": chords, "key": key, "sections": sections, "tracks": [], "prompt": obj.get("style", "")}


@app.post("/api/project/load")
async def project_load(file: UploadFile = File(...)):
    data = await read_upload(file)
    name = (file.filename or "").lower()
    explain = []
    if name.endswith(".json"):
        try:
            proj = project_from_json(json.loads(data))
        except (ValueError, KeyError, json.JSONDecodeError) as e:
            bad(f"Couldn't read project JSON: {e}")
        explain.append(f"Loaded project **{proj['name']}** from JSON.")
        if proj["sections"]:
            explain.append("Sections: " + ", ".join(f"{s['name']} (bars {int(s['start']/proj['beats_per_bar'])+1}–{int(s['end']/proj['beats_per_bar'])})" for s in proj["sections"]) + ".")
    elif name.endswith((".mid", ".midi")):
        try:
            tracks, bpm, bpb = read_midi(data)
        except Exception:
            bad("Couldn't read that MIDI file.")
        chords = chords_from_tracks(tracks)
        if not chords:
            bad("No pitched notes found in this MIDI project.")
        t, mo, _ = theory.key_from_chords(chords)
        proj = {"name": file.filename, "bpm": bpm, "beats_per_bar": bpb, "chords": chords, "key": (t, mo),
                "sections": [], "tracks": tracks, "prompt": ""}
        explain.append(f"Loaded MIDI project with **{len(tracks)} track(s)**: " + ", ".join(f"{tr['name']} ({tr['role']})" for tr in tracks) + ".")
        explain.append("Worked out the chord progression from the notes in the existing tracks.")
    else:
        bad("Upload a project as .json or .mid")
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


class StemReq(BaseModel):
    chords: list[dict]
    key: list | None = None
    bpm: float = 100
    roles: list[str] = Field(default_factory=lambda: ["drums", "bass", "chords", "melody"])
    prompt: str = ""
    instruments: dict = Field(default_factory=dict)
    kit: str | None = None
    beats_per_bar: int = 4
    seed: int = 11


@app.post("/api/stems")
def stems(req: StemReq):
    chords = [Chord.from_dict(c) for c in req.chords]
    if not chords:
        bad("No chords to build stems from.")
    if not req.roles:
        bad("Pick at least one part to generate.")
    key = (int(req.key[0]), str(req.key[1])) if req.key else theory.key_from_chords(chords)[:2]
    return clean(generate_stems(chords, key, req.bpm, req.roles, req.prompt, req.instruments, req.kit, req.beats_per_bar, req.seed))


# ---------- audio -> chords ----------
@app.post("/api/audio/chords")
async def audio_chords(file: UploadFile = File(...)):
    data = await read_upload(file)
    from .chords_audio import extract_chords  # lazy: librosa import is slow
    try:
        res = extract_chords(data)
    except ValueError as e:
        bad(str(e))
    except Exception as e:
        bad(f"Couldn't decode that audio. WAV, FLAC and OGG always work. MP3 needs ffmpeg installed. ({type(e).__name__})")
    chords = [Chord.from_dict(c) for c in res["chords"]]
    res["track"] = chord_track(chords, "Detected chords") if chords else None
    res["diatonic"] = theory.diatonic_chords(*res["key_tuple"])
    return clean(res)


# ---------- humanize ----------
class HumanizeReq(BaseModel):
    tracks: list[dict]
    bpm: float
    timing_ms: float = 12
    velocity: float = 10
    swing: float = 0.5
    swing_grid: float = 0.25
    feel: str = "none"
    accents: float = 0.5
    strum_ms: float = 8
    seed: int = 3


@app.post("/api/humanize")
def humanize(req: HumanizeReq):
    out, explain = [], []
    for t in req.tracks:
        nt, ex = humanize_track(t, req.bpm, req.timing_ms, req.velocity, req.swing, req.swing_grid, req.feel,
                                req.accents, req.strum_ms, req.seed)
        out.append(nt)
        for e in ex:  # union of explanations, keep order, drop near-duplicates
            if e not in explain and not any(e.split(":")[0] == x.split(":")[0] for x in explain):
                explain.append(e)
    return clean({"tracks": out, "explain": explain})


# ---------- export ----------
class ExportReq(BaseModel):
    tracks: list[dict]
    bpm: float
    beats_per_bar: int = 4
    transpose: int = 0
    filename: str = "mei"


def _transposed(tracks: list[dict], semis: int) -> list[dict]:
    if not semis:
        return tracks
    return [t if t.get("is_drum") else {**t, "notes": [{**n, "p": n["p"] + semis} for n in t["notes"]]} for t in tracks]


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_")[:60] or "track"


@app.post("/api/export/midi")
def export_midi(req: ExportReq):
    data = write_midi(_transposed(req.tracks, req.transpose), req.bpm, req.beats_per_bar)
    return Response(data, media_type="audio/midi",
                    headers={"Content-Disposition": f'attachment; filename="{_safe(req.filename)}.mid"'})


@app.post("/api/export/zip")
def export_zip(req: ExportReq):
    tracks = _transposed(req.tracks, req.transpose)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{_safe(req.filename)}_full.mid", write_midi(tracks, req.bpm, req.beats_per_bar))
        for i, t in enumerate(tracks, 1):
            z.writestr(f"stems/{i:02d}_{_safe(t.get('name', 'track'))}.mid", write_midi([t], req.bpm, req.beats_per_bar))
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{_safe(req.filename)}_stems.zip"'})
