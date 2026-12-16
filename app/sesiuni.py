"""Sesiunile de evaluare inregistrate: video + jurnal de evenimente + analiza.

Fiecare sesiune sta in dosarul de date al utilizatorului:

    sesiuni/<id>/
        meta.json          profil, sursa, stare, durata, progresul procesarii
        video.webm|mp4     inregistrarea
        events.json        jurnalul de evenimente, acelasi format ca pe robot
                           (timpi in secunde fata de T0 = inceputul video-ului)
        rezultate.json     analiza: cronologia cadrelor si procentul pe eveniment

Fluxul in modul dezvoltator:
    1. browserul porneste camera si inregistrarea, apoi cere /api/sesiuni/start
       cu momentul exact in care a inceput video-ul (acelasi ceas ca serverul,
       fiindca ruleaza pe acelasi calculator)
    2. evaluarea simulata noteaza evenimentele (intrebare, raspuns) prin
       inceput() / sfarsit() de mai jos
    3. la final browserul trimite video-ul; jurnalul se inchide si se scrie
    4. procesarea ruleaza in fundal si scrie rezultate.json

Pe robot, pasii 1-3 vor fi facuti de robot (inregistrare + session_logger),
iar video-ul si jurnalul vor fi aduse aici; restul ramane identic.
"""

import csv
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

from flask import Blueprint, Response, jsonify, request, send_file

import cai

bp = Blueprint("sesiuni", __name__)

_lock = threading.Lock()
_activa = None            # sesiunea care se inregistreaza acum
_in_lucru = {}            # id -> firul de procesare
_instalare = {"stare": "", "mesaj": ""}
_anulate = set()          # sesiuni oprite: video-ul lor nu se mai primeste

ID_VALID = re.compile(r"^\d{8}_\d{6}$")
EXTENSII_VIDEO = (".webm", ".mp4", ".mov", ".mkv", ".m4v", ".avi")
_log = print


def set_logger(functie):
    global _log
    _log = functie


# ------------------------------------------------------------------
# fisiere
# ------------------------------------------------------------------
def dosar_sesiuni():
    d = os.path.join(cai.dosar_date(), "sesiuni")
    os.makedirs(d, exist_ok=True)
    return d


def cale(sid, *parti):
    if not ID_VALID.match(sid or ""):
        raise ValueError("id de sesiune invalid")
    return os.path.join(dosar_sesiuni(), sid, *parti)


def _citeste(sid, nume, implicit=None):
    try:
        with open(cale(sid, nume), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return implicit


def _scrie(sid, nume, date):
    """Scriere atomica: nu ramane niciodata un JSON taiat pe jumatate."""
    tinta = cale(sid, nume)
    tmp = tinta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(date, f, indent=2, ensure_ascii=False)
    os.replace(tmp, tinta)


def _meta(sid):
    return _citeste(sid, "meta.json", {}) or {}


def _actualizeaza_meta(sid, **campuri):
    with _lock:
        m = _meta(sid)
        m.update(campuri)
        _scrie(sid, "meta.json", m)
        return m


def _fisier_video(sid):
    try:
        for n in os.listdir(cale(sid)):
            if n.startswith("video") and n.lower().endswith(EXTENSII_VIDEO):
                return cale(sid, n)
    except Exception:
        pass
    return None


def _marime(sid):
    total = 0
    try:
        for n in os.listdir(cale(sid)):
            total += os.path.getsize(cale(sid, n))
    except Exception:
        pass
    return total


def _id_nou():
    sid = time.strftime("%Y%m%d_%H%M%S")
    while os.path.exists(os.path.join(dosar_sesiuni(), sid)):
        time.sleep(1)
        sid = time.strftime("%Y%m%d_%H%M%S")
    os.makedirs(os.path.join(dosar_sesiuni(), sid))
    return sid


# ------------------------------------------------------------------
# jurnalul de evenimente (chemat de evaluarea simulata din app.py)
# ------------------------------------------------------------------
def _durata_vorbire(text):
    """Cat vorbeste robotul simulat un text: aceeasi regula ca in simulator."""
    return max(1.5, len(text or "") * 0.06)


def inceput(nume, la=None, **meta):
    with _lock:
        s = _activa
        if not s or s["terminata"]:
            return
        if nume in s["deschise"]:
            s["evenimente"][s["deschise"].pop(nume)]["end"] = la or time.time()
        s["evenimente"].append({"name": nume, "kind": "span", "start": la or time.time(),
                                "end": None, "meta": meta})
        s["deschise"][nume] = len(s["evenimente"]) - 1


def sfarsit(nume, la=None, **meta):
    with _lock:
        s = _activa
        if not s or nume not in s["deschise"]:
            return
        ev = s["evenimente"][s["deschise"].pop(nume)]
        ev["end"] = la or time.time()
        # raspunsul a venit inainte ca robotul simulat sa termine intrebarea:
        # intrebarea se considera terminata in acel moment (nu se suprapun)
        if nume.endswith("_answer"):
            _taie_vorbirea(s, ev["end"])
        # In modul dezvoltator poti raspunde inainte ca robotul simulat sa
        # "termine" de vorbit: atunci raspunsul incepe acum, nu in viitor.
        if ev["end"] < ev["start"]:
            ev["start"] = ev["end"]
        ev["meta"].update(meta)


def punct(nume, la=None, **meta):
    with _lock:
        s = _activa
        if not s or s["terminata"]:
            return
        s["evenimente"].append({"name": nume, "kind": "point", "start": la or time.time(),
                                "end": None, "meta": meta})


def _taie_vorbirea(s, t):
    """Vorbirea robotului estimata sa se termine dupa t se opreste la t."""
    for e in s["evenimente"]:
        vorbire = e["name"].endswith("_ask") or e["name"] in ("intro", "outro")
        if e["kind"] == "span" and vorbire and e["end"] and e["end"] > t:
            e["end"] = t
            e["start"] = min(e["start"], t)     # nici nu apucase sa inceapa


def robotul_spune(nume, text, dupa=None):
    """Robotul simulat rosteste un text: evenimentul tine cat vorbirea."""
    start = max(time.time(), dupa or 0)
    with _lock:
        s = _activa
        if s and not s["terminata"]:
            _taie_vorbirea(s, start)
            # asteptarea dupa raspuns se termina cand robotul incepe sa vorbeasca
            for n in [n for n in s["deschise"] if n.endswith("_after")]:
                ev = s["evenimente"][s["deschise"].pop(n)]
                ev["end"] = max(ev["start"], start)
    inceput(nume, la=start, text=text)
    sfarsit(nume, la=start + _durata_vorbire(text))
    return start + _durata_vorbire(text)


def _durata_raspuns(text):
    """Cat ar dura rostit raspunsul scris in modul dezvoltator (estimare)."""
    return min(8.0, max(0.6, len(text or "") * 0.08))


def raspuns(nr, text, la=None):
    """Raspunsul la intrebarea nr. Imparte asteptarea dupa intrebare in:
        qN_think  - gandirea: de la finalul intrebarii pana incepe raspunsul
        qN_answer - raspunsul propriu-zis
        qN_after  - asteptarea dupa raspuns, pana robotul vorbeste din nou
    In modul dezvoltator raspunsul e scris, deci durata lui e estimata din text
    (ca vorbirea robotului simulat). Pe robot, momentele vin din audio."""
    t = la or time.time()
    with _lock:
        s = _activa
        if not s or s["terminata"]:
            return
        _taie_vorbirea(s, t)                    # robotul nu mai poate vorbi peste raspuns
        idx = s["deschise"].pop("q%d_think" % nr, None)
        gand = s["evenimente"][idx] if idx is not None else None
        inceput_gand = min(gand["start"], t) if gand else t
        a_start = max(inceput_gand, t - _durata_raspuns(text))
        if gand:
            gand["start"], gand["end"] = inceput_gand, a_start
        s["evenimente"].append({"name": "q%d_answer" % nr, "kind": "span", "start": a_start, "end": t,
                                "meta": {"transcript": text, "durata": "estimata"}})
        s["evenimente"].append({"name": "q%d_after" % nr, "kind": "span", "start": t, "end": None, "meta": {}})
        s["deschise"]["q%d_after" % nr] = len(s["evenimente"]) - 1


def termina(motiv="terminat"):
    """Inchide evenimentele deschise si scrie events.json. Sesiunea asteapta video-ul."""
    global _activa
    with _lock:
        s = _activa
        if not s or s["terminata"]:
            return
        acum = time.time()
        if s.get("pauza_din"):
            s["pauze"].append([s.pop("pauza_din"), acum])
        for idx in s["deschise"].values():
            s["evenimente"][idx]["end"] = acum
        s["deschise"].clear()
        s["terminata"] = True
        s["motiv"] = motiv
        _scrie_evenimente(s)


def pauza():
    """Evaluarea s-a pus pe pauza: si video-ul se opreste (in browser)."""
    with _lock:
        s = _activa
        if not s or s["terminata"] or s.get("pauza_din"):
            return
        s["pauza_din"] = time.time()
    punct("pause")


def reluare():
    with _lock:
        s = _activa
        if not s or not s.get("pauza_din"):
            return
        s["pauze"].append([s.pop("pauza_din"), time.time()])
    punct("resume")


def anuleaza(motiv="evaluare oprita"):
    """Evaluarea a fost oprita inainte de final: sesiunea nu se pastreaza."""
    global _activa
    with _lock:
        s = _activa
        _activa = None
    if s:
        _anulate.add(s["id"])
        shutil.rmtree(cale(s["id"]), ignore_errors=True)
        _log("Sesiunea %s nu se pastreaza (%s)." % (s["id"], motiv))


def sterge_nesalvate(pastreaza=None):
    """Sesiunile inregistrate pe care evaluatorul nu le-a salvat."""
    n = 0
    for sid in os.listdir(dosar_sesiuni()):
        if not ID_VALID.match(sid) or sid == pastreaza or (_activa and _activa["id"] == sid):
            continue
        if _meta(sid).get("salvata") is False and not se_proceseaza(sid):
            shutil.rmtree(cale(sid), ignore_errors=True)
            n += 1
    return n


def marcheaza_salvata(sid, evaluare=None):
    """Evaluatorul a salvat evaluarea: sesiunea ramane (cu evaluarea alaturi)."""
    try:
        if not os.path.isdir(cale(sid)):
            return False
    except ValueError:
        return False
    if evaluare is not None:
        _scrie(sid, "evaluare.json", evaluare)
    _actualizeaza_meta(sid, salvata=True)
    return True


def citeste_evaluarea(sid):
    try:
        return _citeste(sid, "evaluare.json", None)
    except ValueError:
        return None


def scrie_evaluarea(sid, evaluare):
    _scrie(sid, "evaluare.json", evaluare)


def start_robot(profil_id=None, profil=None):
    """Sesiune filmata de camera robotului. Robotul primeste id-ul si inregistreaza;
    la final dashboard-ul descarca fisierele (vezi finalizeaza_robot)."""
    sterge_nesalvate()
    sid = _id_nou()
    _scrie(sid, "meta.json", {
        "salvata": False, "creat": time.strftime("%Y-%m-%d %H:%M:%S"),
        "profil_id": profil_id or None, "profil": (profil or "").strip()[:120] or None,
        "sursa": "robot", "stare": "inregistrare_robot", "progres": 0,
    })
    _log("Sesiune filmata de robot: %s (%s)" % (sid, profil or "fara profil"))
    return sid


def sterge_dosarul(sid):
    try:
        shutil.rmtree(cale(sid), ignore_errors=True)
    except ValueError:
        pass


def finalizeaza_robot(sid, dosar_robot, etapa=None):
    """Fisierele descarcate de pe robot -> video.webm + events.json, apoi procesarea."""
    import conversie
    _actualizeaza_meta(sid, stare="conversie", progres=0)
    evenimente, durata, info = conversie.pregateste(
        dosar_robot, cale(sid),
        progres=lambda p: (_actualizeaza_meta(sid, progres=round(p, 1)),
                           etapa and etapa("Se pregătește video-ul robotului (%d%%)..." % int(p))))
    _scrie(sid, "events.json", {
        "schema": 1, "session_id": sid, "clock": "robot_monotonic",
        "time_unit": "seconds on the final video (pauses removed)",
        "t0": info.get("t0"), "closed": True, "events": evenimente,
        "conversie": {k: v for k, v in info.items() if k != "t0"},
    })
    _actualizeaza_meta(sid, stare="de_procesat", durata=round(durata, 2), progres=0,
                       t0_sursa="ceasul robotului", video_robot=info)
    return porneste_procesarea(sid)


def id_activ():
    """Id-ul sesiunii care se inregistreaza acum (inca neterminata), sau None."""
    s = _activa
    return s["id"] if s and not s["terminata"] else None


def asteapta_contactul(sid, etapa=None, anulat=None, max_video=180, max_total=1200):
    """Asteapta ca sesiunea sa fie incarcata si procesata.

    Returneaza (rezultate, motiv): rezultate = continutul rezultate.json sau
    None, cu motivul pentru care nu exista (fara motor, eroare, timp depasit).
    etapa(text) primeste progresul, anulat() opreste asteptarea."""
    import analiza
    inceput_t = time.time()
    while True:
        if anulat and anulat():
            return None, "evaluare oprita"
        m = _meta(sid)
        stare = m.get("stare")
        scurs = time.time() - inceput_t
        if stare == "gata":
            return _citeste(sid, "rezultate.json", None), None
        if stare == "eroare":
            return None, "procesarea video a esuat: %s" % (m.get("eroare") or "")
        if stare == "asteapta_motor" or (stare == "de_procesat" and not analiza.motor_disponibil()):
            return None, "motorul de analiza video (OpenCV) nu este instalat"
        if stare == "inregistrare":
            if scurs > max_video:
                return None, "video-ul nu a ajuns la server"
            etapa and etapa("Se salvează înregistrarea video...")
        elif stare == "procesare":
            etapa and etapa("Se analizează contactul vizual (%d%%)..." % int(m.get("progres") or 0))
        if scurs > max_total:
            return None, "procesarea video dureaza prea mult"
        time.sleep(1)


def _timp_video(s, t):
    """Momentul t (epoch) pe video: pauzele nu se filmeaza, deci se scad."""
    scazut = 0.0
    for a, b in s.get("pauze", []):
        if t >= b:
            scazut += b - a
        elif t > a:
            scazut += t - a
    return max(0.0, t - s["t0"] - scazut)


def _scrie_evenimente(s):
    t0 = s["t0"]
    evenimente = []
    for i, e in enumerate(s["evenimente"], 1):
        evenimente.append({
            "id": i, "name": e["name"], "kind": e["kind"],
            "start": round(_timp_video(s, e["start"]), 3),
            "end": round(_timp_video(s, e["end"]), 3) if e["end"] else None,
            "meta": e["meta"],
        })
    _scrie(s["id"], "events.json", {
        "schema": 1, "session_id": s["id"], "clock": "pc_epoch",
        "time_unit": "seconds relative to T0 (video start)",
        "t0": {"epoch": t0, "info": {"method": "acelasi ceas (browser + server pe acelasi calculator)"}},
        "closed": True, "events": evenimente,
        "pauze": [[round(a - t0, 3), round(b - t0, 3)] for a, b in s.get("pauze", [])],
    })


# ------------------------------------------------------------------
# procesarea
# ------------------------------------------------------------------
_coada = []                # sesiunile care asteapta procesarea, in ordine
_curent = None             # sesiunea procesata acum
_coada_lock = threading.Lock()


def se_proceseaza(sid=None):
    """Cu sid: sesiunea e in lucru sau la rand? Fara sid: lucreaza ceva acum?"""
    with _coada_lock:
        if sid is None:
            return bool(_curent or _coada)
        return sid == _curent or sid in _coada


def _proceseaza_una(sid):
    import analiza
    t0 = time.time()
    _actualizeaza_meta(sid, stare="procesare", progres=0, eroare=None)
    try:
        video = _fisier_video(sid)
        if not video:
            raise RuntimeError("Sesiunea nu are video.")
        jurnal = _citeste(sid, "events.json", {"events": []}) or {"events": []}
        cfg, prof = config_pentru(sid)
        rez = analiza.analizeaza(
            video, jurnal.get("events", []),
            progres=lambda p: _actualizeaza_meta(sid, progres=round(p, 1)),
            durata_estimata=_meta(sid).get("durata"), cfg=cfg)
        rez["durata_procesare"] = round(time.time() - t0, 1)
        dupa_analiza(sid, rez, jurnal.get("events", []), cfg, prof)
        _scrie(sid, "rezultate.json", rez)
        _actualizeaza_meta(sid, stare="gata", progres=100, durata=rez.get("durata_video") or _meta(sid).get("durata"),
                           rezumat=rez.get("total"))
        _log("Sesiunea %s procesata in %.1f s." % (sid, time.time() - t0))
    except Exception as e:
        _actualizeaza_meta(sid, stare="eroare", eroare=str(e))
        _log("Procesarea sesiunii %s a esuat: %s" % (sid, e), "ERROR")


def config_pentru(sid):
    """Pragurile pentru o sesiune: cele generale + profilul personal al pacientului, invatat la
    ultima calibrare DINAINTEA sesiunii (o reprocesare ulterioara da acelasi rezultat), daca
    sesiunea nu e chiar o calibrare. Returneaza (cfg, profilul aplicat sau None)."""
    import calibrare
    import config_cv
    m = _meta(sid)
    prof = None
    alegere = m.get("calibrare_aleasa")          # None = automat, "general", sau sesiunea unei calibrari
    if m.get("tip") != "calibrare" and m.get("profil_id") and alegere != "general":
        prof = (calibrare.profil_din_istoric(m.get("profil_id"), alegere) if alegere
                else calibrare.profil_inainte(m.get("profil_id"), sid))
    return config_cv.incarca(peste=calibrare.cfg_din_profil(prof), sursa=m.get("sursa")), prof


def dupa_analiza(sid, rez, evenimente, cfg, prof):
    """Calibrare: metricile fata de eticheta asteptata + profilul personal (salvat pe pacient).
    Validare: si metricile cu profilul din calibrarea scurta de dinainte (cat ajuta profilul).
    Evaluare: ce profil personal s-a aplicat."""
    import calibrare
    m = _meta(sid)
    if m.get("tip") == "calibrare":
        ti, ts = (m.get("tampon_cal") or [calibrare.TAMPON_INCEPUT_S, calibrare.TAMPON_SFARSIT_S])[:2]
        ev = calibrare.evalueaza(rez, evenimente, ti, ts)
        if ev:
            profil = calibrare.invata_profil(rez, evenimente, cfg, ti, ts)
            ev["profil"] = profil
            ev["protocol"] = m.get("protocol")
            ev["versiune"] = m.get("versiune_protocol", 1)
            # doar calibrarea scurta devine o calibrare a pacientului; validarea e un test al algoritmului
            if m.get("profil_id") and profil.get("valid") and m.get("protocol") == "pacient":
                ev["profil_salvat"] = calibrare.salveaza_profil(m.get("profil_id"), profil, sid, m.get("protocol"))
            if m.get("protocol") == "validare":
                ev["cu_profil"] = _validare_cu_profil(sid, m, rez, evenimente, ti, ts)
            rez["calibrare"] = ev
            gl = (ev.get("global") or {}).get("final") or {}
            rez["total"] = dict(rez.get("total") or {}, acuratete_calibrare=(gl.get("strict") or {}).get("acuratete"),
                                kappa_calibrare=(gl.get("strict") or {}).get("kappa"))
    elif not prof:
        rez.pop("profil_personal", None)          # punctata cu valorile generale
    else:
        rez["profil_personal"] = {k: prof.get(k) for k in ("t_neutru", "v_neutru", "deschidere_referinta", "eticheta",
                                                           "sesiune_calibrare", "salvat", "calitate")}


def _validare_cu_profil(sid, m, rez, evenimente, ti, ts):
    """Aceeasi validare, punctata cu profilul invatat la calibrarea scurta (protocolul 'pacient')
    DINAINTEA ei - nu din validarea insasi, altfel profilul ar fi invatat chiar pe datele testate."""
    import copy
    import analiza
    import calibrare
    import config_cv
    alegere = m.get("calibrare_aleasa")
    if alegere == "general":
        return {"disponibil": False, "motiv": "Ai ales valorile generale pentru această sesiune."}
    if alegere and alegere != sid:
        prof = calibrare.profil_din_istoric(m.get("profil_id"), alegere) if m.get("profil_id") else None
    else:
        prof = calibrare.profil_inainte(m.get("profil_id"), sid, ("pacient",)) if m.get("profil_id") else None
    if not prof:
        return {"disponibil": False,
                "motiv": "Nu există o calibrare scurtă a acestui pacient înaintea validării."}
    try:
        cfg = config_cv.incarca(peste=calibrare.cfg_din_profil(prof), sursa=m.get("sursa"))
        r2 = analiza.rescoreaza(copy.deepcopy(rez), evenimente, cfg)
        r2["durata_procesare"] = rez.get("durata_procesare")
        ev2 = calibrare.evalueaza(r2, evenimente, ti, ts)
    except Exception as e:
        return {"disponibil": False, "motiv": str(e)}
    if not ev2:
        return {"disponibil": False, "motiv": "fără pași măsurați"}
    return {"disponibil": True, "sesiune_calibrare": prof.get("sesiune_calibrare"), "salvat": prof.get("salvat"),
            "eticheta": prof.get("eticheta"),
            "profil": {k: prof.get(k) for k in ("t_neutru", "v_neutru", "deschidere_referinta", "calitate")},
            "global": ev2["global"], "pe_test": ev2["pe_test"], "episoade": ev2["episoade"],
            "mae_contact": ev2["mae_contact"], "schimbari_pe_minut": ev2["schimbari_pe_minut"],
            "pasi": [{k: x.get(k) for k in ("id", "corect_final", "corect_brut", "verde_final")} for x in ev2["pasi"]]}


def _lucrator():
    """Proceseaza sesiunile din coada, pe rand (toate folosesc aceleasi retele neuronale)."""
    global _curent
    while True:
        with _coada_lock:
            if not _coada:
                _curent = None
                return
            _curent = _coada.pop(0)
            sid = _curent
        if os.path.isdir(cale(sid)):
            _proceseaza_una(sid)


def porneste_procesarea(sid, manual=False):
    """Pune sesiunea la rand pentru procesare.
    manual=True (butonul Reproceseaza): refuza daca se proceseaza deja altceva."""
    import analiza
    if not analiza.motor_disponibil():
        _actualizeaza_meta(sid, stare="asteapta_motor")
        return False, "Motorul de analiza nu este instalat."
    if not _fisier_video(sid):
        return False, "Sesiunea nu are video."
    with _coada_lock:
        if sid == _curent or sid in _coada:
            return False, "Sesiunea se proceseaza deja."
        if manual and (_curent or _coada):
            return False, "Se proceseaza deja o sesiune. Asteapta sa se termine, apoi porneste urmatoarea."
        _coada.append(sid)
        porneste = _curent is None and len(_coada) == 1
        _actualizeaza_meta(sid, stare="de_procesat", progres=0, eroare=None)
        if porneste:
            _in_lucru["lucrator"] = threading.Thread(target=_lucrator, daemon=True)
            _in_lucru["lucrator"].start()
    return True, "Procesarea a pornit." if porneste else "Sesiunea a intrat la rand pentru procesare."


# ------------------------------------------------------------------
# rute
# ------------------------------------------------------------------
def _rezumat_sesiune(sid):
    m = _meta(sid)
    m["id"] = sid
    m["marime"] = _marime(sid)
    m["are_video"] = bool(_fisier_video(sid))
    return m


@bp.route("/api/sesiuni")
def lista():
    import analiza
    sesiuni = []
    for n in sorted(os.listdir(dosar_sesiuni()), reverse=True):
        if ID_VALID.match(n) and os.path.isdir(os.path.join(dosar_sesiuni(), n)):
            sesiuni.append(_rezumat_sesiune(n))
    activa = None
    if _activa and not _activa["terminata"]:
        activa = _activa["id"]
    return jsonify({
        "sesiuni": sesiuni,
        "total_marime": sum(s["marime"] for s in sesiuni),
        "procesare_activa": se_proceseaza(),
        "motor": analiza.motor_disponibil(),
        "motor_motiv": analiza.motiv_indisponibil(),
        "instalare": dict(_instalare),
        "activa": activa,
        "dosar": dosar_sesiuni(),
    })


@bp.route("/api/sesiuni/start", methods=["POST"])
def start():
    """Incepe o sesiune inregistrata. t0 = momentul (ms) in care a pornit video-ul."""
    global _activa
    try:
        t0 = float(request.form.get("t0", 0)) / 1000.0
    except ValueError:
        t0 = 0
    if abs(t0 - time.time()) > 60:          # ceas aiurea: luam momentul de acum
        t0 = time.time()
    sterge_nesalvate()
    sid = _id_nou()
    m = {
        "salvata": False,
        "creat": time.strftime("%Y-%m-%d %H:%M:%S"),
        "profil_id": request.form.get("profil_id") or None,
        "profil": (request.form.get("profil") or "").strip()[:120] or None,
        "sursa": request.form.get("sursa") or "webcam",
        "stare": "inregistrare", "progres": 0,
    }
    with _lock:
        _scrie(sid, "meta.json", m)
        _activa = {"id": sid, "t0": t0, "evenimente": [], "deschise": {}, "terminata": False, "pauze": []}
    punct("recording_start", la=t0)
    _log("Sesiune inregistrata pornita: %s (%s)" % (sid, m["profil"] or "fara profil"))
    return jsonify({"status": "ok", "id": sid})


@bp.route("/api/sesiuni/activa")
def activa():
    s = _activa
    if not s:
        return jsonify({"activa": False})
    return jsonify({"activa": True, "id": s["id"], "terminata": s["terminata"],
                    "evenimente": len(s["evenimente"])})


def _taie_la_durata(sid, durata):
    """Filmarea se opreste putin dupa ultimul eveniment; vorbirea estimata a
    robotului poate depasi video-ul. Ce trece de final se taie la final."""
    jurnal = _citeste(sid, "events.json", None)
    if not jurnal:
        return
    for e in jurnal.get("events", []):
        for k in ("start", "end"):
            if isinstance(e.get(k), (int, float)) and e[k] > durata:
                e[k] = round(durata, 3)
    _scrie(sid, "events.json", jurnal)


@bp.route("/api/sesiuni/<sid>/video", methods=["POST"])
def primeste_video(sid):
    global _activa
    try:
        cale(sid)
    except ValueError:
        return jsonify({"status": "error", "msg": "Sesiune necunoscuta."}), 404
    if sid in _anulate or not os.path.isdir(cale(sid)):
        return jsonify({"status": "ok", "procesare": False, "anulata": True,
                        "msg": "Evaluarea a fost oprita; video-ul nu se pastreaza."})
    f = request.files.get("video")
    if not f:
        return jsonify({"status": "error", "msg": "Nu am primit video-ul."}), 400
    tip = (f.mimetype or "").lower()
    ext = ".mp4" if "mp4" in tip else ".webm"
    f.save(cale(sid, "video" + ext))
    try:
        durata = float(request.form.get("durata", 0)) / 1000.0 or None
    except ValueError:
        durata = None

    if _activa and _activa["id"] == sid:
        termina("video primit")
        with _lock:
            _activa = None
    if durata:
        _taie_la_durata(sid, durata)
    _actualizeaza_meta(sid, stare="de_procesat", durata=durata, progres=0)
    ok, mesaj = porneste_procesarea(sid)
    return jsonify({"status": "ok", "procesare": ok, "msg": mesaj})


@bp.route("/api/sesiuni/import", methods=["POST"])
def importa():
    """Video adus din alta parte (telefon, robot) + jurnalul robotului, optional."""
    f = request.files.get("video")
    if not f or not f.filename.lower().endswith(EXTENSII_VIDEO):
        return jsonify({"status": "error", "msg": "Alege un fisier video (.mp4, .mov, .webm...)."}), 400
    sid = _id_nou()
    ext = os.path.splitext(f.filename)[1].lower()
    f.save(cale(sid, "video" + ext))
    m = {"salvata": True, "creat": time.strftime("%Y-%m-%d %H:%M:%S"), "sursa": "import",
         "profil": (request.form.get("profil") or "").strip()[:120] or None,
         "fisier_original": os.path.basename(f.filename)[:200], "stare": "de_procesat", "progres": 0}

    jurnal = request.files.get("jurnal")
    if jurnal:
        try:
            date = json.load(jurnal.stream)
            if not isinstance(date.get("events"), list):
                raise ValueError("lipseste lista events")
            offset = request.form.get("t0_video")
            if offset not in (None, ""):
                t0v = float(offset)
                m["t0_sursa"] = "manual"
            else:
                from_beep = _t0_din_bip(cale(sid, "video" + ext))
                t0v = from_beep if from_beep is not None else 0.0
                m["t0_sursa"] = "bip de sincronizare" if from_beep is not None else "nedetectat (0)"
            for e in date["events"]:
                for k in ("start", "end"):
                    if isinstance(e.get(k), (int, float)):
                        e[k] = round(e[k] + t0v, 3)
            date["t0_video_s"] = t0v
            _scrie(sid, "events.json", date)
        except Exception as e:
            shutil.rmtree(cale(sid), ignore_errors=True)
            return jsonify({"status": "error", "msg": "Jurnalul nu e valid: %s" % e}), 400
    _scrie(sid, "meta.json", m)
    ok, mesaj = porneste_procesarea(sid)
    return jsonify({"status": "ok", "id": sid, "procesare": ok, "msg": mesaj})


def _t0_din_bip(video):
    """Momentul bipului de sincronizare al robotului, daca exista ffmpeg."""
    try:
        import sync_detect   # are nevoie de numpy si de ffmpeg in PATH
    except Exception:
        return None
    try:
        t0, _ = sync_detect.detect_t0(video)
        return t0
    except Exception:
        return None


@bp.route("/api/sesiuni/<sid>")
def detalii(sid):
    try:
        cale(sid)
    except ValueError:
        return jsonify({"status": "error"}), 404
    jurnal = _citeste(sid, "events.json", {}) or {}
    return jsonify({
        "status": "ok",
        "sesiune": _rezumat_sesiune(sid),
        "evenimente": jurnal.get("events", []),
        "rezultate": _citeste(sid, "rezultate.json", None),
        "evaluare": _citeste(sid, "evaluare.json", None),
    })


@bp.route("/api/sesiuni/<sid>/fisier_video")
def video(sid):
    try:
        v = _fisier_video(sid)
    except ValueError:
        v = None
    if not v:
        return "Fara video.", 404
    return send_file(v, conditional=True)


@bp.route("/api/sesiuni/<sid>/proceseaza", methods=["POST"])
def proceseaza(sid):
    try:
        cale(sid)
    except ValueError:
        return jsonify({"status": "error"}), 404
    ok, mesaj = porneste_procesarea(sid, manual=True)
    return jsonify({"status": "ok" if ok else "error", "msg": mesaj})


@bp.route("/api/sesiuni/reproceseaza_toate", methods=["POST"])
def reproceseaza_toate():
    """Toate sesiunile cu video, una dupa alta."""
    if se_proceseaza():
        return jsonify({"status": "error", "msg": "Se proceseaza deja o sesiune. Asteapta sa se termine."})
    n = 0
    for sid in sorted(os.listdir(dosar_sesiuni())):
        if not ID_VALID.match(sid) or (_activa and _activa["id"] == sid):
            continue
        if _meta(sid).get("stare") in ("inregistrare", "inregistrare_robot", "conversie"):
            continue
        if _fisier_video(sid):
            ok, _ = porneste_procesarea(sid)
            n += ok
    return jsonify({"status": "ok", "n": n, "msg": "%d sesiuni puse la rand." % n})


@bp.route("/api/sesiuni/<sid>/calibrare", methods=["POST"])
def alege_calibrarea(sid):
    """Cu ce valori se puncteaza sesiunea: {"alegere": "auto" | "general" | <sesiunea unei calibrari>}.
    La o evaluare schimba punctajul; la o validare, profilul din comparatia general vs. profil.
    Se aplica imediat (din masuratorile salvate, fara reanaliza video)."""
    try:
        cale(sid)
    except ValueError:
        return jsonify({"status": "error"}), 404
    a = ((request.get_json(silent=True) or {}).get("alegere") or "auto").strip()
    if a not in ("auto", "general") and not ID_VALID.match(a):
        return jsonify({"status": "error", "msg": "Alegere invalidă."}), 400
    _actualizeaza_meta(sid, calibrare_aleasa=None if a == "auto" else a)
    return repuncteaza(sid)


@bp.route("/api/sesiuni/<sid>/repuncteaza", methods=["POST"])
def repuncteaza(sid):
    """Recalculeaza starile, episoadele si metricile cu pragurile actuale (config_cv.json),
    din masuratorile deja salvate: fara sa ruleze din nou analiza video."""
    try:
        cale(sid)
    except ValueError:
        return jsonify({"status": "error"}), 404
    eroare = _repuncteaza(sid)
    return jsonify({"status": "error", "msg": eroare} if eroare else {"status": "ok"})


def _repuncteaza(sid):
    """Repunctarea din masuratorile salvate. Returneaza None sau textul erorii."""
    import analiza
    rez = _citeste(sid, "rezultate.json", None)
    if not rez:
        return "Sesiunea nu este procesata."
    try:
        jurnal = _citeste(sid, "events.json", {"events": []}) or {"events": []}
        cfg, prof = config_pentru(sid)
        rez = analiza.rescoreaza(rez, jurnal.get("events", []), cfg)
        dupa_analiza(sid, rez, jurnal.get("events", []), cfg, prof)
    except Exception as e:
        return str(e)
    _scrie(sid, "rezultate.json", rez)
    _actualizeaza_meta(sid, rezumat=rez.get("total"))
    return None


def _dupa_stergere_calibrari(profil_id, sterse):
    """Calibrarile sterse dispar si din sesiunile pacientului: alegerile care le foloseau revin la
    automat, iar evaluarile si validarile procesate se repuncteaza (fara calibrare: valorile generale)."""
    import calibrare
    calibrare.sterge_din_istoric(profil_id, sterse)
    n = 0
    for sid in os.listdir(dosar_sesiuni()):
        if not ID_VALID.match(sid) or not os.path.isdir(cale(sid)):
            continue
        m = _meta(sid)
        if m.get("profil_id") != profil_id or (m.get("tip") == "calibrare" and m.get("protocol") != "validare"):
            continue
        if m.get("calibrare_aleasa") in sterse:
            _actualizeaza_meta(sid, calibrare_aleasa=None)
        if os.path.exists(cale(sid, "rezultate.json")) and not se_proceseaza(sid):
            _repuncteaza(sid)
            n += 1
    return n


@bp.route("/api/profiluri/<profil_id>/sterge_calibrari", methods=["POST"])
def sterge_calibrari(profil_id):
    """Sterge o calibrare scurta ({"sesiune": sid}) sau pe toate ({"sesiune": "toate"}) ale pacientului:
    sesiunea, intrarea din profil si urma ei din evaluari. Validarile raman."""
    import calibrare
    tinta = ((request.get_json(silent=True) or {}).get("sesiune") or "").strip()
    p = calibrare.profil_salvat(profil_id) or {}
    din_profil = [x.get("sesiune_calibrare") for x in (p.get("istoric") or []) if x.get("protocol") != "validare"]
    sesiuni_cal = [sid for sid in os.listdir(dosar_sesiuni()) if ID_VALID.match(sid) and os.path.isdir(cale(sid))
                   and _meta(sid).get("profil_id") == profil_id and _meta(sid).get("tip") == "calibrare"
                   and _meta(sid).get("protocol") != "validare"]
    sterse = set(din_profil + sesiuni_cal) if tinta == "toate" else ({tinta} if ID_VALID.match(tinta) else set())
    if not sterse:
        return jsonify({"status": "error", "msg": "Nicio calibrare de șters."}), 404
    for sid in sterse:
        if sid in sesiuni_cal and not (_activa and _activa["id"] == sid):
            shutil.rmtree(cale(sid), ignore_errors=True)
    n = _dupa_stergere_calibrari(profil_id, sterse)
    return jsonify({"status": "ok", "sterse": len(sterse), "repunctate": n})


def _gol(v):
    return "" if v is None else v


@bp.route("/api/sesiuni/<sid>/export.csv")
def export_csv(sid):
    import contact
    rez = _citeste(sid, "rezultate.json", None)
    if not rez:
        return "Sesiunea nu este procesata.", 404
    out = io.StringIO()
    w = csv.writer(out)
    met = rez.get("metrici") or {}
    if met:
        lat, inat, ep = met.get("latenta") or {}, met.get("inatentie") or {}, met.get("contact_episoade") or {}
        w.writerow(["metrica", "valoare"])
        for et, v in [
                ("contact_ponderat_pe_faze_pct", met.get("contact_ponderat")),
                ("contact_brut_toata_sesiunea_pct", (rez.get("total") or {}).get("contact")),
                ("contact_ascultare_pct (robotul vorbeste)", met.get("pct_ascultare")),
                ("contact_gandire_pct", met.get("pct_gandire")),
                ("contact_vorbire_pct (raspuns)", met.get("pct_vorbire")),
                ("delta_mod (ascultare - gandire)", met.get("delta_mod")),
                ("inatentie_episoade_>=prag", inat.get("episoade")),
                ("inatentie_durata_s", inat.get("durata")),
                ("inatentie_pct_din_fazele_active", inat.get("pct")),
                ("episoade_contact_nr", ep.get("nr")),
                ("episoade_contact_pe_minut", ep.get("pe_minut")),
                ("episoade_contact_durata_medie_s", ep.get("durata_medie")),
                ("latenta_orientare_medie_s", lat.get("medie")),
                ("latenta_orientare_mediana_s", lat.get("mediana")),
                ("intrebari_se_uita_deja", lat.get("deja")),
                ("intrebari_fara_orientare", lat.get("fara_orientare"))]:
            w.writerow([et, _gol(v)])
        w.writerow([])
    cal = rez.get("calibrare")
    if cal:
        w.writerow(["calibrare", "protocol", cal.get("protocol"), "tampon_s", cal["tampon"][0], cal["tampon"][1]])
        w.writerow(["bloc", "serie", "cadre", "acuratete", "acuratete_echilibrata", "kappa", "f1_macro",
                    "precizie_contact", "recall_contact", "f1_contact", "precizie_fara", "recall_fara", "f1_fara",
                    "tp", "tn", "fp", "fn"])
        blocuri = [("global", cal.get("global"))] + [("test_" + k, v) for k, v in (cal.get("pe_test") or {}).items()]
        cp = cal.get("cu_profil") or {}
        if cp.get("disponibil"):
            # aceeasi validare, punctata cu profilul din calibrarea scurta de dinainte
            blocuri += [("cu_profil_global", cp.get("global"))] + [("cu_profil_test_" + k, v)
                                                                  for k, v in (cp.get("pe_test") or {}).items()]
        for nume, b in blocuri:
            for serie in ("final", "brut"):
                m = ((b or {}).get(serie) or {}).get("strict")
                if m:
                    w.writerow([nume, serie] + [_gol(m.get(k)) for k in (
                        "cadre", "acuratete", "acuratete_echilibrata", "kappa", "f1_macro", "precizie_contact",
                        "recall_contact", "f1_contact", "precizie_fara", "recall_fara", "f1_fara", "tp", "tn", "fp", "fn")])
        ep = cal.get("episoade") or {}
        w.writerow(["episoade_lungi_gasite", _gol(ep.get("lungi_gasite")), "din", _gol(ep.get("lungi")),
                    "false", _gol(ep.get("false")), "scurte_ignorate", _gol(ep.get("scurte_ignorate")), "din", _gol(ep.get("scurte"))])
        w.writerow(["mae_contact_pp", _gol(cal.get("mae_contact")), "schimbari_min_brut",
                    (cal.get("schimbari_pe_minut") or {}).get("brut"), "schimbari_min_final",
                    (cal.get("schimbari_pe_minut") or {}).get("final"),
                    "ms_pe_cadru", _gol((cal.get("viteza") or {}).get("ms_pe_cadru"))])
        if cp.get("disponibil"):
            w.writerow(["cu_profil_din_calibrarea", cp.get("sesiune_calibrare"), "mae_contact_pp", _gol(cp.get("mae_contact"))])
        w.writerow([])
        w.writerow(["pas", "test", "asteptat (2=contact, 0=fara)", "start_s", "end_s", "cadre_punctate",
                    "verde_final_pct", "verde_brut_pct", "corect_final_pct", "corect_brut_pct",
                    "adaptiv", "reusit", "reactie_s"])
        for p_ in cal.get("pasi") or []:
            w.writerow([p_["id"], p_["test"], _gol(p_["asteptat"]), p_["start"], p_["end"], p_["cadre"],
                        _gol(p_["verde_final"]), _gol(p_["verde_brut"]), _gol(p_["corect_final"]), _gol(p_["corect_brut"]),
                        _gol(p_.get("adaptiv")), _gol(p_.get("reusit")), _gol(p_.get("reactie_s"))])
        w.writerow([])
    w.writerow(["eveniment", "start_s", "end_s", "durata_s", "cadre", "contact_pct", "fata_pct", "ochi_pct",
                "intoarsa_pct", "lipsa_pct", "episoade_fara_contact"])
    for e in rez.get("evenimente", []):
        w.writerow([e["name"], e["start"], e["end"], round(e["end"] - e["start"], 2), e["cadre"],
                    e["contact"], e.get("contact_fata", e["contact"]), e.get("contact_ochi"),
                    e["intoarsa"], e["lipsa"], _gol(e.get("episoade_lipsa"))])
    w.writerow([])
    if rez.get("episoade_lipsa"):
        w.writerow(["episod_fara_contact_start_s", "end_s", "durata_s", "peste_pragul_lung"])
        for ep in rez["episoade_lipsa"]:
            w.writerow([ep["start"], ep["end"], ep["durata"], int(bool(ep.get("lung")))])
        w.writerow([])

    ochi = rez.get("ochi")
    brut = rez.get("brut") or {}
    mas = rez.get("masuratori") or []
    final = rez.get("contact_final") or []
    marc = rez.get("marcaje") or []
    jurnal = _citeste(sid, "events.json", {"events": []}) or {"events": []}
    spans = [e for e in jurnal.get("events", []) if e.get("kind") == "span" and e.get("end") is not None]

    def faza(t):
        for e in spans:
            if e["start"] <= t < e["end"]:
                return contact.faza_evenimentului(e["name"]) or ""
        return ""
    w.writerow(["timp_s", "faza", "contact (2=verde, 1=galben, 0=rosu)",
                "fata (2=spre camera, 1=intoarsa, 0=fara fata)",
                "ochi (2=spre robot, 1=aproape, 0=in alta parte, gol=nemasurat)", "abatere_ochi",
                "clipit", "ochi_inchisi", "ochi_coborati", "punte", "fata_bruta", "ochi_bruti (-1=inchisi)",
                "rotire_cap_grade", "inclinare_cap_grade", "iris_t", "iris_v", "ear", "deschidere_ochi",
                "asteptat_protocol"])
    gt = (cal or {}).get("gt") or []
    for i, (t, st) in enumerate(rez.get("cronologie", [])):
        o = ochi[i] if ochi and i < len(ochi) and ochi[i] else [None, None]
        m = list(mas[i]) + [None] * (7 - len(mas[i])) if i < len(mas) and mas[i] else [None] * 7
        mk = marc[i] if i < len(marc) else ""
        fb = (brut.get("fata") or [])
        ob = (brut.get("ochi") or [])
        w.writerow([t, faza(t), _gol(final[i] if i < len(final) else None), st, _gol(o[0]), _gol(o[1]),
                    int("b" in mk), int("i" in mk), int("j" in mk), int("p" in mk),
                    _gol(fb[i] if i < len(fb) else None), _gol(ob[i] if i < len(ob) else None),
                    _gol(m[1]), _gol(m[2]), _gol(m[3]), _gol(m[4]), _gol(m[5]), _gol(m[6]),
                    _gol(gt[i] if i < len(gt) else None)])
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=sesiune_%s.csv" % sid})


@bp.route("/api/sesiuni/<sid>", methods=["DELETE"])
def sterge(sid):
    global _activa
    try:
        d = cale(sid)
    except ValueError:
        return jsonify({"status": "error"}), 404
    if _activa and _activa["id"] == sid:
        with _lock:
            _activa = None
    m = _meta(sid)
    shutil.rmtree(d, ignore_errors=True)
    # o calibrare scurta stearsa dispare si din profilul pacientului si din evaluarile lui
    if m.get("tip") == "calibrare" and m.get("protocol") != "validare" and m.get("profil_id"):
        _dupa_stergere_calibrari(m["profil_id"], {sid})
    return jsonify({"status": "ok"})


@bp.route("/api/sesiuni/curata", methods=["POST"])
def curata():
    try:
        zile = max(1, int(request.form.get("zile", 30)))
    except ValueError:
        zile = 30
    limita = time.time() - zile * 86400
    sterse = 0
    for n in os.listdir(dosar_sesiuni()):
        p = os.path.join(dosar_sesiuni(), n)
        if ID_VALID.match(n) and os.path.isdir(p) and os.path.getmtime(p) < limita:
            if not (_activa and _activa["id"] == n):
                shutil.rmtree(p, ignore_errors=True)
                sterse += 1
    return jsonify({"status": "ok", "sterse": sterse})


@bp.route("/api/sesiuni/instaleaza_motor", methods=["POST"])
def instaleaza_motor():
    """Instaleaza OpenCV in Python-ul aplicatiei (doar din modul dezvoltator)."""
    if _instalare["stare"] == "lucru":
        return jsonify({"status": "ok"})

    def lucreaza():
        import analiza
        _instalare.update(stare="lucru", mesaj="Se instaleaza OpenCV 4 si ffmpeg (~70 MB)...")
        # imageio-ffmpeg aduce ffmpeg: sunetul in video-urile filmate de robot
        cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", analiza.PACHET_MOTOR, "imageio-ffmpeg"]
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        text = r.stdout.decode("utf-8", "replace")
        if r.returncode != 0 and "externally-managed-environment" in text:
            r = subprocess.run(cmd + ["--break-system-packages"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            text = r.stdout.decode("utf-8", "replace")
        if r.returncode == 0:
            import importlib
            importlib.invalidate_caches()
            if "cv2" in sys.modules:            # o versiune veche era deja incarcata
                _instalare.update(stare="gata", mesaj="OpenCV 4 instalat. Reporneste aplicatia ca sa-l foloseasca.")
                return
            _instalare.update(stare="gata", mesaj="OpenCV instalat.")
            for n in os.listdir(dosar_sesiuni()):
                if ID_VALID.match(n) and _meta(n).get("stare") == "asteapta_motor":
                    porneste_procesarea(n)
        else:
            _instalare.update(stare="eroare", mesaj=text.strip().split("\n")[-1][:300])

    threading.Thread(target=lucreaza, daemon=True).start()
    return jsonify({"status": "ok"})
