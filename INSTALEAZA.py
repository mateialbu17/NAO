"""Pornirea instalarii pe macOS, cand fisierele .command nu se pot deschide.

De ce exista acest fisier:

Cand folderul ajunge pe Mac prin Google Drive, prin e-mail sau printr-un stick
formatat pentru Windows, fisierele pierd bitul de executie. Sistemele de
fisiere Windows nu cunosc notiunea, iar Finder refuza sa deschida un .command
fara el, cu mesajul "you do not have appropriate access privileges".

Fisierele .py nu au nevoie de bitul de executie. Deci acesta porneste oricum.

Cum il deschizi:
    dublu-click, daca ai Python de pe python.org (vine cu Python Launcher)
    sau click dreapta -> Open With -> Python Launcher
    sau, din Terminal:  python3 INSTALEAZA.py

Ce face: repara permisiunile tuturor scripturilor, apoi porneste instalarea.
Dupa asta, fisierele .command vor merge normal la dublu-click.
"""

import os
import stat
import subprocess
import sys

AICI = os.path.dirname(os.path.abspath(__file__))


def repara_permisiunile():
    reparate = []
    for nume in sorted(os.listdir(AICI)):
        if not nume.endswith((".command", ".sh")):
            continue
        cale = os.path.join(AICI, nume)
        mod = os.stat(cale).st_mode
        if not (mod & stat.S_IXUSR):
            try:
                os.chmod(cale, mod | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                reparate.append(nume)
            except Exception as e:
                print("   nu am putut repara %s: %s" % (nume, e))
    return reparate


def scoate_carantina():
    """Fisierele descarcate primesc o eticheta de carantina de la macOS.

    Din cauza ei apare "cannot be opened because it is from an unidentified
    developer". O scoatem pentru folderul nostru, ca sa nu fie nevoie de
    click dreapta -> Open la fiecare fisier.
    """
    try:
        subprocess.run(["xattr", "-dr", "com.apple.quarantine", AICI],
                       capture_output=True, timeout=30)
        return True
    except Exception:
        return False


def main():
    print()
    print("=" * 58)
    print("  NAO Commander - pregatire pentru macOS")
    print("=" * 58)
    print()

    reparate = repara_permisiunile()
    if reparate:
        print("  Am reparat permisiunile pentru:")
        for n in reparate:
            print("     " + n)
    else:
        print("  Permisiunile erau deja in regula.")

    if scoate_carantina():
        print("  Am scos eticheta de carantina pusa de macOS la descarcare.")

    print()
    print("  De acum poti deschide direct fisierele .command cu dublu-click.")
    print()
    print("  Pornesc instalarea...")
    print()

    instalare = os.path.join(AICI, "app", "instalare.py")
    if not os.path.exists(instalare):
        print("  Nu gasesc app/instalare.py. Esti sigur ca ai copiat tot folderul?")
        return 1

    os.chdir(os.path.join(AICI, "app"))
    return subprocess.call([sys.executable, instalare])


if __name__ == "__main__":
    v = sys.version_info
    if v < (3, 8):
        print("Ai Python %d.%d, dar e nevoie de 3.8 sau mai nou." % (v.major, v.minor))
        print("Descarca de pe https://www.python.org/downloads/macos/")
        sys.exit(1)
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nIntrerupt.")
        sys.exit(1)
