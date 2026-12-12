"""room: every video is one little room of one house. The same house, door, voice, ending and sound; only the subject changes.

    make(post, out_dir, kit)                              the PC's render path (engine/pc/render.py) calls this
    python formats/room/make.py stills batch.json --out sheet.jpg [--only id]     one contact sheet, a row per room, in seconds
    python formats/room/make.py check  batch.json                                 the words, the cues, the length, the photo's source

post["prompts"] is the piece (brief.md lists the fields; everfields/every-little-room scripts/rooms/rooms.mjs writes it from the site's data).
CPU only: Kokoro's stock voice, headless Chrome and ffmpeg. No model, no GPU, no AI picture. The one picture that is not ours is the
maker's own product photo, fetched from the maker at render time and never committed (photo.py, D-166).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402

import photo  # noqa: E402
from sound import SR, mix_sound  # noqa: E402

CACHE = Path(os.environ.get("ROOM_CACHE") or Path.home() / ".cos-pc" / "rooms" / "cache")
SHARDS = int(os.environ.get("ROOM_SHARDS") or 4)
ORDER = ["hook", "name", "who", "size", "fact", "punch"]
_tts: dict = {}


def template() -> dict:
    return json.loads((HERE / "template.json").read_text(encoding="utf-8"))


def ffmpeg() -> str:
    """The PC's copy under social-pc/tools is blocked by a Windows policy; this one runs (2026-12-12)."""
    for p in (os.environ.get("FFMPEG_BIN"), "C:/dev/bot-for-president/design/node_modules/ffmpeg-static/ffmpeg.exe", shutil.which("ffmpeg")):
        if p and Path(p).is_file():
            return str(p)
    raise RuntimeError("no ffmpeg that runs: set FFMPEG_BIN")


# ---------------------------------------------------------------- voice
def voice(text: str, v: str, lang: str, speed: float) -> tuple[np.ndarray, list[dict]]:
    """(audio at SR, words [{w, s, e}] in seconds), cached by text: a second look costs nothing."""
    d = CACHE / "voice"
    d.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(f"{v}|{speed}|{text}".encode()).hexdigest()[:16]
    wav, meta = d / f"{key}.wav", d / f"{key}.json"
    if not (wav.exists() and meta.exists()):
        from kokoro import KPipeline
        pipe = _tts.get(lang) or _tts.setdefault(lang, KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M", device="cpu"))
        chunks, words, off = [], [], 0.0
        for r in pipe(text, voice=v, speed=speed):
            a = np.asarray(r.audio)
            for tk in r.tokens or []:
                if tk.start_ts is None or not re.search(r"\w", tk.text):
                    continue
                words.append({"w": tk.text, "s": round(off + tk.start_ts, 3), "e": round(off + tk.end_ts, 3)})
            chunks.append(a)
            off += len(a) / 24000
        pcm = (np.clip(np.concatenate(chunks), -1, 1) * 32767).astype("<i2")
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm.tobytes())
        meta.write_text(json.dumps(words), encoding="utf-8")
    with wave.open(str(wav), "rb") as w:
        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32767
    words = json.loads(meta.read_text(encoding="utf-8"))
    idx = np.where(np.abs(a) > 0.01)[0]
    i0, i1 = (max(0, idx[0] - 600), idx[-1] + 1800) if len(idx) else (0, len(a))
    a, shift = a[i0:i1], i0 / 24000
    words = [{"w": x["w"], "s": round(max(0, x["s"] - shift), 3), "e": round(max(0, x["e"] - shift), 3)} for x in words]
    x = np.linspace(0, len(a) - 1, int(len(a) * SR / 24000))
    return np.interp(x, np.arange(len(a)), a).astype(np.float32), words


# ---------------------------------------------------------------- timeline
def norm(w: str) -> str:
    return re.sub(r"[^a-z0-9]", "", w.lower())


def cue(lines: dict, ref: list, off: float = 0.0) -> float:
    ln = lines[ref[0]]
    for x in ln["words"]:
        if norm(x["w"]) and norm(x["w"]).startswith(norm(ref[1])):
            return round(ln["start"] + x["s"] + off, 3)
    raise ValueError(f"the cue word {ref[1]!r} is not spoken in the line {ref[0]!r}: {ln['text']!r}")


def events(L: dict, p: dict, cut: dict, duration: float) -> dict:
    pace, f, m = cut["pace"], p["fact"], p["measure"]
    ev = {"door_open": round(L["hook"]["start"] + 0.55, 3), "door_dur": round(1.5 * pace, 3), "name_in": L["name"]["start"]}
    ev["to_int"] = round(L["name"]["end"] + 0.22, 3)
    ev["card_in"] = round(max(L["who"]["start"] - 0.05, ev["to_int"] + 0.1), 3)
    ev["labels"] = [cue(L, lb["cue"], -0.05) for lb in p["product"].get("labels") or []]
    ev["ruler"] = cue(L, m["cue"], -0.1) if m.get("cue") else round(L["size"]["start"] + 0.3, 3)
    ev["ruler_dur"] = 0.9
    ev["paper_label"] = round(ev["ruler"] + 0.55, 3) if not m.get("paper_cue") else cue(L, m["paper_cue"], -0.1)
    ev["pan"] = cue(L, f["pan_cue"], -0.25) if f.get("pan_cue") else round(L["fact"]["start"] - 0.2, 3)
    if f["kind"] == "calendar":
        if f.get("only"):
            ev["only"] = cue(L, f["only"]["cue"], -0.05)
        ev["cal_flip"] = cue(L, f["flip_cue"], -0.05)
        ev["cal_circle"] = round(ev["cal_flip"] + 0.5, 3)
    else:
        ev["items"] = [cue(L, x["cue"], -0.08) for x in (f["items"] if f["kind"] == "checklist" else f["lines"])]
    if f.get("stamp"):
        ev["stamp"] = cue(L, f["stamp"]["cue"], 0.02)
    ev["back_toy"] = round(L["punch"]["start"] - 0.2, 3)
    ev["tag_in"] = round(L["punch"]["start"] - 0.02, 3)
    if p["punch"].get("struck"):
        ev["strike"] = cue(L, p["punch"]["strike_cue"])
    # the tag is read, not only written: its words are done a second before the light takes the room
    ev["write"] = round(min(cue(L, p["punch"]["write_cue"], -0.05), L["close"]["start"] - 1.25), 3)
    if "strike" in ev:
        ev["strike"] = round(min(ev["strike"], ev["write"] - 0.3), 3)
    ev["to_ext"] = round(L["close"]["start"] - 0.15, 3)
    ev["room_lit"] = round(L["close"]["start"] + 0.35, 3)
    ev["brand_mark"] = round(L["brand"]["start"] - 0.1, 3)
    ev["brand_type"] = round(L["brand"]["start"] + 0.05, 3)
    ev["end"] = duration
    return ev


def lay_out(p: dict, cut_name: str = "youtube") -> tuple[dict, list]:
    """The voice, the timeline and the photo of one piece: everything the scene and the sound need."""
    t = template()
    cut = t["cuts"][cut_name]
    by_id = {ln["id"]: ln for ln in p["lines"]}
    if [ln["id"] for ln in p["lines"]] != ORDER:
        raise ValueError(f"lines: exactly {', '.join(ORDER)}, in that order")
    at, lines, clips = cut["lead"], {}, []
    gaps = {"hook": 0.0, "name": 0.3, "who": 0.45, "size": 0.35, "fact": 0.4, "punch": 0.4}
    for ln in [by_id[i] for i in ORDER] + t["closing"]:
        a, words = voice(ln.get("say") or ln["text"], t["voice"]["voice"], t["voice"]["lang"], round(cut["speed"] * ln.get("speed", 1.0), 3))
        start = at + ln.get("gap", gaps.get(ln["id"], 0.3)) * cut["gap_scale"]
        dur = len(a) / SR
        lines[ln["id"]] = {"start": round(start, 3), "end": round(start + dur, 3), "text": ln["text"], "words": words}
        clips.append((start, a))
        at = start + dur + ln.get("hold", {"name": 0.3, "punch": 0.75}.get(ln["id"], 0.0)) * cut["gap_scale"]
    duration = round(at + cut["tail"], 3)
    piece = {**p, "product": {"base_frac": 0.97, **photo.prepare(p["product"], CACHE / "photos")}}
    return {"piece": piece, "cut": {**cut, "name": cut_name}, "template": t, "lines": lines, "ev": events(lines, p, cut, duration), "duration": duration}, clips


# ---------------------------------------------------------------- pictures
def draw(tl: dict, work: Path, frames: Path, times: list[float] | None = None, shards: int = SHARDS) -> None:
    work.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(frames, ignore_errors=True)
    (work / "timeline.json").write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")
    cmd = ["node", str(HERE / "render.mjs"), "--root", str(HERE), "--scene", "scene/index.html", "--timeline", str(work / "timeline.json"),
           "--photo", tl["piece"]["product"]["file"], "--out", str(frames), "--fps", str(tl["template"]["size"]["fps"])]
    if times:
        cmd += ["--times", ",".join(f"{x:.2f}" for x in times)]
    n = 1 if times else max(1, shards)
    quiet = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    ps = [subprocess.Popen([*cmd, "--shard", f"{i}/{n}"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", **quiet) for i in range(n)]
    for q in ps:
        out, err = q.communicate(timeout=900)
        logs = json.loads(out.strip().splitlines()[-1]).get("logs", []) if q.returncode == 0 and out.strip() else []
        if q.returncode or any("EXC" in x for x in logs):
            raise RuntimeError(f"the scene failed: {(err or ' '.join(logs))[-900:]}")


def ff(*args: str) -> str:
    quiet = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    r = subprocess.run([ffmpeg(), "-hide_banner", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", **quiet)
    if r.returncode:
        raise RuntimeError(f"ffmpeg: {r.stderr[-700:]}")
    return r.stderr


def make(post: dict, out_dir, kit=None) -> dict:
    t0, work = time.time(), Path(out_dir)
    problems = check_piece(post["prompts"])
    if problems:
        raise ValueError(f"{post['id']}: " + "; ".join(problems))
    tl, clips = lay_out(post["prompts"], post["prompts"].get("cut", "youtube"))
    ev, duration, fps = tl["ev"], tl["duration"], tl["template"]["size"]["fps"]
    frames = work / "frames"
    draw(tl, work, frames)
    want, got = math.ceil(duration * fps), len(list(frames.glob("f*.jpg")))
    if got != want:
        raise RuntimeError(f"{post['id']}: {got} frames drawn, {want} expected")
    a_in, a_out = ev["to_int"], ev["to_ext"]
    inside = lambda tt: np.clip((tt - a_in + 0.3) / 0.6, 0, 1) * np.clip((a_out + 0.3 - tt) / 0.6, 0, 1)  # noqa: E731
    mix = mix_sound(duration, clips, ev, tl["lines"], inside, np.random.default_rng(11))
    wav = work / "mix.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((mix * 32767).astype("<i2").tobytes())
    # two passes of loudnorm, so a short clip lands near -14 LUFS
    m = ff("-i", str(wav), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-")
    j = json.loads(m[m.rindex("{"): m.rindex("}") + 1])
    af = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={j['input_i']}:measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}:"
          f"measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true")
    out = work / f"{post['id']}.mp4"
    ff("-v", "error", "-y", "-framerate", str(fps), "-i", str(frames / "f%05d.jpg"), "-i", str(wav), "-c:v", "libx264", "-preset", "medium", "-crf", "19",
       "-pix_fmt", "yuv420p", "-af", af, "-ar", "48000", "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-shortest", "-movflags", "+faststart", str(out))
    ff("-v", "error", "-y", "-i", str(out), "-vf", "fps=1/2,scale=200:-1,tile=12x1", "-frames:v", "1", "-q:v", "3", str(work / "strip.jpg"))
    shutil.rmtree(frames, ignore_errors=True)
    (work / "made.json").write_text(json.dumps({"id": post["id"], "duration_s": duration, "wall_s": round(time.time() - t0, 1), "photo": {k: tl["piece"]["product"][k] for k in ("url", "page", "maker", "sha256")}}), encoding="utf-8")
    # No AI picture: code-drawn art and the maker's photo. The narrator is a stock synthetic voice, said on the end card and in the description.
    return {"file": out, "ai": {"generated": False}}


# ---------------------------------------------------------------- checks and stills
def check_piece(p: dict) -> list[str]:
    out = []
    for k in ("room", "subject", "titles", "lines", "name_card", "product", "measure", "fact", "punch"):
        if k not in p:
            out.append(f"missing {k}")
    if out:
        return out
    try:
        photo.check_source(p["product"]["url"], p["product"]["page"], p["product"]["maker"])
    except (ValueError, KeyError) as e:
        out.append(str(e))
    for ln in p["lines"]:
        if ln["id"] in ("who", "size", "fact") and not ln.get("sources"):
            out.append(f"line {ln['id']}: a fact with no source")
    f = p["fact"]
    if f["kind"] not in ("calendar", "checklist", "note"):
        out.append(f"fact.kind {f['kind']}: calendar, checklist or note")
    for x in f.get("items") or []:
        if len(x["text"]) > 34:
            out.append(f"checklist item too long ({len(x['text'])} of 34): {x['text']}")
    if len(p["name_card"]["lines"]) > 2 or any(len(x) > 62 for x in p["name_card"]["lines"]):
        out.append("name_card: at most two lines of 62 characters")
    return out


def look_times(tl: dict) -> list[float]:
    ev, L = tl["ev"], tl["lines"]
    return [0.1, ev["name_in"] + 0.25, ev["card_in"] + 1.5, min(ev["ruler"] + 1.7, ev["pan"]), L["fact"]["end"] - 0.05, ev["back_toy"] + 0.75, max(ev["write"] + 0.6, L["punch"]["end"] - 0.1), tl["duration"] - 0.2]


def stills(posts: list[dict], out: Path, tmp: Path) -> None:
    from PIL import Image, ImageDraw
    rows = []
    for post in posts:
        tl, _ = lay_out(post["prompts"], post["prompts"].get("cut", "youtube"))
        ts = look_times(tl)
        d = tmp / post["id"]
        draw(tl, d, d / "stills", ts)
        rows.append((f"{post['id']}  {tl['duration']:.1f} s", [Image.open(d / "stills" / f"f{i:05d}.jpg").convert("RGB") for i in range(len(ts))]))
    w, h = 250, 444
    sheet = Image.new("RGB", (w * 8, (h + 18) * len(rows)), "#222")
    dr = ImageDraw.Draw(sheet)
    for r, (label, ims) in enumerate(rows):
        dr.text((6, r * (h + 18) + 3), label, fill="white")
        for c, im in enumerate(ims):
            sheet.paste(im.resize((w - 4, h)), (c * w + 2, r * (h + 18) + 18))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=86)


def main() -> None:
    cmd, batch = sys.argv[1], json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    opt = lambda k, d=None: sys.argv[sys.argv.index(f"--{k}") + 1] if f"--{k}" in sys.argv else d  # noqa: E731
    posts = [p for p in batch["posts"] if p["format"] == "room" and opt("only", p["id"]) == p["id"]]
    if cmd == "check":
        lo, hi = template()["length_s"]
        bad = 0
        for p in posts:
            probs = check_piece(p["prompts"])
            try:
                tl, _ = lay_out(p["prompts"])
                if not lo <= tl["duration"] <= hi:
                    probs.append(f"{tl['duration']:.1f} s, outside {lo} to {hi}")
                print(f"{p['id']}: {tl['duration']:.1f} s")
            except Exception as e:  # noqa: BLE001
                probs.append(str(e))
            for x in probs:
                print(f"  ! {x}")
            bad += len(probs)
        sys.exit(1 if bad else 0)
    if cmd == "stills":
        stills(posts, Path(opt("out", "stills.jpg")), Path(opt("tmp", str(CACHE / "stills"))))
        print(opt("out", "stills.jpg"))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
