# toate valorile default ale analizei de contact vizual, intr-un singur loc
# ca sa schimbi o valoare fara sa umbli in cod: copiezi config_cv.exemplu.json din dosarul de date
# ca config_cv.json, pastrezi doar cheile pe care le schimbi si apesi "aplica pragurile" pe sesiune
# abaterile ochilor sunt in latimi de ochi (0.10 = 10% din distanta dintre colturile ochiului)

import copy
import json
import os

IMPLICIT = {
    # detectia fetei si urmarirea unei singure fete (se aplica la analiza: cer "reproceseaza")
    "fata": {
        "latime_minima": 0.06,        # fata trebuie sa aiba macar 6% din latimea cadrului
        "vecini_haar": 6,             # mai mare = mai putine fete false in fundal
        "incredere_preluare": 0.70,   # scorul face mesh ca sa inceapa urmarirea unei fete noi
        "incredere_urmarire": 0.50,   # scorul face mesh cat timp fata e deja urmarita
        "incredere_doar_mesh": 0.80,  # face mesh singur tine fata cand haar o pierde
        "iou_minim": 0.20,            # suprapunerea minima cu fata din cadrul anterior
        "salt_maxim": 0.60,           # sau: centrul mutat cu cel mult 60% din latimea fetei
        "raport_arie_maxim": 2.0,     # fata nu poate creste brusc de peste 2 ori
        "pierdere_s": 1.0,            # dupa atatea secunde fara fata se poate prelua alta
        "rotire_maxima_frontal": 35,  # grade: peste atat fata conteaza ca intoarsa (cel mult galben)
    },
    # privirea: irisul fata de colturile ochiului plus rotirea capului
    "ochi": {
        "prag_verde": 0.10,           # abatere pana aici = verde
        "prag_galben": 0.20,          # pana aici = galben, peste = rosu
        "prag_galben_sever": 0.16,    # galbenul de peste atat conteaza la episoade
        "raza_glob": 0.30,            # raza ochiului fata de latimea lui: cat compenseaza rotirea capului
        "raza_glob_vertical": 0.25,   # la fel pentru inclinarea capului
        "t_neutru": 0.44,             # unde sta irisul stanga-dreapta cand privesti camera
        "v_neutru": -0.02,            # unde sta irisul sus-jos cand privesti camera (- = mai sus)
        "inclinare_neutra": 0.0,      # grade: corectie fixa pentru inclinarea capului
        "offset_vertical": 0.0,       # cat de sub camera e tinta privirii (+ = mai jos)
        "toleranta_jos": 0.10,        # privirea usor in jos ramane verde pana aici
        "pondere_jos": 2.0,           # peste, coborarea privirii conteaza dublu
        "toleranta_sus": 0.05,        # privirea in sus: zona mica fara penalizare
        "pondere_sus": 5.0,           # peste ea, privirea in sus conteaza de 5 ori
        "prag_iris_sus": None,        # optional: irisul prea sus = rosu oricum (null = oprit)
        "latime_minima_px": 7.0,      # sub atatia pixeli ochiul e prea mic ca sa fie masurat
        "deschidere_coborata": 0.70,  # pleoapele sub 70% din deschiderea obisnuita = galben
        "deschidere_inchisa": 0.55,   # sub 55% = rosu
        "deschidere_implicita": 0.27, # deschiderea obisnuita cand sesiunea are prea putine cadre
        "deschidere_referinta": None, # deschiderea obisnuita din calibrare (null = din sesiune)
        "ear_relativ": 0.65,          # doar pentru sesiunile vechi (1.5.0)
        "ear_absolut": 0.12,
        "ear_implicit": 0.28,
        "clipit_max_s": 0.40,         # ochi inchisi mai scurt de atat = clipit, se ignora
        "pastrare_nemasurat_s": 0.40, # un cadru scurt fara ochi pastreaza culoarea de dinainte
    },
    # netezirea in timp si episoadele
    "timp": {
        "histerezis_s": 0.6,          # o culoare noua se accepta doar daca dureaza macar atat
        "punte_s": 1.2,               # pauzele mai scurte intre doua verzi devin verde
        "episod_lipsa_s": 3.0,        # fara contact atat timp = episod de neatentie
        "episod_lipsa_lung_s": 5.0,   # episod lung
        "episod_contact_minim_s": 0.6, # un episod de contact dureaza macar atat
        "latenta_deja_s": 0.4,        # verde in primele 0.4 s ale intrebarii = se uita deja
    },
    # cat conteaza fiecare faza a dialogului
    "faze": {
        "ponderi": {"ascultare": 1.0, "vorbire": 0.5, "gandire": 0.0, "asteptare": 0.0, "altele": 0.0},
        "faze_active": ["ascultare", "vorbire"],
    },
    # scorul 0-3 al itemului "contact vizual"
    "scor": {
        "praguri": [[60, 0], [40, 1], [20, 2], [0, 3]],   # (procent minim de contact, scor)
        "lipsa_maxima": 50,           # peste atat % fara fata masurarea nu e de incredere
        "cadre_minime": 25,           # minim ~5 secunde analizate
    },
    # valori care depind de camera, puse peste cele de mai sus
    "surse": {
        # camera laptopului e deasupra ochilor, deci privirea spre ea ridica irisul
        "webcam": {"ochi": {"v_neutru": -0.05}},
    },
}


# dosarul de date al aplicatiei (acolo se cauta config_cv.json)
def _dosar_date():
    try:
        import cai
        return cai.dosar_date()
    except Exception:
        return None


# pune valorile din `peste` peste cele din `baza`, cheie cu cheie
def _imbina(baza, peste):
    for k, v in (peste or {}).items():
        if isinstance(v, dict) and isinstance(baza.get(k), dict):
            _imbina(baza[k], v)
        elif k in baza:
            baza[k] = v
    return baza


# configuratia finala: default -> config_cv.json -> valorile camerei -> calibrarea pacientului
def incarca(cale=None, peste=None, sursa=None):
    cfg = copy.deepcopy(IMPLICIT)
    dosar = _dosar_date()
    if dosar:
        try:
            with open(os.path.join(dosar, "config_cv.exemplu.json"), "w", encoding="utf-8") as f:
                json.dump(IMPLICIT, f, indent=2, ensure_ascii=False)
        except Exception:
            pass
    fisiere = [cale] if cale else ([os.path.join(dosar, "config_cv.json")] if dosar else [])
    for fis in fisiere:
        if fis and os.path.exists(fis):
            with open(fis, encoding="utf-8") as f:
                _imbina(cfg, json.load(f))
    if sursa:
        _imbina(cfg, copy.deepcopy((cfg.get("surse") or {}).get(sursa)))
    return _imbina(cfg, peste)
