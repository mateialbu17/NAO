"""Vocea romaneasca pe laptop: Google Text-to-Speech, aceeasi voce ca pe robot.

Pe robot, tts_google_play cere vocea ro-RO cu cheia de serviciu Google (google_key.json).
Cu camera laptopului, instructiunile calibrarii le rostea browserul, care pe multe
calculatoare nu are voce romaneasca si citea cu vocea englezeasca. Aici laptopul cere
acelasi sunet de la Google, cu aceeasi cheie (Setari -> Robot), si il pastreaza pe disc:
frazele protocoalelor sunt fixe, deci fiecare se genereaza o singura data.

Fara pachete noi: semnatura cheii de serviciu (JWT, RS256) se face cu `cryptography`,
pe care aplicatia il are deja (vine cu paramiko). Daca ceva lipseste (cheia, internetul),
disponibila() spune motivul, iar pagina foloseste vocea browserului.
"""
import base64
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave

LIMBA = "ro-RO"
URL_TTS = "https://texttospeech.googleapis.com/v1/text:synthesize"
DOMENIU = "https://www.googleapis.com/auth/cloud-platform"

_lacat = threading.Lock()
_jeton = {"valoare": None, "expira": 0.0}
_ultima_eroare = {"text": None, "la": 0.0}
PAUZA_DUPA_EROARE_S = 60.0     # dupa o eroare nu mai incercam la fiecare fraza


def _cale_cheie():
    import cai
    import setari
    nume = setari.date_robot().get("google_credentials_file") or "google_key.json"
    cale = nume if os.path.isabs(nume) else cai.fisier(nume)
    return cale if os.path.isfile(cale) else None


def _dosar_cache():
    import cai
    d = os.path.join(cai.dosar_date(), "voce_cache")
    os.makedirs(d, exist_ok=True)
    return d


def _cale_audio(text):
    h = hashlib.sha1(("%s|%s" % (LIMBA, text)).encode("utf-8")).hexdigest()[:20]
    return os.path.join(_dosar_cache(), h + ".wav")


def _context_ssl():
    """Python-ul de pe Mac (python.org) nu are mereu certificatele sistemului; certifi, daca exista."""
    try:
        import ssl
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return None


def _post(url, date, antete, timeout=15):
    req = urllib.request.Request(url, data=date, headers=antete, method="POST")
    ctx = _context_ssl()
    with (urllib.request.urlopen(req, timeout=timeout, context=ctx) if ctx
          else urllib.request.urlopen(req, timeout=timeout)) as r:
        return json.loads(r.read().decode("utf-8"))


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=")


def _jeton_acces():
    """Jetonul OAuth din cheia de serviciu (valabil o ora; il refolosim)."""
    if _jeton["valoare"] and time.time() < _jeton["expira"] - 120:
        return _jeton["valoare"]
    cale = _cale_cheie()
    if not cale:
        raise RuntimeError("lipsește cheia Google (google_key.json) din Setări")
    with open(cale, encoding="utf-8") as f:
        cheie = json.load(f)
    if not cheie.get("private_key") or not cheie.get("client_email"):
        raise RuntimeError("google_key.json nu e o cheie de serviciu (lipsesc private_key / client_email)")
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    acum = int(time.time())
    aud = cheie.get("token_uri") or "https://oauth2.googleapis.com/token"
    antet = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    corp = _b64(json.dumps({"iss": cheie["client_email"], "scope": DOMENIU, "aud": aud,
                            "iat": acum, "exp": acum + 3600}).encode())
    semnat = antet + b"." + corp
    pk = serialization.load_pem_private_key(cheie["private_key"].encode("utf-8"), password=None)
    jwt = semnat + b"." + _b64(pk.sign(semnat, padding.PKCS1v15(), hashes.SHA256()))
    date = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                   "assertion": jwt.decode("ascii")}).encode()
    r = _post(aud, date, {"Content-Type": "application/x-www-form-urlencoded"})
    _jeton.update(valoare=r["access_token"], expira=time.time() + float(r.get("expires_in", 3600)))
    return _jeton["valoare"]


def _sintetizeaza_google(text):
    corp = json.dumps({
        "input": {"text": text},
        # aceleasi optiuni ca pe robot (tts_google_play): aceeasi voce
        "voice": {"languageCode": LIMBA, "ssmlGender": "NEUTRAL"},
        "audioConfig": {"audioEncoding": "LINEAR16"},
    }).encode("utf-8")
    r = _post(URL_TTS, corp, {"Content-Type": "application/json",
                              "Authorization": "Bearer " + _jeton_acces()})
    return base64.b64decode(r["audioContent"])


def in_cache(text):
    c = _cale_audio(text)
    return c if os.path.isfile(c) else None


def audio(text):
    """Calea fisierului WAV pentru text (din cache sau generat acum). Arunca RuntimeError cu motivul."""
    text = (text or "").strip()
    if not text:
        raise RuntimeError("text gol")
    c = in_cache(text)
    if c:
        return c
    with _lacat:
        c = in_cache(text)
        if c:
            return c
        if _ultima_eroare["text"] and time.time() - _ultima_eroare["la"] < PAUZA_DUPA_EROARE_S:
            raise RuntimeError(_ultima_eroare["text"])
        try:
            date = _sintetizeaza_google(text)
        except urllib.error.HTTPError as e:
            try:
                detaliu = json.loads(e.read().decode("utf-8", "replace")).get("error", {}).get("message", "")
            except Exception:
                detaliu = ""
            _ultima_eroare.update(text="Google TTS: HTTP %s %s" % (e.code, detaliu[:160]), la=time.time())
            raise RuntimeError(_ultima_eroare["text"])
        except Exception as e:
            _ultima_eroare.update(text="Google TTS: %s" % e, la=time.time())
            raise RuntimeError(_ultima_eroare["text"])
        _ultima_eroare.update(text=None, la=0.0)
        c = _cale_audio(text)
        tmp = c + ".tmp"
        with open(tmp, "wb") as f:
            f.write(date)
        os.replace(tmp, c)
        return c


def durata(text):
    """Durata sunetului in secunde, daca e deja generat (altfel None)."""
    c = in_cache(text)
    if not c:
        return None
    try:
        with wave.open(c, "rb") as w:
            return w.getnframes() / float(w.getframerate() or 1)
    except Exception:
        return None


def disponibila():
    """(True, None) daca vocea Google se poate folosi, altfel (False, motivul)."""
    if not _cale_cheie():
        return False, "lipsește cheia Google (google_key.json) din Setări"
    if _ultima_eroare["text"] and time.time() - _ultima_eroare["la"] < PAUZA_DUPA_EROARE_S:
        return False, _ultima_eroare["text"]
    return True, None


def pregateste(texte):
    """Genereaza in fundal frazele care lipsesc, ca sa porneasca fara intarziere.
    Returneaza imediat; se opreste la prima eroare (motivul ramane in disponibila())."""
    lipsa = [t for t in dict.fromkeys(texte) if t and not in_cache(t)]
    if not lipsa or not _cale_cheie():
        return

    def lucreaza():
        for t in lipsa:
            try:
                audio(t)
            except Exception:
                return
    threading.Thread(target=lucreaza, daemon=True).start()

