"""Pornirea aplicatiei, asa cum o face o scurtatura de pe desktop.

Diferenta fata de "python app.py":
  - nu lasa nicio fereastra neagra pe Windows (se ruleaza cu pythonw)
  - daca aplicatia deja ruleaza, doar deschide fereastra din browser
    in loc sa incerce sa porneasca a doua oara si sa dea eroare de port ocupat
  - daca ceva nu merge, arata o fereastra cu explicatia, nu un text
    care dispare instant odata cu consola
  - se inchide singura cand inchizi ultima fila din browser
"""

import json
import os
import platform
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser

# Verificarile de aici vorbesc doar cu aplicatia de pe acest calculator
# (127.0.0.1): nu trebuie sa treaca prin proxy-ul sistemului, daca exista unul.
urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))

AICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AICI)
os.chdir(AICI)

try:
    import setari
    PORT = setari.ia("robot.port_dashboard", 5000)
    ACCES_RETEA = setari.ia("robot.acces_retea", False)
except Exception:
    # Daca setarile nu se pot citi (prima pornire, fisier stricat), pornim pe
    # valorile obisnuite in loc sa esuam.
    PORT, ACCES_RETEA = 5000, False

# Daca portul ales e luat de alt program, incercam si altele. Pe macOS
# Monterey si mai nou, portul 5000 e ocupat de AirPlay Receiver.
PORTURI_REZERVA = [5001, 5002, 5050, 8000, 8080, 8090]
ADRESA = "http://127.0.0.1:%d" % PORT


def portul_e_ocupat(port=None):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.6)
    try:
        return s.connect_ex(("127.0.0.1", port or PORT)) == 0
    finally:
        s.close()


def semnatura(port):
    """Ce raspunde pe port: None (alt program), sau versiunea aplicatiei noastre
    ("veche" daca e o versiune de dinainte ca serverul sa-si spuna versiunea)."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=2.0) as r:
            d = json.loads(r.read().decode("utf-8"))
    except Exception:
        # versiunile foarte vechi nu au /api/ping; le recunoastem dupa pagina
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/" % port, timeout=2.0) as r:
                pagina = r.read(400000)
            return "veche" if (b"NAO Commander" in pagina and b"ipInput" in pagina) else None
        except Exception:
            return None
    if d.get("app") != "nao-commander":
        return None
    v = d.get("versiune")
    return v if isinstance(v, str) else "veche"


def e_aplicatia_noastra(port):
    return semnatura(port) is not None


def _pid_pe_port(port):
    """Procesul care asculta pe port, sau None."""
    try:
        if platform.system() == "Windows":
            r = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, timeout=10,
                               creationflags=0x08000000)
            for linie in r.stdout.decode("utf-8", "replace").splitlines():
                parti = linie.split()
                if len(parti) >= 5 and parti[1].endswith(":%d" % port) and parti[3].upper() == "LISTENING":
                    return int(parti[4])
        else:
            r = subprocess.run(["lsof", "-nP", "-iTCP:%d" % port, "-sTCP:LISTEN", "-t"],
                               capture_output=True, timeout=10)
            pid = r.stdout.decode().split()
            return int(pid[0]) if pid else None
    except Exception:
        return None
    return None


def opreste_versiunea_veche(port):
    """Opreste serverul ramas de la o versiune mai veche. True daca portul s-a eliberat."""
    stie_sa_se_opreasca = True
    try:      # versiunile noi se opresc singure, curat
        urllib.request.urlopen(urllib.request.Request(
            "http://127.0.0.1:%d/api/oprire" % port, data=b"", method="POST"), timeout=3)
    except urllib.error.HTTPError:
        stie_sa_se_opreasca = False           # versiune veche, fara /api/oprire
    except Exception:
        pass
    for _ in range(20 if stie_sa_se_opreasca else 0):
        if not portul_e_ocupat(port):
            return True
        time.sleep(0.25)
    # versiunile vechi nu au /api/oprire: oprim procesul care tine portul
    pid = _pid_pe_port(port)
    if pid and pid != os.getpid():
        try:
            if platform.system() == "Windows":
                subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=10,
                               creationflags=0x08000000)
            else:
                os.kill(pid, signal.SIGTERM)
        except Exception:
            pass
        for _ in range(20):
            if not portul_e_ocupat(port):
                return True
            time.sleep(0.25)
    return not portul_e_ocupat(port)


def alege_portul():
    """(port, deja_pornita). Port None daca toate sunt ocupate de alte programe."""
    try:
        import cai
        versiune = cai.VERSIUNE
    except Exception:
        versiune = None
    for port in [PORT] + [p for p in PORTURI_REZERVA if p != PORT]:
        if not portul_e_ocupat(port):
            return port, False
        v = semnatura(port)
        if v is None:
            continue                          # alt program, incercam alt port
        if v == versiune:
            return port, True                 # aceeasi versiune: doar deschidem browserul
        # A ramas pornita o versiune mai veche (de dinainte de actualizare):
        # o oprim, altfel browserul s-ar deschide pe ea.
        print("Pe portul %d ruleaza versiunea %s; o opresc si pornesc %s." % (port, v, versiune))
        if opreste_versiunea_veche(port):
            return port, False
    return None, False


def arata_eroare(titlu, mesaj):
    """Fereastra de eroare. Fara ea, pornirea prin scurtatura ar esua in tacere."""
    try:
        import tkinter as tk
        from tkinter import messagebox
        radacina = tk.Tk()
        radacina.withdraw()
        messagebox.showerror(titlu, mesaj)
        radacina.destroy()
        return
    except Exception:
        pass
    print("%s\n\n%s" % (titlu, mesaj))
    try:
        input("Apasa Enter ca sa inchizi...")
    except Exception:
        pass


def deschide_browserul_cand_e_gata():
    for _ in range(60):
        if portul_e_ocupat():
            break
        time.sleep(0.25)
    webbrowser.open(ADRESA)


def main():
    global PORT, ADRESA
    port, deja_pornita = alege_portul()
    if port is None:
        arata_eroare("NAO Commander",
                     "Toate porturile incercate sunt ocupate de alte programe:\n   %s\n\n"
                     "Inchide programele care le folosesc si incearca din nou."
                     % ", ".join(str(p) for p in [PORT] + PORTURI_REZERVA))
        return 1
    if port != PORT:
        print("Portul %d e ocupat de alt program; folosesc %d." % (PORT, port))
    PORT, ADRESA = port, "http://127.0.0.1:%d" % port
    if deja_pornita:
        # Aplicatia ruleaza deja: aducem fereastra in fata, nu pornim din nou.
        webbrowser.open(ADRESA)
        return 0

    try:
        import flask  # noqa: F401
    except ImportError:
        arata_eroare(
            "NAO Commander",
            "Lipsesc pachetele necesare.\n\n"
            "Ruleaza din nou instalarea, sau, dintr-un terminal:\n\n"
            "    %s -m pip install -r requirements.txt" % sys.executable)
        return 1

    threading.Thread(target=deschide_browserul_cand_e_gata, daemon=True).start()

    try:
        import app
        # Pornita din scurtatura, aplicatia se inchide singura cand inchizi
        # ultima fila din browser, ca sa nu ramana pe fundal.
        app.porneste_oprirea_automata()
        app.app.run(host="0.0.0.0" if ACCES_RETEA else "127.0.0.1",
                    port=PORT, threaded=True, debug=False, use_reloader=False)
    except OSError as e:
        arata_eroare("NAO Commander",
                     "Nu am putut porni pe portul %d.\n\n%s\n\n"
                     "Cel mai probabil ruleaza deja alt program pe acest port." % (PORT, e))
        return 1
    except Exception as e:
        import traceback
        arata_eroare("NAO Commander",
                     "Aplicatia s-a oprit cu o eroare:\n\n%s\n\n%s"
                     % (e, traceback.format_exc()[-900:]))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
