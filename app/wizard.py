"""Wizard grafic de instalare pentru NAO Commander.

Toate valorile cerute aici (cheia Gemini, parola modului dezvoltator) se pot
schimba ulterior din aplicatie, la Setari. Wizardul e o scurtatura pentru
prima pornire, nu singura ocazie de a le completa.

Foloseste tkinter, care vine cu Python, deci nu adauga nicio dependinta.
Daca tkinter lipseste (se intampla la unele instalari Homebrew pe macOS),
instalare.py trece automat pe varianta din terminal.

Daca gaseste aplicatia deja instalata, wizardul devine unul de
actualizare: inlocuieste doar programul si nu mai cere nimic din ce a fost
completat data trecuta.

Pasi, instalare noua : bun venit -> pachete -> cheia API -> cheia Google
                       -> mod dezvoltator -> instalare -> robot -> gata
Pasi, actualizare    : actualizare -> pachete -> aplicare -> robot -> gata

Cheia Gemini si fisierul Google sunt ale fiecarui utilizator: le introduce el
aici (sau mai tarziu din Setari). Pachetul de instalare nu contine nicio cheie.
"""

import os
import platform
import queue
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, ttk

AICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AICI)

import robot_pasi  # noqa: E402

NUME = "NAO Commander"
FUNDAL = "#0f1214"
CARD = "#1a1d21"
TEXT = "#f2f4f7"
SLAB = "#9aa4b0"
ACCENT = "#0ea5e9"
VERDE = "#10b981"
ROSU = "#ef4444"
GALBEN = "#f59e0b"


def dosar_implicit():
    s = platform.system()
    if s == "Windows":
        baza = os.environ.get("ProgramFiles", r"C:\Program Files")
        return os.path.join(baza, NUME)
    if s == "Darwin":
        return "/Applications/%s.app" % NUME
    return os.path.join(os.path.expanduser("~"), ".local", "share", "nao-commander")


class Wizard(tk.Tk):
    def __init__(self):
        super().__init__()

        # Cautam intai o instalare existenta. Daca gasim una, wizardul devine
        # unul de actualizare: trei pasi in loc de sase, si nu mai cere nimic
        # din ce a fost deja completat.
        import instalare
        self.gasita = instalare.gaseste_instalarea()

        self.title(("Actualizare " if self.gasita else "Instalare ") + NUME)
        self.configure(bg=FUNDAL)
        self.resizable(False, False)
        lat, inalt = 680, 600
        x = (self.winfo_screenwidth() - lat) // 2
        y = max(0, (self.winfo_screenheight() - inalt) // 3)
        self.geometry("%dx%d+%d+%d" % (lat, inalt, x, y))

        self.rezultat = {"cheie": "", "parola_admin": "", "destinatie": dosar_implicit(),
                         "scurtaturi": True, "instalat": False, "actualizare": False}
        self.pas = 0
        self.coada = queue.Queue()

        self._antet()
        # Subsolul se aseaza INAINTE de zona de continut. In tkinter, un widget
        # cu expand=True asezat primul inghite tot spatiul ramas, iar bara de
        # jos, cu butonul "Continua", ajungea in afara ferestrei pe paginile
        # cu mai mult text.
        self._subsol()
        self.zona = tk.Frame(self, bg=FUNDAL)
        self.zona.pack(fill="both", expand=True, padx=28, pady=(6, 0))
        if self.gasita:
            self.trece_pe_actualizare()
        else:
            self.pasi = self._pasi_instalare_noua()
        self.arata()

    def _pasi_instalare_noua(self):
        return [self.p_bun_venit, self.p_pachete, self.p_cheie,
                lambda: robot_pasi.p_google(self),
                self.p_dezvoltator, self.p_instalare,
                lambda: robot_pasi.p_robot(self), self.p_gata]

    def trece_pe_actualizare(self):
        self.rezultat["actualizare"] = True
        self.rezultat["destinatie"] = self.gasita["destinatie"]
        self.rezultat["dosar_cod"] = self.gasita["dosar_cod"]
        self.pasi = [self.p_actualizare, self.p_pachete, self.p_aplica,
                     lambda: robot_pasi.p_robot(self), self.p_gata]

    def trece_pe_instalare_noua(self):
        """Butonul „Instaleaza in alt loc" din pasul de actualizare."""
        self.gasita = None
        self.rezultat["actualizare"] = False
        self.rezultat["destinatie"] = dosar_implicit()
        self.title("Instalare " + NUME)
        self.rezultat.pop("dosar_cod", None)
        self.pasi = self._pasi_instalare_noua()
        self.pas = 0
        self.valideaza = lambda: True
        self.arata()

    # ---------- schelet ----------
    def _antet(self):
        c = tk.Frame(self, bg=CARD, height=76)
        c.pack(fill="x"); c.pack_propagate(False)
        tk.Label(c, text=NUME, bg=CARD, fg=TEXT,
                 font=("Segoe UI", 17, "bold")).pack(anchor="w", padx=28, pady=(16, 0))
        self.subtitlu = tk.Label(c, text="", bg=CARD, fg=SLAB, font=("Segoe UI", 10))
        self.subtitlu.pack(anchor="w", padx=28)

    def _subsol(self):
        s = tk.Frame(self, bg=FUNDAL)
        s.pack(fill="x", side="bottom", padx=28, pady=18)
        self.eticheta_pas = tk.Label(s, text="", bg=FUNDAL, fg=SLAB, font=("Segoe UI", 9))
        self.eticheta_pas.pack(side="left")
        self.btn_inainte = tk.Button(s, text="Continua", command=self.inainte,
                                     bg=ACCENT, fg="white", relief="flat", bd=0,
                                     font=("Segoe UI", 10, "bold"), padx=26, pady=8,
                                     activebackground="#0284c7", activeforeground="white",
                                     cursor="hand2")
        self.btn_inainte.pack(side="right")
        self.btn_inapoi = tk.Button(s, text="Inapoi", command=self.inapoi,
                                    bg=FUNDAL, fg=SLAB, relief="flat", bd=0,
                                    font=("Segoe UI", 10), padx=16, pady=8,
                                    activebackground=FUNDAL, activeforeground=TEXT,
                                    cursor="hand2")
        self.btn_inapoi.pack(side="right", padx=(0, 8))

    def curata(self):
        for w in self.zona.winfo_children():
            w.destroy()

    def titlu(self, text, sub=""):
        tk.Label(self.zona, text=text, bg=FUNDAL, fg=TEXT,
                 font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(14, 2))
        if sub:
            tk.Label(self.zona, text=sub, bg=FUNDAL, fg=SLAB, font=("Segoe UI", 10),
                     justify="left", wraplength=560).pack(anchor="w", pady=(0, 12))

    def paragraf(self, text, culoare=None, jos=8):
        tk.Label(self.zona, text=text, bg=FUNDAL, fg=culoare or SLAB,
                 font=("Segoe UI", 10), justify="left",
                 wraplength=560).pack(anchor="w", pady=(0, jos))

    def arata(self):
        self.curata()
        self.eticheta_pas.config(text="Pasul %d din %d" % (self.pas + 1, len(self.pasi)))
        self.btn_inapoi.pack_forget() if self.pas == 0 else self.btn_inapoi.pack(
            side="right", padx=(0, 8))
        self.pasi[self.pas]()

    def inainte(self):
        if hasattr(self, "valideaza") and not self.valideaza():
            return
        if self.pas < len(self.pasi) - 1:
            self.pas += 1
            self.valideaza = lambda: True
            self.arata()
        else:
            self.destroy()

    def inapoi(self):
        if self.pas > 0:
            self.pas -= 1
            self.valideaza = lambda: True
            self.arata()

    # ---------- pasii de actualizare ----------
    def p_actualizare(self):
        self.subtitlu.config(text="Aplicatia e deja instalata")
        la_zi = self.gasita["la_zi"]
        self.titlu("Actualizare" if not la_zi else "Reinstalare",
                   "Am gasit aplicatia instalata pe calculatorul acesta. "
                   "Inlocuiesc doar programul, nu si datele tale.")

        cadru = tk.Frame(self.zona, bg=CARD)
        cadru.pack(fill="x", pady=(0, 14))
        tk.Label(cadru, text="   " + self.gasita["destinatie"], bg=CARD, fg=TEXT,
                 font=("Consolas", 9), anchor="w", justify="left",
                 wraplength=560).pack(anchor="w", padx=8, pady=(10, 4))
        sageata = "%s   →   %s" % (self.gasita["versiune"],
                                        self.gasita["versiune_noua"])
        tk.Label(cadru, text="   versiune:  " + sageata, bg=CARD,
                 fg=VERDE if not la_zi else SLAB,
                 font=("Segoe UI", 9)).pack(anchor="w", padx=8, pady=(0, 10))

        self.paragraf("Se pastreaza, exact cum sunt:", TEXT, jos=4)
        for text in ["cheia Gemini si credentialele Google",
                     "parola modului dezvoltator",
                     "toate setarile: tema, limba, porturi, comportamente",
                     "fisele de evaluare"]:
            tk.Label(self.zona, text="   •   " + text, bg=FUNDAL, fg=SLAB,
                     font=("Segoe UI", 10), justify="left").pack(anchor="w", pady=1)

        self.paragraf("")
        if la_zi:
            self.paragraf("Ai deja versiunea %s. Poti continua oricum, daca vrei "
                          "sa refaci fisierele." % self.gasita["versiune_noua"], GALBEN)

        tk.Button(self.zona, text="Instaleaza in alt loc, ca instalare noua",
                  command=self.trece_pe_instalare_noua,
                  bg=FUNDAL, fg=SLAB, relief="flat", bd=0, font=("Segoe UI", 9),
                  activebackground=FUNDAL, activeforeground=TEXT,
                  cursor="hand2").pack(anchor="w", pady=(6, 0))

        self.btn_inainte.config(text="Actualizeaza")

    def p_aplica(self):
        """Actualizarea propriu-zisa: nimic de completat, doar de confirmat."""
        self.subtitlu.config(text="Se inlocuiesc fisierele")
        self.titlu("Gata de actualizare")
        self.paragraf("Programul din dosarul de mai jos se inlocuieste cu versiunea "
                      "noua. Nu se atinge nimic din dosarul tau de date.", SLAB)
        tk.Label(self.zona, text=self.gasita["destinatie"], bg=CARD, fg=TEXT,
                 font=("Consolas", 9), anchor="w", justify="left",
                 wraplength=560).pack(fill="x", ipady=8, ipadx=8)

        self.paragraf("")
        self.vrea_scurtaturi = tk.BooleanVar(value=True)
        tk.Checkbutton(self.zona, text="  Reface scurtaturile (recomandat)",
                       variable=self.vrea_scurtaturi,
                       bg=FUNDAL, fg=TEXT, selectcolor=CARD, activebackground=FUNDAL,
                       activeforeground=TEXT, font=("Segoe UI", 10), bd=0,
                       highlightthickness=0, cursor="hand2").pack(anchor="w")

        self.paragraf("")
        self.paragraf("Daca aplicatia e deschisa acum, inchide-o inainte de a "
                      "continua.", GALBEN)
        self.stare_inst = tk.Label(self.zona, text="", bg=FUNDAL, fg=SLAB,
                                   font=("Segoe UI", 9), wraplength=560, justify="left")
        self.stare_inst.pack(anchor="w", pady=(10, 0))
        self.btn_inainte.config(text="Actualizeaza acum")

        def valideaza():
            self.rezultat["scurtaturi"] = self.vrea_scurtaturi.get()
            self.btn_inainte.config(state="disabled", text="Se actualizeaza...")
            self.update_idletasks()
            ok, mesaj = self._executa_instalarea()
            self.btn_inainte.config(state="normal", text="Continua")
            if not ok:
                self.stare_inst.config(text=mesaj, fg=ROSU)
                return False
            self.mesaj_final = mesaj
            return True
        self.valideaza = valideaza

    # ---------- pasii ----------
    def p_bun_venit(self):
        self.subtitlu.config(text="Controlul robotului NAO")
        self.titlu("Bine ai venit",
                   "Instalarea dureaza cateva minute. Vei avea nevoie de:")
        for text in ["Python 3.8 sau mai nou  (deja pornit, deci il ai)",
                     "Cheia ta API Gemini, gratuita, de pe aistudio.google.com/apikey",
                     "Fisierul tau .json de service account Google (Speech-to-Text + Text-to-Speech)",
                     "Robotul pornit, in aceeasi retea, cu 'Python 3 for NAO' instalat din Store",
                     "IP-ul si parola robotului",
                     "Drepturi de administrator, pentru instalarea programului"]:
            tk.Label(self.zona, text="   •   " + text, bg=FUNDAL, fg=SLAB,
                     font=("Segoe UI", 10), justify="left").pack(anchor="w", pady=2)
        self.paragraf("")
        self.paragraf("La final vei avea o scurtatura pe desktop si in meniul de "
                      "aplicatii. Nu va mai trebui sa deschizi acest folder.", TEXT)
        v = sys.version_info
        self.paragraf("Python gasit: %d.%d.%d" % (v.major, v.minor, v.micro), VERDE, jos=0)

    def p_pachete(self):
        self.subtitlu.config(text="Pachete necesare")
        self.titlu("Actualizez pachetele" if self.rezultat["actualizare"]
                   else "Instalez pachetele",
                   "Flask pentru interfata, Pillow pentru imagini, paramiko pentru robot.")
        self.jurnal = tk.Text(self.zona, height=9, bg=CARD, fg=SLAB, relief="flat",
                              font=("Consolas", 9), wrap="word", bd=0,
                              padx=12, pady=10, insertbackground=TEXT)
        self.jurnal.pack(fill="x")
        self.bara = ttk.Progressbar(self.zona, mode="indeterminate")
        self.bara.pack(fill="x", pady=(10, 0))
        self.btn_inainte.config(state="disabled", text="Se instaleaza...")
        self.bara.start(12)
        threading.Thread(target=self._instaleaza_pachete, daemon=True).start()
        self.after(120, self._verifica_coada)

    def _instaleaza_pachete(self):
        try:
            import instalare
            ok, iesire = instalare.instaleaza_pachete()
            self.coada.put(("gata", ok, iesire))
        except Exception as e:
            self.coada.put(("gata", False, str(e)))

    def _verifica_coada(self):
        try:
            fel, ok, text = self.coada.get_nowait()
        except queue.Empty:
            self.after(120, self._verifica_coada)
            return
        self.bara.stop(); self.bara.pack_forget()
        linii = [l for l in text.strip().split("\n") if l.strip()][-8:]
        self.jurnal.insert("1.0", "\n".join(linii) if linii else "Pachetele erau deja instalate.")
        self.jurnal.config(state="disabled")
        if ok:
            self.paragraf("Pachetele sunt instalate.", VERDE)
            self.btn_inainte.config(state="normal", text="Continua")
        else:
            self.paragraf("Instalarea pachetelor a esuat. Vezi mesajul de mai sus.", ROSU)
            self.btn_inainte.config(state="normal", text="Continua oricum")

    def p_cheie(self):
        self.subtitlu.config(text="Cheia Gemini")
        self.titlu("Cheia API",
                   "Fara ea robotul nu poate raspunde in conversatie. Restul aplicatiei "
                   "merge oricum.")
        self.paragraf("Poti sari peste pasul acesta. Cheia se adauga oricand din "
                      "aplicatie: butonul Setari, sectiunea \u201eChei si acces\u201d.", TEXT)
        tk.Label(self.zona, text="Ia cheia gratuita de pe  aistudio.google.com/apikey",
                 bg=FUNDAL, fg=ACCENT, font=("Segoe UI", 10)).pack(anchor="w", pady=(0, 10))
        self.camp_cheie = tk.Entry(self.zona, font=("Consolas", 11), bg=CARD, fg=TEXT,
                                   relief="flat", insertbackground=TEXT, bd=0)
        self.camp_cheie.pack(fill="x", ipady=9)
        self.camp_cheie.insert(0, self.rezultat["cheie"])
        self.camp_cheie.focus_set()
        self.stare_cheie = tk.Label(self.zona, text="", bg=FUNDAL, fg=SLAB,
                                    font=("Segoe UI", 9), wraplength=560, justify="left")
        self.stare_cheie.pack(anchor="w", pady=(8, 0))
        tk.Button(self.zona, text="Verifica cheia", command=self._verifica_cheia,
                  bg=CARD, fg=TEXT, relief="flat", bd=0, font=("Segoe UI", 9),
                  padx=14, pady=6, cursor="hand2").pack(anchor="w", pady=(10, 0))

        def valideaza():
            self.rezultat["cheie"] = self.camp_cheie.get().strip()
            return True
        self.valideaza = valideaza

    def _verifica_cheia(self):
        cheie = self.camp_cheie.get().strip()
        if not cheie:
            self.stare_cheie.config(text="Nicio cheie. Conversatia nu va functiona.", fg=GALBEN)
            return
        self.stare_cheie.config(text="Verific la Google...", fg=SLAB)
        self.update_idletasks()

        def lucreaza():
            import instalare
            ok, mesaj = instalare.valideaza_cheia(cheie)
            self.coada.put(("cheie", ok, mesaj))
        threading.Thread(target=lucreaza, daemon=True).start()
        self.after(150, self._rezultat_cheie)

    def _rezultat_cheie(self):
        try:
            _, ok, mesaj = self.coada.get_nowait()
        except queue.Empty:
            self.after(150, self._rezultat_cheie)
            return
        culoare = VERDE if ok is True else (GALBEN if ok is None else ROSU)
        self.stare_cheie.config(text=mesaj, fg=culoare)

    def p_dezvoltator(self):
        self.subtitlu.config(text="Mod dezvoltator")
        self.titlu("Modul dezvoltator",
                   "Permite lucrul fara robot: robot simulat, randare 3D si conversatie "
                   "scrisa. Este util cand dezvolti aplicatia.")
        self.paragraf("Daca nu il activezi, modul nu exista deloc pentru cine "
                      "foloseste aplicatia. Lasa nebifat daca instalezi pentru altcineva.")
        self.vrea_dev = tk.BooleanVar(value=bool(self.rezultat["parola_admin"]))
        tk.Checkbutton(self.zona, text="  Activeaza modul dezvoltator, protejat cu parola",
                       variable=self.vrea_dev, command=self._comuta_dev,
                       bg=FUNDAL, fg=TEXT, selectcolor=CARD, activebackground=FUNDAL,
                       activeforeground=TEXT, font=("Segoe UI", 10), bd=0,
                       highlightthickness=0, cursor="hand2").pack(anchor="w", pady=(4, 10))
        self.cadru_parola = tk.Frame(self.zona, bg=FUNDAL)
        tk.Label(self.cadru_parola, text="Parola  (minim 6 caractere)", bg=FUNDAL,
                 fg=SLAB, font=("Segoe UI", 9)).pack(anchor="w")
        self.camp_parola = tk.Entry(self.cadru_parola, show="•", font=("Segoe UI", 11),
                                    bg=CARD, fg=TEXT, relief="flat",
                                    insertbackground=TEXT, bd=0)
        self.camp_parola.pack(fill="x", ipady=8, pady=(4, 8))
        tk.Label(self.cadru_parola, text="Repeta parola", bg=FUNDAL, fg=SLAB,
                 font=("Segoe UI", 9)).pack(anchor="w")
        self.camp_parola2 = tk.Entry(self.cadru_parola, show="•", font=("Segoe UI", 11),
                                     bg=CARD, fg=TEXT, relief="flat",
                                     insertbackground=TEXT, bd=0)
        self.camp_parola2.pack(fill="x", ipady=8, pady=(4, 0))
        self.eroare_parola = tk.Label(self.cadru_parola, text="", bg=FUNDAL, fg=ROSU,
                                      font=("Segoe UI", 9))
        self.eroare_parola.pack(anchor="w", pady=(6, 0))
        self._comuta_dev()

        def valideaza():
            if not self.vrea_dev.get():
                self.rezultat["parola_admin"] = ""
                return True
            p1, p2 = self.camp_parola.get(), self.camp_parola2.get()
            if len(p1) < 6:
                self.eroare_parola.config(text="Parola trebuie sa aiba cel putin 6 caractere.")
                return False
            if p1 != p2:
                self.eroare_parola.config(text="Cele doua parole nu sunt la fel.")
                return False
            self.rezultat["parola_admin"] = p1
            return True
        self.valideaza = valideaza

    def _comuta_dev(self):
        if self.vrea_dev.get():
            self.cadru_parola.pack(fill="x")
        else:
            self.cadru_parola.pack_forget()

    def p_instalare(self):
        self.subtitlu.config(text="Unde se instaleaza")
        self.titlu("Locul instalarii")
        rand = tk.Frame(self.zona, bg=FUNDAL); rand.pack(fill="x")
        self.camp_dest = tk.Entry(rand, font=("Segoe UI", 10), bg=CARD, fg=TEXT,
                                  relief="flat", insertbackground=TEXT, bd=0)
        self.camp_dest.pack(side="left", fill="x", expand=True, ipady=8)
        self.camp_dest.insert(0, self.rezultat["destinatie"])
        tk.Button(rand, text="Alege...", command=self._alege_dosar, bg=CARD, fg=TEXT,
                  relief="flat", bd=0, font=("Segoe UI", 9), padx=14,
                  cursor="hand2").pack(side="left", padx=(8, 0))

        self.paragraf("")
        self.vrea_scurtaturi = tk.BooleanVar(value=True)
        eticheta = ("  Scurtatura pe desktop si in meniul Start"
                    if platform.system() == "Windows"
                    else "  Adauga in Applications si Launchpad")
        tk.Checkbutton(self.zona, text=eticheta, variable=self.vrea_scurtaturi,
                       bg=FUNDAL, fg=TEXT, selectcolor=CARD, activebackground=FUNDAL,
                       activeforeground=TEXT, font=("Segoe UI", 10), bd=0,
                       highlightthickness=0, cursor="hand2").pack(anchor="w")

        self.paragraf("")
        self.paragraf("Datele tale (cheia, fisele de evaluare, setarile) se pastreaza "
                      "separat de program, in dosarul tau de utilizator. Asa raman la "
                      "locul lor si daca reinstalezi.", SLAB)
        self.stare_inst = tk.Label(self.zona, text="", bg=FUNDAL, fg=SLAB,
                                   font=("Segoe UI", 9), wraplength=560, justify="left")
        self.stare_inst.pack(anchor="w", pady=(10, 0))

        def valideaza():
            self.rezultat["destinatie"] = self.camp_dest.get().strip()
            self.rezultat["scurtaturi"] = self.vrea_scurtaturi.get()
            self.btn_inainte.config(state="disabled", text="Se instaleaza...")
            self.update_idletasks()
            ok, mesaj = self._executa_instalarea()
            self.btn_inainte.config(state="normal", text="Continua")
            if not ok:
                self.stare_inst.config(text=mesaj, fg=ROSU)
                return False
            self.mesaj_final = mesaj
            return True
        self.valideaza = valideaza

    def _alege_dosar(self):
        d = filedialog.askdirectory(title="Unde se instaleaza " + NUME)
        if d:
            self.camp_dest.delete(0, "end")
            self.camp_dest.insert(0, os.path.join(d, NUME))

    def _executa_instalarea(self):
        import instalare
        self.rezultat["dosar_cod"] = instalare.dosar_cod_din(self.rezultat["destinatie"])
        return instalare.executa_instalarea(
            destinatie=self.rezultat["destinatie"],
            cheie=self.rezultat["cheie"],
            parola_admin=self.rezultat["parola_admin"],
            scurtaturi=self.rezultat["scurtaturi"],
            actualizare=self.rezultat["actualizare"],
            google_json=self.rezultat.get("google_json", ""),
            raporteaza=lambda t: (self.stare_inst.config(text=t, fg=SLAB),
                                  self.update_idletasks()))

    def p_gata(self):
        actualizat = self.rezultat["actualizare"]
        self.subtitlu.config(text="Actualizare terminata" if actualizat
                             else "Instalare terminata")
        self.titlu("Gata")
        for linie in getattr(self, "mesaj_final", "").split("\n"):
            if linie.strip():
                culoare = VERDE if linie.startswith("OK") else (
                    GALBEN if linie.startswith("ATENTIE") else SLAB)
                self.paragraf(linie, culoare, jos=4)
        if self.rezultat.get("robot_ip"):
            self.paragraf("OK  Robotul %s este configurat." % self.rezultat["robot_ip"],
                          VERDE, jos=4)
        elif not actualizat:
            self.paragraf("ATENTIE  Robotul nu a fost configurat. Il configurezi oricand cu "
                          "'Trimite pe robot'.", GALBEN, jos=4)
        self.paragraf("")
        self.paragraf("Poti inchide aceasta fereastra si porni aplicatia din "
                      "scurtatura.", TEXT)
        if actualizat:
            self.paragraf("Setarile se deschid din aplicatie, cu butonul din "
                          "bara laterala.", SLAB, jos=0)
        self.rezultat["instalat"] = True
        self.btn_inainte.config(text="Inchide")
        self.btn_inapoi.pack_forget()


def porneste():
    """Returneaza True daca instalarea s-a terminat cu bine."""
    w = Wizard()
    w.mainloop()
    return w.rezultat.get("instalat", False)


if __name__ == "__main__":
    porneste()
