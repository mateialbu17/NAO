# -*- coding: utf-8 -*-
"""Inregistrarea screeningului pe robot si privirea robotului spre copil.

Pe robot doar se INREGISTREAZA. Procesarea (contactul vizual) se face pe
laptop, dupa ce dashboard-ul descarca fisierele.

InregistrareSesiune
    video.avi   - camera de sus (din frunte), cu ALVideoRecorder (MJPG)
    audio.wav   - sunetul ascultat de VAD in timpul raspunsurilor, asezat pe
                  acelasi ceas (pauzele dintre ascultari raman liniste)
    events.json - jurnalul sesiunii (session_logger.py), cu T0 = inceputul screeningului
    Momentele video_start / video_stop (cu numarul de cadre) si audio_start
    se noteaza in jurnal pe ceasul robotului, ca laptopul sa poata alinia
    exact video-ul cu evenimentele, chiar daca robotul filmeaza mai rar decat
    cere (cadrele se impart uniform intre start si stop).

PrivireCopil
    Robotul se uita la fata celui cu care vorbeste (ALTracker, doar capul).
    Daca pierde fata mai mult de PIERDUTA_DUPA secunde, se intoarce incet spre
    vocea auzita (ALSoundLocalization) si cauta fata in jurul ei; fara voce,
    cauta lent in fata lui. Cand o gaseste, o urmareste din nou.

Totul e fail-safe: daca un serviciu NAOqi lipseste sau da eroare, screeningul
continua; starea si motivul apar in /status, la "inregistrare" si "privire".
"""
import json
import math
import os
import shutil
import struct
import threading
import time
import wave

DOSAR_SESIUNI = "/home/nao/nao_sesiuni"

# camera: 0 = sus (in frunte, la nivelul ochilor), rezolutie 2 = VGA 640x480
CAMERA = 0
REZOLUTIE = 2
CADRE_PE_SECUNDA = 15


def _sigur(functie, implicit=None):
    try:
        return functie()
    except Exception:
        return implicit


class InregistrareSesiune(object):
    def __init__(self, sid, qi_session, jurnal, rata_audio=16000, log=None):
        self.sid = sid
        self.dosar = os.path.join(DOSAR_SESIUNI, sid)
        self.qi = qi_session
        self.jurnal = jurnal
        self.rata = rata_audio
        self.log = log or (lambda *a: None)
        self.stare = "pregatire"
        self.mesaj = ""
        self.video = None            # calea video-ului pe robot
        self.cadre = None
        self._lock = threading.Lock()
        self._wav = None
        self._a0 = None              # time.monotonic() la inceputul fisierului audio
        self._esantioane = 0

    # ---------- pornire ----------
    def porneste(self):
        if not os.path.isdir(self.dosar):
            os.makedirs(self.dosar)
        self._porneste_audio()
        self._porneste_video()
        return self.stare == "inregistreaza"

    def _porneste_video(self):
        if not self.qi:
            self.stare, self.mesaj = "eroare", "NAOqi nu e disponibil: nu pot porni camera."
            return
        try:
            vr = self.qi.service("ALVideoRecorder")
        except Exception as e:
            self.stare, self.mesaj = "eroare", "ALVideoRecorder lipseste: %s" % e
            return
        _sigur(lambda: vr.isRecording() and vr.stopRecording())
        incercari = [(REZOLUTIE, CADRE_PE_SECUNDA), (1, CADRE_PE_SECUNDA), (1, 10)]
        ultima = ""
        for rez, fps in incercari:
            try:
                vr.setCameraID(CAMERA)
                vr.setResolution(rez)
                vr.setFrameRate(fps)
                vr.setVideoFormat("MJPG")
                vr.startRecording(self.dosar, "video", True)
                self.jurnal.point("video_start", camera=CAMERA, rezolutie=rez, fps_cerut=fps)
                self.stare = "inregistreaza"
                self.mesaj = "camera %d, %s, %d cadre/s" % (CAMERA, {2: "640x480", 1: "320x240"}.get(rez, rez), fps)
                self.log("REC", "Inregistrare video pornita: " + self.mesaj)
                return
            except Exception as e:
                ultima = str(e)
        self.stare, self.mesaj = "eroare", "Camera nu a pornit: %s" % ultima

    def _porneste_audio(self):
        try:
            self._wav = wave.open(os.path.join(self.dosar, "audio.wav"), "wb")
            self._wav.setnchannels(1)
            self._wav.setsampwidth(2)
            self._wav.setframerate(self.rata)
            self._a0 = time.monotonic()
            self._esantioane = 0
            self.jurnal.point("audio_start", rata=self.rata, sursa="vad")
        except Exception as e:
            self._wav = None
            self.log("REC", "Audio indisponibil: %s" % e)

    # ---------- sunetul (din bucatile citite de VAD) ----------
    def bucata_audio(self, date, sfarsit_mono=None):
        """O bucata citita de VAD (16 bit, mono). sfarsit_mono = momentul citirii."""
        if not self._wav or not date:
            return
        sfarsit_mono = sfarsit_mono or time.monotonic()
        n = len(date) // 2
        with self._lock:
            inceput = int(round((sfarsit_mono - self._a0) * self.rata)) - n
            gol = inceput - self._esantioane
            if gol > 0:                              # liniste pana la bucata asta
                while gol > 0:
                    pas = min(gol, self.rata)
                    self._wav.writeframes(b"\x00\x00" * pas)
                    gol -= pas
                    self._esantioane += pas
            elif gol < -self.rata // 4:              # mult in urma: sarim suprapunerea
                taie = min(n, -gol)
                date = date[taie * 2:]
                n -= taie
            if n > 0:
                self._wav.writeframes(date[:n * 2])
                self._esantioane += n

    # ---------- oprire ----------
    def opreste(self):
        """Opreste filmarea. Returneaza True daca exista un video."""
        if self.stare == "inregistreaza" and self.qi:
            try:
                vr = self.qi.service("ALVideoRecorder")
                rez = vr.stopRecording()
                self.cadre = int(rez[0]) if rez else None
                self.video = str(rez[1]) if rez and len(rez) > 1 else os.path.join(self.dosar, "video.avi")
                self.jurnal.point("video_stop", cadre=self.cadre, fisier=os.path.basename(self.video))
                self.log("REC", "Inregistrare oprita: %s cadre" % self.cadre)
            except Exception as e:
                self.stare, self.mesaj = "eroare", "Oprirea camerei a esuat: %s" % e
        with self._lock:
            if self._wav:
                _sigur(self._wav.close)
                self._wav = None
        if self.stare == "inregistreaza":
            self.stare = "gata"
        return self.stare == "gata"

    def salveaza_jurnalul(self):
        """Copia jurnalului inchis langa video (ca sa se descarce impreuna)."""
        cale = getattr(self.jurnal, "path", None)
        if cale and os.path.exists(cale):
            _sigur(lambda: shutil.copyfile(cale, os.path.join(self.dosar, "events.json")))

    def sterge(self):
        _sigur(lambda: self.qi and self.qi.service("ALVideoRecorder").isRecording()
               and self.qi.service("ALVideoRecorder").stopRecording())
        with self._lock:
            if self._wav:
                _sigur(self._wav.close)
                self._wav = None
        shutil.rmtree(self.dosar, ignore_errors=True)
        self.stare = "stearsa"

    def fisiere(self):
        out = {}
        for n in ("video.avi", "audio.wav", "events.json"):
            p = os.path.join(self.dosar, n)
            if os.path.exists(p):
                out[n] = os.path.getsize(p)
        return out

    def info(self):
        return {"sid": self.sid, "stare": self.stare, "mesaj": self.mesaj,
                "cadre": self.cadre, "fisiere": self.fisiere()}


def cale_fisier(sid, nume):
    """Calea unui fisier de sesiune, doar pentru nume cunoscute (fara ../)."""
    if not sid or not all(c.isdigit() or c == "_" for c in sid):
        return None
    if nume not in ("video.avi", "audio.wav", "events.json"):
        return None
    p = os.path.join(DOSAR_SESIUNI, sid, nume)
    return p if os.path.exists(p) else None


def sterge_sesiunea(sid):
    if sid and all(c.isdigit() or c == "_" for c in sid):
        shutil.rmtree(os.path.join(DOSAR_SESIUNI, sid), ignore_errors=True)
        return True
    return False


# ======================================================================
# Privirea robotului spre copil
# ======================================================================
LIMITE_YAW = (-1.0, 1.0)          # cat de mult isi intoarce capul (rad)
LIMITE_PITCH = (-0.38, 0.30)      # sus / jos
VITEZA_LENTA = 0.07               # fractiune din viteza maxima: miscare de calibrare, lenta
PIERDUTA_DUPA = 1.5               # secunde fara fata pana incepe cautarea
FATA_PROASPATA = 0.6              # o detectie mai veche de atat nu mai conteaza


def _intre(v, lim):
    return max(lim[0], min(lim[1], v))


class PrivireCopil(threading.Thread):
    def __init__(self, qi_session, stare_robot, jurnal=None, log=None):
        threading.Thread.__init__(self)
        self.daemon = True
        self.qi = qi_session
        self.stare_robot = stare_robot          # functie: "SPEAKING", "LISTENING", ...
        self.jurnal = jurnal
        self.log = log or (lambda *a: None)
        self._opreste = threading.Event()
        self.mod = "pornire"
        self.mesaj = ""
        self.fata = False
        self._ultima_voce = 0.0

    def opreste(self):
        self._opreste.set()

    def info(self):
        return {"mod": self.mod, "fata": self.fata, "mesaj": self.mesaj}

    # ---------- servicii ----------
    def _servicii(self):
        s = {}
        for nume in ("ALTracker", "ALMotion", "ALMemory", "ALFaceDetection", "ALSoundLocalization"):
            s[nume] = _sigur(lambda: self.qi.service(nume))
        return s

    def _fata_vazuta(self):
        """True daca ALFaceDetection a vazut o fata in ultimele FATA_PROASPATA secunde."""
        date = _sigur(lambda: self.mem.getData("FaceDetected"))
        if not date or len(date) < 2 or not date[1]:
            return False
        try:
            t = date[0][0] + date[0][1] / 1e6
        except Exception:
            return True
        # ALFaceDetection goleste valoarea cand pierde fata; timpul il verificam
        # doar daca e pe ceasul obisnuit (secunde de la 1970)
        return t < 1e9 or time.time() - t < FATA_PROASPATA + 0.4

    def _vocea(self):
        """(yaw, pitch) absolute spre vocea auzita recent, sau None."""
        if not self.sunet:
            return None
        date = _sigur(lambda: self.mem.getData("ALSoundLocalization/SoundLocated"))
        if not date or len(date) < 3:
            return None
        try:
            t = date[0][0] + date[0][1] / 1e6
            azimut, elevatie, incredere = date[1][0], date[1][1], date[1][2]
            cap = date[2]                         # pozitia capului (6D) cand s-a auzit sunetul
        except Exception:
            return None
        if t <= self._ultima_voce or incredere < 0.4 or (t > 1e9 and time.time() - t > 2.0):
            return None
        self._ultima_voce = t
        # unghiurile sunetului sunt fata de cap: adunam pozitia capului de atunci
        yaw = (cap[5] if len(cap) > 5 else 0.0) + azimut
        pitch = (cap[4] if len(cap) > 4 else 0.0) - elevatie
        return _intre(yaw, LIMITE_YAW), _intre(pitch, LIMITE_PITCH)

    def _urmareste(self):
        if self.tracker:
            _sigur(lambda: self.tracker.track("Face"))
        self.mod = "urmareste"

    def _opreste_urmarirea(self):
        if self.tracker:
            _sigur(self.tracker.stopTracker)

    def _du_capul(self, yaw, pitch, viteza=VITEZA_LENTA):
        """Misca incet capul si se opreste daca vede o fata pe drum."""
        if not self.motion:
            return False
        _sigur(lambda: self.motion.setAngles(["HeadYaw", "HeadPitch"],
                                              [_intre(yaw, LIMITE_YAW), _intre(pitch, LIMITE_PITCH)], viteza))
        sfarsit = time.time() + 2.5
        while time.time() < sfarsit and not self._opreste.is_set():
            if self._fata_vazuta():
                return True
            cur = _sigur(lambda: self.motion.getAngles(["HeadYaw", "HeadPitch"], True), [yaw, pitch])
            if abs(cur[0] - yaw) < 0.03 and abs(cur[1] - pitch) < 0.03:
                break
            time.sleep(0.1)
        return self._fata_vazuta()

    def _cauta(self, centru):
        """Cauta fata in jurul unei directii (vocea) sau in fata robotului."""
        yaw0, pitch0 = centru
        puncte = [(0, 0), (0.25, 0), (-0.25, 0), (0, -0.18), (0.25, -0.18), (-0.25, -0.18), (0, 0.12)]
        if centru == (0.0, -0.1):                  # fara voce: o cautare mai larga, in fata
            puncte = [(0, 0), (0.4, 0), (0.7, -0.05), (0.4, -0.2), (0, -0.2),
                      (-0.4, -0.2), (-0.7, -0.05), (-0.4, 0), (0, 0.1)]
        for dy, dp in puncte:
            if self._opreste.is_set():
                return False
            v = self._vocea()                       # a vorbit din nou: mergem spre voce
            if v and centru != v:
                self.mod = "spre_voce"
                return self._cauta(v)
            if self._du_capul(yaw0 + dy, pitch0 + dp):
                return True
        return False

    # ---------- bucla ----------
    def run(self):
        if not self.qi:
            self.mod, self.mesaj = "indisponibil", "NAOqi lipseste"
            return
        s = self._servicii()
        self.tracker, self.motion, self.mem = s["ALTracker"], s["ALMotion"], s["ALMemory"]
        self.face, self.sunet = s["ALFaceDetection"], s["ALSoundLocalization"]
        if not self.mem or not self.motion:
            self.mod, self.mesaj = "indisponibil", "ALMemory/ALMotion lipsesc"
            return
        _sigur(lambda: self.motion.setStiffnesses("Head", 1.0))
        if self.face:
            _sigur(lambda: self.face.subscribe("PrivireCopil", 200, 0.0))
        if self.sunet:
            if _sigur(lambda: self.sunet.subscribe("PrivireCopil"), "err") == "err":
                self.sunet = None
            else:
                _sigur(lambda: self.sunet.setParameter("Sensitivity", 0.8))
        if self.tracker:
            _sigur(lambda: self.tracker.setMode("Head"))
            _sigur(lambda: self.tracker.registerTarget("Face", 0.15))
        self.mesaj = "voce: %s, urmarire: %s" % ("da" if self.sunet else "nu", "da" if self.tracker else "nu")
        self._urmareste()
        ultima_fata = time.time()
        try:
            while not self._opreste.is_set():
                vazuta = self._fata_vazuta()
                if vazuta:
                    ultima_fata = time.time()
                    if not self.fata and self.jurnal:
                        self.jurnal.point("fata_gasita")
                    self.fata = True
                    if self.mod != "urmareste":
                        self._urmareste()
                    time.sleep(0.15)
                    continue
                if self.fata and time.time() - ultima_fata > PIERDUTA_DUPA:
                    self.fata = False
                    if self.jurnal:
                        self.jurnal.point("fata_pierduta")
                if time.time() - ultima_fata < PIERDUTA_DUPA:
                    time.sleep(0.15)
                    continue
                # cat vorbeste robotul nu cautam dupa sunet (si-ar auzi propria voce)
                if self.stare_robot() == "SPEAKING":
                    time.sleep(0.2)
                    continue
                self._opreste_urmarirea()
                v = self._vocea()
                self.mod = "spre_voce" if v else "cauta"
                gasita = self._cauta(v or (0.0, -0.1))
                if gasita:
                    ultima_fata = time.time()
                    self._urmareste()
                else:
                    time.sleep(0.4)
        finally:
            self._opreste_urmarirea()
            if self.tracker:
                _sigur(self.tracker.unregisterAllTargets)
            if self.face:
                _sigur(lambda: self.face.unsubscribe("PrivireCopil"))
            if self.sunet:
                _sigur(lambda: self.sunet.unsubscribe("PrivireCopil"))
            self.mod = "oprit"
