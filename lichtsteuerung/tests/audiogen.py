"""Synthetische DnB-artige Testsignale: Kick + Snare + Bass, Breakdown mit Riser, Drop."""

import numpy as np

SR = 44100


def kick(sr=SR):
    n = int(0.15 * sr)
    t = np.arange(n) / sr
    env = np.exp(-t * 25)
    return (np.sin(2 * np.pi * (50 + 120 * np.exp(-t * 40)) * t) * env).astype(np.float32)


def snare(rng, sr=SR):
    n = int(0.12 * sr)
    t = np.arange(n) / sr
    return (rng.standard_normal(n) * np.exp(-t * 30) * 0.4).astype(np.float32)


def track(bpm=174.0, intro_bars=16, breakdown_bars=8, drop_bars=8, sr=SR, seed=1):
    """Liefert (Signal, Drop-Zeitpunkt in s, Breakdown-Start in s)."""
    rng = np.random.default_rng(seed)
    beat = 60.0 / bpm
    bars = intro_bars + breakdown_bars + drop_bars
    total = bars * 4 * beat
    sig = np.zeros(int((total + 1) * sr), np.float32)
    k, sn = kick(sr), snare(rng, sr)

    def add(x, t, gain=1.0):
        i = int(t * sr)
        m = min(len(x), len(sig) - i)
        sig[i:i + m] += x[:m] * gain

    bd_start = intro_bars * 4 * beat
    drop_t = (intro_bars + breakdown_bars) * 4 * beat
    for b in range(bars * 4):
        t = b * beat
        in_bd = bd_start <= t < drop_t
        if not in_bd:
            if b % 4 in (0, 2):
                add(k, t, 0.9 if b % 4 == 0 else 0.6)  # Taktanfang etwas lauter
            if b % 4 in (1, 3):
                add(sn, t)
    # Sub-Bass außerhalb des Breakdowns
    tt = np.arange(len(sig)) / sr
    sub = (np.sin(2 * np.pi * 45 * tt) * 0.25).astype(np.float32)
    mask = (tt < bd_start) | (tt >= drop_t)
    sig += sub * mask
    # Riser im Breakdown: Rauschen, das lauter wird
    bd = (tt >= bd_start) & (tt < drop_t)
    ramp = np.clip((tt - bd_start) / max(drop_t - bd_start, 1e-9), 0, 1)
    sig += (rng.standard_normal(len(sig)) * 0.03 * (0.3 + 4 * ramp ** 2) * bd).astype(np.float32)
    # leises Pad im Breakdown, damit es nicht still ist
    sig += (np.sin(2 * np.pi * 440 * tt) * 0.05 * bd).astype(np.float32)
    return np.clip(sig * 0.7, -1, 1).astype(np.float32), drop_t, bd_start


def neuro(bpm=185.0, seconds=40, reese=1.0, sr=SR, seed=3):
    """Neurofunk-artig: DnB-Beat (Kick auf 1 und 3-und, Snare auf 2 und 4, Achtel-Hats) unter einem
    lauten, durchgehenden Reese-Bass (zwei verstimmte Sägezähne). Der Bass verdeckt die Kicks."""
    from scipy.signal import butter, sosfilt

    rng = np.random.default_rng(seed)
    n = int(seconds * sr)
    t = np.arange(n) / sr
    sig = np.zeros(n, np.float32)
    beat = 60.0 / bpm
    k, sn = kick(sr), snare(rng, sr)
    hat_n = int(0.03 * sr)

    def add(x, at, gain=1.0):
        i = int(at * sr)
        m = min(len(x), n - i)
        if m > 0:
            sig[i:i + m] += x[:m] * gain

    b = 0
    while b * beat < seconds:
        pos = b % 4
        if pos == 0:
            add(k, b * beat, 0.9)
        if pos == 2:
            add(k, (b + 0.5) * beat, 0.7)
        if pos in (1, 3):
            add(sn, b * beat)
        for h in (0.0, 0.5):
            hat = rng.standard_normal(hat_n) * np.exp(-np.arange(hat_n) / sr * 120)
            add(hat.astype(np.float32), (b + h) * beat, 0.15)
        b += 1
    f = 55 * np.where((t / (4 * beat)).astype(int) % 2 == 0, 1.0, 0.75)
    saw = 2 * (np.cumsum(f / sr) % 1) - 1 + 2 * (np.cumsum(f * 1.01 / sr) % 1) - 1
    sig += (sosfilt(butter(2, 400, "lowpass", fs=sr, output="sos"), saw) * reese).astype(np.float32)
    return np.clip(sig * 0.5, -1, 1).astype(np.float32)
