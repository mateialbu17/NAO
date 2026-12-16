"""Setarile aplicatiei: citire, validare si scriere in config.json.

De ce exista fisierul asta
--------------------------
Pana acum, singurul moment in care se puteau scrie cheia Gemini, parola
modului dezvoltator sau datele robotului era instalarea. Daca sareai peste
pasul cu cheia in wizard, nu mai aveai nicio cale sa o adaugi din aplicatie:
config.json ajunge in %APPDATA%\\NAO Commander, unde nimeni nu se uita.

Acum toate setarile trec pe aici, iar interfata are o sectiune dedicata.

Reguli
------
- Valorile secrete (cheia Gemini, parola SSH, hash-ul parolei de dezvoltator)
  NU pleaca niciodata intregi catre browser. Se trimite doar daca sunt puse si
  o previzualizare de forma "AIza...4f2a".
- Orice valoare primita din interfata trece prin validare inainte de scriere.
  O valoare invalida nu strica fisierul: se pastreaza cea veche.
- Scrierea e atomica (fisier temporar + inlocuire), ca o intrerupere de curent
  in mijlocul salvarii sa nu lase un config.json trunchiat.
- Cheile vechi din config.json raman neatinse. Un config.json scris de
  installerul vechi merge mai departe fara conversie.
"""

import copy
import json
import os
import platform
import shutil
import sys
import tempfile

import cai

FISIER = lambda: cai.fisier("config.json")  # noqa: E731  (calea se decide la rulare)

# Chei care nu ies niciodata intregi din aplicatie.
SECRETE = ("gemini_api_key", "robot_password", "admin_password")

# Ce contine sectiunea "setari" din config.json, cu valorile de pornire.
# Orice cheie care lipseste din fisier se completeaza de aici.
IMPLICITE = {
    "interfata": {
        "tema": "dark",            # dark | light | sistem
        "limba": "ro",             # ro | en
        "densitate": "normal",     # normal | compact
    },
    "robot": {
        "ip_implicit": "",
        "autoconectare": False,
        "port_naoqi": 9559,
        "port_server": 8085,
        "port_dashboard": 5000,
        "acces_retea": False,      # True = aplicatia asculta si in retea, nu doar local
    },
    "implicite": {
        "viteza": 50,
        "volum": 60,
        "limba_conversatie": "RO",  # RO | EN
        "prag_vad": 130,
        "prag_protectie": 0.35,
        "face_tracking_auto": False,
    },
    "video": {
        "fps": 10,                 # cate cadre pe secunda cere dashboard-ul
        "calitate": 55,            # calitatea JPEG ceruta robotului
        "rezolutie": 1,            # 0=160x120  1=320x240  2=640x480  3=1280x960
    },
    "avansat": {
        "interval_telemetrie": 500,  # ms intre citirile de senzori
        "nivel_log": "INFO",         # DEBUG | INFO | WARN | ERROR
    },
}

# Cum se valideaza fiecare camp: (fel, argumente).
#   "optiune" -> lista de valori acceptate
#   "intreg"  -> (minim, maxim)
#   "zecimal" -> (minim, maxim)
#   "boolean" -> fara argumente
#   "text"    -> lungimea maxima
REGULI = {
    "interfata.tema": ("optiune", ["dark", "light", "sistem"]),
    "interfata.limba": ("optiune", ["ro", "en"]),
    "interfata.densitate": ("optiune", ["normal", "compact"]),

    "robot.ip_implicit": ("text", 64),
    "robot.autoconectare": ("boolean", None),
    "robot.port_naoqi": ("intreg", (1, 65535)),
    "robot.port_server": ("intreg", (1, 65535)),
    "robot.port_dashboard": ("intreg", (1, 65535)),
    "robot.acces_retea": ("boolean", None),

    "implicite.viteza": ("intreg", (10, 100)),
    "implicite.volum": ("intreg", (0, 100)),
    "implicite.limba_conversatie": ("optiune", ["RO", "EN"]),
    "implicite.prag_vad": ("intreg", (30, 800)),
    "implicite.prag_protectie": ("zecimal", (0.05, 1.5)),
    "implicite.face_tracking_auto": ("boolean", None),

    "video.fps": ("intreg", (1, 25)),
    "video.calitate": ("intreg", (20, 95)),
    "video.rezolutie": ("optiune", [0, 1, 2, 3]),

    "avansat.interval_telemetrie": ("intreg", (150, 5000)),
    "avansat.nivel_log": ("optiune", ["DEBUG", "INFO", "WARN", "ERROR"]),
}


# ==================================================================
# citire si scriere
# ==================================================================
def _citeste_brut():
    """Continutul config.json, sau {} daca lipseste ori e stricat."""
    try:
        with open(FISIER(), "r", encoding="utf-8") as f:
            date = json.load(f)
        return date if isinstance(date, dict) else {}
    except Exception:
        return {}


def _scrie_brut(cfg):
    """Scriere atomica: intai un fisier temporar, apoi inlocuire.

    Fara asta, o intrerupere in mijlocul scrierii lasa un config.json
    trunchiat, iar aplicatia porneste data viitoare fara nicio setare.
    """
    dosar = os.path.dirname(FISIER()) or "."
    os.makedirs(dosar, exist_ok=True)
    descriptor, temporar = tempfile.mkstemp(dir=dosar, prefix=".config-", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporar, FISIER())
    except Exception:
        try:
            os.remove(temporar)
        except Exception:
            pass
        raise


def _completeaza(valori, implicite):
    """Adauga recursiv cheile lipsa, fara sa atinga ce exista deja."""
    rezultat = copy.deepcopy(implicite)
    if not isinstance(valori, dict):
        return rezultat
    for cheie, valoare in valori.items():
        if cheie in rezultat and isinstance(rezultat[cheie], dict):
            rezultat[cheie] = _completeaza(valoare, rezultat[cheie])
        else:
            rezultat[cheie] = valoare
    return rezultat


def toate():
    """Sectiunea de setari, completata cu valorile implicite lipsa."""
    return _completeaza(_citeste_brut().get("setari"), IMPLICITE)


def ia(cale, implicit=None):
    """O singura setare, dupa calea ei: ia("video.fps")."""
    nod = toate()
    for parte in cale.split("."):
        if not isinstance(nod, dict) or parte not in nod:
            return implicit
        nod = nod[parte]
    return nod


# ==================================================================
# validare
# ==================================================================
def _valideaza(cale, valoare):
    """Returneaza (valoare_curatata, eroare). Eroare None inseamna in regula."""
    regula = REGULI.get(cale)
    if regula is None:
        return None, "setare necunoscuta: %s" % cale
    fel, arg = regula

    if fel == "boolean":
        if isinstance(valoare, bool):
            return valoare, None
        if isinstance(valoare, str):
            return valoare.strip().lower() in ("1", "true", "da", "yes", "on"), None
        return bool(valoare), None

    if fel == "optiune":
        # Optiunile numerice ajung din JSON uneori ca text ("1" in loc de 1).
        if arg and isinstance(arg[0], int) and not isinstance(valoare, bool):
            try:
                valoare = int(valoare)
            except (TypeError, ValueError):
                return None, "%s trebuie sa fie numar" % cale
        if valoare in arg:
            return valoare, None
        return None, "%s accepta doar: %s" % (cale, ", ".join(str(o) for o in arg))

    if fel == "intreg":
        try:
            numar = int(float(valoare))
        except (TypeError, ValueError):
            return None, "%s trebuie sa fie numar intreg" % cale
        minim, maxim = arg
        if not (minim <= numar <= maxim):
            return None, "%s trebuie sa fie intre %s si %s" % (cale, minim, maxim)
        return numar, None

    if fel == "zecimal":
        try:
            numar = float(valoare)
        except (TypeError, ValueError):
            return None, "%s trebuie sa fie numar" % cale
        if numar != numar or numar in (float("inf"), float("-inf")):
            return None, "%s are o valoare imposibila" % cale
        minim, maxim = arg
        if not (minim <= numar <= maxim):
            return None, "%s trebuie sa fie intre %s si %s" % (cale, minim, maxim)
        return round(numar, 4), None

    if fel == "text":
        text = ("" if valoare is None else str(valoare)).strip()
        if len(text) > arg:
            return None, "%s e prea lung (maxim %d caractere)" % (cale, arg)
        return text, None

    return None, "regula necunoscuta pentru %s" % cale


def _aplatizeaza(dictionar, prefix=""):
    """{"video": {"fps": 10}} -> {"video.fps": 10}"""
    plat = {}
    for cheie, valoare in (dictionar or {}).items():
        cale = "%s.%s" % (prefix, cheie) if prefix else str(cheie)
        if isinstance(valoare, dict):
            plat.update(_aplatizeaza(valoare, cale))
        else:
            plat[cale] = valoare
    return plat


def salveaza(modificari):
    """Scrie doar setarile primite. Returneaza (reusit, erori, setari_noi).

    `modificari` poate fi imbricat ({"video": {"fps": 12}}) sau plat
    ({"video.fps": 12}). Daca vreo valoare e invalida, NIMIC nu se scrie:
    mai bine ramane totul ca inainte decat sa se salveze pe jumatate.
    """
    plate = _aplatizeaza(modificari)
    curatate, erori = {}, []
    for cale, valoare in plate.items():
        buna, eroare = _valideaza(cale, valoare)
        if eroare:
            erori.append(eroare)
        else:
            curatate[cale] = buna

    if erori:
        return False, erori, toate()

    cfg = _citeste_brut()
    setari = _completeaza(cfg.get("setari"), IMPLICITE)
    for cale, valoare in curatate.items():
        sectiune, cheie = cale.split(".", 1)
        setari.setdefault(sectiune, {})[cheie] = valoare
    cfg["setari"] = setari
    _scrie_brut(cfg)
    return True, [], setari


# ==================================================================
# valorile din afara sectiunii "setari" (chei, credentiale, robot)
# ==================================================================
def previzualizare_secret(valoare):
    """Cum arata o cheie in interfata, fara sa o dezvaluie."""
    valoare = (valoare or "").strip()
    if not valoare:
        return ""
    if len(valoare) <= 10:
        return valoare[:2] + "…" + valoare[-2:]
    return valoare[:6] + "…" + valoare[-4:]


def cheie_gemini():
    return (_citeste_brut().get("gemini_api_key") or "").strip()


def seteaza_cheie_gemini(cheie):
    cfg = _citeste_brut()
    cheie = (cheie or "").strip()
    if cheie:
        cfg["gemini_api_key"] = cheie
    else:
        cfg.pop("gemini_api_key", None)
    _scrie_brut(cfg)
    return cheie


def date_robot():
    cfg = _citeste_brut()
    return {
        "user": cfg.get("robot_user") or "nao",
        "parola": cfg.get("robot_password") or "",
        "google_credentials_file": cfg.get("google_credentials_file") or "google_key.json",
    }


def seteaza_date_robot(user=None, parola=None, google_file=None):
    cfg = _citeste_brut()
    if user is not None:
        cfg["robot_user"] = str(user).strip() or "nao"
    if parola is not None:
        cfg["robot_password"] = str(parola)
    if google_file is not None:
        cfg["google_credentials_file"] = str(google_file).strip() or "google_key.json"
    _scrie_brut(cfg)


def cale_google_json():
    """Calea completa a fisierului de credentiale Google, sau "" daca lipseste."""
    nume = date_robot()["google_credentials_file"]
    if not nume:
        return ""
    cale = nume if os.path.isabs(nume) else cai.fisier(nume)
    return cale if os.path.exists(cale) else ""


# ==================================================================
# revenirea la valorile prestabilite
# ==================================================================
def reset_complet():
    """Sterge TOATE setarile si TOATE cheile. Ramane un config.json gol.

    Se pastreaza doar structura minima, ca aplicatia sa porneasca. Cheia
    Gemini, parola de dezvoltator, parola SSH si fisierul de credentiale
    Google dispar; utilizatorul trebuie sa le puna din nou.

    Fisierul vechi se salveaza ca config.json.inainte-de-reset, ca sa existe
    o cale de intoarcere daca cineva apasa butonul din greseala.
    """
    vechi = FISIER()
    if os.path.exists(vechi):
        try:
            shutil.copy2(vechi, vechi + ".inainte-de-reset")
        except Exception:
            pass

    cfg = {
        "gemini_api_key": "",
        "google_credentials_file": "google_key.json",
        "robot_user": "nao",
        "robot_password": "",
        "setari": copy.deepcopy(IMPLICITE),
    }
    _scrie_brut(cfg)

    # Fisierul de credentiale Google nu se sterge de pe disc: e un fisier pe
    # care utilizatorul l-a descarcat singur din Google Cloud si l-ar pierde.
    return cfg["setari"]


# ==================================================================
# ce se arata in sectiunea "Despre"
# ==================================================================
def diagnostic():
    """Informatii pentru panoul Despre. Nimic secret, doar stari."""
    import admin_acces

    google = cale_google_json()
    cfg = _citeste_brut()
    instalare = cfg.get("_instalare") or {}
    return {
        "versiune": cai.VERSIUNE,
        "versiune_instalata": instalare.get("versiune", ""),
        "instalat_la": instalare.get("data", ""),
        "versiune_python": "%d.%d.%d" % sys.version_info[:3],
        "sistem": "%s %s" % (platform.system(), platform.release()),
        "dosar_cod": cai.DOSAR_COD,
        "dosar_date": cai.dosar_date(),
        "mod": "instalat" if cai.e_instalata() else "portabil",
        "cheie_gemini_setata": bool(cheie_gemini()),
        "cheie_gemini_previzualizare": previzualizare_secret(cheie_gemini()),
        "google_json_gasit": bool(google),
        "google_json_cale": google,
        "mod_dezvoltator_activ": admin_acces.este_activat(),
        "parola_ssh_setata": bool(date_robot()["parola"]),
    }
