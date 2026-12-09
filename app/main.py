# ==========================================================================
# main.py  -  THE WEB LAYER (the "front door" of the backend)
# ==========================================================================
# WHAT TO SAY: "This file is deliberately thin. It only turns HTTP requests
# from the browser into normal Python function calls in core.py, and turns
# the results back into HTTP responses. No music logic lives here."
#
# How a request flows:
#   browser fetch()  ->  Uvicorn (web server)  ->  a route below  ->  core.py
#   core.py returns a dict  ->  FastAPI turns it into JSON  ->  browser
#
# Run it with:  uvicorn app.main:app --reload   (run.bat does this for you)
"""MEI web server (FastAPI). Run:  uvicorn app.main:app --reload  then open http://localhost:8000

All the actual work lives in core.py. This file only turns HTTP requests into calls to it.
"""
from __future__ import annotations

import os
from pathlib import Path

# FastAPI pieces we use:
#   Body          -> "read the JSON body of the request into a Python dict"
#   File/UploadFile -> "this endpoint receives an uploaded file"
#   HTTPException -> "stop and send an error status code (e.g. 400) to the browser"
#   FileResponse/Response -> send back a file or raw bytes (MIDI, zip)
#   StaticFiles   -> serve a whole folder as-is (our HTML/CSS/JS and samples)
from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

# core.py holds every feature as a plain function. UserError is our own
# exception type for "the user's input was wrong" (shown to them as-is).
from . import core
from .core import UserError

# ROOT = the project folder (two levels up from this file: app/main.py -> midiforge/).
ROOT = Path(__file__).resolve().parent.parent
# Create the web application object. Uvicorn looks for this exact name: "app.main:app".
app = FastAPI(title="MEI", version="0.2")
# Serve the frontend files. Any URL starting with /static/ is read straight from
# the static/ folder (app.js, audio.js, style.css). /samples/ serves the demo files
# so the "Try a sample" buttons can download them.
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
app.mount("/samples", StaticFiles(directory=ROOT / "samples"), name="samples")

# Safety limits. Uploads over 40 MB are rejected. Audio analysis is cut at 240
# seconds because librosa uses a lot of memory; it can be changed with the
# environment variable MEI_MAX_AUDIO_SECONDS (e.g. lower on a small free server).
MAX_UPLOAD = 40 * 1024 * 1024
# Audio analysis is the memory-heavy part. Small free hosting plans can lower this.
MAX_AUDIO_SECONDS = float(os.environ.get("MEI_MAX_AUDIO_SECONDS", 240))


# run() is a tiny wrapper used by every route.
# It calls the core function, and if that function raises UserError
# ("Add some chords first", "Couldn't read that MIDI file"...), it converts
# it into HTTP status 400 with that friendly message, instead of a crash (500).
# The browser shows the message in a toast popup.
def run(fn, *args):
    try:
        return fn(*args)
    except UserError as e:
        raise HTTPException(status_code=400, detail=str(e))


# Reads an uploaded file into memory as bytes and checks it isn't empty or too big.
# "async"/"await" lets the server handle other requests while the file arrives.
async def read_upload(f: UploadFile) -> bytes:
    data = await f.read()
    if not data:
        raise HTTPException(400, "The uploaded file is empty.")
    if len(data) > MAX_UPLOAD:
        raise HTTPException(400, "File is larger than 40 MB.")
    return data


# Wraps bytes (a .mid or .zip) in a response with a "Content-Disposition:
# attachment" header, which tells the browser "this is a file to download".
def attachment(data: bytes, media_type: str, filename: str) -> Response:
    return Response(data, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


# ---------------------------- ROUTES (ENDPOINTS) ----------------------------
# Each block below is: a decorator saying METHOD + URL, then a small function.
# GET  = "give me something"      POST = "here is data, do work on it"
# The pattern is always the same: read input -> call core.<feature> -> return.
# ---------------------------------------------------------------------------
#
# GET /  -> send the main page (index.html). This is what opens at localhost:8000.
@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


# The little icon in the browser tab, drawn as an inline SVG so we need no image file.
# include_in_schema=False hides it from FastAPI's auto-generated API docs (/docs).
@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="#7c5cff"/><path d="M16 6l10 10-10 10L6 16z" fill="#fff"/></svg>'
    return Response(svg, media_type="image/svg+xml")


# GET /api/meta -> lists of styles, drum kits, instruments and example prompts.
# The frontend calls this once on load to fill its dropdowns and buttons,
# so the UI never hard-codes what the backend supports.
@app.get("/api/meta")
def meta():
    return core.meta(MAX_AUDIO_SECONDS)


# GET /api/diatonic?key=C&mode=major -> the 7 chords that belong to a key
# (C, Dm, Em, F, G, Am, Bdim). Powers the quick-pick chord buttons.
@app.get("/api/diatonic")
def diatonic(key: str = "C", mode: str = "major"):
    return run(core.diatonic, key, mode)


# POST /api/chords/parse  body: {"text": "C G Am F", "beats_per_bar": 4}
# -> chords, detected key, and a ready-to-play chord track.
# 422 = "you forgot a required field" (standard HTTP code for that).
@app.post("/api/chords/parse")
def parse_chords(req: dict = Body(...)):
    if "text" not in req:
        raise HTTPException(422, "Missing 'text'.")
    return run(core.parse_chords, req["text"], int(req.get("beats_per_bar", 4)))


# POST /api/chords/name  body: {"pitches": [60, 64, 67]}  -> {"name": "C"}
# Used live by the on-screen piano and the USB MIDI keyboard.
@app.post("/api/chords/name")
def name_chord(req: dict = Body(...)):
    return run(core.name_chord, [int(p) for p in req.get("pitches", [])])


# POST /api/chords/from-midi  (file upload) -> chords, tempo, key from a .mid file.
@app.post("/api/chords/from-midi")
async def chords_from_midi(file: UploadFile = File(...)):
    return run(core.chords_from_midi, await read_upload(file))


# POST /api/drums  -> BRIEF PART 1: chords + text prompt -> drum MIDI track.
# body: {"chords": [...], "prompt": "lofi, chill", "bpm": 85, "kit": null, "seed": 7}
@app.post("/api/drums")
def drums(req: dict = Body(...)):
    return run(core.drums, req)


# POST /api/project/load  (upload .json or .mid) -> BRIEF PART 2, step 1:
# read the project, find its chords/key/tempo and which parts are missing.
@app.post("/api/project/load")
async def project_load(file: UploadFile = File(...)):
    return run(core.project_load, await read_upload(file), file.filename or "")


# POST /api/stems  -> BRIEF PART 2, step 2: generate the parts you ticked
# (drums, bass, chords, pad, arp, melody), each as its own track ("stem").
@app.post("/api/stems")
def stems(req: dict = Body(...)):
    return run(core.stems, req)


# POST /api/audio/chords  (upload audio) -> BRIEF PART 3: chords, key and tempo
# found in an audio file.
@app.post("/api/audio/chords")
async def audio_chords(file: UploadFile = File(...)):
    return run(core.audio_chords_from_file, await read_upload(file), MAX_AUDIO_SECONDS)


# POST /api/humanize  -> BRIEF PART 4: tracks + slider values -> humanised tracks.
@app.post("/api/humanize")
def humanize(req: dict = Body(...)):
    return run(core.humanize, req)


# POST /api/export/midi -> one .mid file containing all tracks (download).
# safe_name() strips odd characters so the filename is valid on every OS.
@app.post("/api/export/midi")
def export_midi(req: dict = Body(...)):
    return attachment(run(core.export_midi, req), "audio/midi", core.safe_name(req.get("filename", "mei")) + ".mid")


# POST /api/export/zip -> a .zip with the full song + one .mid per part,
# ready to drag into a DAW (Ableton, FL Studio, Logic...).
@app.post("/api/export/zip")
def export_zip(req: dict = Body(...)):
    return attachment(run(core.export_zip, req), "application/zip", core.safe_name(req.get("filename", "mei")) + "_stems.zip")
