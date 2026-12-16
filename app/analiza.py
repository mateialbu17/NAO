# analiza video a unei sesiuni: cat timp se uita pacientul spre robot

import threading

NUME_MOTOR = "OpenCV: fata (Haar, urmarita) + ochii (MediaPipe Face Mesh si Iris)"
NUME_MOTOR_FARA_OCHI = "OpenCV Haar: fata orientata spre camera (fara ochi)"


PACHET_MOTOR = "opencv-python-headless>=4.8,<5"


# verifica daca opencv are detectoarele haar
def motor_disponibil():
    try:
        import cv2
    except Exception:
        return None
    if not hasattr(cv2, "CascadeClassifier") or not hasattr(cv2, "data"):
        return None
    return {"nume": NUME_MOTOR, "versiune": cv2.__version__}


# spune de ce analiza nu poate porni
def motiv_indisponibil():
    try:
        import cv2
    except Exception:
        return "OpenCV nu este instalat."
    if not hasattr(cv2, "CascadeClassifier"):
        return "OpenCV %s nu mai are detectorul Haar; e nevoie de OpenCV 4." % cv2.__version__
    return ""


# incarca cele doua cascade haar: fata din fata si fata din profil
def _detectoare():
    import cv2
    baza = cv2.data.haarcascades
    frontal = cv2.CascadeClassifier(baza + "haarcascade_frontalface_default.xml")
    profil = cv2.CascadeClassifier(baza + "haarcascade_profileface.xml")
    if frontal.empty() or profil.empty():
        raise RuntimeError("Detectoarele Haar lipsesc din instalarea OpenCV.")
    return frontal, profil


# cauta fete in cadru cu haar (frontal si profil, inclusiv oglindit)
def candidati(cadru, frontal, profil, cfg_fata):
    import cv2
    h, w = cadru.shape[:2]
    if w > 640:
        cadru = cv2.resize(cadru, (640, int(h * 640 / w)))
    gri = cv2.equalizeHist(cv2.cvtColor(cadru, cv2.COLOR_BGR2GRAY))
    H, W = gri.shape[:2]
    minim = (max(24, int(W * cfg_fata["latime_minima"])),) * 2
    vecini = int(cfg_fata["vecini_haar"])

    # transforma detectiile in casete relative la cadru
    def casete(det, oglindit=False):
        out = []
        for x, y, cw, ch in det:
            if oglindit:
                x = W - x - cw
            out.append([round(float(x) / W, 4), round(float(y) / H, 4), round(float(cw) / W, 4), round(float(ch) / H, 4)])
        return sorted(out, key=lambda c: -c[2] * c[3])

    fr = casete(frontal.detectMultiScale(gri, 1.12, vecini, minSize=minim))
    pr = casete(profil.detectMultiScale(gri, 1.12, vecini, minSize=minim))
    pr += casete(profil.detectMultiScale(cv2.flip(gri, 1), 1.12, vecini, minSize=minim), oglindit=True)
    return fr, pr


# cat se suprapun doua casete (0..1)
def _iou(a, b):
    ax2, ay2, bx2, by2 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
    iw = max(0.0, min(ax2, bx2) - max(a[0], b[0]))
    ih = max(0.0, min(ay2, by2) - max(a[1], b[1]))
    inter = iw * ih
    uni = a[2] * a[3] + b[2] * b[3] - inter
    return inter / uni if uni > 0 else 0.0


# urmareste o singura fata de la un cadru la altul
class UrmarireFata(object):
    # porneste fara nicio fata urmarita
    def __init__(self, cfg_fata):
        self.cfg = cfg_fata
        self.caseta = None
        self.vazuta = None
        self.latime = None

    # e inca urmarita o fata la momentul t?
    def activa(self, t):
        return self.caseta is not None and t - self.vazuta <= self.cfg["pierdere_s"]

    # candidatul e aceeasi fata ca cea urmarita?
    def potrivita(self, c):
        a = self.caseta
        raport = (c[2] / max(self.latime or a[2], 1e-9)) ** 2
        if not (1.0 / self.cfg["raport_arie_maxim"] <= raport <= self.cfg["raport_arie_maxim"]):
            return False
        if _iou(a, c) >= self.cfg["iou_minim"]:
            return True
        dx = (c[0] + c[2] / 2) - (a[0] + a[2] / 2)
        dy = (c[1] + c[3] / 2) - (a[1] + a[3] / 2)
        return (dx * dx + dy * dy) ** 0.5 <= self.cfg["salt_maxim"] * max(a[2], c[2])

    # pastreaza doar candidatii potriviti, cei mai apropiati primii
    def ordoneaza(self, cand, t):
        if not self.activa(t):
            return list(cand)
        ok = [c for c in cand if self.potrivita(c)]
        ref = self.latime or self.caseta[2]
        return sorted(ok, key=lambda c: (-round(_iou(self.caseta, c), 1), abs(c[2] - ref)))

    # retine pozitia (si marimea) fetei urmarite
    def actualizeaza(self, caseta, t, marime=True):
        if not self.activa(t):
            self.latime = None
        self.caseta, self.vazuta = caseta, t
        if marime:
            self.latime = caseta[2] if self.latime is None else 0.7 * self.latime + 0.3 * caseta[2]


# un cadru: starea fetei (2 spre camera, 1 intoarsa, 0 lipsa), caseta si masuratorile ochilor
def analizeaza_cadru_urmarit(cadru, t, frontal, profil, urm, det_ochi, cfg):
    cf = cfg["fata"]
    fr, pr = candidati(cadru, frontal, profil, cf)
    activa = urm.activa(t)
    for c in urm.ordoneaza(fr, t):
        if det_ochi is None:
            if activa or c[2] >= cf["latime_minima"]:
                urm.actualizeaza(c, t)
                return 2, c, None
            continue
        try:
            m = det_ochi.masoara(cadru, c)
        except Exception:
            continue
        if m["scor"] < (cf["incredere_urmarire"] if activa else cf["incredere_preluare"]):
            continue
        urm.actualizeaza(c, t)
        if abs(m["rotire"]) > cf["rotire_maxima_frontal"]:
            # capul intors peste rotire_maxima_frontal: cel mult galben
            return 1, c, m
        return 2, c, m
    if activa:
        for c in urm.ordoneaza(pr, t):
            urm.actualizeaza(c, t, marime=False)
            m = None
            if det_ochi is not None:
                try:
                    m = det_ochi.masoara(cadru, c)
                    if m["scor"] < cf["incredere_urmarire"]:
                        m = None
                except Exception:
                    m = None
            return 1, c, m
        if det_ochi is not None:
            try:
                m = det_ochi.masoara(cadru, urm.caseta)
            except Exception:
                m = None
            if m and m["scor"] >= cf["incredere_doar_mesh"] and m["caseta"][2] > 0 and m["caseta"][3] > 0:
                c = m["caseta"]
                urm.actualizeaza(c, t)
                return (1 if abs(m["rotire"]) > cf["rotire_maxima_frontal"] else 2), c, m
    return 0, None, None


# pregateste datele de contact vizual pentru evaluarea finala
def contact_pentru_evaluare(rezultate):
    import config_cv
    cs = (rezultate.get("config_cv") or config_cv.incarca()).get("scor") or config_cv.IMPLICIT["scor"]
    total = rezultate.get("total") or {}
    metrici = rezultate.get("metrici") or {}
    pe_intrebari = {}
    for e in rezultate.get("evenimente") or []:
        nume = e.get("name") or ""
        if nume[:1] == "q" and "_" in nume:
            nr, tip = nume[1:].split("_", 1)
            if nr.isdigit() and tip in ("ask", "think", "answer"):
                q = pe_intrebari.setdefault(int(nr), {})
                q[tip] = e.get("contact")
                q["durata_" + tip] = round(e["end"] - e["start"], 1) if e.get("end") is not None else None
    latente = {nr: v for nr, v in (metrici.get("latenta") or {}).get("lista") or []}
    ponderat = total.get("contact_ponderat")
    date = {
        "contact": ponderat if ponderat is not None else total.get("contact"),
        "contact_brut": total.get("contact"),
        "intoarsa": total.get("intoarsa"),
        "contact_fata": total.get("contact_fata", total.get("contact")),
        "contact_ochi": total.get("contact_ochi"),
        "lipsa": total.get("lipsa"), "intrebari": total.get("intrebari"),
        "raspunsuri": total.get("raspunsuri"), "gandire": total.get("gandire"),
        "cadre": total.get("cadre") or 0,
        "pe_intrebari": [{"nr": n, "cand_intreaba": v.get("ask"), "cand_gandeste": v.get("think"),
                          "cand_raspunde": v.get("answer"), "timp_gandire": v.get("durata_think"),
                          "latenta_orientare": latente.get(n)}
                         for n, v in sorted(pe_intrebari.items())],
        "metrici": {k: metrici.get(k) for k in ("pct_ascultare", "pct_gandire", "pct_vorbire", "delta_mod",
                                                 "inatentie", "contact_episoade", "latenta")} if metrici else None,
        "motor": rezultate.get("motor"), "scor": None, "motiv": None,
    }
    if date["contact"] is None or date["cadre"] < cs["cadre_minime"]:
        date["motiv"] = "prea putine cadre analizate"
    elif (date["lipsa"] or 0) > cs["lipsa_maxima"]:
        date["motiv"] = "fata nu s-a vazut in %s%% din timp" % date["lipsa"]
    else:
        date["scor"] = next(s for prag, s in cs["praguri"] if date["contact"] >= prag)
    return date


VERSIUNE_ALGORITM = 3


# reface masuratorile brute din rezultate.json
def _brut_din_rezultate(rez):
    brut = []
    cr, mas = rez["cronologie"], rez.get("masuratori") or []
    fata = (rez.get("brut") or {}).get("fata") or [s for _, s in cr]
    for i, (t, _) in enumerate(cr):
        m = mas[i] if i < len(mas) else None
        brut.append({"t": t, "fata": fata[i],
                     "m": None if not m else {"scor": m[0], "rotire": m[1], "inclinare": m[2],
                                              "t": m[3], "v": m[4], "ear": m[5],
                                              "deschidere": m[6] if len(m) > 6 else None}})
    return brut


# aplica pragurile pe masuratori si scrie rezultatul
def _puncteaza(rezultat, brut, evenimente, cfg, cu_ochi):
    import contact
    scor = contact.scoreaza(brut, evenimente, cfg, 1.0 / rezultat["fps_analiza"], cu_ochi=cu_ochi)
    rezultat.update(scor)
    if not cu_ochi:
        rezultat.pop("ochi", None)
    rezultat["config_cv"] = cfg
    rezultat["ochi_praguri"] = [cfg["ochi"]["prag_verde"], cfg["ochi"]["prag_galben"]]
    return rezultat


# recalculeaza culorile cu pragurile actuale, fara sa ruleze din nou retelele
def rescoreaza(rezultate, evenimente, cfg=None):
    import config_cv
    if rezultate.get("versiune_algoritm", 1) < 2 or "masuratori" not in rezultate:
        raise RuntimeError("Sesiunea a fost analizata cu o versiune veche: trebuie reprocesata din video.")
    cfg = cfg or config_cv.incarca()
    cu_ochi = rezultate.get("ochi") is not None
    return _puncteaza(rezultate, _brut_din_rezultate(rezultate), evenimente, cfg, cu_ochi)


_LACAT_ANALIZA = threading.Lock()


# analizeaza o sesiune (cate una pe rand)
def analizeaza(video, evenimente, progres=None, fps=5.0, durata_estimata=None, cfg=None):
    with _LACAT_ANALIZA:
        return _analizeaza(video, evenimente, progres, fps, durata_estimata, cfg)


# citeste video-ul la 5 cadre/s, masoara fiecare cadru si puncteaza sesiunea
def _analizeaza(video, evenimente, progres=None, fps=5.0, durata_estimata=None, cfg=None):
    import cv2
    import config_cv
    import ochi as modul_ochi
    cfg = cfg or config_cv.incarca()
    frontal, profil = _detectoare()
    detector_ochi = modul_ochi.detector()
    if detector_ochi is not None:
        detector_ochi.latime_minima = cfg["ochi"]["latime_minima_px"]
    cap = cv2.VideoCapture(video)
    if not cap.isOpened():
        raise RuntimeError("Nu pot deschide video-ul (format necunoscut pentru OpenCV).")
    nr_cadre = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    fps_video = cap.get(cv2.CAP_PROP_FPS) or 0
    durata = None
    if nr_cadre > 0 and 0 < fps_video < 300:
        durata = nr_cadre / fps_video
    durata = durata or durata_estimata or max([e.get("end") or 0 for e in evenimente] + [1])

    urm = UrmarireFata(cfg["fata"])
    brut, casete, cercuri, masuratori = [], [], [], []
    urmator, ultim_raport, idx = 0.0, -1, 0
    pas = 1.0 / fps
    while True:
        if not cap.grab():
            break
        t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        if t <= 0 and fps_video > 0:
            t = idx / fps_video
        idx += 1
        if t + 1e-6 < urmator:
            continue
        ok, cadru = cap.retrieve()
        if not ok:
            continue
        urmator = t + pas
        stare, cas, m = analizeaza_cadru_urmarit(cadru, t, frontal, profil, urm, detector_ochi, cfg)
        brut.append({"t": round(t, 2), "fata": stare, "m": m})
        casete.append(cas)
        cercuri.append(m["cercuri"] if m else None)
        masuratori.append([m["scor"], m["rotire"], m["inclinare"], m["t"], m["v"], m["ear"], m.get("deschidere")]
                          if m else None)
        if progres and durata:
            p = min(99.0, 100.0 * t / durata)
            if p - ultim_raport >= 2:
                progres(p)
                ultim_raport = p
    cap.release()
    if not brut:
        raise RuntimeError("Video-ul nu contine cadre care pot fi citite.")

    cu_ochi = detector_ochi is not None
    rezultat = {
        "motor": NUME_MOTOR if cu_ochi else NUME_MOTOR_FARA_OCHI,
        "versiune_algoritm": VERSIUNE_ALGORITM,
        "fps_analiza": fps,
        "durata_video": round(max(durata or 0, brut[-1]["t"]), 2),
        "casete": casete,
        "cercuri_ochi": cercuri if cu_ochi else None,
        "masuratori": masuratori,
    }
    if not cu_ochi:
        rezultat["ochi_motiv"] = modul_ochi.motiv()
    return _puncteaza(rezultat, brut, evenimente, cfg, cu_ochi)
