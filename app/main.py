"""MEI web server (FastAPI). Run:  uvicorn app.main:app --reload  then open http://localhost:8000

All the actual work lives in core.py. This file only turns HTTP requests into calls to it.
"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from . import core
from .core import UserError

ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="MEI", version="0.2")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
app.mount("/samples", StaticFiles(directory=ROOT / "samples"), name="samples")

MAX_UPLOAD = 40 * 1024 * 1024
# Audio analysis is the memory-heavy part. Small free hosting plans can lower this.
MAX_AUDIO_SECONDS = float(os.environ.get("MEI_MAX_AUDIO_SECONDS", 240))


def run(fn, *args):
    try:
        return fn(*args)
    except UserError as e:
        raise HTTPException(status_code=400, detail=str(e))


async def read_upload(f: UploadFile) -> bytes:
    data = await f.read()
    if not data:
        raise HTTPException(400, "The uploaded file is empty.")
    if len(data) > MAX_UPLOAD:
        raise HTTPException(400, "File is larger than 40 MB.")
    return data


def attachment(data: bytes, media_type: str, filename: str) -> Response:
    return Response(data, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="#7c5cff"/><path d="M16 6l10 10-10 10L6 16z" fill="#fff"/></svg>'
    return Response(svg, media_type="image/svg+xml")


@app.get("/api/meta")
def meta():
    return core.meta(MAX_AUDIO_SECONDS)


@app.get("/api/diatonic")
def diatonic(key: str = "C", mode: str = "major"):
    return run(core.diatonic, key, mode)


@app.post("/api/chords/parse")
def parse_chords(req: dict = Body(...)):
    if "text" not in req:
        raise HTTPException(422, "Missing 'text'.")
    return run(core.parse_chords, req["text"], int(req.get("beats_per_bar", 4)))


@app.post("/api/chords/name")
def name_chord(req: dict = Body(...)):
    return run(core.name_chord, [int(p) for p in req.get("pitches", [])])


@app.post("/api/chords/from-midi")
async def chords_from_midi(file: UploadFile = File(...)):
    return run(core.chords_from_midi, await read_upload(file))


@app.post("/api/drums")
def drums(req: dict = Body(...)):
    return run(core.drums, req)


@app.post("/api/project/load")
async def project_load(file: UploadFile = File(...)):
    return run(core.project_load, await read_upload(file), file.filename or "")


@app.post("/api/stems")
def stems(req: dict = Body(...)):
    return run(core.stems, req)


@app.post("/api/audio/chords")
async def audio_chords(file: UploadFile = File(...)):
    return run(core.audio_chords_from_file, await read_upload(file), MAX_AUDIO_SECONDS)


@app.post("/api/humanize")
def humanize(req: dict = Body(...)):
    return run(core.humanize, req)


@app.post("/api/export/midi")
def export_midi(req: dict = Body(...)):
    return attachment(run(core.export_midi, req), "audio/midi", core.safe_name(req.get("filename", "mei")) + ".mid")


@app.post("/api/export/zip")
def export_zip(req: dict = Body(...)):
    return attachment(run(core.export_zip, req), "application/zip", core.safe_name(req.get("filename", "mei")) + "_stems.zip")
