"""Pasii de wizard pentru robot: fisierul Google (STT/TTS) si configurarea robotului.

Separat de wizard.py ca sa poata fi legat si in varianta de Windows cu doar
cateva linii. Functiile primesc instanta Wizard (self) si folosesc helperii
ei: titlu, paragraf, zona, btn_inainte, valideaza, rezultat.

Configurarea robotului ruleaza deploy_robot.py intr-un proces separat. Cheia,
fisierul JSON si parola ajung la el prin variabile de mediu, nu pe disc si nu
in linia de comanda.
"""

import importlib.util
import json
import os
import platform
import queue
import re
import subprocess
import sys
import threading
# tkinter e optional: Python-ul din Homebrew (macOS) vine fara el. Atunci
# installerul merge din terminal si foloseste doar google_text() si
# robot_text(); pasii grafici se apeleaza numai cand tkinter exista.
try:
    import tkinter as tk
    from tkinter import filedialog
except ImportError:
    tk = filedialog = None

AICI = os.path.dirname(os.path.abspath(__file__))

FUNDAL = "#0f1214"
CARD = "#1a1d21"
TEXT = "#f2f4f7"
SLAB = "#9aa4b0"
ACCENT = "#0ea5e9"
VERDE = "#10b981"
ROSU = "#ef4444"
GALBEN = "#f59e0b"


# ------------------------------------------------------------------
# logica fara interfata (folosita si de varianta din terminal)
# ------------------------------------------------------------------
def citeste_cheie_google(cale):
    """Verifica fisierul JSON. Returneaza (ok, mesaj)."""
    try:
        with open(cale, "r", encoding="utf-8") as f:
            d = json.load(f)
    except Exception as e:
        return False, "Nu pot citi fisierul ca JSON (%s)." % e
    if d.get("type") != "service_account":
        return False, ("Nu e o cheie de service account. Descarc-o din Google Cloud: "
                       "IAM -> Service accounts -> Manage keys -> Add key -> JSON.")
    if not d.get("private_key") or not d.get("client_email"):
        return False, "Fisierului ii lipseste private_key sau client_email."
    return True, "Cont: %s  |  proiect: %s" % (d.get("client_email"), d.get("project_id", "?"))


def python_pentru_deploy():
    """Python-ul care are paramiko: cel curent, altfel cel din mediul aplicatiei."""
    if importlib.util.find_spec("paramiko") is not None:
        return sys.executable
    try:
        import mediu
        if mediu.exista():
            return mediu.python_din_mediu()
    except Exception:
        pass
    return sys.executable


def comanda_deploy(ip, parola, cheie_gemini, cale_json, dosar_cod=None):
    """(argumente, mediu) pentru rularea deploy_robot.py.

    `dosar_cod` e copia instalata a programului. Rulam deploy-ul de acolo,
    ca sa gaseasca cheile salvate la instalare (sau mai demult, la o
    actualizare) in dosarul de date al utilizatorului.
    """
    dosar = dosar_cod if dosar_cod and os.path.exists(
        os.path.join(dosar_cod, "deploy_robot.py")) else AICI
    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if parola:
        env["NAO_ROBOT_PASSWORD"] = parola
    if cheie_gemini:
        env["NAO_GEMINI_KEY"] = cheie_gemini
    if cale_json:
        env["NAO_GOOGLE_JSON"] = os.path.abspath(cale_json)
    args = [python_pentru_deploy(), "-u", os.path.join(dosar, "deploy_robot.py"), ip]
    return args, env, dosar


IP_VALID = re.compile(r"^[A-Za-z0-9.\-:]+$")

MESAJ_COD = {
    0: (VERDE, "Robotul este configurat. Poti vorbi cu el din aplicatie."),
    3: (GALBEN, "Robotul merge, dar au ramas probleme (vezi ultimele linii de mai sus)."),
    4: (ROSU, "Serverul ruleaza, dar pachetele Google nu s-au instalat pe robot, deci nu "
              "aude si nu vorbeste. De obicei robotul nu are internet. Verifica si apasa din nou."),
    2: (ROSU, "Pe robot lipseste Python 3. Instaleaza 'Python 3 for NAO' din pagina "
              "robotului (Store -> +), apoi apasa din nou."),
}


# ------------------------------------------------------------------
# pasul: fisierul Google
# ------------------------------------------------------------------
def p_google(w):
    w.subtitlu.config(text="Vocea robotului")
    w.titlu("Cheia Google (ascultare si vorbire)",
            "Fisierul .json de service account din Google Cloud, din proiectul in care "
            "sunt activate Speech-to-Text si Text-to-Speech. Fara el robotul nu aude "
            "si nu vorbeste.")
    w.rezultat.setdefault("google_json", "")

    rand = tk.Frame(w.zona, bg=FUNDAL)
    rand.pack(fill="x")
    camp = tk.Entry(rand, font=("Segoe UI", 10), bg=CARD, fg=TEXT, relief="flat",
                    insertbackground=TEXT, bd=0)
    camp.pack(side="left", fill="x", expand=True, ipady=8)
    camp.insert(0, w.rezultat["google_json"])
    stare = tk.Label(w.zona, text="", bg=FUNDAL, fg=SLAB, font=("Segoe UI", 9),
                     wraplength=560, justify="left")

    def arata_stare():
        cale = camp.get().strip()
        if not cale:
            stare.config(text="", fg=SLAB)
            return
        ok, mesaj = citeste_cheie_google(cale)
        stare.config(text=mesaj, fg=VERDE if ok else ROSU)

    def alege():
        cale = filedialog.askopenfilename(title="Alege cheia Google (.json)",
                                          filetypes=[("Cheie JSON", "*.json"), ("Toate", "*.*")])
        if cale:
            camp.delete(0, "end")
            camp.insert(0, cale)
            arata_stare()

    tk.Button(rand, text="Alege...", command=alege, bg=CARD, fg=TEXT, relief="flat", bd=0,
              font=("Segoe UI", 9), padx=14, cursor="hand2").pack(side="left", padx=(8, 0))
    stare.pack(anchor="w", pady=(10, 0))
    camp.bind("<FocusOut>", lambda e: arata_stare())
    camp.bind("<Return>", lambda e: arata_stare())
    w.paragraf("")
    w.paragraf("Fisierul ramane doar pe acest calculator si pe roboti. Nu il trimite "
               "nimanui si nu il pune pe git.", SLAB)
    arata_stare()
    avertizat = {"da": False}

    def valideaza():
        cale = camp.get().strip()
        if not cale:
            if not avertizat["da"]:
                avertizat["da"] = True
                stare.config(text="Nu ai ales fisierul. Apasa Continua inca o data ca sa "
                                  "sari peste (robotul nu va auzi si nu va vorbi).", fg=GALBEN)
                return False
            w.rezultat["google_json"] = ""
            return True
        ok, mesaj = citeste_cheie_google(cale)
        if not ok:
            stare.config(text=mesaj, fg=ROSU)
            return False
        w.rezultat["google_json"] = os.path.abspath(cale)
        return True
    w.valideaza = valideaza


# ------------------------------------------------------------------
# pasul: robotul
# ------------------------------------------------------------------
def p_robot(w):
    w.subtitlu.config(text="Robotul")
    if w.rezultat.get("actualizare"):
        w.titlu("Actualizeaza si robotul",
                "Versiunea noua aduce si un server nou pentru robot. Scrie IP-ul si "
                "apasa Configureaza; cheile salvate se folosesc singure. Daca robotul "
                "nu e pornit acum, sari peste si foloseste mai tarziu 'Trimite pe robot'.")
    else:
        w.titlu("Configureaza robotul",
                "Inainte: instaleaza 'Python 3 for NAO' din pagina robotului (deschide IP-ul "
                "robotului in browser -> Store -> +). Restul se face de aici: pachetele "
                "Python, serverul, cheile, fisierele audio si pornirea automata. Dureaza "
                "3-5 minute.")
    w.btn_inapoi.pack_forget()      # instalarea pe calculator e deja facuta

    grila = tk.Frame(w.zona, bg=FUNDAL)
    grila.pack(fill="x")
    tk.Label(grila, text="IP robot (apasa butonul de pe piept)", bg=FUNDAL, fg=SLAB,
             font=("Segoe UI", 9)).grid(row=0, column=0, sticky="w")
    tk.Label(grila, text="Parola robot", bg=FUNDAL, fg=SLAB,
             font=("Segoe UI", 9)).grid(row=0, column=1, sticky="w", padx=(12, 0))
    camp_ip = tk.Entry(grila, font=("Consolas", 11), bg=CARD, fg=TEXT, relief="flat",
                       insertbackground=TEXT, bd=0, width=22)
    camp_ip.grid(row=1, column=0, sticky="we", ipady=7, pady=(4, 0))
    camp_parola = tk.Entry(grila, show="•", font=("Consolas", 11), bg=CARD, fg=TEXT,
                           relief="flat", insertbackground=TEXT, bd=0, width=16)
    camp_parola.grid(row=1, column=1, sticky="we", ipady=7, pady=(4, 0), padx=(12, 0))
    camp_parola.insert(0, "nao")
    buton = tk.Button(grila, text="Configureaza", bg=ACCENT, fg="white", relief="flat",
                      bd=0, font=("Segoe UI", 10, "bold"), padx=16, cursor="hand2",
                      activebackground="#0284c7", activeforeground="white")
    buton.grid(row=1, column=2, sticky="ns", pady=(4, 0), padx=(12, 0))
    grila.columnconfigure(0, weight=1)

    jurnal = tk.Text(w.zona, height=11, bg=CARD, fg=SLAB, relief="flat",
                     font=("Consolas", 9), wrap="word", bd=0, padx=10, pady=8)
    jurnal.pack(fill="both", expand=True, pady=(12, 0))
    jurnal.config(state="disabled")
    stare = tk.Label(w.zona, text="", bg=FUNDAL, fg=SLAB, font=("Segoe UI", 9),
                     wraplength=600, justify="left")
    stare.pack(anchor="w", pady=(6, 0))

    coada = queue.Queue()
    lucru = {"ruleaza": False}
    w.btn_inainte.config(text="Sari peste")

    def scrie(text):
        jurnal.config(state="normal")
        jurnal.insert("end", text)
        jurnal.see("end")
        jurnal.config(state="disabled")

    def citeste_proces(args, env, dosar):
        try:
            extra = {}
            if platform.system() == "Windows":
                extra["creationflags"] = 0x08000000      # CREATE_NO_WINDOW
            p = subprocess.Popen(args, env=env, cwd=dosar, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **extra)
            for linie in iter(p.stdout.readline, b""):
                coada.put(("linie", linie.decode("utf-8", "replace")))
            coada.put(("gata", p.wait()))
        except Exception as e:
            coada.put(("linie", "Nu am putut porni deploy_robot.py: %s\n" % e))
            coada.put(("gata", 1))

    def verifica():
        try:
            while True:
                fel, val = coada.get_nowait()
                if fel == "linie":
                    scrie(val)
                else:
                    lucru["ruleaza"] = False
                    culoare, mesaj = MESAJ_COD.get(val, (ROSU, "Configurarea a esuat "
                                                     "(vezi mesajele de mai sus). Corecteaza si "
                                                     "apasa din nou."))
                    stare.config(text=mesaj, fg=culoare)
                    buton.config(state="normal", text="Din nou")
                    w.btn_inainte.config(state="normal",
                                         text="Continua" if val in (0, 3) else "Sari peste")
                    if val in (0, 3):
                        w.rezultat["robot_ip"] = camp_ip.get().strip()
                    return
        except queue.Empty:
            pass
        w.after(100, verifica)

    def porneste():
        ip = camp_ip.get().strip()
        if not ip or not IP_VALID.match(ip):
            stare.config(text="Scrie IP-ul robotului, de exemplu 192.168.1.180.", fg=ROSU)
            return
        jurnal.config(state="normal")
        jurnal.delete("1.0", "end")
        jurnal.config(state="disabled")
        stare.config(text="Lucrez pe robot... nu inchide fereastra.", fg=SLAB)
        buton.config(state="disabled")
        w.btn_inainte.config(state="disabled")
        lucru["ruleaza"] = True
        args, env, dosar = comanda_deploy(ip, camp_parola.get(), w.rezultat.get("cheie", ""),
                                          w.rezultat.get("google_json", ""),
                                          w.rezultat.get("dosar_cod"))
        threading.Thread(target=citeste_proces, args=(args, env, dosar), daemon=True).start()
        w.after(100, verifica)

    buton.config(command=porneste)
    camp_ip.focus_set()

    def valideaza():
        return not lucru["ruleaza"]
    w.valideaza = valideaza


# ------------------------------------------------------------------
# varianta din terminal
# ------------------------------------------------------------------
def curata_cale(text):
    """Calea scrisa sau trasa in terminal. macOS o da cu spatii escapate
    ("My\\ Key.json") si un spatiu la final; Windows o da intre ghilimele."""
    cale = text.strip()
    if len(cale) >= 2 and cale[0] == cale[-1] and cale[0] in "'\"":
        cale = cale[1:-1]
    elif os.sep == "/":
        cale = re.sub(r"\\(.)", r"\1", cale)
    return os.path.expanduser(cale)


def google_text():
    """Cere calea fisierului JSON. Returneaza calea absoluta sau ''."""
    print("        (poti trage fisierul in aceasta fereastra)")
    while True:
        cale = curata_cale(input("        Calea catre fisierul .json (Enter ca sa sari): "))
        if not cale:
            return ""
        ok, mesaj = citeste_cheie_google(cale)
        print("        " + mesaj)
        if ok:
            return os.path.abspath(cale)


def robot_text(cheie_gemini, cale_json, dosar_cod=None):
    """Configureaza robotul din terminal. Returneaza codul de iesire al deploy-ului."""
    print("        Inainte: instaleaza 'Python 3 for NAO' din pagina robotului (Store -> +).")
    ip = input("        IP-ul robotului (Enter ca sa sari): ").strip()
    if not ip:
        return None
    import getpass
    parola = getpass.getpass("        Parola robotului [nao]: ") or "nao"
    args, env, dosar = comanda_deploy(ip, parola, cheie_gemini, cale_json, dosar_cod)
    return subprocess.call(args, env=env, cwd=dosar, stdin=subprocess.DEVNULL)
