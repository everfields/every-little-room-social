"""Everything audible in a room except the voice, made by code: the music-box motif, the door, the room tone, the little props.
No sample and no music by anyone else, so there is nothing to license."""

import math

import numpy as np

SR = 48000


def env(n, a=0.005, r=0.1):
    t = np.arange(n) / SR
    return (np.minimum(1, t / max(a, 1e-4)) * np.exp(-t / max(r, 1e-4))).astype(np.float32)


def lowpass(x, k):
    """A moving average, used only to smooth envelopes (not as an audio filter)."""
    k = max(1, int(k))
    return np.convolve(x, np.ones(k) / k, "same").astype(np.float32)


def lp(x, hz, order=4):
    from scipy.signal import butter, sosfiltfilt
    return sosfiltfilt(butter(order, hz, "low", fs=SR, output="sos"), x).astype(np.float32)


def bp(x, lo, hi, order=3):
    from scipy.signal import butter, sosfiltfilt
    return sosfiltfilt(butter(order, [lo, hi], "band", fs=SR, output="sos"), x).astype(np.float32)


def tine(f, dur=1.6, vol=0.2):
    """A music-box tine: a sine with two inharmonic partials and a quick, ringing decay."""
    n = int(dur * SR); t = np.arange(n) / SR
    s = np.sin(2 * np.pi * f * t) + 0.16 * np.sin(2 * np.pi * 3.0 * f * t) * np.exp(-t * 6) + 0.06 * np.sin(2 * np.pi * 5.4 * f * t) * np.exp(-t * 12)
    return (vol * s * env(n, 0.0015, 0.55)).astype(np.float32)


MOTIF_OPEN = [(0.00, 1318.5), (0.17, 1046.5), (0.34, 784.0), (0.51, 880.0), (0.76, 1046.5)]
MOTIF_CLOSE = [(0.00, 784.0), (0.15, 880.0), (0.30, 1046.5), (0.45, 1318.5), (0.70, 1568.0), (0.70, 1046.5)]


def sfx(kind, rng):
    if kind == "latch":
        n = int(0.12 * SR); t = np.arange(n) / SR
        click = bp(rng.standard_normal(n).astype(np.float32), 900, 5000) * env(n, 0.0003, 0.006)
        knock = np.sin(2 * np.pi * (180 + 60 * np.exp(-t * 40)) * t) * env(n, 0.001, 0.03)
        return 0.5 * click + 0.35 * knock.astype(np.float32)
    if kind == "creak":  # a soft wooden hinge: a slow, wobbling pitch through a narrow band
        n = int(1.0 * SR); t = np.arange(n) / SR
        f = 210 + 60 * np.sin(2 * np.pi * 1.3 * t) + 40 * t
        saw = 2 * ((np.cumsum(f) / SR) % 1) - 1
        g = np.sin(np.pi * t / t[-1]) ** 2
        return (0.06 * bp(saw.astype(np.float32), 180, 1800) * g).astype(np.float32)
    if kind == "swell":  # warm air and light: rising filtered noise
        n = int(1.4 * SR); t = np.arange(n) / SR
        nz = rng.standard_normal(n).astype(np.float32)
        out = lp(nz, 700) * 0.7 + bp(nz, 700, 2600) * 0.12 * (t / t[-1])
        return (0.55 * out * (t / t[-1]) ** 1.6 * np.minimum(1, (t[-1] - t) / 0.12)).astype(np.float32)
    if kind == "whoosh":
        n = int(0.6 * SR); t = np.arange(n) / SR
        nz = rng.standard_normal(n).astype(np.float32)
        sweep = bp(nz, 250, 1400) * 0.8 + bp(nz, 1400, 3500) * 0.15
        return (0.6 * sweep * np.sin(np.pi * t / t[-1]) ** 2).astype(np.float32)
    if kind == "bell":
        n = int(1.8 * SR); t = np.arange(n) / SR
        s = sum(a * np.sin(2 * np.pi * 659.25 * m * t) for m, a in ((1, 1), (2.0, 0.28), (3.01, 0.12), (4.2, 0.05)))
        return (0.16 * s * env(n, 0.002, 0.6)).astype(np.float32)
    if kind == "tick":
        n = int(0.03 * SR); t = np.arange(n) / SR
        return (0.16 * (bp(rng.standard_normal(n).astype(np.float32), 1500, 4500) * 0.6 + np.sin(2 * np.pi * 2200 * t)) * env(n, 0.0004, 0.005)).astype(np.float32)
    if kind == "pop":
        n = int(0.09 * SR); t = np.arange(n) / SR
        f = 700 * np.exp(-t * 18) + 420
        return (0.28 * np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.002, 0.03)).astype(np.float32)
    if kind == "flick":  # a paper page turning
        n = int(0.32 * SR); t = np.arange(n) / SR
        nz = rng.standard_normal(n).astype(np.float32)
        band = bp(nz, 1200, 5000)
        return (0.32 * band * np.sin(np.pi * t / t[-1]) ** 0.7 * (1 + 0.6 * np.sin(2 * np.pi * 23 * t))).astype(np.float32)
    if kind == "scribble":  # a pencil or marker on paper
        n = int(0.55 * SR); t = np.arange(n) / SR
        nz = rng.standard_normal(n).astype(np.float32)
        band = bp(nz, 1800, 5500)
        strokes = (0.55 + 0.45 * np.sin(2 * np.pi * 7 * t)) ** 2
        return (0.13 * band * strokes * np.sin(np.pi * t / t[-1])).astype(np.float32)
    if kind == "stamp":  # a rubber stamp on paper: a short, soft thud
        n = int(0.22 * SR); t = np.arange(n) / SR
        thud = np.sin(2 * np.pi * (95 + 70 * np.exp(-t * 45)) * t) * env(n, 0.001, 0.05)
        return (0.75 * thud + 0.3 * bp(rng.standard_normal(n).astype(np.float32), 500, 2600) * env(n, 0.0006, 0.014)).astype(np.float32)
    if kind == "switch":
        n = int(0.08 * SR)
        nz = rng.standard_normal(n).astype(np.float32)
        return (0.5 * bp(nz, 800, 6000) * env(n, 0.0002, 0.004) + 0.3 * np.sin(2 * np.pi * 1300 * np.arange(n) / SR) * env(n, 0.0005, 0.01)).astype(np.float32)
    if kind == "keys":  # soft typing, one key every 70 ms
        n = int(1.2 * SR); out = np.zeros(n, np.float32)
        for k in range(16):
            i = int((k * 0.07 + rng.uniform(0, 0.012)) * SR); m = int(0.014 * SR)
            out[i:i + m] += 0.18 * bp(rng.standard_normal(m + 400).astype(np.float32), 1200, 5000)[200:200 + m] * env(m, 0.0003, 0.003)
        return out
    raise ValueError(kind)


def pad(dur, chords, bar, vol):
    n = int(dur * SR); out = np.zeros(n, np.float32); t_all = np.arange(n) / SR
    for i in range(int(math.ceil(dur / bar))):
        ch = chords[i % len(chords)]
        a, b = int(i * bar * SR), min(n, int((i + 1) * bar * SR + 0.8 * SR))
        t = t_all[a:b] - i * bar
        e = np.minimum(1, t / 0.9) * np.minimum(1, np.maximum(0, (bar + 0.8 - t) / 0.9))
        s = sum(np.sin(2 * np.pi * f * t) + 0.22 * np.sin(2 * np.pi * 2 * f * t + 0.4) + 0.08 * np.sin(2 * np.pi * 3 * f * t) for f in ch)
        out[a:b] += (vol / len(ch)) * s * e
    return out


def mix_sound(duration, clips, ev, lines, interior, rng):
    n = int(duration * SR)
    vox = np.zeros(n, np.float32)
    for start, a in clips:
        i = int(start * SR); vox[i:i + len(a)] += a[: max(0, min(len(a), n - i))]
    t = np.arange(n) / SR
    bed = np.zeros(n, np.float32)
    # outside: soft wind; inside: a warm room tone with a few fire crackles
    nz = rng.standard_normal(n).astype(np.float32)
    wind = lp(nz, 380) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.23 * t + 1.0))
    wind = 0.9 * wind / (np.abs(wind).max() + 1e-6)
    room = lp(rng.standard_normal(n).astype(np.float32), 220)
    room = 0.5 * room / (np.abs(room).max() + 1e-6)
    crack = np.zeros(n, np.float32)
    for _ in range(int(duration * 3)):
        i = int(rng.uniform(0, n - 2000)); m = int(rng.uniform(0.004, 0.02) * SR)
        crack[i:i + m] += rng.uniform(0.02, 0.06) * rng.standard_normal(m).astype(np.float32) * env(m, 0.0002, 0.004)
    inside = np.clip(interior(t), 0, 1).astype(np.float32)
    bed += 0.035 * wind * (1 - inside) + (0.03 * room + bp(crack, 700, 3200)) * inside
    # the pad: Fmaj7, C/E, Dm7, Bbmaj7, one chord every 3.2 s
    chords = [[174.6, 220.0, 261.6, 329.6], [164.8, 261.6, 329.6, 392.0], [146.8, 220.0, 261.6, 349.2], [116.5, 233.1, 293.7, 349.2]]
    bed += pad(duration, chords, 3.2, 0.05) * (0.55 + 0.45 * inside)
    # duck the bed under the voice
    level = lowpass(np.abs(vox), 2400)
    duck = lowpass(1 - np.clip(level * 12, 0, 0.6), 4800)
    out = vox + bed * duck

    def put(kind_or_sig, at, gain=1.0):
        s = sfx(kind_or_sig, rng) if isinstance(kind_or_sig, str) else kind_or_sig
        i = int(at * SR)
        if 0 <= i < n:
            out[i:i + len(s)] += (gain * s)[: max(0, min(len(s), n - i))]

    for dt, f in MOTIF_OPEN:
        put(tine(f, vol=0.075), 0.05 + dt)
    put("latch", ev["door_open"] - 0.06)
    put("creak", ev["door_open"], 0.8)
    put("swell", ev["to_int"] - 1.25, 0.7)
    put("bell", ev["name_in"], 0.8)
    put("whoosh", ev["to_int"] - 0.2, 0.5)
    for lb in ev["labels"]:
        put("pop", lb)
    put("pop", ev["card_in"], 0.8)
    for k in range(9):
        put("tick", ev["ruler"] + k * ev["ruler_dur"] / 8.5)
    put("scribble", ev["paper_label"], 0.8)
    put("whoosh", ev["pan"], 0.35)
    if "only" in ev:
        put("pop", ev["only"], 0.8)
    if "cal_flip" in ev:
        put("flick", ev["cal_flip"])
        put("scribble", ev["cal_circle"], 0.9)
    for at in ev.get("items", []):
        put("scribble", at, 0.55)
    if "stamp" in ev:
        put("stamp", ev["stamp"])
    put("whoosh", ev["back_toy"], 0.3)
    put("pop", ev["tag_in"], 0.7)
    if "strike" in ev:
        put("scribble", ev["strike"], 0.7)
    put("scribble", ev["write"], 0.9)
    put("whoosh", ev["to_ext"] - 0.25, 0.6)
    put("switch", ev["room_lit"])
    put("keys", ev["brand_type"], 0.8)
    for dt, f in MOTIF_CLOSE:
        put(tine(f, dur=2.2, vol=0.065), ev["brand_mark"] + dt)
    fade = int(0.5 * SR); out[-fade:] *= np.linspace(1, 0, fade)
    peak = np.abs(out).max()
    return out / peak * 0.89 if peak > 0.89 else out
