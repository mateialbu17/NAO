"""Punte NAOqi peste HTTP.

Inlocuieste SDK-ul NAOqi pe PC. In loc sa vorbeasca direct cu robotul prin
biblioteca binara naoqi (care merge doar pe Python 2 si trebuie copiata pe
fiecare calculator), trimite comenzile prin HTTP la naofinal2.py, care ruleaza
pe robot si are NAOqi instalat nativ.

RemoteProxy imita ALProxy, deci codul care il foloseste ramane neschimbat:

    proxy = ALProxy("ALMotion", "192.168.1.10", 9559)
    proxy.wakeUp()
    proxy.post.goToPosture("Stand", 0.5)
"""

import json
import socket
import urllib.request
import urllib.parse

BRIDGE_PORT = 8085

# Citirile trebuie sa fie rapide, ca interfata sa nu se blocheze cand robotul
# e deconectat. Actiunile fizice au nevoie de mult mai mult timp: ridicarea in
# picioare sau o postura dureaza usor 5-8 secunde, iar un comportament si mai mult.
# Cu un timeout mic, comenzile astea esuau in tacere si robotul ramanea in crouch.
FAST_TIMEOUT = 4.0
NORMAL_TIMEOUT = 8.0
ACTION_TIMEOUT = 45.0
DEFAULT_TIMEOUT = NORMAL_TIMEOUT

# Citiri si comenzi care nu blocheaza: raspund instant. Bucla de teleoperare
# trimite setAngles de zeci de ori pe secunda, deci aici timeout-ul trebuie mic.
FAST_METHODS = {
    "getListData", "getData", "getOutputVolume", "getState", "robotName",
    "isBehaviorRunning", "getBehaviorNames", "getImageRemote", "getAngles",
    "setAngles", "moveToward", "stopMove", "setStiffnesses", "fadeRGB",
    "setOutputVolume", "stopAll",
}

# Comenzi care misca fizic robotul sau pornesc module grele. Ridicarea in
# picioare sau o postura dureaza usor 5-8 secunde, un comportament si mai mult.
SLOW_METHODS = {
    "wakeUp", "rest", "goToPosture", "goToPostureWithSpeed", "moveTo",
    "angleInterpolation", "angleInterpolationWithSpeed", "runBehavior",
    "startBehavior", "stopBehavior", "setState", "startAwareness",
    "stopAwareness", "setEngagementMode", "setTrackingMode",
    "setStimulusDetectionEnabled", "track", "registerTarget", "stopTracker",
    "unregisterAllTargets", "subscribe", "subscribeCamera", "unsubscribe",
    "setBreathEnabled", "playFile", "closeDialog", "shutdown", "pause",
}

_log = None


def set_logger(func):
    """Primeste functia de logare din app.py, ca erorile sa nu mai dispara in tacere."""
    global _log
    _log = func


def _report(msg, level="WARN"):
    if _log:
        try:
            _log(msg, level)
            return
        except Exception:
            pass
    print("[nao_bridge] %s" % msg)


class BridgeError(Exception):
    pass


# ------------------------------------------------------------------
# Robotul e mereu in reteaua locala: cererile catre el nu trec printr-un
# proxy. Pe retelele cu proxy (universitati, firme), Windows si macOS dau
# proxy-ul sistemului tuturor programelor; urllib il folosea si pentru
# http://<IP robot>:8085, proxy-ul nu ajunge la robot, iar aplicatia spunea
# "serverul nu raspunde" desi SSH-ul (direct) mergea. Adresele locale merg
# acum direct; restul (Gemini, Google) foloseste in continuare proxy-ul.
# ------------------------------------------------------------------
def adresa_locala(gazda):
    import ipaddress
    gazda = (gazda or "").strip("[]").lower()
    if gazda in ("localhost",) or gazda.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(gazda)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local


class _ProxyDoarPentruInternet(urllib.request.ProxyHandler):
    def proxy_open(self, req, proxy, type):
        gazda = req.host.rsplit(":", 1)[0] if req.host.count(":") == 1 else req.host
        if adresa_locala(gazda):
            return None                      # urmatorul handler: legatura directa
        return urllib.request.ProxyHandler.proxy_open(self, req, proxy, type)


urllib.request.install_opener(urllib.request.build_opener(_ProxyDoarPentruInternet()))


def _port_deschis(ip, port, timeout=2.0):
    """Legatura TCP directa (fara proxy): "da", "refuzat", "nu" (nimic nu raspunde)
    sau "blocat" (macOS a oprit legatura inainte sa plece din laptop)."""
    import errno
    import sys
    import time
    pornit = time.monotonic()
    try:
        s = socket.create_connection((ip, port), timeout=timeout)
        s.close()
        return "da"
    except ConnectionRefusedError:
        return "refuzat"
    except OSError as e:
        # macOS 15+ (Retea locala): cand aplicatia nu are voie in reteaua locala,
        # legatura cade INSTANT cu "No route to host", fara sa astepte raspuns.
        # Un robot oprit sau o adresa gresita raspund altfel sau abia dupa secunde.
        if (sys.platform == "darwin" and adresa_locala(ip)
                and e.errno in (errno.EHOSTUNREACH, errno.EPERM, errno.EACCES)
                and time.monotonic() - pornit < 0.5):
            return "blocat"
        return "nu"


def _post_json(ip, path, payload, timeout):
    url = "http://%s:%d%s" % (ip, BRIDGE_PORT, path)
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def bridge_status(ip, timeout=3.0):
    """Verifica ce fel de server e pe robot.

    Returneaza:
      "ok"      - serverul nou, cu punte NAOqi, gata de treaba
      "no-qi"   - serverul nou raspunde, dar nu are sesiune NAOqi
      "old"     - raspunde un server VECHI, fara punte (trebuie actualizat)
      "down"    - portul 8085 e deschis, dar serverul nu raspunde la cereri
      "closed"  - robotul e gasit, dar pe portul 8085 nu asculta nimic
      "unreachable" - la adresa asta nu raspunde nimic (adresa gresita / alta retea)
      "macos_retea_locala" - macOS nu lasa aplicatia sa intre in reteaua locala
    """
    try:
        url = "http://%s:%d/naoqi/ping" % (ip, BRIDGE_PORT)
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return "ok" if data.get("naoqi") else "no-qi"
    except Exception:
        pass

    # Daca /status raspunde dar /naoqi/ping nu, e serverul vechi.
    try:
        url = "http://%s:%d/status" % (ip, BRIDGE_PORT)
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            resp.read()
        return "old"
    except Exception:
        pass
    # Nimic pe HTTP: aflam de ce, cu legaturi directe la robot.
    port_server = _port_deschis(ip, BRIDGE_PORT)
    if port_server == "da":
        return "down"
    # orice NAO are SSH deschis: daca raspunde portul 22, robotul e acolo
    port_ssh = _port_deschis(ip, 22)
    if port_ssh == "da":
        return "closed"
    if port_server == "blocat" and port_ssh == "blocat":
        return "macos_retea_locala"
    return "unreachable"


STATUS_MESSAGES = {
    "old": (
        "Pe robot ruleaza versiunea VECHE a serverului, care nu stie sa preia comenzile "
        "dashboard-ului. Ruleaza 3_trimite_pe_robot ca sa-l actualizezi "
        "(cheia Gemini si JSON_BUN.json se pastreaza automat)."
    ),
    "no-qi": (
        "Serverul de pe robot raspunde, dar nu are sesiune NAOqi. "
        "Cel mai probabil a fost pornit cu python3 in loc de runpy3. "
        "Ruleaza 4_verifica_robot ca sa vezi logul."
    ),
    "down": (
        "Serverul de pe robot nu raspunde deloc. "
        "Ruleaza 3_trimite_pe_robot, apoi 4_verifica_robot daca tot nu merge."
    ),
    "closed": (
        "Robotul e gasit la adresa asta, dar serverul aplicatiei nu ruleaza pe el. "
        "Asteapta un minut dupa pornirea robotului; daca tot nu merge, ruleaza "
        "3_trimite_pe_robot, apoi 4_verifica_robot."
    ),
    "unreachable": (
        "Nu ajung la robot la adresa asta. Verifica adresa (apasa o data butonul de pe "
        "pieptul robotului: o spune cu voce tare) si ca laptopul si robotul sunt in aceeasi "
        "retea. Unele retele (de exemplu cele de universitate) nu lasa dispozitivele sa "
        "vorbeasca intre ele: atunci foloseste un router sau hotspotul telefonului."
    ),
    "macos_retea_locala": (
        "macOS nu lasa NAO Commander sa acceseze reteaua locala, deci nu poate ajunge la robot. "
        "Deschide Setari sistem > Confidentialitate si securitate > Retea locala si porneste "
        "comutatorul pentru NAO Commander (sau Python). Apoi inchide aplicatia de tot "
        "(inchide fila si asteapta cateva secunde) si deschide-o din nou. "
        "Daca ti-a aparut intrebarea \"...sa gaseasca dispozitive in reteaua locala?\", "
        "apasa Permite si conecteaza-te din nou. Varianta de rezerva: porneste aplicatia "
        "din Terminal cu comanda "
        "\"/Applications/NAO Commander.app/Contents/MacOS/naocommander\"."
    ),
}


def bridge_available(ip, timeout=3.0):
    """Compatibilitate: True doar daca puntea e complet functionala."""
    return bridge_status(ip, timeout) == "ok"


class _AsyncCaller:
    """Reproduce proxy.post.metoda(...) din NAOqi: porneste si nu asteapta."""

    def __init__(self, proxy):
        self._proxy = proxy

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def call(*args):
            return self._proxy._call(name, args, background=True)

        return call


class RemoteProxy:
    """Se comporta ca ALProxy, dar trimite fiecare apel prin HTTP la robot."""

    def __init__(self, module, ip, port=None, timeout=None):
        self.module = module
        self.ip = ip
        self.timeout = timeout
        self.post = _AsyncCaller(self)

    def _timeout_for(self, method, background):
        if self.timeout is not None:
            return self.timeout
        if background:
            return NORMAL_TIMEOUT
        if method in FAST_METHODS:
            return FAST_TIMEOUT
        if method in SLOW_METHODS:
            return ACTION_TIMEOUT
        return NORMAL_TIMEOUT

    def _call(self, method, args, background=False):
        payload = {
            "module": self.module,
            "method": method,
            "args": list(args),
            "background": background,
        }
        timeout = self._timeout_for(method, background)
        try:
            out = _post_json(self.ip, "/naoqi", payload, timeout)
        except socket.timeout:
            msg = "%s.%s a depasit %.0f secunde" % (self.module, method, timeout)
            _report(msg)
            raise BridgeError(msg)
        except Exception as e:
            msg = "nu pot contacta robotul pentru %s.%s (%s)" % (self.module, method, e)
            _report(msg)
            raise BridgeError(msg)
        if out.get("error"):
            msg = "%s.%s a esuat pe robot: %s" % (self.module, method, out["error"])
            _report(msg)
            raise BridgeError(msg)
        return out.get("result")

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)

        def call(*args):
            return self._call(name, args)

        return call


def ALProxy(module, ip, port=None):
    """Semnatura identica cu ALProxy din SDK, ca sa nu se schimbe apelurile existente."""
    return RemoteProxy(module, ip, port)


def get_camera_frame(ip, cam_id=0, timeout=5.0, rezolutie=None, calitate=None):
    """Ia un cadru de la camera robotului.

    Returneaza ("jpeg", octeti) daca robotul a comprimat singur imaginea,
    sau ("raw", (latime, inaltime, octeti_rgb)) daca robotul nu are PIL.

    `rezolutie` si `calitate` sunt sugestii trimise robotului. Un robot cu
    versiunea veche a serverului ignora parametrii in plus din adresa si
    trimite cadrul ca pana acum, deci nu trebuie actualizat ca sa mearga.
    """
    url = "http://%s:%d/camera.jpg?cam=%d" % (ip, BRIDGE_PORT, cam_id)
    if rezolutie is not None:
        url += "&res=%d" % int(rezolutie)
    if calitate is not None:
        url += "&q=%d" % int(calitate)
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        ctype = resp.headers.get("Content-Type", "")
        blob = resp.read()
        if ctype.startswith("image/jpeg"):
            return "jpeg", blob
        w = int(resp.headers.get("X-Width", "0"))
        h = int(resp.headers.get("X-Height", "0"))
        if not w or not h:
            return None, None
        return "raw", (w, h, blob)
