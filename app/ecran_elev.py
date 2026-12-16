"""Ecranul pentru elev (instructiunile calibrarii) si fisa de evaluare.

Doua moduri de acces:
  - pe laptop: /ecran si /fisa din aplicatia principala (doar local, ca restul aplicatiei);
  - de pe tableta: un server separat, pornit la cerere (Ecran pentru elev -> Tableta), care
    asculta in retea pe alt port si serveste DOAR aceste pagini, cu un cod de 4 cifre.
    Panoul de control al robotului ramane accesibil numai de pe laptop.
"""
import os
import random
import socket
import threading
import time

from flask import Blueprint, Flask, abort, jsonify, make_response, redirect, render_template, request, send_from_directory

AICI = os.path.dirname(os.path.abspath(__file__))
bp = Blueprint("ecran_elev", __name__)

# app.py inlocuieste functia cu una care stie si de calibrarea de pe robot
furnizor_stare = None

NOTE = {1: "Foarte scăzut", 2: "Scăzut", 3: "Mediu", 4: "Ridicat", 5: "Foarte ridicat"}


def _stare():
    import calibrare
    return furnizor_stare() if furnizor_stare else calibrare.stare_publica()


# ------------------------------------------------------------------
# pagini
# ------------------------------------------------------------------
@bp.route("/ecran")
def ecran():
    return render_template("ecran.html")


@bp.route("/fisa")
def fisa():
    return render_template("fisa.html")


ULTIMA_VOCE = {"t": 0.0}     # cand a cerut starea ultima oara un ecran cu vocea pornita


def ecran_cu_voce():
    return time.time() - ULTIMA_VOCE["t"] < 2.5


def voce_google():
    try:
        import voce
        return voce.disponibila()[0]
    except Exception:
        return False


@bp.route("/api/ecran/stare")
def api_stare():
    if request.args.get("voce") == "1":
        ULTIMA_VOCE["t"] = time.time()
    return jsonify(dict(_stare(), voce_google=voce_google()))


@bp.route("/api/ecran/voce")
def api_voce():
    """Sunetul unei replici a calibrarii (Google ro-RO, ca pe robot). Doar frazele protocoalelor:
    pagina e accesibila si de pe tableta, deci nu sintetizam text oarecare."""
    import calibrare
    import voce
    text = (request.args.get("text") or "").strip()
    if text not in set(calibrare.fraze()):
        abort(404)
    try:
        cale = voce.audio(text)
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 503
    r = make_response(send_from_directory(os.path.dirname(cale), os.path.basename(cale), mimetype="audio/wav"))
    r.headers["Cache-Control"] = "private, max-age=86400"
    return r


# ------------------------------------------------------------------
# fisa de evaluare
# ------------------------------------------------------------------
def _sesiuni_calibrare():
    import sesiuni
    out = []
    d = sesiuni.dosar_sesiuni()
    for sid in sorted(os.listdir(d), reverse=True):
        if not sesiuni.ID_VALID.match(sid):
            continue
        m = sesiuni._meta(sid)
        if m.get("tip") != "calibrare":
            continue
        out.append({"id": sid, "creat": m.get("creat"), "profil": m.get("profil"),
                    "protocol": m.get("protocol"), "stare": m.get("stare"),
                    "are_fisa": os.path.exists(os.path.join(d, sid, "fisa.json"))})
    return out


def teste_pentru(protocol):
    """Pasii notati in fisa: testele 1-5 (validare) sau directiile calibrarii scurte."""
    import calibrare
    if protocol == "validare":
        return [{"id": str(t), "titlu": calibrare.TESTE[t]} for t in (1, 2, 3, 4, 5)]
    return [{"id": "centru", "titlu": "Privirea spre robot"},
            {"id": "sus", "titlu": "Privire în sus"},
            {"id": "jos", "titlu": "Privire în jos"},
            {"id": "stanga", "titlu": "Privire în stânga"},
            {"id": "dreapta", "titlu": "Privire în dreapta"}]


@bp.route("/api/fisa/sesiuni")
def api_fisa_sesiuni():
    return jsonify({"sesiuni": _sesiuni_calibrare(), "note": NOTE})


@bp.route("/api/fisa/<sid>", methods=["GET"])
def api_fisa_citeste(sid):
    import sesiuni
    try:
        sesiuni.cale(sid)
    except ValueError:
        abort(404)
    m = sesiuni._meta(sid)
    if m.get("tip") != "calibrare":
        abort(404)
    fisa = sesiuni._citeste(sid, "fisa.json", None)
    rez = sesiuni._citeste(sid, "rezultate.json", None) or {}
    out = {"id": sid, "profil": m.get("profil"), "creat": m.get("creat"), "protocol": m.get("protocol"),
           "teste": teste_pentru(m.get("protocol")), "note": NOTE, "fisa": fisa}
    # rezultatele algoritmului apar doar DUPA ce fisa e completata (evaluare "oarba")
    if fisa and rez.get("calibrare"):
        out["comparatie"] = comparatie(m.get("protocol"), fisa, rez["calibrare"])
    return jsonify(out)


@bp.route("/api/fisa/<sid>", methods=["POST"])
def api_fisa_scrie(sid):
    import sesiuni
    try:
        sesiuni.cale(sid)
    except ValueError:
        abort(404)
    m = sesiuni._meta(sid)
    if m.get("tip") != "calibrare":
        abort(404)
    date = request.get_json(silent=True) or {}
    valide = {t["id"] for t in teste_pentru(m.get("protocol"))}
    note = {}
    for k, v in (date.get("note") or {}).items():
        try:
            v = int(v)
        except (TypeError, ValueError):
            continue
        if k in valide and 1 <= v <= 5:
            note[k] = v
    if len(note) != len(valide):
        return jsonify({"status": "error", "msg": "Notează toți pașii (1–5)."})
    fisa = {"note": note,
            "observatii": {k: str(v)[:500] for k, v in (date.get("observatii") or {}).items() if k in valide},
            "evaluator": str(date.get("evaluator") or "")[:80],
            "completata": time.strftime("%Y-%m-%d %H:%M:%S"),
            "scala": NOTE}
    sesiuni._scrie(sid, "fisa.json", fisa)
    return jsonify({"status": "ok"})


def comparatie(protocol, fisa, cal):
    """Nota evaluatorului vs. acuratetea masurata, pe fiecare pas al fisei."""
    randuri = []
    for t in teste_pentru(protocol):
        if protocol == "validare":
            b = ((cal.get("pe_test") or {}).get(t["id"]) or {}).get("final") or {}
            acc = (b.get("strict") or {}).get("acuratete")
            kappa = (b.get("strict") or {}).get("kappa")
        else:
            pasi = [p for p in cal.get("pasi") or [] if p.get("tinta") == t["id"] and p.get("corect_final") is not None]
            acc = round(sum(p["corect_final"] for p in pasi) / (100.0 * len(pasi)), 3) if pasi else None
            kappa = None
        nota = (fisa.get("note") or {}).get(t["id"])
        randuri.append({"id": t["id"], "titlu": t["titlu"], "nota": nota,
                        "nota_procent": None if nota is None else (nota - 1) * 25,
                        "acuratete": acc, "kappa": kappa})
    perechi = [(r["nota"], r["acuratete"]) for r in randuri if r["nota"] is not None and r["acuratete"] is not None]
    return {"randuri": randuri, "spearman": _spearman(perechi), "n": len(perechi),
            "diferenta_medie": round(sum(abs(r["nota_procent"] - 100 * r["acuratete"]) for r in randuri
                                         if r["nota"] is not None and r["acuratete"] is not None)
                                     / len(perechi), 1) if perechi else None}


def _ranguri(x):
    ordine = sorted(range(len(x)), key=lambda i: x[i])
    r = [0.0] * len(x)
    i = 0
    while i < len(ordine):
        j = i
        while j + 1 < len(ordine) and x[ordine[j + 1]] == x[ordine[i]]:
            j += 1
        for k in range(i, j + 1):
            r[ordine[k]] = (i + j) / 2.0 + 1
        i = j + 1
    return r


def _spearman(perechi):
    """Corelatia de rang Spearman intre nota evaluatorului si acuratetea masurata."""
    if len(perechi) < 3:
        return None
    a, b = _ranguri([p[0] for p in perechi]), _ranguri([p[1] for p in perechi])
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = (sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) ** 0.5
    return round(num / den, 3) if den else None


# ------------------------------------------------------------------
# serverul pentru tableta
# ------------------------------------------------------------------
PORT_RETEA = 5001
_retea = {"server": None, "fir": None, "cod": None, "port": None}


def ip_local():
    """Adresa laptopului in reteaua locala (fara sa trimita nimic in afara)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
    except Exception:
        ip = None
    finally:
        s.close()
    if not ip or ip.startswith("127."):
        try:
            ip = socket.gethostbyname(socket.gethostname())
        except Exception:
            ip = None
    return ip


def _aplicatie_retea():
    app = Flask("ecran_retea", template_folder=os.path.join(AICI, "templates"),
                static_folder=None)
    app.register_blueprint(bp)
    PERMISE = {"ecran.js", "voce_ro.js", "fisa.js", "ecran.css", "favicon.svg", "favicon.ico"}

    @app.before_request
    def verifica_codul():
        if request.path.startswith("/static/"):
            return None
        cod = request.args.get("cod") or request.cookies.get("cod_ecran")
        if cod != _retea["cod"]:
            if request.path.startswith("/api/"):
                return jsonify({"status": "error", "msg": "cod gresit"}), 403
            return make_response(PAGINA_COD, 403 if request.args.get("cod") else 200)
        return None

    @app.after_request
    def tine_minte_codul(raspuns):
        if request.args.get("cod") == _retea["cod"]:
            raspuns.set_cookie("cod_ecran", _retea["cod"], max_age=12 * 3600, samesite="Lax")
        return raspuns

    @app.route("/")
    def radacina():
        return redirect("/ecran")

    @app.route("/static/<path:nume>")
    def static_permis(nume):
        if nume not in PERMISE:
            abort(404)
        return send_from_directory(os.path.join(AICI, "static"), nume)

    return app


PAGINA_COD = """<!doctype html><html lang="ro"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>NAO Commander · ecran elev</title>
<style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#0d1117;
color:#e6edf3;font:18px system-ui,sans-serif}form{text-align:center}input{font-size:2.4rem;width:6.5ch;text-align:center;
letter-spacing:.3em;padding:.3em;border-radius:12px;border:1px solid #30363d;background:#161b22;color:#fff}
button{display:block;margin:18px auto 0;font-size:1.1rem;padding:.6em 1.6em;border-radius:10px;border:0;
background:#2f81f7;color:#fff}</style></head><body><form method="get" action="/ecran">
<p>Scrie codul afișat pe laptop</p><input name="cod" inputmode="numeric" maxlength="4" autofocus>
<button>Deschide</button></form></body></html>"""


def porneste_retea(port=PORT_RETEA):
    """Porneste (o singura data) serverul pentru tableta. Returneaza informatiile de conectare."""
    from werkzeug.serving import make_server
    if _retea["server"] is None:
        _retea["cod"] = "%04d" % random.randint(0, 9999)
        ultima = None
        for p in (port, port + 1, port + 2):
            try:
                srv = make_server("0.0.0.0", p, _aplicatie_retea(), threaded=True)
                break
            except OSError as e:
                ultima = e
        else:
            raise RuntimeError("Nu pot deschide portul pentru tabletă: %s" % ultima)
        _retea.update(server=srv, port=srv.server_port)
        _retea["fir"] = threading.Thread(target=srv.serve_forever, daemon=True)
        _retea["fir"].start()
    return info_retea()


def info_retea():
    if _retea["server"] is None:
        return {"activ": False}
    ip = ip_local()
    url = "http://%s:%d/ecran?cod=%s" % (ip or "ADRESA-LAPTOP", _retea["port"], _retea["cod"])
    qr = None
    try:
        import segno
        qr = segno.make(url, error="m").svg_inline(scale=6, dark="#0d1117", light="#ffffff", border=2)
    except Exception:
        qr = None
    return {"activ": True, "ip": ip, "port": _retea["port"], "cod": _retea["cod"], "url": url,
            "url_scurt": "http://%s:%d" % (ip or "ADRESA-LAPTOP", _retea["port"]),
            "url_fisa": "http://%s:%d/fisa?cod=%s" % (ip or "ADRESA-LAPTOP", _retea["port"], _retea["cod"]),
            "qr": qr}


def opreste_retea():
    srv = _retea.get("server")
    if srv is not None:
        threading.Thread(target=srv.shutdown, daemon=True).start()
    _retea.update(server=None, fir=None, cod=None, port=None)
    return {"activ": False}
