"""Cine are voie in modul admin.

Modul admin ocoleste robotul si da acces la simulator, la randarea 3D si la
consumul cheii API. Nu are ce cauta la indemana oricui deschide aplicatia.

Reguli:
  - daca nu exista nicio parola configurata, modul admin NU exista deloc;
    scrii "admin" in casuta de IP si aplicatia se poarta ca la un robot
    inexistent, fara sa lase sa se inteleaga ca ar exista un mod ascuns
  - daca exista o parola, se cere si se verifica inainte de intrare

Parola nu se pastreaza niciodata in clar. Se salveaza un hash PBKDF2-HMAC-SHA256
cu sare aleatoare si 200.000 de iteratii, verificat in timp constant.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time

import cai

ITERATII = 200000
LUNGIME_SARE = 16
CHEIE_CONFIG = "admin_password"

# Intarziere dupa incercari gresite, ca sa nu se poata ghici prin incercari
# repetate de la o pagina deschisa.
_incercari = {}
MAX_INCERCARI = 5
PAUZA_SECUNDE = 60


def _config():
    try:
        with open(cai.fisier("config.json"), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _scrie_config(cfg):
    with open(cai.fisier("config.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def creeaza_hash(parola):
    """Transforma parola intr-un sir care poate fi pus in config.json."""
    sare = os.urandom(LUNGIME_SARE)
    cheie = hashlib.pbkdf2_hmac("sha256", parola.encode("utf-8"), sare, ITERATII)
    return "pbkdf2_sha256$%d$%s$%s" % (
        ITERATII,
        base64.b64encode(sare).decode("ascii"),
        base64.b64encode(cheie).decode("ascii"),
    )


def verifica_hash(parola, salvat):
    try:
        algoritm, iteratii, sare_b64, cheie_b64 = salvat.split("$")
        if algoritm != "pbkdf2_sha256":
            return False
        sare = base64.b64decode(sare_b64)
        asteptat = base64.b64decode(cheie_b64)
        calculat = hashlib.pbkdf2_hmac("sha256", parola.encode("utf-8"),
                                       sare, int(iteratii))
        return hmac.compare_digest(calculat, asteptat)
    except Exception:
        return False


def este_activat():
    """True doar daca cineva a pus o parola de admin la instalare."""
    return bool((_config().get(CHEIE_CONFIG) or "").strip())


def seteaza_parola(parola):
    """Foloseste installerul. Parola goala dezactiveaza modul admin."""
    cfg = _config()
    if parola:
        cfg[CHEIE_CONFIG] = creeaza_hash(parola)
    else:
        cfg.pop(CHEIE_CONFIG, None)
    _scrie_config(cfg)
    return bool(parola)


def _cheie_client(ip_client):
    return ip_client or "necunoscut"


def blocat(ip_client):
    """Cate secunde mai are de asteptat, dupa prea multe incercari gresite."""
    date = _incercari.get(_cheie_client(ip_client))
    if not date:
        return 0
    numar, ultima = date
    if numar < MAX_INCERCARI:
        return 0
    ramas = PAUZA_SECUNDE - (time.time() - ultima)
    return int(ramas) if ramas > 0 else 0


def verifica(parola, ip_client=None):
    """Returneaza (reusit, motiv). Motivul e pentru log, nu pentru utilizator."""
    if not este_activat():
        return False, "modul admin nu este configurat"

    asteptare = blocat(ip_client)
    if asteptare:
        return False, "blocat inca %d secunde" % asteptare

    salvat = _config().get(CHEIE_CONFIG, "")
    if verifica_hash(parola or "", salvat):
        _incercari.pop(_cheie_client(ip_client), None)
        return True, "parola corecta"

    cheie = _cheie_client(ip_client)
    numar = _incercari.get(cheie, (0, 0))[0] + 1
    _incercari[cheie] = (numar, time.time())
    return False, "parola gresita (incercarea %d)" % numar
