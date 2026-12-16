# calibrarea pe pacient si validarea algoritmului (f1 si kappa)

import json
import math
import os
import re
import threading
import time

VERSIUNE_PROTOCOL = 2
TAMPON_INCEPUT_S = 0.5
TAMPON_SFARSIT_S = 0.3

CONFIRMARI = ["Mulțumesc!", "Foarte bine, mulțumesc!", "Perfect, trecem mai departe."]
NEREUSIT = "Nu-i nimic, trecem mai departe."


# descrie un pas din protocol
def _p(id_, test, spune, ecran, durata, asteptat, tinta, **extra):
    d = {"id": id_, "test": test, "spune": spune, "ecran": ecran, "durata": durata,
         "asteptat": asteptat, "tinta": tinta}
    d.update(extra)
    return d


PROTOCOALE = {
    "pacient": {
        "titlu": "Calibrare scurtă (pacient)",
        "descriere": "Aproximativ un minut: învață cum arată ochii persoanei când privește robotul.",
        "adaptiv": True,
        "versiune": 2,
        "pasi": [
            _p("intro", 0, "Bună! Te rog să te uiți la mine. Vreau să mă ajuți să îmi calibrez senzorii, "
                           "ca să putem face evaluarea mai bine.", "Uită-te la robot", 0, None, "centru"),
            _p("centru1", 0, "Uită-te la ochii mei.", "Uită-te la ochii robotului", 6, 2, "centru",
               mentinere=3.0, timeout=12.0),
            _p("sus", 0, "Acum uită-te în sus, spre tavan.", "Uită-te în sus", 3, 0, "sus"),
            _p("centru2", 0, "Și înapoi la mine.", "Înapoi la robot", 3, 2, "centru"),
            _p("jos", 0, "Uită-te în jos, la mâinile tale.", "Uită-te în jos", 3, 0, "jos"),
            _p("centru3", 0, "Și iar la mine.", "Înapoi la robot", 3, 2, "centru"),
            _p("stanga", 0, "Uită-te în partea stângă.", "Uită-te în stânga", 3, 0, "stanga"),
            _p("centru4", 0, "Înapoi la mine.", "Înapoi la robot", 3, 2, "centru"),
            _p("dreapta", 0, "Acum în partea dreaptă.", "Uită-te în dreapta", 3, 0, "dreapta"),
            _p("centru5", 0, "Și încă o dată la mine. Poți să clipești normal.", "Uită-te la robot", 5, 2, "centru"),
            _p("final", 0, "Mulțumesc! Senzorii mei sunt calibrați.", "Gata, mulțumesc!", 0, None, "gata"),
        ],
    },
    "validare": {
        "titlu": "Protocol de validare (testele 1–5)",
        "descriere": "Aproximativ 5,5 minute: adevărul de referință pentru măsurarea acurateței algoritmului.",
        "versiune": 2,
        "tampon": [1.0, TAMPON_SFARSIT_S],
        "pasi": (
            [_p("t1_intro", 1, "Ascultă instrucțiunile, nu e nevoie să te uiți la ecran. "
                            "Testul unu. Privește camera timp de treizeci de secunde și clipește normal.",
                "Test 1 · Privește camera", 0, None, "centru"),
             _p("t1_camera", 1, "Acum.", "Privește camera · clipește normal", 30, 2, "centru")]
            + [_p("t2_intro", 2, "Testul doi. Rotește capul cum îți spun. Când îți cer, ține privirea pe cameră.",
                  "Test 2 · Mișcări ale capului", 0, None, "centru")]
            + [_p("t2_%s" % i, 2, s, e, 5, a, tt) for i, (s, e, a, tt) in enumerate([
                ("Capul drept, privește camera.", "Capul drept · privește camera", 2, "centru"),
                ("Rotește ușor capul spre stânga, dar privește tot camera.", "Capul ușor spre stânga · ochii la cameră", 2, "cap_stanga_usor"),
                ("Rotește ușor capul spre dreapta, privirea tot pe cameră.", "Capul ușor spre dreapta · ochii la cameră", 2, "cap_dreapta_usor"),
                ("Întoarce capul complet spre stânga, din profil.", "Capul complet spre stânga (profil)", 0, "cap_stanga"),
                ("Întoarce capul complet spre dreapta, din profil.", "Capul complet spre dreapta (profil)", 0, "cap_dreapta"),
                ("Ridică bărbia și privește tavanul.", "Bărbia sus · privește tavanul", 0, "cap_sus"),
                ("Apleacă capul și privește podeaua.", "Capul în jos · privește podeaua", 0, "cap_jos"),
                ("Capul drept, privește camera.", "Capul drept · privește camera", 2, "centru")], 1)]
            + [_p("t3_intro", 3, "Testul trei. Ține capul nemișcat și mută doar ochii.",
                  "Test 3 · Doar ochii, capul nemișcat", 0, None, "centru")]
            + [_p("t3_%s" % i, 3, s, e, 5, a, tt) for i, (s, e, a, tt) in enumerate([
                ("Privește camera.", "Privește camera", 2, "centru"),
                ("Doar ochii în sus, spre tavan.", "Doar ochii în sus", 0, "sus"),
                ("Ochii înapoi la cameră.", "Privește camera", 2, "centru"),
                ("Doar ochii în jos, spre tastatură.", "Doar ochii în jos", 0, "jos"),
                ("Ochii la cameră.", "Privește camera", 2, "centru"),
                ("Doar ochii spre stânga.", "Doar ochii în stânga", 0, "stanga"),
                ("Ochii la cameră.", "Privește camera", 2, "centru"),
                ("Doar ochii spre dreapta.", "Doar ochii în dreapta", 0, "dreapta"),
                ("Ochii la cameră.", "Privește camera", 2, "centru")], 1)]
            + [_p("t4_intro", 4, "Testul patru. Privește camera. Când îți spun scurt, uită-te o clipă în altă parte "
                                 "și revino imediat. Când îți spun lung, rămâi cu privirea în altă parte până te chem înapoi.",
                  "Test 4 · Devieri scurte și lungi", 0, None, "centru"),
               _p("t4_camera1", 4, "Privește camera.", "Privește camera", 4, 2, "centru"),
               _p("t4_scurt1", 4, "Scurt!", "Scurt: o clipă în stânga, apoi înapoi", 2, None, "stanga", deviere="scurta"),
               _p("t4_camera2", 4, "", "Privește camera", 4, 2, "centru"),
               _p("t4_scurt2", 4, "Scurt!", "Scurt: o clipă în sus, apoi înapoi", 2, None, "sus", deviere="scurta"),
               _p("t4_camera3", 4, "", "Privește camera", 4, 2, "centru"),
               _p("t4_scurt3", 4, "Scurt!", "Scurt: o clipă în dreapta, apoi înapoi", 2, None, "dreapta", deviere="scurta"),
               _p("t4_camera4", 4, "", "Privește camera", 4, 2, "centru"),
               _p("t4_lung1", 4, "Lung! Privește în stânga.", "Lung: rămâi cu privirea în stânga", 6, 0, "stanga", deviere="lunga"),
               _p("t4_camera5", 4, "Înapoi la cameră.", "Privește camera", 5, 2, "centru"),
               _p("t4_lung2", 4, "Lung! Privește în sus.", "Lung: rămâi cu privirea în sus", 6, 0, "sus", deviere="lunga"),
               _p("t4_camera6", 4, "Înapoi la cameră.", "Privește camera", 5, 2, "centru")]
            + [_p("t5_intro", 5, "Testul cinci. Așază-te la aproximativ cincizeci de centimetri de cameră.",
                  "Test 5 · Așază-te la ~50 cm", 8, None, "aproape"),
               _p("t5_camera_50", 5, "Privește camera.", "50 cm · privește camera", 6, 2, "centru"),
               _p("t5_postit_50", 5, "Privește bilețelul de sub cameră.", "50 cm · privește bilețelul de sub cameră", 6, 2, "postit"),
               _p("t5_muta", 5, "Acum mută-te la aproximativ un metru.", "Mută-te la ~1 m", 10, None, "departe"),
               _p("t5_camera_100", 5, "Privește camera.", "1 m · privește camera", 6, 2, "centru"),
               _p("t5_postit_100", 5, "Privește bilețelul de sub cameră.", "1 m · privește bilețelul de sub cameră", 6, 2, "postit"),
               _p("final", 5, "Gata, mulțumesc! Protocolul s-a încheiat.", "Gata, mulțumesc!", 0, None, "gata")]
        ),
    },
}

TESTE = {
    0: "Calibrare",
    1: "Test 1 · Privire constantă (clipit natural)",
    2: "Test 2 · Rotiri de cap",
    3: "Test 3 · Doar ochii (capul fix)",
    4: "Test 4 · Devieri scurte vs. inatenție",
    5: "Test 5 · Paralaxă și distanță",
}


# protocolul dupa nume (pacient sau validare)
def protocol(nume):
    p = PROTOCOALE.get(nume)
    if not p:
        raise ValueError("protocol necunoscut: %s" % nume)
    return p


# cat dureaza aproximativ protocolul
def durata_estimata(nume):
    return round(sum(p["durata"] + len(p["spune"] or "") / 12.0 + 0.6 for p in protocol(nume)["pasi"]))


# cat se sare la inceputul si sfarsitul fiecarui pas
def tampon(nume):
    return list(protocol(nume).get("tampon") or [TAMPON_INCEPUT_S, TAMPON_SFARSIT_S])


# ce se salveaza in sesiune la pornirea calibrarii
def meta_sesiune(nume):
    p = protocol(nume)
    return {"tip": "calibrare", "protocol": nume, "versiune_protocol": p.get("versiune", 1),
            "tampon_cal": tampon(nume)}


# toate frazele rostite, ca vocea sa fie pregatita dinainte
def fraze():
    out = [p["spune"] for pr in PROTOCOALE.values() for p in pr["pasi"] if p["spune"]]
    return list(dict.fromkeys(out + CONFIRMARI + [NEREUSIT]))


# pasii trimisi robotului
def pasi_pentru_robot(nume):
    return [{"id": p["id"], "spune": p["spune"], "durata": p["durata"], "asteptat": p["asteptat"],
             "test": p["test"], "tinta": p["tinta"], "deviere": p.get("deviere")}
            for p in protocol(nume)["pasi"]]


POARTA_CFG = {
    "fereastra_stabil_s": 1.0,
    "stabil_max": 0.05,
    "centru_max": 0.08,
    "orizontal_min": 0.10,
    "rotire_min_grade": 20.0,
    "sus_min": 0.06,
    "jos_min": 0.08,
    "pleoape_jos": 0.75,
    "pauza_clipit_s": 0.4,
    "fara_cadre_s": 2.5,
}


# verifica live, pe camera laptopului, daca persoana a facut miscarea ceruta
class Poarta(object):
    # incarca detectoarele si porneste fara pozitie de baza
    def __init__(self):
        import analiza
        import config_cv
        import ochi
        self.cfg = config_cv.incarca(sursa="webcam")
        self.frontal, self.profil = analiza._detectoare()
        self.det = ochi.DetectorOchi() if ochi.modele_prezente() else None
        if self.det is not None:
            self.det.latime_minima = self.cfg["ochi"]["latime_minima_px"]
        self.urm = analiza.UrmarireFata(self.cfg["fata"])
        self.lacat = threading.Lock()
        self.baza = None
        self.ultim_cadru = 0.0
        self.cadre = 0
        self.cere(None)

    # seteaza miscarea asteptata la pasul curent
    def cere(self, tinta, mentinere=1.5):
        with getattr(self, "lacat", threading.Lock()):
            self.tinta, self.mentinere = tinta, mentinere
            self.inceput, self.ultim_ok, self.reusit, self.sens = None, None, None, None
            self.istoric = []

    # progresul pasului curent, pentru ecran
    def stare(self):
        with self.lacat:
            acum = time.time()
            prog = 0.0
            if self.inceput is not None and self.ultim_ok is not None:
                prog = min(1.0, (self.ultim_ok - self.inceput) / max(0.1, self.mentinere))
            return {"cadre_recente": acum - self.ultim_cadru < POARTA_CFG["fara_cadre_s"],
                    "detectat": self.inceput is not None, "progres": round(prog, 2),
                    "reusit": self.reusit, "sens": self.sens}

    # pozitia privirii, cu efectul capului scos
    def _trasaturi(self, m):
        if not m or m.get("t") is None or m.get("v") is None:
            return None
        co = self.cfg["ochi"]
        rot, inc = math.radians(m["rotire"]), math.radians(m["inclinare"] - co["inclinare_neutra"])
        return (m["t"] + co["raza_glob"] * math.sin(rot), m["v"] + co["raza_glob_vertical"] * math.sin(inc))

    # pozitia privirii spre robot (valorile generale pana la primul pas reusit)
    def _baza(self):
        if self.baza:
            return self.baza
        co = self.cfg["ochi"]
        return {"h": co["t_neutru"], "v": co["v_neutru"], "rot": 0.0, "des": None}

    # cadrul arata miscarea ceruta?
    def _ok(self, stare_fata, m, tr, t):
        c, tinta = POARTA_CFG, self.tinta
        b = self._baza()
        if tinta == "centru":
            if stare_fata != 2 or tr is None:
                return False
            if self.baza is None:
                f = [x for x in self.istoric if x[0] >= t - c["fereastra_stabil_s"]]
                if len(f) < 4:
                    return False

                # abaterea standard
                def sd(v):
                    mu = sum(v) / len(v)
                    return math.sqrt(sum((x - mu) ** 2 for x in v) / len(v))
                return sd([x[1] for x in f]) <= c["stabil_max"] and sd([x[2] for x in f]) <= c["stabil_max"]
            return abs(tr[0] - b["h"]) <= c["centru_max"] and abs(tr[1] - b["v"]) <= c["centru_max"]
        if tinta in ("stanga", "dreapta"):
            if stare_fata in (0, 1):
                return True
            if tr is not None and abs(tr[0] - b["h"]) >= c["orizontal_min"]:
                self.sens = 1 if tr[0] > b["h"] else -1
                return True
            return bool(m) and abs(m["rotire"] - b["rot"]) >= c["rotire_min_grade"]
        if tinta == "sus":
            return stare_fata == 0 or (tr is not None and tr[1] - b["v"] <= -c["sus_min"])
        if tinta == "jos":
            if stare_fata == 0 or (m and tr is None):
                return True
            if tr is not None and tr[1] - b["v"] >= c["jos_min"]:
                return True
            return bool(m and b["des"] and m.get("deschidere") and m["deschidere"] <= c["pleoape_jos"] * b["des"])
        return False

    # proceseaza un cadru si verifica daca pasul a reusit
    def proceseaza(self, cadru, t):
        import analiza
        with self.lacat:
            self.ultim_cadru = time.time()
            self.cadre += 1
            stare_fata, _, m = analiza.analizeaza_cadru_urmarit(cadru, t, self.frontal, self.profil,
                                                                self.urm, self.det, self.cfg)
            tr = self._trasaturi(m)
            if self.tinta is None or self.reusit is not None:
                return {"fata": stare_fata, "ok": None}
            if tr is not None and stare_fata == 2:
                self.istoric.append((t, tr[0], tr[1], m["rotire"], m.get("deschidere")))
            ok = self._ok(stare_fata, m, tr, t)
            if ok:
                if self.inceput is None:
                    self.inceput = t
                self.ultim_ok = t
                if self.ultim_ok - self.inceput >= self.mentinere:
                    self.reusit = True
                    self.sfarsit = t
                    if self.tinta == "centru" and self.baza is None:
                        self._seteaza_baza()
            elif self.inceput is not None and t - self.ultim_ok > POARTA_CFG["pauza_clipit_s"]:
                self.inceput = None
            return {"fata": stare_fata, "ok": ok}

    # pozitia de baza din tot pasul, daca primul pas n-a reusit
    def baza_din_pas(self):
        with self.lacat:
            if self.baza is None and len(self.istoric) >= 5:
                self._seteaza_baza(toate=True)

    # retine pozitia de baza (mediana cadrelor)
    def _seteaza_baza(self, toate=False):
        f = [x for x in self.istoric if toate or x[0] >= self.inceput]

        # mediana
        def med(v):
            v = sorted(x for x in v if x is not None)
            return v[len(v) // 2] if v else None
        self.baza = {"h": med([x[1] for x in f]), "v": med([x[2] for x in f]),
                     "rot": med([x[3] for x in f]) or 0.0, "des": med([x[4] for x in f])}

    # inceputul si sfarsitul miscarii reusite
    def interval(self):
        return self.inceput, getattr(self, "sfarsit", self.ultim_ok)


POARTA = {"obiect": None}


# poarta calibrarii care ruleaza acum
def poarta_activa():
    return POARTA["obiect"]


# primeste un cadru de la camera laptopului in timpul calibrarii
def primeste_cadru(date_jpeg, t_client=None):
    p = POARTA["obiect"]
    if p is None:
        return None
    import cv2
    import numpy as np
    cadru = cv2.imdecode(np.frombuffer(date_jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
    if cadru is None:
        return {"eroare": "cadru ilizibil"}
    acum = time.time()
    t = t_client if t_client and abs(t_client - acum) < 2.0 else acum
    return p.proceseaza(cadru, t)


STARE = {"activ": False}


# starea calibrarii pentru ecranul pacientului
def stare_publica():
    s = dict(STARE)
    if s.get("activ") or s.get("faza") in ("gata", "oprit", "eroare"):
        pasi = s.get("pasi") or []
        i = s.get("pas", -1)
        pas = pasi[i] if 0 <= i < len(pasi) else None
        adaptiv = bool(s.get("adaptiv_pas"))
        return {"activ": bool(s.get("activ")), "faza": s.get("faza"), "protocol": s.get("protocol"),
                "titlu": s.get("titlu"), "pas": i, "total": len(pasi),
                "ecran": pas and pas["ecran"], "tinta": pas and pas["tinta"],
                "spune": s.get("spune_acum"), "vorbire": s.get("vorbire", 0),
                "test": pas and pas["test"], "ramas": max(0.0, round((s.get("sfarsit_pas") or 0) - time.time(), 1)),
                "durata": pas and pas["durata"], "voce_ecran": bool(s.get("voce_ecran")),
                "adaptiv": adaptiv, "detectat": bool(s.get("detectat")), "progres": s.get("progres", 0.0),
                "cadre": bool(s.get("activ") and s.get("trimite_cadre")),
                "generatie": s.get("generatie", 0), "sid": s.get("sid"), "mesaj": s.get("mesaj")}
    return {"activ": False, "faza": "inactiv", "generatie": s.get("generatie", 0)}


# cat dureaza o replica rostita
def _durata_vorbire(text):
    if not text:
        return 0.0
    try:
        import voce
        d = voce.durata(text)
        if d:
            return d + 0.35
    except Exception:
        pass
    return 0.8 + len(text) / 13.0


# rosteste o replica si asteapta sa se termine
def _vorbeste(text, gen, faza="instructiune"):
    acum = time.time()
    d = _durata_vorbire(text)
    STARE.update(faza=faza, spune_acum=text, vorbire=STARE.get("vorbire", 0) + 1)
    _asteapta(acum + d, gen)
    return acum, d


# genereaza dinainte vocea pentru toate frazele
def _pregateste_vocea(texte, gen, limita_s=25.0):
    try:
        import voce
        if not voce.disponibila()[0]:
            return
        STARE.update(faza="pornire", mesaj="Pregătesc vocea...")
        sfarsit = time.time() + limita_s
        for t in dict.fromkeys(texte):
            if time.time() > sfarsit or STARE.get("generatie") != gen or not STARE.get("activ"):
                return
            try:
                voce.audio(t)
            except Exception:
                return
    except Exception:
        return
    finally:
        STARE.update(mesaj=None)


# ruleaza calibrarea pas cu pas pe laptop
def ruleaza_local(sid, nume, sesiuni_mod, voce_ecran=True):
    p = protocol(nume)
    gen = STARE.get("generatie", 0) + 1
    STARE.clear()
    STARE.update(activ=True, faza="pornire", protocol=nume, titlu=p["titlu"], pasi=p["pasi"], pas=-1,
                 sid=sid, voce_ecran=voce_ecran, generatie=gen, mod="webcam", vorbire=0)
    poarta = None
    if p.get("adaptiv"):
        try:
            poarta = Poarta()
        except Exception:
            poarta = None
    POARTA["obiect"] = poarta
    STARE.update(trimite_cadre=poarta is not None)
    try:
        t0 = time.time()
        _pregateste_vocea([x["spune"] for x in p["pasi"] if x["spune"]] +
                          (CONFIRMARI + [NEREUSIT] if poarta else []), gen)
        _asteapta(max(t0 + 1.0, time.time()), gen)
        tamp = tampon(nume)
        k_conf = 0
        for i, pas in enumerate(p["pasi"]):
            if not STARE.get("activ") or STARE.get("generatie") != gen:
                return False
            STARE.update(pas=i, adaptiv_pas=False, detectat=False, progres=0.0)
            if pas["spune"]:
                acum = time.time()
                STARE.update(sfarsit_pas=acum + _durata_vorbire(pas["spune"]) + pas["durata"])
                acum, d = _vorbeste(pas["spune"], gen)
                sesiuni_mod.inceput("cal_spune_" + pas["id"], la=acum, text=pas["spune"])
                sesiuni_mod.sfarsit("cal_spune_" + pas["id"], la=acum + d)
            if not pas["durata"]:
                continue
            if poarta is not None and pas["asteptat"] in (2, 0) and poarta.stare()["cadre_recente"]:
                rez = _pas_adaptiv(pas, poarta, sesiuni_mod, gen)
                if rez is None:
                    return False
                if rez == "fix":
                    continue
                urm = p["pasi"][i + 1] if i + 1 < len(p["pasi"]) else None
                if rez and urm is not None and not urm["durata"] and urm["spune"]:
                    continue
                if rez:
                    _vorbeste(CONFIRMARI[k_conf % len(CONFIRMARI)], gen, faza="confirmare")
                    k_conf += 1
                else:
                    _vorbeste(NEREUSIT, gen, faza="confirmare")
                continue
            t = time.time()
            STARE.update(faza="masurare", sfarsit_pas=t + pas["durata"])
            sesiuni_mod.inceput("cal_" + pas["id"], la=t, asteptat=pas["asteptat"], test=pas["test"],
                                tinta=pas["tinta"], deviere=pas.get("deviere"), text=pas["ecran"],
                                tampon_inceput=tamp[0], tampon_sfarsit=tamp[1])
            _asteapta(t + pas["durata"], gen)
            sesiuni_mod.sfarsit("cal_" + pas["id"], la=t + pas["durata"])
        if STARE.get("generatie") != gen or not STARE.get("activ"):
            return False
        STARE.update(faza="gata", activ=False, mesaj="Calibrarea s-a încheiat.")
        return True
    finally:
        if POARTA["obiect"] is poarta:
            POARTA["obiect"] = None
        STARE.update(trimite_cadre=False)


# asteapta miscarea ceruta sau pana expira timpul
def _pas_adaptiv(pas, poarta, sesiuni_mod, gen):
    mentinere = float(pas.get("mentinere") or 1.5)
    limita = float(pas.get("timeout") or 8.0)
    t_start = time.time()
    poarta.cere(pas["tinta"], mentinere)
    STARE.update(faza="masurare", adaptiv_pas=True, detectat=False, progres=0.0, sfarsit_pas=t_start + limita)
    while True:
        if not STARE.get("activ") or STARE.get("generatie") != gen:
            poarta.cere(None)
            return None
        st = poarta.stare()
        STARE.update(detectat=st["detectat"], progres=st["progres"])
        acum = time.time()
        if st["reusit"]:
            a, b = poarta.interval()
            poarta.cere(None)
            sesiuni_mod.inceput("cal_" + pas["id"], la=a, asteptat=pas["asteptat"], test=pas["test"],
                                tinta=pas["tinta"], deviere=pas.get("deviere"), text=pas["ecran"],
                                adaptiv=True, reusit=True, reactie_s=round(max(0.0, a - t_start), 2),
                                sens=st.get("sens"), tampon_inceput=0.0, tampon_sfarsit=0.0)
            sesiuni_mod.sfarsit("cal_" + pas["id"], la=b)
            return True
        if not st["cadre_recente"] and acum - t_start > POARTA_CFG["fara_cadre_s"]:
            poarta.cere(None)
            STARE.update(adaptiv_pas=False, sfarsit_pas=t_start + pas["durata"])
            sesiuni_mod.inceput("cal_" + pas["id"], la=t_start, asteptat=pas["asteptat"], test=pas["test"],
                                tinta=pas["tinta"], deviere=pas.get("deviere"), text=pas["ecran"],
                                tampon_inceput=TAMPON_INCEPUT_S, tampon_sfarsit=TAMPON_SFARSIT_S)
            _asteapta(t_start + pas["durata"], gen)
            sesiuni_mod.sfarsit("cal_" + pas["id"], la=max(time.time(), t_start + 0.1))
            return "fix"
        if acum - t_start > limita:
            if pas["tinta"] == "centru":
                poarta.baza_din_pas()
            poarta.cere(None)
            sesiuni_mod.inceput("cal_" + pas["id"], la=t_start, asteptat=None, test=pas["test"],
                                tinta=pas["tinta"], text=pas["ecran"], adaptiv=True, reusit=False,
                                motiv="timp depasit")
            sesiuni_mod.sfarsit("cal_" + pas["id"], la=acum)
            return False
        time.sleep(0.05)


# asteapta pana la un moment, daca nu s-a oprit calibrarea
def _asteapta(pana, gen):
    while time.time() < pana and STARE.get("activ") and STARE.get("generatie") == gen:
        time.sleep(0.05)


# opreste calibrarea
def opreste_local():
    if STARE.get("activ"):
        STARE.update(activ=False, faza="oprit", mesaj="Calibrarea a fost oprită.")


_RE_CAL = re.compile(r"^cal_(?!spune_)(.+)$")


# pasii protocolului din jurnalul sesiunii
def _pasi_masurati(evenimente):
    out = []
    for e in evenimente:
        m = _RE_CAL.match(e.get("name") or "")
        if m and e.get("kind") == "span" and e.get("end") is not None:
            meta = e.get("meta") or {}
            out.append({"id": m.group(1), "start": e["start"], "end": e["end"],
                        "asteptat": meta.get("asteptat"), "test": meta.get("test"),
                        "tinta": meta.get("tinta"), "deviere": meta.get("deviere"), "text": meta.get("text"),
                        "adaptiv": meta.get("adaptiv"), "reusit": meta.get("reusit"),
                        "reactie_s": meta.get("reactie_s"),
                        "tampon_inceput": meta.get("tampon_inceput"), "tampon_sfarsit": meta.get("tampon_sfarsit")})
    return out


# culoarea pe cadru fara netezire
def _brut_contact(fata, ochi):
    if fata == 0:
        return 0
    if fata == 1:
        return 1 if ochi == 2 else 0
    return {2: 2, 1: 1, 0: 0, -1: 0}.get(ochi, 1)


# matricea de confuzie: asteptat vs. algoritm
def _matrice(gt, pred):
    m = {g: {p: 0 for p in (2, 1, 0)} for g in (2, 0)}
    for g, p in zip(gt, pred):
        if g in m and p in (2, 1, 0):
            m[g][p] += 1
    return m


# f1, kappa si acuratete pe contact / fara contact
def _metrici_binare(gt, pred, galben_e_contact):
    y = [g == 2 for g in gt]
    p = [(q == 2) or (galben_e_contact and q == 1) for q in pred]
    n = len(y)
    if not n:
        return None
    tp = sum(1 for a, b in zip(y, p) if a and b)
    tn = sum(1 for a, b in zip(y, p) if not a and not b)
    fp = sum(1 for a, b in zip(y, p) if not a and b)
    fn = sum(1 for a, b in zip(y, p) if a and not b)

    # impartire care tolereaza zero
    def div(a, b):
        return a / b if b else None

    # f1 din precizie si recall
    def f1(pr, rc):
        return 2 * pr * rc / (pr + rc) if pr is not None and rc is not None and (pr + rc) else None
    pr_c, rc_c = div(tp, tp + fp), div(tp, tp + fn)
    pr_n, rc_n = div(tn, tn + fn), div(tn, tn + fp)
    f_c, f_n = f1(pr_c, rc_c), f1(pr_n, rc_n)
    acc = (tp + tn) / n
    # kappa: acordul observat peste cel la intamplare
    pe = ((tp + fp) * (tp + fn) + (tn + fn) * (tn + fp)) / float(n * n)
    kappa = (acc - pe) / (1 - pe) if pe < 1 else None
    f_valide = [f for f in (f_c, f_n) if f is not None]
    rot = lambda v: None if v is None else round(v, 3)
    return {"cadre": n, "tp": tp, "tn": tn, "fp": fp, "fn": fn,
            "acuratete": rot(acc),
            "acuratete_echilibrata": rot((rc_c + rc_n) / 2) if rc_c is not None and rc_n is not None else None,
            "precizie_contact": rot(pr_c), "recall_contact": rot(rc_c), "f1_contact": rot(f_c),
            "precizie_fara": rot(pr_n), "recall_fara": rot(rc_n), "f1_fara": rot(f_n),
            "f1_macro": rot(sum(f_valide) / len(f_valide)) if f_valide else None,
            "kappa": rot(kappa)}


# kappa in cuvinte (scala landis & koch)
def interpreteaza_kappa(k):
    if k is None:
        return "—"
    for prag, txt in ((0.81, "aproape perfect"), (0.61, "substanțial"), (0.41, "moderat"),
                      (0.21, "rezonabil"), (0.0, "slab")):
        if k >= prag:
            return txt
    return "sub întâmplare"


# cat se suprapun doua intervale de timp
def _tiou(a, b):
    inter = max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
    uni = max(a[1], b[1]) - min(a[0], b[0])
    return inter / uni if uni > 0 else 0.0


# tamponul pasului sau cel implicit
def _tampoane(p, ti, ts):
    a, b = p.get("tampon_inceput"), p.get("tampon_sfarsit")
    return (ti if a is None else a), (ts if b is None else b)


# compara algoritmul cu ce i s-a cerut persoanei, cadru cu cadru
def evalueaza(rez, evenimente, tampon_inceput=TAMPON_INCEPUT_S, tampon_sfarsit=TAMPON_SFARSIT_S):
    pasi = _pasi_masurati(evenimente)
    if not pasi:
        return None
    cr = rez["cronologie"]
    T = [t for t, _ in cr]
    pas_t = 1.0 / rez.get("fps_analiza", 5.0)
    final = rez.get("contact_final") or [2 if s == 2 else 0 for _, s in cr]
    bf = (rez.get("brut") or {}).get("fata") or [s for _, s in cr]
    bo = (rez.get("brut") or {}).get("ochi") or [None] * len(cr)
    brut = [_brut_contact(bf[i], bo[i]) for i in range(len(cr))]

    gt = [None] * len(cr)
    rand_pas = [None] * len(cr)
    pe_pas = []
    for k, p in enumerate(pasi):
        ti, ts = _tampoane(p, tampon_inceput, tampon_sfarsit)
        a, b = p["start"] + ti, p["end"] - ts
        idx = [i for i in range(len(cr)) if p["start"] <= T[i] < p["end"]]
        punct = [i for i in idx if a <= T[i] < b]
        for i in idx:
            rand_pas[i] = k
        if p["asteptat"] in (2, 0):
            for i in punct:
                gt[i] = p["asteptat"]

        # procentul de cadre cu o anumita valoare
        def proc(serie, ii, val):
            return round(100.0 * sum(1 for i in ii if serie[i] == val) / len(ii), 1) if ii else None
        corect_final = proc(final, punct, p["asteptat"]) if p["asteptat"] in (2, 0) else None
        pe_pas.append({
            "id": p["id"], "test": p["test"], "text": p["text"], "tinta": p["tinta"], "asteptat": p["asteptat"],
            "deviere": p.get("deviere"), "start": p["start"], "end": p["end"], "cadre": len(punct),
            "verde_final": proc(final, punct or idx, 2), "verde_brut": proc(brut, punct or idx, 2),
            "rosu_final": proc(final, punct or idx, 0),
            "corect_final": corect_final,
            "corect_brut": proc(brut, punct, p["asteptat"]) if p["asteptat"] in (2, 0) else None,
            "fata_vazuta": round(100.0 * sum(1 for i in idx if bf[i] != 0) / len(idx), 1) if idx else None,
            "adaptiv": p.get("adaptiv"), "reusit": p.get("reusit"), "reactie_s": p.get("reactie_s"),
        })

    # f1 si kappa pe toata sesiunea sau pe un test
    def bloc(test=None):
        ii = [i for i in range(len(cr)) if gt[i] is not None
              and (test is None or pasi[rand_pas[i]]["test"] == test)]
        if not ii:
            return None
        g = [gt[i] for i in ii]
        return {
            "final": {"strict": _metrici_binare(g, [final[i] for i in ii], False),
                      "tolerant": _metrici_binare(g, [final[i] for i in ii], True),
                      "matrice": _matrice(g, [final[i] for i in ii])},
            "brut": {"strict": _metrici_binare(g, [brut[i] for i in ii], False),
                     "tolerant": _metrici_binare(g, [brut[i] for i in ii], True),
                     "matrice": _matrice(g, [brut[i] for i in ii])},
        }

    teste = sorted({p["test"] for p in pasi if p["test"] is not None})
    pe_test = {str(t): bloc(t) for t in teste}

    ep_pred = [(e["start"], e["end"]) for e in rez.get("episoade_lipsa") or []]
    lungi = [(p["start"], p["end"]) for p in pasi if p.get("deviere") == "lunga"]
    scurte = [(p["start"], p["end"]) for p in pasi if p.get("deviere") == "scurta"]
    episoade = None
    if lungi or scurte:
        gasite = [g for g in lungi if any(_tiou(g, e) >= 0.5 for e in ep_pred)]
        t4 = [p for p in pasi if p["test"] == 4]
        zona = (min(p["start"] for p in t4), max(p["end"] for p in t4)) if t4 else None
        in_zona = [e for e in ep_pred if zona and e[1] > zona[0] and e[0] < zona[1]]
        false_ep = [e for e in in_zona if not any(_tiou(g, e) >= 0.5 for g in lungi)]
        ignorate = [s for s in scurte if all(
            final[i] == 2 for i in range(len(cr)) if s[0] + 0.2 <= T[i] < s[1])]
        episoade = {"lungi": len(lungi), "lungi_gasite": len(gasite),
                    "recall": round(len(gasite) / len(lungi), 3) if lungi else None,
                    "prezise": len(in_zona), "false": len(false_ep),
                    "precizie": round((len(in_zona) - len(false_ep)) / len(in_zona), 3) if in_zona else None,
                    "scurte": len(scurte), "scurte_ignorate": len(ignorate),
                    "prag_tiou": 0.5}

    erori = [abs((p["verde_final"] or 0) - (100.0 if p["asteptat"] == 2 else 0.0))
             for p in pe_pas if p["asteptat"] in (2, 0) and p["cadre"]]
    mae = round(sum(erori) / len(erori), 1) if erori else None

    durata_min = max(1e-6, (T[-1] - T[0] + pas_t) / 60.0) if T else 1

    # de cate ori se schimba culoarea
    def schimbari(serie):
        return sum(1 for i in range(1, len(serie)) if serie[i] != serie[i - 1])

    viteza = None
    if rez.get("durata_procesare"):
        viteza = {"secunde": rez["durata_procesare"], "cadre": len(cr),
                  "ms_pe_cadru": round(1000.0 * rez["durata_procesare"] / max(1, len(cr)), 1),
                  "fps": round(len(cr) / rez["durata_procesare"], 1),
                  "timp_real": len(cr) / rez["durata_procesare"] >= rez.get("fps_analiza", 5.0)}

    return {
        "versiune": VERSIUNE_PROTOCOL,
        "tampon": [tampon_inceput, tampon_sfarsit],
        "pasi": pe_pas,
        "global": bloc(),
        "pe_test": pe_test,
        "episoade": episoade,
        "mae_contact": mae,
        "schimbari_pe_minut": {"brut": round(schimbari(brut) / durata_min, 1),
                               "final": round(schimbari(final) / durata_min, 1)},
        "viteza": viteza,
        "gt": gt,
    }


# invata profilul persoanei: unde sta irisul cand priveste robotul si cat de deschisi ii sunt ochii
def invata_profil(rez, evenimente, cfg, tampon_inceput=TAMPON_INCEPUT_S, tampon_sfarsit=TAMPON_SFARSIT_S):
    co = cfg["ochi"]
    pasi = [p for p in _pasi_masurati(evenimente) if p["asteptat"] == 2 and p["tinta"] in ("centru", None)]
    cr, mas = rez["cronologie"], rez.get("masuratori") or []
    bf = (rez.get("brut") or {}).get("fata") or [s for _, s in cr]
    T = [t for t, _ in cr]
    t0s, v0s, des, lat, scor = [], [], [], [], []
    ferestre = []
    for p in pasi:
        ti, ts = _tampoane(p, tampon_inceput, tampon_sfarsit)
        ferestre.append((p["start"] + ti, p["end"] - ts))
    for a, b in ferestre:
        for i in range(len(cr)):
            if not (a <= T[i] < b):
                continue
            m = mas[i] if i < len(mas) else None
            if not m or bf[i] != 2 or m[3] is None or m[4] is None:
                continue
            rot, inc = math.radians(m[1]), math.radians(m[2] - co["inclinare_neutra"])
            # scoate efectul capului, ca in formula abaterii
            t0s.append(m[3] + co["raza_glob"] * math.sin(rot))
            v0s.append(m[4] + co["raza_glob_vertical"] * math.sin(inc))
            if len(m) > 6 and m[6] is not None:
                des.append(m[6])
            scor.append(m[0])
            if rez.get("casete") and rez["casete"][i]:
                lat.append(rez["casete"][i][2])
    total = sum(1 for a, b in ferestre for i in range(len(cr)) if a <= T[i] < b)

    # mediana
    def med(x):
        x = sorted(x)
        return x[len(x) // 2] if x else None

    # cat de imprastiate sunt valorile
    def iqr(x):
        x = sorted(x)
        return round(x[int(0.75 * (len(x) - 1))] - x[int(0.25 * (len(x) - 1))], 4) if len(x) >= 4 else None
    calitate = round(100.0 * len(t0s) / total, 1) if total else 0.0
    avertismente = []
    if total and calitate < 60:
        avertismente.append("Ochii s-au putut măsura doar în %s%% din cadrele în care persoana privea robotul "
                            "(lumină slabă, umbre, distanță prea mare sau contrast scăzut între iris și albul ochiului)."
                            % calitate)
    if len(t0s) < 10:
        return {"valid": False, "cadre": len(t0s), "calitate": calitate,
                "avertismente": avertismente + ["Prea puține cadre măsurate: profilul nu se poate învăța."]}
    prof = {
        "valid": True, "cadre": len(t0s), "calitate": calitate,
        # profilul = mediana cadrelor
        "t_neutru": round(med(t0s), 4), "v_neutru": round(med(v0s), 4),
        "imprastiere_t": iqr(t0s), "imprastiere_v": iqr(v0s),
        "deschidere_referinta": round(med(des), 4) if des else None,
        "latime_fata": round(med(lat), 4) if lat else None,
        "scor_mesh": round(med(scor), 3),
        "avertismente": avertismente,
    }
    prof["diferenta_t"] = round(prof["t_neutru"] - co["t_neutru"], 4)
    prof["diferenta_v"] = round(prof["v_neutru"] - co["v_neutru"], 4)
    if (prof["imprastiere_t"] or 0) > 0.08 or (prof["imprastiere_v"] or 0) > 0.06:
        avertismente.append("Privirea spre robot a variat mult în timpul calibrării: profilul e mai puțin sigur.")
    return prof


# profilul -> valorile puse peste cele generale
def cfg_din_profil(prof):
    if not prof or not prof.get("valid"):
        return None
    ochi = {"t_neutru": prof["t_neutru"], "v_neutru": prof["v_neutru"],
            "offset_vertical": 0.0}
    if prof.get("deschidere_referinta"):
        ochi["deschidere_referinta"] = prof["deschidere_referinta"]
    return {"ochi": ochi}


# dosarul cu profilurile pacientilor
def _dosar_profiluri():
    import cai
    d = os.path.join(cai.dosar_date(), "profiluri_cv")
    os.makedirs(d, exist_ok=True)
    return d


# fisierul profilului unui pacient
def _cale_profil(profil_id):
    if not profil_id or not re.match(r"^[A-Za-z0-9_\-]{1,64}$", str(profil_id)):
        return None
    return os.path.join(_dosar_profiluri(), "%s.json" % profil_id)


CAMPURI_PROFIL = ("valid", "cadre", "calitate", "t_neutru", "v_neutru", "imprastiere_t", "imprastiere_v",
                  "deschidere_referinta", "latime_fata", "scor_mesh", "diferenta_t", "diferenta_v", "avertismente")


# data calibrarii din id-ul sesiunii
def _data_din_id(sid):
    m = re.match(r"^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})", str(sid or ""))
    return "%s-%s-%s %s:%s" % m.groups() if m else time.strftime("%Y-%m-%d %H:%M")


# salveaza profilul si il adauga in istoric
def salveaza_profil(profil_id, prof, sid, protocol_cal=None):
    cale = _cale_profil(profil_id)
    if not cale or not prof or not prof.get("valid"):
        return False
    vechi = profil_salvat(profil_id) or {}
    istoric = list(vechi.get("istoric") or [])
    if not istoric and vechi.get("sesiune_calibrare"):
        istoric.append(dict({k: vechi.get(k) for k in CAMPURI_PROFIL}, sesiune_calibrare=vechi["sesiune_calibrare"],
                            salvat=vechi.get("salvat"), protocol=vechi.get("protocol")))
    anterioara = next((x for x in istoric if x.get("sesiune_calibrare") == sid), None)
    intrare = dict({k: prof.get(k) for k in CAMPURI_PROFIL}, sesiune_calibrare=sid,
                   salvat=_data_din_id(sid), protocol=protocol_cal,
                   eticheta=(anterioara or {}).get("eticheta"))
    istoric = [x for x in istoric if x.get("sesiune_calibrare") != sid] + [intrare]
    istoric.sort(key=lambda x: x.get("sesiune_calibrare") or "")
    fixat = None if anterioara is None else vechi.get("fixat")
    date = dict(istoric[-1], istoric=istoric[-50:], fixat=fixat)
    tmp = cale + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(date, f, indent=2, ensure_ascii=False)
    os.replace(tmp, cale)
    return True


# citeste profilul unui pacient
def profil_salvat(profil_id):
    cale = _cale_profil(profil_id)
    if cale and os.path.exists(cale):
        try:
            with open(cale, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None
    return None


# ultima calibrare dinaintea unei sesiuni (sau cea fixata)
def profil_inainte(profil_id, sid, protocoale=None):
    p = profil_salvat(profil_id)
    if not p:
        return None
    istoric = [x for x in (p.get("istoric") or ([dict(p)] if p.get("sesiune_calibrare") else []))
               if x.get("protocol") != "validare"]
    if p.get("fixat"):
        f = next((x for x in istoric if x.get("sesiune_calibrare") == p["fixat"]), None)
        if f and f.get("valid") and (protocoale is None or f.get("protocol") in protocoale) \
                and f.get("sesiune_calibrare") != str(sid):
            return f
    bune = [x for x in istoric if x.get("valid") and (x.get("sesiune_calibrare") or "") < str(sid)
            and (protocoale is None or x.get("protocol") in protocoale)]
    return bune[-1] if bune else None


# scrie fisierul profilului
def _scrie_profil(profil_id, date):
    cale = _cale_profil(profil_id)
    tmp = cale + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(date, f, indent=2, ensure_ascii=False)
    os.replace(tmp, cale)


# o anumita calibrare din istoric
def profil_din_istoric(profil_id, sid):
    p = profil_salvat(profil_id) or {}
    istoric = p.get("istoric") or ([dict(p)] if p.get("sesiune_calibrare") else [])
    return next((x for x in istoric if x.get("sesiune_calibrare") == sid and x.get("valid")
                 and x.get("protocol") != "validare"), None)


# alege calibrarea folosita la evaluari
def fixeaza_calibrarea(profil_id, sid):
    p = profil_salvat(profil_id)
    if not p:
        return False
    if sid and not any(x.get("sesiune_calibrare") == sid and x.get("valid") for x in p.get("istoric") or []):
        return False
    p["fixat"] = sid or None
    _scrie_profil(profil_id, p)
    return True


# pune un nume unei calibrari
def eticheteaza_calibrarea(profil_id, sid, eticheta):
    p = profil_salvat(profil_id)
    if not p:
        return False
    gasit = False
    for x in p.get("istoric") or []:
        if x.get("sesiune_calibrare") == sid:
            x["eticheta"] = (eticheta or "").strip()[:40] or None
            gasit = True
    if p.get("sesiune_calibrare") == sid:
        p["eticheta"] = (eticheta or "").strip()[:40] or None
    if gasit:
        _scrie_profil(profil_id, p)
    return gasit


# tabelul cu valorile generale si diferentele fiecarei calibrari
def tabel_calibrari(profil_id):
    import config_cv
    co = config_cv.incarca(sursa="webcam")["ochi"]
    p = profil_salvat(profil_id) or {}
    istoric = [x for x in (p.get("istoric") or ([dict(p)] if p.get("sesiune_calibrare") else []))
               if x.get("valid") and x.get("protocol") != "validare"]
    fixat = p.get("fixat")
    folosita = fixat if fixat and any(x.get("sesiune_calibrare") == fixat for x in istoric) else \
        (istoric[-1]["sesiune_calibrare"] if istoric else None)
    general = {"t_neutru": co["t_neutru"], "v_neutru": co["v_neutru"],
               "deschidere_referinta": co.get("deschidere_referinta") or co["deschidere_implicita"]}
    return {
        "profil_id": profil_id, "fixat": fixat, "folosita": folosita, "general": general,
        "prag_verde": co["prag_verde"],
        "calibrari": [{"sesiune": x.get("sesiune_calibrare"), "eticheta": x.get("eticheta"), "salvat": x.get("salvat"),
                       "protocol": x.get("protocol"), "cadre": x.get("cadre"), "calitate": x.get("calitate"),
                       "t_neutru": x.get("t_neutru"), "v_neutru": x.get("v_neutru"),
                       "deschidere_referinta": x.get("deschidere_referinta"),
                       "avertismente": x.get("avertismente") or []} for x in istoric],
    }


# sterge calibrari din istoric
def sterge_din_istoric(profil_id, sesiuni_sterse):
    p = profil_salvat(profil_id)
    if not p:
        return 0
    sterse = set(sesiuni_sterse)
    istoric = p.get("istoric") or ([dict(p)] if p.get("sesiune_calibrare") else [])
    ramase = [x for x in istoric if x.get("sesiune_calibrare") not in sterse]
    n = len(istoric) - len(ramase)
    if not any(x.get("protocol") != "validare" and x.get("valid") for x in ramase):
        sterge_profil(profil_id)
        return n
    fixat = p.get("fixat") if p.get("fixat") not in sterse else None
    _scrie_profil(profil_id, dict(ramase[-1], istoric=ramase, fixat=fixat))
    return n


# sterge tot profilul pacientului
def sterge_profil(profil_id):
    cale = _cale_profil(profil_id)
    if cale and os.path.exists(cale):
        os.remove(cale)
        return True
    return False
