"""Run: pytest -q"""
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app import theory  # noqa: E402
from app.drums import generate_drums, parse_prompt  # noqa: E402
from app.humanize import humanize_track  # noqa: E402
from app.main import app  # noqa: E402
from app.midi_io import chord_track, chords_from_tracks, read_midi, write_midi  # noqa: E402
from app.stems import generate_stems  # noqa: E402

client = TestClient(app)
SAMPLES = ROOT / "samples"


# ---------- theory ----------
@pytest.mark.parametrize("prog,key", [("C G Am F", "C major"), ("Am F C G", "A minor"), ("Dm7 G7 Cmaj7", "C major"),
                                      ("Bb Eb F Gm", "Bb major"), ("Am Dm E7 Am", "A minor")])
def test_key_from_chords(prog, key):
    assert theory.key_name(*theory.key_from_chords(theory.parse_progression(prog))[:2]) == key


def test_parse_progression_durations():
    ch = theory.parse_progression("C*2 G:2 Am/E")
    assert [c.dur for c in ch] == [8, 2, 4] and ch[2].bass == 4 and ch[2].name == "Am/E"


@pytest.mark.parametrize("prog", ["Cmaj7 Am7 Dm7 G7 C/E F G Am", "Bb Eb F Gm", "E B C#m A", "Dm7b5 G7 Cm"])
def test_chord_midi_roundtrip(prog):
    """Chords -> MIDI notes -> recognised chords must give the same names back."""
    ch = theory.parse_progression(prog)
    tracks, _, _ = read_midi(write_midi([chord_track(ch)], 100))
    assert [c.name for c in chords_from_tracks(tracks)] == [c.name for c in ch]


# ---------- drums ----------
def test_prompt_parsing():
    p = parse_prompt("Lofi hip hop, chill, 85 bpm")
    assert p["style"] == "lofi" and p["bpm"] == 85 and p["energy"] < 0.5


@pytest.mark.parametrize("prompt,style", [("energetic rock", "rock"), ("house groove", "house"), ("jazz swing", "jazz"),
                                          ("dark trap", "trap"), ("something", "pop")])
def test_drums_follow_prompt(prompt, style):
    ch = theory.parse_progression("C G Am F C G Am F")
    d = generate_drums(ch, prompt)
    assert d["style"] == style and d["track"]["is_drum"] and len(d["track"]["notes"]) > 20
    assert max(n["s"] for n in d["track"]["notes"]) < 32  # 8 bars of 4/4
    assert d["explain"]


def test_drums_deterministic_with_seed():
    ch = theory.parse_progression("C G Am F")
    assert generate_drums(ch, "pop", seed=1)["track"]["notes"] == generate_drums(ch, "pop", seed=1)["track"]["notes"]


# ---------- stems ----------
def test_stems_stay_in_key():
    ch = theory.parse_progression("Am F C G")
    res = generate_stems(ch, (9, "minor"), 90, ["bass", "melody", "chords"], "pop")
    mel = next(t for t in res["tracks"] if t["role"] == "melody")
    scale = set(theory.scale_pcs(9, "minor"))
    assert all(n["p"] % 12 in scale for n in mel["notes"])
    bass = next(t for t in res["tracks"] if t["role"] == "bass")
    assert all(n["p"] < 55 for n in bass["notes"])


# ---------- humanize ----------
def test_humanize_changes_but_stays_close():
    ch = theory.parse_progression("C G Am F")
    t = generate_drums(ch, "pop")["track"]
    h, ex = humanize_track(t, 100, timing_ms=10, velocity=8)
    assert len(h["notes"]) == len(t["notes"]) and ex
    diffs = [abs(a["s"] - b["s"]) for a, b in zip(sorted(t["notes"], key=lambda n: (n["s"], n["p"])), h["notes"])]
    assert max(diffs) < 0.2  # under ~120 ms at 100 BPM
    assert any(d > 0 for d in diffs)


# ---------- API ----------
def test_api_end_to_end():
    r = client.post("/api/chords/parse", json={"text": "C G Am F"})
    assert r.status_code == 200
    chords = r.json()["chords"]
    d = client.post("/api/drums", json={"chords": chords, "prompt": "lofi"}).json()
    s = client.post("/api/stems", json={"chords": chords, "bpm": 90, "roles": ["bass", "melody"]}).json()
    tracks = [d["track"]] + s["tracks"]
    z = client.post("/api/export/zip", json={"tracks": tracks, "bpm": 90, "transpose": 2})
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert len(names) == 4 and any("Drums" in n for n in names)


def test_api_project_samples():
    for name in ("project_late_night_drive.json", "project_half_finished.mid"):
        with open(SAMPLES / name, "rb") as f:
            r = client.post("/api/project/load", files={"file": (name, f)})
        assert r.status_code == 200, r.text
        assert r.json()["chords"]
    with open(SAMPLES / "project_half_finished.mid", "rb") as f:
        j = client.post("/api/project/load", files={"file": ("p.mid", f)}).json()
    assert "drums" in j["suggested_roles"] and "bass" in j["suggested_roles"]


def test_bad_inputs_give_friendly_errors():
    assert client.post("/api/chords/parse", json={"text": "H7 X"}).status_code == 400
    r = client.post("/api/chords/from-midi", files={"file": ("x.mid", b"not midi")})
    assert r.status_code == 400 and "MIDI" in r.json()["detail"]


# ---------- audio (slow: ~5 s per clip) ----------
@pytest.mark.parametrize("fname", ["audio_pop_C_major.wav", "audio_minor_ballad.wav"])
def test_audio_chords_on_synthetic_clips(fname):
    from app.chords_audio import extract_chords
    truth = json.loads((SAMPLES / "audio_ground_truth.json").read_text())[fname]
    res = extract_chords((SAMPLES / fname).read_bytes())
    assert [c["name"] for c in res["chords"]] == truth["chords"].split()
    assert abs(res["bpm"] - truth["bpm"]) < 5
