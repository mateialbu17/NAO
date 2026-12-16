# ============================================================
# RULEAZA PE ROBOTUL NAO (Python 3, fara dependinte externe).
# Pas 1 + 2 din pipeline-ul de contact vizual:
#   - jurnal de evenimente (JSON) cu robotul ca ceas principal
#   - marker de sincronizare (bip audio + gest) care defineste T0
#
# Compatibil cu Python 3.5+ (fara f-strings, fara type hints).
# Daca lipseste qi_session (test pe PC), gestul e sarit, bipul se reda
# doar daca exista `aplay`.
# ============================================================

import json
import math
import os
import struct
import subprocess
import threading
import time
import wave

SCHEMA_VERSION = 1

# Bipul de sincronizare: 3 bipuri scurte la 1500 Hz. PC-ul le cauta in
# audio-ul filmarii ca sa afle cand a fost T0 in video.
BEEP_FREQ_HZ = 1500
BEEP_COUNT = 3
BEEP_DURATION_S = 0.15
BEEP_GAP_S = 0.15
BEEP_AMPLITUDE = 0.9
SAMPLE_RATE = 16000
BEEP_PATH = "/tmp/sync_beep.wav"

# Intarzierea dintre momentul in care noteaza T0 si primul sunet real din
# difuzor (pornirea lui aplay). Se calibreaza o singura data (vezi README).
SYNC_LATENCY_S = 0.0


def make_beep_wav(path=BEEP_PATH):
    """Genereaza WAV-ul cu bipuri (mono, 16 bit) doar cu biblioteca standard."""
    frames = []
    fade = int(0.005 * SAMPLE_RATE)  # 5 ms fade, ca sa nu pocneasca

    def tone(duration):
        n = int(duration * SAMPLE_RATE)
        for i in range(n):
            env = 1.0
            if i < fade:
                env = i / float(fade)
            elif i > n - fade:
                env = (n - i) / float(fade)
            v = BEEP_AMPLITUDE * env * math.sin(2 * math.pi * BEEP_FREQ_HZ * i / SAMPLE_RATE)
            frames.append(struct.pack("<h", int(v * 32767)))

    def silence(duration):
        frames.extend([struct.pack("<h", 0)] * int(duration * SAMPLE_RATE))

    for k in range(BEEP_COUNT):
        tone(BEEP_DURATION_S)
        if k < BEEP_COUNT - 1:
            silence(BEEP_GAP_S)

    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(b"".join(frames))
    return path


class SessionLogger(object):
    """Jurnal de evenimente cu timp relativ la T0 (marker-ul de sincronizare).

    Toate momentele se masoara cu time.monotonic() (nu sare cand se schimba
    ceasul robotului prin NTP). Epoch-ul se salveaza doar ca informatie.

    Utilizare:
        log = SessionLogger("/home/nao/autism_results")
        log.sync_marker(qi_session)          # defineste T0
        log.begin("q1_ask", text="...")      # robotul pune intrebarea
        ... tts ...
        log.end("q1_ask")
        log.close()
    """

    def __init__(self, out_dir, session_id=None, meta=None):
        self.out_dir = out_dir
        self.session_id = session_id or time.strftime("%Y%m%d_%H%M%S")
        self.path = os.path.join(out_dir, "session_%s_events.json" % self.session_id)
        self.meta = dict(meta or {})
        self._lock = threading.Lock()
        self._mono_start = time.monotonic()
        self._epoch_start = time.time()
        self._t0_mono = None
        self._t0_epoch = None
        self._t0_info = None
        self._events = []
        self._open = {}      # nume -> index in _events
        self._next_id = 1
        self._closed = False

    # ---------- ceas ----------
    def _now(self):
        return time.monotonic() - self._mono_start

    def _rel(self, raw):
        """Secunde fata de T0. Inainte de T0 valorile sunt negative."""
        if raw is None or self._t0_mono is None:
            return None
        return round(raw - self._t0_mono, 3)

    # ---------- evenimente ----------
    def begin(self, name, **meta):
        """Marcheaza inceputul unui eveniment cu durata."""
        with self._lock:
            if name in self._open:            # deschis deja: il inchidem intai
                self._end_locked(name)
            ev = {"id": self._next_id, "name": name, "kind": "span",
                  "_start": self._now(), "_end": None, "meta": meta}
            self._next_id += 1
            self._events.append(ev)
            self._open[name] = len(self._events) - 1
            self._save_locked()

    def end(self, name, **meta):
        """Marcheaza sfarsitul unui eveniment. Ignora daca nu a fost deschis."""
        with self._lock:
            self._end_locked(name, meta)
            self._save_locked()

    def _end_locked(self, name, meta=None):
        idx = self._open.pop(name, None)
        if idx is None:
            return
        ev = self._events[idx]
        ev["_end"] = self._now()
        if meta:
            ev["meta"].update(meta)

    def span_at(self, name, start_mono, end_mono, **meta):
        """Eveniment cu durata masurata deja: momentele sunt valori time.monotonic()
        (de exemplu inceputul si sfarsitul vocii gasite de VAD)."""
        if start_mono is None or end_mono is None:
            return
        with self._lock:
            ev = {"id": self._next_id, "name": name, "kind": "span",
                  "_start": start_mono - self._mono_start,
                  "_end": max(start_mono, end_mono) - self._mono_start, "meta": meta}
            self._next_id += 1
            self._events.append(ev)
            self._save_locked()

    def point(self, name, **meta):
        """Eveniment instantaneu (fara durata)."""
        with self._lock:
            ev = {"id": self._next_id, "name": name, "kind": "point",
                  "_start": self._now(), "_end": None, "meta": meta}
            self._next_id += 1
            self._events.append(ev)
            self._save_locked()

    # ---------- marker de sincronizare ----------
    def sync_marker(self, qi_session=None, gesture=False, beep=False):
        """Defineste T0 = acum (inceputul screeningului).

        Cand robotul filmeaza singur, totul e pe ceasul lui si nu e nevoie de
        niciun semnal. Bipul (beep=True) ramane doar pentru o camera externa
        (telefon), unde PC-ul il cauta in sunet. Gestul de brate a fost scos:
        cu robotul in picioare il dezechilibra pe spate; parametrul e ignorat.
        """
        gesture = False
        info = {"method": "audio_beep" if beep else "robot_clock",
                "beep_freq_hz": BEEP_FREQ_HZ, "beep_count": BEEP_COUNT,
                "beep_duration_s": BEEP_DURATION_S, "beep_gap_s": BEEP_GAP_S,
                "latency_correction_s": SYNC_LATENCY_S, "beep_played": False,
                "gesture_done": False}

        if beep:
            try:
                make_beep_wav()
                mono_before = time.monotonic()
                epoch_before = time.time()
                p = subprocess.Popen(["aplay", "-q", "-D", "default", BEEP_PATH])
                total = BEEP_COUNT * BEEP_DURATION_S + (BEEP_COUNT - 1) * BEEP_GAP_S
                p.wait()
                info["beep_played"] = (p.returncode == 0)
                info["beep_total_s"] = round(total, 3)
            except Exception as e:
                info["beep_error"] = str(e)
                mono_before = time.monotonic()
                epoch_before = time.time()
        else:
            mono_before = time.monotonic()
            epoch_before = time.time()

        with self._lock:
            self._t0_mono = mono_before + SYNC_LATENCY_S - self._mono_start   # baza: start logger
            self._t0_epoch = epoch_before + SYNC_LATENCY_S
            self._t0_info = info
            ev = {"id": self._next_id, "name": "sync_marker", "kind": "point",
                  "_start": self._t0_mono, "_end": None,
                  "meta": {"beep_played": info["beep_played"],
                           "gesture_done": info["gesture_done"]}}
            self._next_id += 1
            self._events.append(ev)
            self._save_locked()
        return info["beep_played"]

    # ---------- salvare ----------
    def _serialize_locked(self):
        events = []
        for ev in self._events:
            events.append({
                "id": ev["id"], "name": ev["name"], "kind": ev["kind"],
                "start": self._rel(ev["_start"]),
                "end": self._rel(ev["_end"]),
                "meta": ev["meta"],
            })
        return {
            "schema": SCHEMA_VERSION,
            "session_id": self.session_id,
            "clock": "robot_monotonic",
            "time_unit": "seconds relative to T0 (sync marker); null until T0 is set",
            "t0": {
                "epoch": self._t0_epoch,
                "iso": (time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self._t0_epoch))
                        if self._t0_epoch else None),
                "info": self._t0_info,
            },
            "session_started_epoch": self._epoch_start,
            "meta": self.meta,
            "closed": self._closed,
            "events": events,
        }

    def _save_locked(self):
        """Scrie atomic (fisier temporar + rename), ca sa nu ramana JSON taiat
        daca robotul se opreste in mijlocul sesiunii."""
        try:
            if not os.path.isdir(self.out_dir):
                os.makedirs(self.out_dir)
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self._serialize_locked(), f, indent=2, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.rename(tmp, self.path)
        except Exception:
            pass   # jurnalul nu are voie sa strice sesiunea

    def close(self):
        with self._lock:
            for name in list(self._open):
                self._end_locked(name)
            self._closed = True
            self._save_locked()
        return self.path


class NullLogger(object):
    """Inlocuitor care nu face nimic, daca modulul lipseste de pe robot."""
    session_id = None
    path = None

    def begin(self, *a, **k): pass
    def end(self, *a, **k): pass
    def point(self, *a, **k): pass
    def span_at(self, *a, **k): pass
    def sync_marker(self, *a, **k): return False
    def close(self): return None
