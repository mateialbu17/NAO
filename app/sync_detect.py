"""Pas 2 (partea PC): gaseste in audio-ul filmarii bipul de sincronizare.

Returneaza momentul (secunde, in timpul video-ului) la care a inceput primul
bip = T0 din jurnalul robotului.

Utilizare:
    python sync_detect.py --video sesiune.mp4
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import wave

import numpy as np

# Trebuie sa fie identice cu robot/session_logger.py
BEEP_FREQ_HZ = 1500
BEEP_COUNT = 3
BEEP_DURATION_S = 0.15
BEEP_GAP_S = 0.15

SR = 16000
WIN = 320          # 20 ms
HOP = 160          # 10 ms
BAND_HZ = 120      # +/- in jurul frecventei bipului


def extract_audio(video, wav_path, max_seconds=None):
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", video, "-vn", "-ac", "1",
           "-ar", str(SR)]
    if max_seconds:
        cmd += ["-t", str(max_seconds)]
    cmd += ["-f", "wav", wav_path]
    subprocess.run(cmd, check=True)


def read_wav(path):
    with wave.open(path, "rb") as w:
        assert w.getsampwidth() == 2 and w.getnchannels() == 1
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def beep_frames(x):
    """Pentru fiecare fereastra: True daca energia e concentrata la frecventa bipului."""
    if len(x) < WIN:
        return np.zeros(0, dtype=bool), 0.0
    window = np.hanning(WIN).astype(np.float32)
    freqs = np.fft.rfftfreq(WIN, 1.0 / SR)
    band = (freqs >= BEEP_FREQ_HZ - BAND_HZ) & (freqs <= BEEP_FREQ_HZ + BAND_HZ)
    n = 1 + (len(x) - WIN) // HOP
    flags = np.zeros(n, dtype=bool)
    for i in range(n):
        seg = x[i * HOP:i * HOP + WIN]
        rms = float(np.sqrt(np.mean(seg * seg)))
        if rms < 0.004:                       # aproape liniste
            continue
        spec = np.abs(np.fft.rfft(seg * window)) ** 2
        total = float(spec.sum()) + 1e-12
        flags[i] = (float(spec[band].sum()) / total) > 0.55
    return flags, HOP / float(SR)


def runs_from_flags(flags, hop_s):
    """Liste de (start_s, durata_s) pentru sirurile continue de True."""
    runs, start = [], None
    for i, f in enumerate(flags):
        if f and start is None:
            start = i
        elif not f and start is not None:
            runs.append((start * hop_s, (i - start) * hop_s))
            start = None
    if start is not None:
        runs.append((start * hop_s, (len(flags) - start) * hop_s))
    return [r for r in runs if r[1] >= 0.08]


def find_pattern(runs):
    """Cauta BEEP_COUNT bipuri la distanta potrivita. Returneaza start-ul primului."""
    period = BEEP_DURATION_S + BEEP_GAP_S
    for i in range(len(runs) - BEEP_COUNT + 1):
        ok = True
        for k in range(1, BEEP_COUNT):
            expected = runs[i][0] + k * period
            if abs(runs[i + k][0] - expected) > 0.08:
                ok = False
                break
        if ok:
            return runs[i][0]
    return None


def detect_t0(video, search_seconds=180):
    """T0 in timpul video-ului, sau None daca bipul nu a fost gasit."""
    with tempfile.TemporaryDirectory() as tmp:
        wav = os.path.join(tmp, "a.wav")
        extract_audio(video, wav, max_seconds=search_seconds)
        x = read_wav(wav)
    flags, hop_s = beep_frames(x)
    runs = runs_from_flags(flags, hop_s)
    t = find_pattern(runs)
    if t is None:
        return None, {"candidate_runs": [(round(a, 3), round(b, 3)) for a, b in runs[:10]]}
    # Fereastra de 20 ms e centrata mai tarziu decat inceputul ei: corectie ~ -0 (marja < 10 ms)
    return round(t, 3), {"runs_used": BEEP_COUNT}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--video", required=True)
    ap.add_argument("--search-seconds", type=int, default=180,
                    help="cat din inceputul filmarii se cauta bipul (implicit 180 s)")
    a = ap.parse_args()
    t0, info = detect_t0(a.video, a.search_seconds)
    if t0 is None:
        print(json.dumps({"found": False, **info}))
        sys.exit(2)
    print(json.dumps({"found": True, "t0_video_s": t0}))


if __name__ == "__main__":
    main()
