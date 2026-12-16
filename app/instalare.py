"""Instalare NAO Commander. Ruleaza la fel pe Windows, macOS si Linux.

Deschide wizardul grafic. Daca tkinter lipseste (se intampla la unele
instalari Homebrew pe macOS), trece automat pe varianta din terminal, cu
aceiasi pasi si aceeasi logica.

Ce face instalarea:
  1. verifica Python
  2. instaleaza pachetele din requirements.txt
  3. cere cheia Gemini si o valideaza cu o cerere reala
     (se poate sari; cheia se adauga apoi din Setari -> Chei si acces)
  4. cere fisierul .json Google (STT/TTS) al utilizatorului
  5. optional, pune o parola pentru modul dezvoltator
     (se poate schimba oricand din Setari)
  6. copiaza programul la destinatie
  7. creeaza scurtaturi (desktop si meniu, sau Applications pe macOS)
  8. configureaza robotul: pachete Python, server, chei, audio, pornire la boot
"""

import json
import os
import platform
import shutil
import subprocess
import sys
import time

AICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AICI)
CERINTE = os.path.join(AICI, "requirements.txt")
MINIM = (3, 8)
NUME = "NAO Commander"

# Versiunea care se instaleaza acum. Vine din cai.py, ca sa fie una singura.
import cai  # noqa: E402  (dupa sys.path, altfel nu se gaseste)

VERSIUNE = cai.VERSIUNE

# Ce se copiaza la instalare. Fisierele de date NU: ele se creeaza in dosarul
# utilizatorului la prima pornire.
FISIERE = ["app.py", "cai.py", "admin_acces.py", "nao_bridge.py", "nao_simulator.py",
           "gemini_client.py", "deploy_robot.py", "porneste.py", "scurtaturi.py",
           "instalare.py", "wizard.py", "setari.py", "rute_setari.py", "robot_pasi.py",
           "sesiuni.py", "analiza.py", "sync_detect.py", "conversie.py", "ochi.py",
           "contact.py", "config_cv.py", "reproceseaza.py", "calibrare.py", "ecran_elev.py", "voce.py",
           "requirements.txt", "behavior_timings.json",
           "config.example.json", "README.md", "DURATE_SIMULATOR.md"]
DOSARE = ["robot", "static", "templates", "modele"]


# ==================================================================
# gasirea unei instalari existente
#
# Fara asta, rularea installerului peste o instalare existenta o lua de la
# capat: cerea din nou cheia si parola, propunea Program Files chiar daca
# programul era in alta parte, si — cel mai rau — daca sareai peste pasul cu
# modul dezvoltator, stergea parola pusa la instalarea anterioara.
# ==================================================================
def _e_instalare_valida(dosar):
    """True daca dosarul chiar contine programul, nu doar un nume potrivit."""
    if not dosar or not os.path.isdir(dosar):
        return False
    return os.path.exists(os.path.join(dosar, "app.py")) and \
        os.path.exists(os.path.join(dosar, "porneste.py"))


def _dosar_din_scurtatura():
    """Citeste unde duce scurtatura de pe Desktop sau din meniul Start.

    Folosim acelasi mecanism cu care a fost creata (WScript.Shell), ca sa nu
    trebuiasca sa desfacem de mana formatul .lnk.
    """
    if platform.system() != "Windows":
        return ""

    candidate = [
        os.path.join(os.path.expanduser("~"), "Desktop", NUME + ".lnk"),
        os.path.join(os.environ.get("USERPROFILE", ""), "OneDrive", "Desktop",
                     NUME + ".lnk"),
        os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows",
                     "Start Menu", "Programs", NUME + ".lnk"),
    ]
    for lnk in candidate:
        if not os.path.exists(lnk):
            continue
        vbs = ('Set oWS = WScript.CreateObject("WScript.Shell")\n'
               'Set oLink = oWS.CreateShortcut("%s")\n'
               'WScript.Echo oLink.WorkingDirectory\n' % lnk.replace('"', '""'))
        import tempfile
        f = tempfile.NamedTemporaryFile("w", suffix=".vbs", delete=False,
                                        encoding="utf-8")
        f.write(vbs)
        f.close()
        try:
            r = subprocess.run(["cscript", "//nologo", f.name],
                               capture_output=True, timeout=20)
            cale = r.stdout.decode("utf-8", "replace").strip()
            if _e_instalare_valida(cale):
                return cale
        except Exception:
            pass
        finally:
            try:
                os.unlink(f.name)
            except Exception:
                pass
    return ""


def versiunea_din(dosar):
    """Ce versiune are programul din `dosar`.

    Se citeste din cai.py de acolo, nu importand modulul: importul ar aduce in
    memorie codul VECHI, peste cel nou, si de aici ar veni erori greu de gasit.
    """
    import re
    try:
        with open(os.path.join(dosar, "cai.py"), "r", encoding="utf-8") as f:
            m = re.search(r'^VERSIUNE\s*=\s*"([^"]+)"', f.read(), re.M)
        return m.group(1) if m else "necunoscuta"
    except Exception:
        return "necunoscuta"


def gaseste_instalarea():
    """Cauta o instalare existenta. Returneaza un dict sau None.

    Ordinea conteaza: intai unde spune configurarea ca a fost instalat
    (informatia cea mai sigura), apoi unde duce scurtatura, apoi locurile
    obisnuite. Asa o instalare mutata de utilizator e gasita oricum.
    """
    candidate = []

    try:
        import cai
        import json as _json
        with open(cai.fisier("config.json"), "r", encoding="utf-8") as f:
            candidate.append((_json.load(f).get("_instalare") or {}).get("dosar", ""))
    except Exception:
        pass

    candidate.append(_dosar_din_scurtatura())

    sistem = platform.system()
    if sistem == "Darwin":
        for baza in ("/Applications", os.path.join(os.path.expanduser("~"), "Applications")):
            candidate.append(os.path.join(baza, NUME + ".app", "Contents", "Resources", "app"))
    else:
        candidate.append(wizard_dosar_implicit())
        if sistem == "Windows":
            for cheie in ("ProgramFiles(x86)", "LOCALAPPDATA"):
                baza = os.environ.get(cheie)
                if baza:
                    candidate.append(os.path.join(baza, NUME))

    for dosar in candidate:
        if not _e_instalare_valida(dosar):
            continue
        # Pe macOS destinatia aratata utilizatorului e pachetul .app, nu
        # dosarul cu cod din interiorul lui.
        afisat = dosar
        marcaj = os.path.join("Contents", "Resources", "app")
        if dosar.endswith(marcaj):
            afisat = dosar[:-(len(marcaj) + 1)]
        return {
            "dosar_cod": dosar,
            "destinatie": afisat,
            "versiune": versiunea_din(dosar),
            "versiune_noua": VERSIUNE,
            "la_zi": versiunea_din(dosar) == VERSIUNE,
        }
    return None


# ==================================================================
# parti folosite si de wizard, si de varianta din terminal
# ==================================================================
def verifica_python():
    v = sys.version_info
    if v < MINIM:
        return False, ("Ai Python %d.%d, dar este nevoie de %d.%d sau mai nou."
                       % (v.major, v.minor, MINIM[0], MINIM[1]))
    return True, "Python %d.%d.%d pe %s" % (v.major, v.minor, v.micro, platform.system())


def instaleaza_pachete():
    if not os.path.exists(CERINTE):
        return False, "Nu gasesc requirements.txt langa acest script."
    baza = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
            "-r", CERINTE]
    r = subprocess.run(baza, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    iesire = r.stdout.decode("utf-8", "replace")
    if r.returncode != 0 and "externally-managed-environment" in iesire:
        # Python-ul din Homebrew (macOS) refuza pip fara acest steag (PEP 668).
        # Aplicatia porneste exact cu acest Python, deci pachetele trebuie
        # sa ajunga in el.
        r = subprocess.run(baza + ["--break-system-packages"],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        iesire = r.stdout.decode("utf-8", "replace")
    if r.returncode == 0:
        iesire += "\n" + instaleaza_analiza_video(baza[:5] + (["--break-system-packages"]
                                                               if "--break-system-packages" in r.args else []))
    return r.returncode == 0, iesire


# Pentru contactul vizual: OpenCV 4 (analiza) si ffmpeg (sunetul din video-urile
# filmate de robot). Optionale: daca nu se instaleaza acum, se pot instala din
# fila Sesiuni; aplicatia porneste oricum.
PACHETE_ANALIZA = ["opencv-python-headless>=4.8,<5", "imageio-ffmpeg", "segno"]


def instaleaza_analiza_video(baza):
    r = subprocess.run(baza + PACHETE_ANALIZA, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if r.returncode == 0:
        return "Analiza video: OpenCV si ffmpeg instalate."
    return ("Analiza video nu s-a instalat acum (se poate instala din fila Sesiuni): "
            + r.stdout.decode("utf-8", "replace").strip().split("\n")[-1][:200])


def copiaza_fisier(sursa, tinta):
    """Ca shutil.copy2, dar un fisier doar-citire (lasat de o versiune veche) nu mai
    opreste actualizarea, iar copia ramane mereu modificabila de tine."""
    import stat
    if os.path.exists(tinta) and not os.access(tinta, os.W_OK):
        try:
            os.chmod(tinta, os.stat(tinta).st_mode | stat.S_IWUSR)
        except OSError:
            pass                      # nu e al tau: eroarea de mai jos spune ce e de facut
    shutil.copy2(sursa, tinta)
    try:
        os.chmod(tinta, os.stat(tinta).st_mode | stat.S_IWUSR)
    except OSError:
        pass
    return tinta


def _fa_scriibil_si_reia(functie, cale, _info):
    import stat
    try:
        os.chmod(cale, os.stat(cale).st_mode | stat.S_IWUSR)
        os.chmod(os.path.dirname(cale), os.stat(os.path.dirname(cale)).st_mode | stat.S_IWUSR)
    except OSError:
        pass
    functie(cale)


def mesaj_fara_drepturi(destinatie, e):
    """Ce anume nu se poate scrie si ce e de facut, dupa motivul exact."""
    import errno
    fisier = getattr(e, "filename", None) or destinatie
    sistem = platform.system()
    if sistem == "Windows":
        return ("Nu am drepturi de scriere in %s.\nPorneste instalarea ca administrator "
                "(click dreapta -> Ruleaza ca administrator)." % fisier)
    if sistem == "Darwin":
        proprietar = None
        try:
            import pwd
            uid = os.stat(fisier).st_uid
            if uid != os.getuid():
                proprietar = pwd.getpwuid(uid).pw_name
        except Exception:
            pass
        pachet = destinatie if destinatie.endswith(".app") else fisier
        if proprietar:
            # fisiere ramase de la o instalare facuta cu sudo
            return ("Nu pot inlocui %s: fisierul apartine utilizatorului „%s”.\n"
                    "Ruleaza o data in Terminal, apoi porneste din nou instalarea:\n"
                    "    sudo chown -R \"$(whoami)\" \"%s\"" % (fisier, proprietar, pachet))
        if getattr(e, "errno", None) == errno.EPERM:
            # macOS (Ventura si mai nou) nu lasa Terminalul sa modifice alte aplicatii
            return ("macOS a blocat modificarea aplicatiei %s (protectia „Gestionarea aplicatiilor”).\n"
                    "  1. Inchide NAO Commander (fila din browser), daca e deschis.\n"
                    "  2. Setari sistem -> Confidentialitate si securitate -> Gestionarea aplicatiilor\n"
                    "     (App Management): porneste comutatorul pentru Terminal.\n"
                    "  3. Porneste din nou instalarea.\n"
                    "(Detaliu: %s)" % (pachet, e))
    return ("Nu am drepturi de scriere in %s.\nRuleaza instalarea cu sudo, sau alege "
            "un dosar din contul tau. (Detaliu: %s)" % (fisier, e))


def dosar_cod_din(destinatie):
    """Unde ajunge codul pentru o destinatie data (pe macOS, in pachetul .app)."""
    if platform.system() == "Darwin" and destinatie.endswith(".app"):
        return os.path.join(destinatie, "Contents", "Resources", "app")
    return destinatie


def valideaza_cheia(cheie):
    """Cerere reala la Gemini. Returneaza (True/False/None, mesaj).
    None inseamna ca nu am putut verifica, de exemplu fara internet."""
    import urllib.error
    import urllib.request
    corp = json.dumps({"contents": [{"role": "user", "parts": [{"text": "salut"}]}]}
                      ).encode("utf-8")
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           "gemini-2.5-flash:generateContent?key=" + cheie)
    req = urllib.request.Request(url, data=corp,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            resp.read()
        return True, "Cheia functioneaza."
    except urllib.error.HTTPError as e:
        if e.code in (400, 401, 403):
            return False, "Cheia a fost respinsa de Google (HTTP %d)." % e.code
        if e.code == 429:
            return True, "Cheia e valida, dar ai atins limita de cereri momentan."
        return False, "Raspuns neasteptat de la Google (HTTP %d)." % e.code
    except Exception as e:
        return None, "Nu am putut verifica online (%s). O salvez oricum." % e


def executa_instalarea(destinatie, cheie, parola_admin, scurtaturi=True,
                       raporteaza=None, actualizare=False, google_json=""):
    """Copiaza programul, scrie configurarea si face scurtaturile.

    `actualizare=True` inseamna ca peste dosarul acesta exista deja programul:
    se inlocuieste doar codul, iar cheia Gemini si parola modului dezvoltator
    raman exact cum erau. Fara steagul asta, o reinstalare in care sareai
    peste pasul cu modul dezvoltator stergea parola pusa data trecuta.

    Returneaza (reusit, mesaj_pentru_utilizator).
    """
    def spune(t):
        if raporteaza:
            raporteaza(t)

    sistem = platform.system()
    # Pe macOS destinatia e chiar pachetul .app; codul sta inauntrul lui.
    dosar_cod = dosar_cod_din(destinatie)

    # --- 1. copiaza fisierele ---
    spune("Actualizez fisierele..." if actualizare else "Copiez fisierele...")
    try:
        os.makedirs(dosar_cod, exist_ok=True)
        for nume in FISIERE:
            sursa = os.path.join(AICI, nume)
            if os.path.exists(sursa):
                copiaza_fisier(sursa, os.path.join(dosar_cod, nume))
        for dosar in DOSARE:
            s = os.path.join(AICI, dosar)
            if os.path.isdir(s):
                d = os.path.join(dosar_cod, dosar)
                if os.path.exists(d):
                    shutil.rmtree(d, onerror=_fa_scriibil_si_reia)
                shutil.copytree(s, d, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                                copy_function=copiaza_fisier)

        # Codul compilat al versiunii vechi nu mai are ce cauta acolo.
        vechi = os.path.join(dosar_cod, "__pycache__")
        if os.path.isdir(vechi):
            shutil.rmtree(vechi, ignore_errors=True)
    except PermissionError as e:
        return False, mesaj_fara_drepturi(destinatie, e)
    except Exception as e:
        return False, "Copierea a esuat: %s" % e

    # --- 2. scrie configurarea in dosarul de date al utilizatorului ---
    spune("Scriu configurarea...")
    try:
        import cai
        # Marcam instalarea. Fara marcaj, aplicatia ar crede ca e portabila
        # (installerul ruleaza ca administrator, deci Program Files pare
        # scriibil) si ar scrie datele acolo, unde utilizatorul obisnuit nu
        # are voie sa scrie cand foloseste programul.
        with open(os.path.join(dosar_cod, cai.MARCAJ_INSTALARE), "w",
                  encoding="utf-8") as f:
            f.write("Instalat de installerul NAO Commander.\n"
                    "Acest fisier spune aplicatiei sa pastreze datele in\n"
                    "dosarul utilizatorului, nu langa program.\n")

        cai.DOSAR_COD = dosar_cod
        cai._dosar_date = None
        dosar_date = cai.dosar_date()

        fisier_config = os.path.join(dosar_date, "config.json")
        cfg = {}
        if os.path.exists(fisier_config):
            try:
                with open(fisier_config, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
            except Exception:
                cfg = {}
        cfg.setdefault("google_credentials_file", "google_key.json")
        cfg.setdefault("robot_user", "nao")
        cfg.setdefault("robot_password", "")
        cheie_veche = cfg.get("gemini_api_key", "")
        cfg["gemini_api_key"] = cheie or cheie_veche

        if parola_admin:
            import admin_acces
            cfg["admin_password"] = admin_acces.creeaza_hash(parola_admin)
        elif not actualizare:
            # La o instalare noua, lipsa parolei e o alegere: utilizatorul a
            # vazut pasul si a lasat modul dezactivat. La actualizare nu i-a
            # fost cerut nimic, deci nu are cum sa fie o alegere.
            cfg.pop("admin_password", None)

        # Unde a fost instalat programul. De aici stie installerul, data
        # viitoare, ca exista deja o instalare si unde anume — chiar daca a
        # fost mutata sau scurtatura a fost stearsa.
        cfg["_instalare"] = {
            "dosar": dosar_cod,
            "versiune": VERSIUNE,
            "data": time.strftime("%Y-%m-%d %H:%M"),
        }

        # Fisierul Google ales in wizard ajunge langa config.json, unde il
        # cauta si Setarile, si "Trimite pe robot". La actualizare, fara un
        # fisier nou, cel existent ramane neatins.
        google_vechi = os.path.exists(os.path.join(
            dosar_date, cfg.get("google_credentials_file") or "google_key.json"))
        if google_json and os.path.exists(google_json):
            tinta_json = os.path.join(dosar_date, "google_key.json")
            if os.path.abspath(google_json) != os.path.abspath(tinta_json):
                shutil.copy2(google_json, tinta_json)
            cfg["google_credentials_file"] = "google_key.json"

        with open(fisier_config, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
    except Exception as e:
        return False, "Nu am putut scrie configurarea: %s" % e

    # --- 3. scurtaturi ---
    if actualizare:
        linii = ["OK  Aplicatia a fost actualizata la versiunea " + VERSIUNE + ".",
                 "OK  Programul se afla in:", "      " + destinatie,
                 "OK  Datele tale au ramas neatinse, in:", "      " + dosar_date]
        if cheie_veche:
            linii.append("OK  Cheia Gemini a fost pastrata.")
    else:
        linii = ["OK  Programul a fost instalat in:", "      " + destinatie,
                 "OK  Datele tale se pastreaza in:", "      " + dosar_date]
    if scurtaturi:
        spune("Creez scurtaturile...")
        try:
            import scurtaturi as sc
            if sistem == "Darwin":
                facute, ratate = sc.instaleaza_macos(dosar_cod)
            else:
                facute, ratate = sc.instaleaza_windows(dosar_cod)
            for eticheta, _ in facute:
                linii.append("OK  Scurtatura creata: " + eticheta)
            for r in ratate:
                linii.append("ATENTIE  Nu am putut crea scurtatura: " + str(r))
        except Exception as e:
            linii.append("ATENTIE  Scurtaturile au esuat: %s" % e)

    if google_json:
        linii.append("OK  Cheia Google a fost salvata.")
    elif not google_vechi:
        linii.append("ATENTIE  Nu ai ales fisierul Google .json. Robotul nu va auzi si")
        linii.append("         nu va vorbi pana nu il adaugi: Setari -> Chei si acces.")
    if not cheie and not cheie_veche:
        linii.append("ATENTIE  Nu ai pus cheia Gemini. Robotul nu va putea raspunde")
        linii.append("         in conversatie pana nu o adaugi.")
        linii.append("         O adaugi din aplicatie: Setari -> Chei si acces.")
    if parola_admin:
        linii.append("OK  Modul dezvoltator este activ, protejat cu parola.")
    if actualizare:
        linii.append("")
        linii.append("Daca aplicatia era deschisa, inchide-o si porneste-o din nou,")
        linii.append("ca sa se incarce versiunea noua.")

    return True, "\n".join(linii)


# ==================================================================
# varianta din terminal, cand tkinter lipseste
# ==================================================================
CULOARE = sys.stdout.isatty() and os.environ.get("TERM") != "dumb"


def c(text, cod):
    return "\033[%sm%s\033[0m" % (cod, text) if CULOARE else text


def actualizare_text(gasita):
    """Actualizarea din terminal: doar pachetele si fisierele, nimic de completat."""
    print()
    print(c("=" * 60, "36"))
    print(c("  %s - actualizare" % NUME, "1;36"))
    print(c("=" * 60, "36"))
    print()
    print("  Am gasit aplicatia instalata in:")
    print("      " + gasita["destinatie"])
    print("  Versiunea instalata: %s   ->   se instaleaza: %s"
          % (gasita["versiune"], gasita["versiune_noua"]))
    print()
    print("  Se inlocuieste doar programul. Cheia Gemini, parola modului")
    print("  dezvoltator, setarile si fisele de evaluare raman neatinse.")
    print()
    raspuns = input("  Continui? [Da/nu/alt-loc]: ").strip().lower()
    if raspuns in ("a", "alt", "alt-loc", "altloc"):
        return instalare_text(sari_peste_cautare=True)
    if raspuns in ("n", "nu", "no"):
        print("  Anulat.")
        return 0

    print()
    print("  [1/3] " + verifica_python()[1])
    print("  [2/3] Actualizez pachetele...")
    ok, iesire = instaleaza_pachete()
    if not ok:
        print(c("        Instalarea pachetelor a esuat:", "31"))
        for l in iesire.strip().split("\n")[-10:]:
            print("        " + l)
        return 1
    print("        gata")

    print("  [3/3] Copiez fisierele...")
    ok, mesaj = executa_instalarea(gasita["destinatie"], "", "", True,
                                   raporteaza=lambda t: print("    " + t),
                                   actualizare=True)
    print()
    for linie in mesaj.split("\n"):
        print("  " + linie)
    print()
    if not ok:
        return 1
    print("  Robotul (optional): versiunea noua aduce si un server nou pentru robot.")
    _robot_din_terminal("", "", gasita["dosar_cod"])
    return 0


def instalare_text(sari_peste_cautare=False):
    if not sari_peste_cautare:
        gasita = gaseste_instalarea()
        if gasita:
            return actualizare_text(gasita)

    print()
    print(c("=" * 60, "36"))
    print(c("  %s - instalare" % NUME, "1;36"))
    print(c("=" * 60, "36"))
    print()
    print("  (interfata grafica nu e disponibila, folosim terminalul)")
    print()

    ok, mesaj = verifica_python()
    print("  [1/7] " + mesaj)
    if not ok:
        print("        Descarca de pe https://www.python.org/downloads/")
        return 1

    print("  [2/7] Instalez pachetele...")
    ok, iesire = instaleaza_pachete()
    if not ok:
        print(c("        Instalarea pachetelor a esuat:", "31"))
        for l in iesire.strip().split("\n")[-10:]:
            print("        " + l)
        return 1
    print("        gata")

    print("  [3/7] Cheia Gemini (o iei de pe aistudio.google.com/apikey)")
    print("        Poti sari acum si sa o pui mai tarziu din aplicatie,")
    print("        la Setari -> Chei si acces.")
    cheie = input("        Lipeste cheia, sau Enter ca sa sari: ").strip()
    if cheie:
        stare, mesaj = valideaza_cheia(cheie)
        print("        " + mesaj)

    import robot_pasi
    print("  [4/7] Cheia Google (.json de service account, pentru ascultare si vorbire)")
    google_json = robot_pasi.google_text()

    print("  [5/7] Mod dezvoltator (robot simulat, randare 3D)")
    raspuns = input("        Il activezi? [da/Nu]: ").strip().lower()
    parola = ""
    if raspuns in ("d", "da", "y", "yes"):
        import getpass
        while True:
            parola = getpass.getpass("        Parola (minim 6 caractere): ")
            if len(parola) < 6:
                print("        prea scurta")
                continue
            if parola != getpass.getpass("        Repeta parola: "):
                print("        nu sunt la fel")
                continue
            break

    implicit = wizard_dosar_implicit()
    print("  [6/7] Locul instalarii")
    dest = input("        [%s]: " % implicit).strip() or implicit

    print()
    print("  Instalez...")
    ok, mesaj = executa_instalarea(dest, cheie, parola, True,
                                   raporteaza=lambda t: print("    " + t),
                                   google_json=google_json)
    print()
    for linie in mesaj.split("\n"):
        print("  " + linie)
    print()
    if not ok:
        return 1
    print("  [7/7] Configurez robotul")
    _robot_din_terminal(cheie, google_json, dosar_cod_din(dest))
    return 0


def _robot_din_terminal(cheie, google_json, dosar_cod):
    import robot_pasi
    cod = robot_pasi.robot_text(cheie, google_json, dosar_cod)
    if cod is None:
        print("        Sarit. Il configurezi oricand cu 'Trimite pe robot'.")
    elif cod == 0:
        print(c("        Robotul este configurat.", "32"))
    else:
        print(c("        Configurarea robotului nu s-a terminat curat (cod %d)." % cod, "33"))
    print()


def wizard_dosar_implicit():
    s = platform.system()
    if s == "Windows":
        return os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), NUME)
    if s == "Darwin":
        return "/Applications/%s.app" % NUME
    return os.path.join(os.path.expanduser("~"), ".local", "share", "nao-commander")


def main():
    ok, mesaj = verifica_python()
    if not ok:
        print(mesaj)
        print("Descarca Python 3 de pe https://www.python.org/downloads/")
        try:
            input("Apasa Enter ca sa inchizi...")
        except Exception:
            pass
        return 1
    try:
        import tkinter  # noqa: F401
    except ImportError:
        print()
        print(sfat_tkinter())
        print()
        return instalare_text()
    try:
        import wizard
        wizard.porneste()
        return 0
    except Exception as e:
        print("Wizardul grafic nu a pornit (%s). Continui in terminal." % e)
        return instalare_text()


def sfat_tkinter():
    """Ce face utilizatorul daca vrea wizardul grafic si tkinter lipseste."""
    if platform.system() == "Darwin":
        v = sys.version_info
        return ("Wizardul grafic are nevoie de tkinter, care lipseste din acest Python.\n"
                "Instalarea merge si asa, din terminal. Daca vrei fereastra grafica:\n"
                "   brew install python-tk@%d.%d\n"
                "sau instaleaza Python de pe python.org, care il include deja." % (v.major, v.minor))
    if platform.system() == "Linux":
        return ("Wizardul grafic are nevoie de tkinter:  sudo apt install python3-tk\n"
                "Instalarea merge si asa, din terminal.")
    return "Wizardul grafic nu e disponibil. Instalarea merge din terminal."


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nInstalare intrerupta.")
        sys.exit(1)
