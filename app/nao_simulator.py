"""Robot NAO simulat, pentru modul admin.

Permite lucrul la aplicatie fara robot fizic. SimProxy are exact aceeasi
interfata ca RemoteProxy din nao_bridge, deci codul din app.py nu stie
diferenta: apeleaza proxies["motion"].wakeUp() la fel ca de obicei.

Starea (unghiuri articulatii, postura, LED-uri, comportament curent) este
tinuta in RobotState si citita de fereastra de randare 3D.
"""

import math
import random
import threading
import time

# Cele 26 de articulatii ale lui NAO v6, in ordinea din documentatie.
JOINT_NAMES = [
    "HeadYaw", "HeadPitch",
    "LShoulderPitch", "LShoulderRoll", "LElbowYaw", "LElbowRoll", "LWristYaw", "LHand",
    "LHipYawPitch", "LHipRoll", "LHipPitch", "LKneePitch", "LAnklePitch", "LAnkleRoll",
    "RHipYawPitch", "RHipRoll", "RHipPitch", "RKneePitch", "RAnklePitch", "RAnkleRoll",
    "RShoulderPitch", "RShoulderRoll", "RElbowYaw", "RElbowRoll", "RWristYaw", "RHand",
]

# Pozitii de referinta, in radiani. Se scriu doar pentru partea stanga;
# dreapta e oglinda ei (Roll si Yaw isi schimba semnul).
def _oglinda(stanga, comune=None):
    poz = dict(comune or {})
    for nume, v in stanga.items():
        poz["L" + nume] = v
        poz["R" + nume] = -v if ("Roll" in nume or "Yaw" in nume and nume != "HipYawPitch") else v
    return poz


POSTURI = {
    # "Init pose" din documentatia Aldebaran: genunchi indoiti, brate in fata.
    "StandInit": _oglinda({
        "ShoulderPitch": 1.396, "ShoulderRoll": 0.349, "ElbowYaw": -1.396, "ElbowRoll": -1.0,
        "WristYaw": 0.0, "Hand": 0.25,
        "HipYawPitch": 0.0, "HipRoll": 0.0, "HipPitch": -0.436, "KneePitch": 0.698,
        "AnklePitch": -0.349, "AnkleRoll": 0.0,
    }, {"HeadYaw": 0.0, "HeadPitch": 0.0}),
    # Stand: in picioare relaxat, picioare aproape drepte, brate pe langa corp.
    "Stand": _oglinda({
        "ShoulderPitch": 1.45, "ShoulderRoll": 0.15, "ElbowYaw": -1.2, "ElbowRoll": -0.45,
        "WristYaw": 0.1, "Hand": 0.3,
        "HipYawPitch": 0.0, "HipRoll": 0.0, "HipPitch": -0.15, "KneePitch": 0.30,
        "AnklePitch": -0.16, "AnkleRoll": 0.0,
    }, {"HeadYaw": 0.0, "HeadPitch": 0.0}),
    # Crouch: unghiurile folosite de ALRobotPosture; genunchiul ajunge la 2,11 rad.
    "Crouch": _oglinda({
        "ShoulderPitch": 1.50, "ShoulderRoll": 0.15, "ElbowYaw": -1.2, "ElbowRoll": -0.40,
        "WristYaw": 0.0, "Hand": 0.2,
        "HipYawPitch": -0.20, "HipRoll": 0.0, "HipPitch": -0.87, "KneePitch": 2.11,
        "AnklePitch": -1.19, "AnkleRoll": 0.0,
    }, {"HeadYaw": 0.0, "HeadPitch": 0.20}),
    # Sit: pe sezut, picioarele intinse in fata si usor indoite, mainile pe genunchi.
    "Sit": _oglinda({
        "ShoulderPitch": 0.95, "ShoulderRoll": 0.12, "ElbowYaw": -0.6, "ElbowRoll": -0.30,
        "WristYaw": -0.6, "Hand": 0.3,
        "HipYawPitch": -0.30, "HipRoll": 0.10, "HipPitch": -1.40, "KneePitch": 0.55,
        "AnklePitch": 0.20, "AnkleRoll": 0.0,
    }, {"HeadYaw": 0.0, "HeadPitch": 0.10}),
    "LyingBack": _oglinda({
        "ShoulderPitch": 1.8, "ShoulderRoll": 0.25, "ElbowYaw": -1.2, "ElbowRoll": -0.3,
        "HipPitch": 0.0, "KneePitch": 0.0, "AnklePitch": 0.0, "Hand": 0.3,
    }),
    "LyingBelly": _oglinda({
        "ShoulderPitch": 1.2, "ShoulderRoll": 0.3, "ElbowYaw": -1.2, "ElbowRoll": -0.3,
        "HipPitch": 0.0, "KneePitch": 0.0, "AnklePitch": 0.0, "Hand": 0.3,
    }),
}
POSTURI["SitRelax"] = POSTURI["Sit"]
POSTURI["StandZero"] = dict((j, 0.0) for j in JOINT_NAMES)
POSTURI["Rest"] = POSTURI["Crouch"]


# Vitezele unghiulare maxime reale ale motoarelor NAO, in radiani pe secunda
# (documentatia Aldebaran, joints "no load speed"). Fara ele, randarea misca
# articulatiile instantaneu si nu seamana cu robotul adevarat.
VITEZA_MAX = {
    "HeadYaw": 8.26, "HeadPitch": 7.19,
    "LShoulderPitch": 8.26, "LShoulderRoll": 7.19,
    "LElbowYaw": 8.26, "LElbowRoll": 7.19,
    "RShoulderPitch": 8.26, "RShoulderRoll": 7.19,
    "RElbowYaw": 8.26, "RElbowRoll": 7.19,
    "LWristYaw": 24.6, "RWristYaw": 24.6, "LHand": 8.0, "RHand": 8.0,
    "LHipYawPitch": 4.16, "LHipRoll": 4.16, "LHipPitch": 6.40,
    "LKneePitch": 6.40, "LAnklePitch": 6.40, "LAnkleRoll": 4.16,
    "RHipYawPitch": 4.16, "RHipRoll": 4.16, "RHipPitch": 6.40,
    "RKneePitch": 6.40, "RAnklePitch": 6.40, "RAnkleRoll": 4.16,
}

# Constante calibrate pe duratele MASURATE pe robotul real, din
# behavior_timings.json (singurele doua pe care aplicatia le cronometreaza):
#
#   squats = 38,25 s = 11 s de pauze + 21 tranzitii de postura
#            -> o tranzitie Stand<->Crouch la viteza 1.0 dureaza ~1,30 s
#            -> deplasare 1,4 rad / (1.0 * K) = 1,30  =>  K ~ 1,08
#
#   dance_show = 7,61 s = 0,7 s posturi + 1,0 s pauze + 2 comportamente
#            -> un runBehavior dureaza ~2,95 s
#
# Duratele scrise de mana in app.py (12 s pentru Ridicare etc.) NU sunt
# masurate, sunt estimari pentru bara de progres, si ies mai mari decat
# realitatea: si pentru dance_show era scris 13 s, iar masurat a iesit 7,61 s.
# Limitele reale ale articulatiilor, din URDF-ul oficial ros-naoqi (radiani).
# Pe robotul adevarat, o comanda in afara acestor limite este pur si simplu
# taiata la limita. Simulatorul face la fel, ca sa nu vezi in randare pozitii
# pe care robotul nu le poate atinge.
LIMITE = {
    "HeadYaw": (-2.08567, 2.08567), "HeadPitch": (-0.671952, 0.514872),
    "LShoulderPitch": (-2.08567, 2.08567), "LShoulderRoll": (-0.314159, 1.32645),
    "LElbowYaw": (-2.08567, 2.08567), "LElbowRoll": (-1.54462, -0.0349066),
    "LWristYaw": (-1.82387, 1.82387), "RWristYaw": (-1.82387, 1.82387),
    "LHand": (0.0, 1.0), "RHand": (0.0, 1.0),
    "RShoulderPitch": (-2.08567, 2.08567), "RShoulderRoll": (-1.32645, 0.314159),
    "RElbowYaw": (-2.08567, 2.08567), "RElbowRoll": (0.0349066, 1.54462),
    "LHipYawPitch": (-1.14529, 0.740718), "RHipYawPitch": (-1.14529, 0.740718),
    "LHipRoll": (-0.379435, 0.79046), "RHipRoll": (-0.79046, 0.379435),
    "LHipPitch": (-1.53589, 0.48398), "RHipPitch": (-1.53589, 0.48398),
    "LKneePitch": (-0.0923279, 2.11255), "RKneePitch": (-0.0923279, 2.11255),
    "LAnklePitch": (-1.18944, 0.922581), "RAnklePitch": (-1.1863, 0.932006),
    "LAnkleRoll": (-0.397761, 0.768992), "RAnkleRoll": (-0.768992, 0.397761),
}


def limiteaza(articulatie, valoare):
    """Taie unghiul la limita fizica a articulatiei, exact ca robotul."""
    jos, sus = LIMITE.get(articulatie, (-3.2, 3.2))
    return max(jos, min(sus, valoare))


K_POSTURA = 1.08            # goToPosture: durata = deplasare_maxima / (viteza * K)
DURATA_COMPORTAMENT = 2.95  # cat blocheaza un runBehavior pe robot
VITEZA_WAKEUP = 0.35        # wakeUp este deliberat lent pe NAO
FRACTIUNE_ANIMATIE = 0.30   # cat de repede urmaresc motoarele o animatie


def _animatie_val(baza, amplitudine, viteza, t, faza=0.0):
    return baza + amplitudine * math.sin(t * viteza + faza)


COAPSA, TIBIA = 0.100, 0.1029      # m, din fisa tehnica


def _ik_picior(x, y, h):
    """Unghiurile soldului, genunchiului si gleznei pentru ca glezna sa ajunga
    la (x inainte, y lateral, h sub sold). Talpa ramane paralela cu torsul."""
    d = min(COAPSA + TIBIA - 1e-4, math.sqrt(x * x + h * h))
    genunchi = math.pi - math.acos((COAPSA ** 2 + TIBIA ** 2 - d * d) / (2 * COAPSA * TIBIA))
    alfa = math.atan2(x, h)
    beta = math.acos((COAPSA ** 2 + d * d - TIBIA ** 2) / (2 * COAPSA * d))
    sold = -(alfa + beta)
    roll = math.atan2(y, h)
    return sold, genunchi, -(sold + genunchi), roll


def _unghiuri_mers(merge, t):
    """Un ciclu de mers calculat in spatiul talpii, apoi trecut prin
    cinematica inversa: piciorul care paseste se ridica si trece in fata,
    celalalt ramane pe sol si impinge torsul. Randarea tine talpa de sprijin
    pe loc, deci robotul inainteaza cu adevarat, la fel inainte si inapoi.
    """
    x, y, theta = (float(v) for v in merge)
    faza = t * 5.2                                    # ~1,65 pasi pe secunda
    s, c = math.sin(faza), math.cos(faza)
    pas = 0.060 * x + 0.015 * abs(theta)              # m, cat avanseaza o talpa
    lat = 0.040 * y
    ridica = 0.022 * min(1.0, abs(x) + abs(y) + abs(theta))
    h0 = 0.186                                        # sold-glezna, genunchi indoiti
    unghi = {}
    for p, semn in (("L", 1), ("R", -1)):
        avans = semn * s                               # +1 = talpa e in fata
        in_aer = max(0.0, semn * c)                    # >0 cat timp talpa e ridicata
        sold, gen, glezna, roll = _ik_picior(pas / 2 * avans, lat / 2 * avans,
                                              h0 - ridica * in_aer)
        legan = 0.035 * s                              # greutatea trece pe talpa de sprijin
        unghi[p + "HipPitch"], unghi[p + "KneePitch"] = sold, gen
        unghi[p + "AnklePitch"] = glezna
        unghi[p + "HipRoll"] = roll + legan
        unghi[p + "AnkleRoll"] = -(roll + legan)
        unghi[p + "HipYawPitch"] = 0.0
    sens = 1 if x >= 0 else -1
    unghi["LShoulderPitch"] = 1.40 + 0.30 * s * sens   # bratele se balanseaza invers
    unghi["RShoulderPitch"] = 1.40 - 0.30 * s * sens
    unghi["LShoulderRoll"], unghi["RShoulderRoll"] = 0.12, -0.12
    unghi["HeadYaw"] = 0.25 * theta
    return unghi


class RobotState:
    """Toata starea robotului simulat. Un singur fir o modifica (bucla de tick)."""

    def __init__(self):
        self.lock = threading.Lock()
        # Pornim direct in pozitia de repaus, ca robotul sa arate natural
        # inca de la prima incarcare a randarii, nu cu bratele in fata.
        odihna = POSTURI["Crouch"]
        self.tinte = dict((j, odihna.get(j, 0.0)) for j in JOINT_NAMES)
        self.unghiuri = dict(self.tinte)
        self.postura = "Crouch"
        self.postura_ceruta = "Crouch"
        # Fractiunea din viteza maxima cu care se misca fiecare articulatie.
        self.fractiune = dict((j, 0.25) for j in JOINT_NAMES)
        self.oprire_ceruta = False
        self.treaz = False
        self.rigiditate = 0.0
        self.leds = [1.0, 1.0, 1.0]
        self.volum = 70
        self.viata_autonoma = "solitary"
        self.respira = False
        self.comportament = ""
        self.animatie = ""
        self.animatie_pana = 0.0
        self.merge = [0.0, 0.0, 0.0]
        self.vorbeste = ""
        self.vorbeste_pana = 0.0
        self.urmarire = False
        self.melodie = ""
        self.baterie = 0.87
        self.pornit_la = time.time()
        self.temperaturi = dict((j, 28.0 + random.uniform(0, 6)) for j in JOINT_NAMES)

    def aplica_postura(self, nume, viteza=0.5):
        """Toate articulatiile pornesc si ajung odata, ca la miscarea coordonata reala.

        Returneaza cat va dura, ca apelantul sa blocheze exact atat.
        """
        poz = POSTURI.get(nume, POSTURI["Stand"])
        viteza = max(0.05, min(1.0, float(viteza)))
        with self.lock:
            self.postura_ceruta = nume
            deplasare_max = 0.0
            noi = {}
            for j in JOINT_NAMES:
                noi[j] = limiteaza(j, poz.get(j, 0.0))
                deplasare_max = max(deplasare_max, abs(noi[j] - self.unghiuri[j]))
            durata = max(0.35, deplasare_max / (viteza * K_POSTURA))
            for j in JOINT_NAMES:
                self.tinte[j] = noi[j]
                # viteza proprie fiecarei articulatii, ca sa ajunga toate simultan
                nevoie = abs(noi[j] - self.unghiuri[j]) / durata
                self.fractiune[j] = max(0.02, min(1.0, nevoie / VITEZA_MAX[j]))
        return durata

    def seteaza_unghiuri(self, nume, valori, viteza):
        viteza = max(0.02, min(1.0, float(viteza)))
        with self.lock:
            for n, v in zip(nume, valori):
                if n in self.tinte:
                    try:
                        self.tinte[n] = limiteaza(n, float(v))
                        self.fractiune[n] = viteza
                    except (TypeError, ValueError):
                        pass

    def porneste_animatie(self, nume, durata=None):
        with self.lock:
            self.oprire_ceruta = False
            self.animatie = nume
            self.animatie_pana = (time.time() + durata) if durata else 0.0
            for j in JOINT_NAMES:
                self.fractiune[j] = FRACTIUNE_ANIMATIE

    def opreste_tot(self):
        """Chemata de stopMove / stopAll / stopBehavior.

        Inainte, niciuna nu oprea animatia, si robotul continua sa danseze
        dupa ce apasai Stop. Acum opreste tot si revine la ultima postura.
        """
        with self.lock:
            self.oprire_ceruta = True
            self.animatie = ""
            self.animatie_pana = 0.0
            self.comportament = ""
            self.melodie = ""
            self.merge = [0.0, 0.0, 0.0]
            # Ingheata pe loc: tinta devine pozitia curenta. Altfel robotul
            # isi continua tranzitia catre ultima postura ceruta si pare ca
            # butonul Stop nu a facut nimic.
            for j in JOINT_NAMES:
                self.tinte[j] = self.unghiuri[j]

    def asteapta(self, durata):
        """Sleep care se intrerupe daca s-a cerut oprirea, ca butonul Stop sa raspunda."""
        limita = time.time() + durata
        while time.time() < limita:
            with self.lock:
                if self.oprire_ceruta:
                    return False
            time.sleep(0.05)
        return True

    def instantaneu(self):
        """Copie a starii, pentru randarea 3D."""
        with self.lock:
            return {
                "joints": dict(self.unghiuri),
                "postura": self.postura,
                "postura_ceruta": self.postura_ceruta,
                "treaz": self.treaz,
                "leds": list(self.leds),
                "comportament": self.comportament,
                "animatie": self.animatie,
                "merge": list(self.merge),
                "vorbeste": self.vorbeste,
                "urmarire": self.urmarire,
                "melodie": self.melodie,
                "viata_autonoma": self.viata_autonoma,
                "volum": self.volum,
                "baterie": int(self.baterie * 100),
                "respira": self.respira,
            }


class Simulator:
    def __init__(self):
        self.stare = RobotState()
        self._ruleaza = True
        t = threading.Thread(target=self._bucla)
        t.daemon = True
        t.start()

    # ---------------- bucla de simulare ----------------
    def _bucla(self):
        """Misca articulatiile catre tinte si ruleaza animatiile, la ~25 Hz."""
        ultim = time.time()
        while self._ruleaza:
            acum = time.time()
            dt = min(0.2, max(0.001, acum - ultim))
            ultim = acum
            s = self.stare
            with s.lock:
                if s.animatie and s.animatie_pana and acum > s.animatie_pana:
                    s.animatie = ""
                    s.comportament = ""
                if s.vorbeste and acum > s.vorbeste_pana:
                    s.vorbeste = ""

                t = acum - s.pornit_la
                supra = {}

                if s.animatie:
                    supra = self._unghiuri_animatie(s.animatie, t)
                elif s.respira and s.treaz:
                    supra = {
                        "LShoulderPitch": _animatie_val(s.tinte["LShoulderPitch"], 0.05, 1.1, t),
                        "RShoulderPitch": _animatie_val(s.tinte["RShoulderPitch"], 0.05, 1.1, t, 0.4),
                        "HeadPitch": _animatie_val(s.tinte["HeadPitch"], 0.03, 0.9, t),
                    }

                if any(abs(v) > 0.01 for v in s.merge):
                    for j, v in _unghiuri_mers(s.merge, t).items():
                        supra.setdefault(j, v)

                if s.urmarire and not s.animatie:
                    supra.setdefault("HeadYaw", _animatie_val(0.0, 0.45, 0.6, t))
                    supra.setdefault("HeadPitch", _animatie_val(-0.05, 0.12, 0.45, t))

                # Miscare limitata de viteza reala a motorului. Fiecare articulatie
                # nu poate parcurge mai mult de viteza_max * fractiune * dt intr-un pas.
                for j in JOINT_NAMES:
                    tinta = limiteaza(j, supra.get(j, s.tinte[j]))
                    curent = s.unghiuri[j]
                    delta = tinta - curent
                    pas_max = VITEZA_MAX[j] * s.fractiune[j] * dt
                    if abs(delta) <= pas_max:
                        s.unghiuri[j] = tinta
                    else:
                        s.unghiuri[j] = curent + (pas_max if delta > 0 else -pas_max)

                if s.postura_ceruta != s.postura:
                    diferenta = sum(abs(s.unghiuri[j] - s.tinte[j]) for j in JOINT_NAMES)
                    if diferenta < 0.25:
                        s.postura = s.postura_ceruta

                s.baterie = max(0.05, s.baterie - 0.0000025)
                efort = 1.0 if (s.animatie or any(abs(v) > 0.01 for v in s.merge)) else 0.0
                for j in JOINT_NAMES:
                    tinta_temp = 30.0 + 14.0 * efort + (6.0 if s.treaz else 0.0)
                    s.temperaturi[j] += (tinta_temp - s.temperaturi[j]) * 0.004
            time.sleep(0.04)

    def _unghiuri_animatie(self, nume, t):
        """Miscari procedurale, ca sa se vada ceva in randare pentru fiecare comportament."""
        n = nume.lower()
        if "dance" in n or "disco" in n or "song" in n or "kids" in n:
            v = 5.0
            return {
                "LShoulderPitch": _animatie_val(0.9, 0.8, v, t),
                "RShoulderPitch": _animatie_val(0.9, 0.8, v, t, math.pi),
                "LShoulderRoll": _animatie_val(0.7, 0.45, v * 0.5, t),
                "RShoulderRoll": _animatie_val(-0.7, 0.45, v * 0.5, t, math.pi),
                "LElbowRoll": _animatie_val(-0.9, 0.5, v, t),
                "RElbowRoll": _animatie_val(0.9, 0.5, v, t, math.pi),
                "HeadYaw": _animatie_val(0.0, 0.5, v * 0.5, t),
                "LHipRoll": _animatie_val(0.0, 0.12, v * 0.5, t),
                "RHipRoll": _animatie_val(0.0, 0.12, v * 0.5, t, math.pi),
                "LKneePitch": _animatie_val(0.35, 0.25, v, t),
                "RKneePitch": _animatie_val(0.35, 0.25, v, t, math.pi),
            }
        if "hey" in n or "wave" in n or "salut" in n:
            return {
                "RShoulderPitch": -0.7, "RShoulderRoll": -0.5,
                "RElbowRoll": _animatie_val(1.1, 0.5, 7.0, t),
                "RElbowYaw": 1.2, "HeadYaw": -0.2,
            }
        if "squat" in n or "workout" in n or "genoflex" in n:
            v = 1.8
            adanc = _animatie_val(0.75, 0.65, v, t)
            return {
                "LHipPitch": -adanc, "RHipPitch": -adanc,
                "LKneePitch": adanc * 1.9, "RKneePitch": adanc * 1.9,
                "LAnklePitch": -adanc * 0.9, "RAnklePitch": -adanc * 0.9,
                "LShoulderPitch": _animatie_val(0.9, 0.6, v, t),
                "RShoulderPitch": _animatie_val(0.9, 0.6, v, t),
            }
        if "taichi" in n or "meditat" in n or "yoga" in n:
            v = 0.7
            return {
                "LShoulderPitch": _animatie_val(0.8, 0.6, v, t),
                "RShoulderPitch": _animatie_val(0.8, 0.6, v, t, math.pi / 2),
                "LShoulderRoll": _animatie_val(0.6, 0.35, v, t),
                "RShoulderRoll": _animatie_val(-0.6, 0.35, v, t, math.pi / 2),
                "LElbowRoll": -0.6, "RElbowRoll": 0.6,
                "HeadYaw": _animatie_val(0.0, 0.35, v * 0.6, t),
                "LKneePitch": 0.5, "RKneePitch": 0.5,
                "LHipPitch": -0.3, "RHipPitch": -0.3,
            }
        if "zombie" in n:
            return {
                "LShoulderPitch": 0.1, "RShoulderPitch": 0.1,
                "LElbowRoll": -0.1, "RElbowRoll": 0.1,
                "HeadPitch": _animatie_val(0.2, 0.15, 1.5, t),
                "LHipPitch": _animatie_val(-0.2, 0.25, 1.6, t),
                "RHipPitch": _animatie_val(-0.2, 0.25, 1.6, t, math.pi),
            }
        if "guitar" in n or "sax" in n:
            return {
                "LShoulderPitch": 0.6, "RShoulderPitch": 1.0,
                "LShoulderRoll": 0.5, "RShoulderRoll": -0.3,
                "LElbowRoll": -1.4, "RElbowRoll": _animatie_val(1.2, 0.4, 6.0, t),
                "HeadPitch": 0.15,
                "LKneePitch": _animatie_val(0.2, 0.12, 3.0, t),
            }
        if "selfie" in n or "camera" in n:
            return {
                "RShoulderPitch": -0.4, "RShoulderRoll": -0.25,
                "RElbowRoll": 1.4, "RElbowYaw": 1.5,
                "LShoulderPitch": 1.4, "HeadPitch": -0.15,
            }
        if "laugh" in n or "positive" in n:
            return {
                "LShoulderPitch": _animatie_val(1.0, 0.3, 8.0, t),
                "RShoulderPitch": _animatie_val(1.0, 0.3, 8.0, t, math.pi),
                "HeadPitch": _animatie_val(-0.2, 0.12, 8.0, t),
            }
        v = 2.5
        return {
            "LShoulderPitch": _animatie_val(1.2, 0.4, v, t),
            "RShoulderPitch": _animatie_val(1.2, 0.4, v, t, math.pi),
            "HeadYaw": _animatie_val(0.0, 0.3, v * 0.5, t),
        }

    # ---------------- fabrica de proxy-uri ----------------
    def proxy(self, modul):
        return SimProxy(modul, self.stare, self)


class _SimAsync:
    """Reproduce proxy.post.metoda(...): porneste si nu asteapta."""

    def __init__(self, proxy):
        self._p = proxy

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def call(*args):
            t = threading.Thread(target=self._p._apel, args=(name, args))
            t.daemon = True
            t.start()
            return None

        return call


class SimProxy:
    """Se comporta ca ALProxy, dar totul se intampla in memorie."""

    def __init__(self, modul, stare, sim):
        self.module = modul
        self.stare = stare
        self.sim = sim
        self.post = _SimAsync(self)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def call(*args):
            return self._apel(name, args)

        return call

    def _apel(self, metoda, args):
        s = self.stare
        m = self.module

        if m == "ALSystem":
            if metoda == "robotName":
                return "NAO-SIMULAT"
            if metoda == "systemVersion":
                return "2.8.7.4"
            return None

        if m == "ALMotion":
            if metoda == "wakeUp":
                with s.lock:
                    s.treaz = True
                    s.rigiditate = 1.0
                durata = s.aplica_postura("Stand", VITEZA_WAKEUP)
                s.asteapta(durata)
                return None
            if metoda == "rest":
                with s.lock:
                    s.treaz = False
                    s.rigiditate = 0.0
                durata = s.aplica_postura("Crouch", 0.6)
                s.asteapta(durata)
                return None
            if metoda == "setAngles":
                nume, unghiuri = args[0], args[1]
                if not isinstance(nume, (list, tuple)):
                    nume, unghiuri = [nume], [unghiuri]
                viteza = args[2] if len(args) > 2 else 0.25
                s.seteaza_unghiuri(nume, unghiuri, viteza)
                return None
            if metoda == "setStiffnesses":
                with s.lock:
                    try:
                        s.rigiditate = float(args[1])
                    except (TypeError, ValueError, IndexError):
                        pass
                return None
            if metoda == "moveToward":
                with s.lock:
                    s.merge = [float(args[0]), float(args[1]), float(args[2])]
                return None
            if metoda == "stopMove":
                s.opreste_tot()
                return None
            if metoda == "setBreathEnabled":
                with s.lock:
                    s.respira = bool(args[1]) if len(args) > 1 else True
                return None
            if metoda == "robotIsWakeUp":
                with s.lock:
                    return s.treaz
            if metoda == "getAngles":
                with s.lock:
                    return [s.unghiuri.get(n, 0.0) for n in (args[0] if isinstance(args[0], list) else [args[0]])]
            return None

        if m == "ALRobotPosture":
            if metoda == "goToPosture":
                nume = args[0] if args else "Stand"
                viteza = args[1] if len(args) > 1 else 0.5
                with s.lock:
                    s.treaz = True
                    s.oprire_ceruta = False
                    s.animatie = ""
                durata = s.aplica_postura(nume, viteza)
                s.asteapta(durata)
                return True
            return None

        if m == "ALLeds":
            if metoda == "fadeRGB" and len(args) >= 4:
                with s.lock:
                    s.leds = [float(args[1]), float(args[2]), float(args[3])]
            return None

        if m == "ALTextToSpeech":
            if metoda == "say":
                text = args[0] if args else ""
                with s.lock:
                    s.vorbeste = str(text)
                    s.vorbeste_pana = time.time() + max(1.5, len(str(text)) * 0.06)
            return None

        if m == "ALAudioDevice":
            if metoda == "getOutputVolume":
                return s.volum
            if metoda == "setOutputVolume":
                with s.lock:
                    try:
                        s.volum = max(0, min(100, int(args[0])))
                    except (TypeError, ValueError):
                        pass
            return None

        if m == "ALAudioPlayer":
            if metoda == "playFile":
                cale = str(args[0]) if args else ""
                nume = cale.split("/")[-1].replace(".mp3", "")
                s.porneste_animatie(nume)     # tine pana la stopAll, ca melodia
                with s.lock:
                    s.melodie = nume
                return None
            if metoda == "stopAll":
                s.opreste_tot()
                return None
            return None

        if m == "ALBehaviorManager":
            if metoda in ("runBehavior", "startBehavior"):
                nume = str(args[0]) if args else ""
                s.porneste_animatie(nume, DURATA_COMPORTAMENT)
                with s.lock:
                    s.comportament = nume
                if metoda == "runBehavior":
                    # pe robot, runBehavior blocheaza pana termina animatia
                    s.asteapta(DURATA_COMPORTAMENT)
                return None
            if metoda == "stopBehavior":
                s.opreste_tot()
                return None
            if metoda == "isBehaviorRunning":
                with s.lock:
                    return bool(s.comportament)
            if metoda in ("getBehaviorNames", "getInstalledBehaviors"):
                return list(COMPORTAMENTE_SIMULATE)
            if metoda == "getRunningBehaviors":
                with s.lock:
                    return [s.comportament] if s.comportament else []
            return None

        if m == "ALAutonomousLife":
            if metoda == "getState":
                with s.lock:
                    return s.viata_autonoma
            if metoda == "setState":
                with s.lock:
                    s.viata_autonoma = str(args[0]) if args else "disabled"
                time.sleep(0.3)
                return None
            return None

        if m == "ALMemory":
            if metoda == "getListData":
                return [self._valoare_memorie(k) for k in (args[0] or [])]
            if metoda == "getData":
                return self._valoare_memorie(args[0])
            return None

        if m == "ALTracker":
            if metoda == "track":
                with s.lock:
                    s.urmarire = True
            elif metoda in ("stopTracker", "unregisterAllTargets"):
                with s.lock:
                    s.urmarire = False
            return None

        if m == "ALBasicAwareness":
            if metoda in ("isAwarenessRunning", "isEnabled"):
                with s.lock:
                    return s.urmarire
            if metoda == "startAwareness":
                with s.lock:
                    s.urmarire = True
            elif metoda == "stopAwareness":
                with s.lock:
                    s.urmarire = False
            return None

        if m == "ALVideoDevice":
            if metoda in ("subscribe", "subscribeCamera"):
                return "sim_handle"
            return None

        return None

    def _valoare_memorie(self, cheie):
        """Valori plauzibile pentru cheile ALMemory folosite de telemetrie."""
        s = self.stare
        cheie = str(cheie)
        if "Battery/Temperature" in cheie:
            with s.lock:
                efort = 1.0 if (s.animatie or any(abs(v) > 0.01 for v in s.merge)) else 0.0
            return round(31.0 + 6.0 * efort + random.uniform(-0.3, 0.3), 1)
        if "Battery/Charge" in cheie:
            with s.lock:
                return s.baterie
        if "Battery/Current" in cheie:
            with s.lock:
                efort = 1.0 if (s.animatie or any(abs(v) > 0.01 for v in s.merge)) else 0.0
            return round(-0.55 - efort * 0.9 + random.uniform(-0.05, 0.05), 2)
        if "US/Left" in cheie:
            return round(random.uniform(0.8, 2.2), 2)
        if "US/Right" in cheie:
            return round(random.uniform(0.8, 2.2), 2)
        if "Temperature" in cheie:
            for j in JOINT_NAMES:
                if "/" + j + "/" in cheie:
                    with s.lock:
                        return round(s.temperaturi[j], 1)
            with s.lock:
                return round(sum(s.temperaturi.values()) / len(s.temperaturi), 1)
        if "FaceDetected" in cheie:
            return []
        return 0.0


# Comportamentele "instalate" pe robotul simulat: aceleasi foldere ca pe NAO,
# plus cateva aplicatii proprii, ca lista din Sistem sa arate ca pe robot.
COMPORTAMENTE_SIMULATE = [
    "animations/Stand/Gestures/Hey_1", "animations/Stand/Gestures/Hey_3",
    "animations/Stand/Gestures/BowShort_1", "animations/Stand/Gestures/Enthusiastic_4",
    "animations/Stand/Gestures/Explain_1", "animations/Stand/Gestures/Explain_11",
    "animations/Stand/Gestures/Yes_1", "animations/Stand/Gestures/No_3",
    "animations/Stand/Gestures/ShowSky_1", "animations/Stand/Gestures/You_1",
    "animations/Stand/Emotions/Positive/Laugh_1", "animations/Stand/Emotions/Positive/Happy_4",
    "animations/Stand/Emotions/Positive/Winner_2", "animations/Stand/Emotions/Negative/Sad_1",
    "animations/Stand/Emotions/Negative/Surprise_2", "animations/Stand/Emotions/Neutral/Embarrassed_1",
    "animations/Stand/Waiting/Think_1", "animations/Stand/Waiting/LookHand_1",
    "animations/Stand/Waiting/Stretch_1", "animations/Sit/Gestures/Hey_1",
    "animations/Sit/Emotions/Positive/Happy_1", "animations/Sit/Waiting/Relaxation_1",
    "dance_show/behavior_1", "dance_complex/behavior_1", "dance_kids/behavior_1",
    "tai_chi_chuan/behavior_1", "guitar/behavior_1", "saxophone/behavior_1",
    "selfie/behavior_1", "handshake/behavior_1",
    "boot-config/animations/hello", "dialog_applauncher/.",
]


def resurse_simulate():
    """Procesor, memorie, Wi-Fi si uptime pentru fila Sistem, in modul dezvoltator.
    Cresc cand robotul simulat danseaza, merge sau vorbeste, ca pe robotul real."""
    s = get_simulator().stare
    with s.lock:
        efort = 1.0 if (s.animatie or any(abs(v) > 0.01 for v in s.merge)) else 0.0
        vorbeste = 1.0 if s.vorbeste else 0.0
        pornit = s.pornit_la
    t = time.time()
    return {
        "cpu": round(min(97.0, 22 + 38 * efort + 14 * vorbeste + 6 * math.sin(t * 0.7) + random.uniform(-2, 2)), 1),
        "ram": round(41 + 7 * efort + 2 * math.sin(t * 0.05), 1),
        "wifi": round(78 + 6 * math.sin(t * 0.23) + random.uniform(-2, 2)),
        "uptime": int(t - pornit + 4 * 3600),
        "procese": 187 + int(4 * efort),
    }


_SIMULATOR = None
_lock_creare = threading.Lock()


def get_simulator():
    """Un singur simulator pe toata aplicatia."""
    global _SIMULATOR
    with _lock_creare:
        if _SIMULATOR is None:
            _SIMULATOR = Simulator()
        return _SIMULATOR


NUME_MODULE = {
    "system": "ALSystem", "motion": "ALMotion", "posture": "ALRobotPosture",
    "tts": "ALTextToSpeech", "video": "ALVideoDevice", "memory": "ALMemory",
    "behavior": "ALBehaviorManager", "leds": "ALLeds", "audio": "ALAudioDevice",
    "player": "ALAudioPlayer", "life": "ALAutonomousLife", "sonar": "ALSonar",
    "face": "ALFaceDetection", "awareness": "ALBasicAwareness",
    "tracker": "ALTracker", "asr": "ALSpeechRecognition", "dialog": "ALDialog",
}


def construieste_proxyuri():
    """Dictionarul de proxy-uri pentru modul admin, cu aceleasi chei ca la robotul real."""
    sim = get_simulator()
    return dict((cheie, sim.proxy(modul)) for cheie, modul in NUME_MODULE.items())
