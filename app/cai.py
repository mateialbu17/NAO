"""Unde stau codul si unde stau datele.

Cand aplicatia este instalata in Program Files (Windows) sau Applications
(macOS), folderul ei NU este scriibil de un utilizator obisnuit. Daca am
scrie config.json sau fisele de evaluare acolo, aplicatia ar crapa la primul
salvat, sau si mai rau, ar parea ca a salvat si datele s-ar pierde.

Asa ca despartim:

    codul   -> langa acest fisier, doar citit
    datele  -> in dosarul de date al utilizatorului

    Windows :  %APPDATA%\\NAO Commander
    macOS   :  ~/Library/Application Support/NAO Commander
    Linux   :  ~/.local/share/nao-commander

Exceptie: daca folderul aplicatiei este scriibil (adica rulezi direct din
folderul descarcat, fara instalare), datele raman acolo. Asa varianta
portabila continua sa mearga exact ca pana acum, si poti pune totul pe un
stick fara sa lase urme pe calculator.
"""

import os
import platform
import shutil
import sys

DOSAR_COD = os.path.dirname(os.path.abspath(__file__))
NUME_APP = "NAO Commander"

# Versiunea programului. Installerul o compara cu cea deja instalata ca sa
# stie daca face o instalare noua sau o actualizare, si o arata in
# Setari -> Despre. Se creste la fiecare livrare.
VERSIUNE = "1.9.4"

# Fisierele pe care aplicatia le scrie in timpul folosirii.
FISIERE_DATE = [
    "config.json",
    "autism_profiles.json",
    "behavior_timings.json",
    "robot_history.txt",
    "last_volume.txt",
    "nao_debug.log",
]

_dosar_date = None


def _e_scriibil(dosar):
    proba = os.path.join(dosar, ".proba_scriere")
    try:
        with open(proba, "w") as f:
            f.write("x")
        os.remove(proba)
        return True
    except Exception:
        return False


def _dosar_sistem():
    sistem = platform.system()
    if sistem == "Windows":
        baza = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(baza, NUME_APP)
    if sistem == "Darwin":
        return os.path.join(os.path.expanduser("~"), "Library",
                            "Application Support", NUME_APP)
    baza = os.environ.get("XDG_DATA_HOME") or os.path.join(
        os.path.expanduser("~"), ".local", "share")
    return os.path.join(baza, "nao-commander")


MARCAJ_INSTALARE = "instalat.txt"


def e_marcata_ca_instalata(dosar_cod=None):
    return os.path.exists(os.path.join(dosar_cod or DOSAR_COD, MARCAJ_INSTALARE))


def dosar_date():
    """Unde se scriu datele. Se decide o singura data, la prima folosire."""
    global _dosar_date
    if _dosar_date:
        return _dosar_date

    # Varianta portabila: rulezi din folderul descarcat, care e scriibil.
    # Marcajul lasat de installer are prioritate: la instalare, programul
    # ruleaza ca administrator, deci Program Files pare scriibil, dar
    # utilizatorul obisnuit nu va putea scrie acolo cand foloseste aplicatia.
    if not e_marcata_ca_instalata() and _e_scriibil(DOSAR_COD):
        _dosar_date = DOSAR_COD
        return _dosar_date

    # Varianta instalata: codul e intr-un loc protejat.
    d = _dosar_sistem()
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        # Ultima solutie, ca aplicatia sa porneasca oricum.
        d = os.path.join(os.path.expanduser("~"), "." + NUME_APP.replace(" ", "_"))
        os.makedirs(d, exist_ok=True)
    _dosar_date = d
    _adu_din_instalare(d)
    return _dosar_date


def _adu_din_instalare(dest):
    """La prima pornire dupa instalare, copiaza fisierele initiale.

    Installerul lasa langa cod versiunile de pornire (config.json completat,
    duratele masurate). Le mutam in dosarul de date ca sa poata fi scrise.
    """
    for nume in FISIERE_DATE:
        tinta = os.path.join(dest, nume)
        if os.path.exists(tinta):
            continue
        sursa = os.path.join(DOSAR_COD, nume)
        if os.path.exists(sursa):
            try:
                shutil.copy2(sursa, tinta)
            except Exception:
                pass


def fisier(nume):
    """Calea completa a unui fisier de date."""
    return os.path.join(dosar_date(), nume)


def e_instalata():
    """True daca rulam dintr-o instalare, nu din folderul descarcat."""
    return dosar_date() != DOSAR_COD


def rezumat():
    return "cod: %s\ndate: %s\nmod: %s" % (
        DOSAR_COD, dosar_date(), "instalat" if e_instalata() else "portabil")


if __name__ == "__main__":
    print(rezumat())
