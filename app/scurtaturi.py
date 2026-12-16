"""Face aplicatia sa se comporte ca un program obisnuit.

Windows : scurtatura pe Desktop si in meniul Start, cu iconita,
          pornita cu pythonw ca sa nu apara fereastra neagra.
          Scurtatura se creeaza prin WScript.Shell, adica prin Windows insusi,
          deci nu e nevoie de niciun pachet in plus (fara pywin32).

macOS   : un pachet .app adevarat in Applications, care apare in Launchpad
          si in Spotlight ca orice alta aplicatie.
"""

import os
import platform
import shutil
import subprocess
import sys
import tempfile

NUME_APP = "NAO Commander"


# ==================================================================
# iconita
# ==================================================================
def _deseneaza_iconita(marime):
    """Iconita: cap stilizat de NAO, cu ochii aprinsi. Desenata cu Pillow,
    care e deja instalat pentru camera robotului."""
    from PIL import Image, ImageDraw
    m = marime
    img = Image.new("RGBA", (m, m), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = int(m * 0.22)

    # fundal rotunjit, albastrul aplicatiei
    d.rounded_rectangle([0, 0, m - 1, m - 1], radius=r, fill=(14, 22, 38, 255))
    d.rounded_rectangle([int(m*.02), int(m*.02), m - 1 - int(m*.02), m - 1 - int(m*.02)],
                        radius=int(r*.92), outline=(37, 57, 111, 255), width=max(1, m // 64))

    # capul
    cx, cy = m / 2, m * 0.47
    lat, inalt = m * 0.30, m * 0.26
    d.rounded_rectangle([cx - lat, cy - inalt, cx + lat, cy + inalt],
                        radius=int(m * 0.07), fill=(240, 242, 245, 255))
    # botul
    d.rounded_rectangle([cx - m*0.055, cy + inalt*0.42, cx + m*0.055, cy + inalt*0.86],
                        radius=int(m*0.02), fill=(70, 76, 85, 255))
    # ochii, in albastrul LED-urilor
    ro = m * 0.062
    for semn in (-1, 1):
        ox = cx + semn * lat * 0.46
        oy = cy - inalt * 0.16
        d.ellipse([ox - ro*1.7, oy - ro*1.7, ox + ro*1.7, oy + ro*1.7], fill=(14, 165, 233, 70))
        d.ellipse([ox - ro, oy - ro, ox + ro, oy + ro], fill=(56, 189, 248, 255))
    # umerii
    d.rounded_rectangle([cx - m*0.34, cy + inalt*1.25, cx + m*0.34, cy + inalt*1.72],
                        radius=int(m*0.05), fill=(37, 57, 111, 255))
    return img


def _icona_windows(dest):
    try:
        marimi = [16, 24, 32, 48, 64, 128, 256]
        imagini = [_deseneaza_iconita(s) for s in marimi]
        imagini[-1].save(dest, format="ICO",
                         sizes=[(s, s) for s in marimi], append_images=imagini[:-1])
        return dest
    except Exception:
        return None


def _icona_macos(dosar_lucru):
    """Pe macOS iconitele sunt .icns; le construim cu iconutil, care vine cu sistemul."""
    try:
        iconset = os.path.join(dosar_lucru, "nao.iconset")
        os.makedirs(iconset, exist_ok=True)
        for marime in (16, 32, 64, 128, 256, 512):
            _deseneaza_iconita(marime).save(
                os.path.join(iconset, "icon_%dx%d.png" % (marime, marime)))
            _deseneaza_iconita(marime * 2).save(
                os.path.join(iconset, "icon_%dx%d@2x.png" % (marime, marime)))
        icns = os.path.join(dosar_lucru, "nao.icns")
        subprocess.run(["iconutil", "-c", "icns", iconset, "-o", icns],
                       check=True, capture_output=True)
        return icns
    except Exception:
        return None


# ==================================================================
# Windows
# ==================================================================
def _pythonw():
    """Interpretorul fara consola. Daca lipseste, folosim python obisnuit."""
    cale = sys.executable
    candidat = os.path.join(os.path.dirname(cale), "pythonw.exe")
    return candidat if os.path.exists(candidat) else cale


def _creeaza_lnk(destinatie, tinta, argumente, dosar_start, icona, descriere):
    """Creeaza o scurtatura .lnk folosind chiar Windows Script Host."""
    vbs = """
Set oWS = WScript.CreateObject("WScript.Shell")
Set oLink = oWS.CreateShortcut("{dest}")
oLink.TargetPath = "{tinta}"
oLink.Arguments = "{args}"
oLink.WorkingDirectory = "{lucru}"
oLink.Description = "{desc}"
{icona}
oLink.Save
""".format(dest=destinatie.replace('"', '""'),
           tinta=tinta.replace('"', '""'),
           args=argumente.replace('"', '""'),
           lucru=dosar_start.replace('"', '""'),
           desc=descriere,
           icona=('oLink.IconLocation = "%s"' % icona.replace('"', '""')) if icona else "")

    f = tempfile.NamedTemporaryFile("w", suffix=".vbs", delete=False, encoding="utf-8")
    f.write(vbs)
    f.close()
    try:
        r = subprocess.run(["cscript", "//nologo", f.name],
                           capture_output=True, timeout=25)
        return r.returncode == 0 and os.path.exists(destinatie)
    except Exception:
        return False
    finally:
        try:
            os.unlink(f.name)
        except Exception:
            pass


def instaleaza_windows(dosar_app, pe_desktop=True, in_meniu=True):
    facute, ratate = [], []
    icona = _icona_windows(os.path.join(dosar_app, "nao.ico"))
    tinta = _pythonw()
    argumente = '"%s"' % os.path.join(dosar_app, "porneste.py")

    locuri = []
    if pe_desktop:
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
        if not os.path.isdir(desktop):
            desktop = os.path.join(os.environ.get("USERPROFILE", ""), "OneDrive", "Desktop")
        locuri.append(("Desktop", os.path.join(desktop, NUME_APP + ".lnk")))
    if in_meniu:
        meniu = os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows",
                             "Start Menu", "Programs")
        locuri.append(("Meniul Start", os.path.join(meniu, NUME_APP + ".lnk")))

    for eticheta, cale in locuri:
        try:
            os.makedirs(os.path.dirname(cale), exist_ok=True)
            if _creeaza_lnk(cale, tinta, argumente, dosar_app, icona,
                            "Controlul robotului NAO"):
                facute.append((eticheta, cale))
            else:
                ratate.append(eticheta)
        except Exception:
            ratate.append(eticheta)
    return facute, ratate


# ==================================================================
# macOS
# ==================================================================
PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>{nume}</string>
    <key>CFBundleDisplayName</key><string>{nume}</string>
    <key>CFBundleIdentifier</key><string>ro.uvt.naocommander</string>
    <key>CFBundleVersion</key><string>{versiune}</string>
    <key>CFBundleShortVersionString</key><string>{versiune}</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleExecutable</key><string>naocommander</string>
    <key>CFBundleIconFile</key><string>nao.icns</string>
    <key>LSMinimumSystemVersion</key><string>10.13</string>
    <key>NSHighResolutionCapable</key><true/>
    <key>NSLocalNetworkUsageDescription</key><string>NAO Commander se conecteaza la robotul NAO din reteaua ta locala.</string>
    <key>LSUIElement</key><false/>
</dict>
</plist>
"""

LANSATOR = """#!/bin/bash
# Pornit prin dublu-click din Applications sau Launchpad.
exec "{python}" "{script}"
"""


def _versiune():
    try:
        from cai import VERSIUNE
        return VERSIUNE
    except Exception:
        return "1.0"


def _reinregistreaza_macos(pachet):
    lsregister = ("/System/Library/Frameworks/CoreServices.framework/Frameworks/"
                  "LaunchServices.framework/Support/lsregister")
    try:
        os.utime(pachet, None)
        if os.path.exists(lsregister):
            subprocess.run([lsregister, "-f", pachet], timeout=30,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def instaleaza_macos(dosar_app, in_applications=True):
    facute, ratate = [], []
    baza = "/Applications" if in_applications else os.path.join(
        os.path.expanduser("~"), "Applications")
    pachet = os.path.join(baza, NUME_APP + ".app")

    try:
        os.makedirs(baza, exist_ok=True)
        macos_dir = os.path.join(pachet, "Contents", "MacOS")
        res_dir = os.path.join(pachet, "Contents", "Resources")
        # Programul se instaleaza chiar in acest pachet (Contents/Resources/app),
        # deci NU stergem pachetul intreg: ar disparea codul tocmai copiat.
        # Refacem doar lansatorul.
        if os.path.isdir(macos_dir):
            shutil.rmtree(macos_dir)
        os.makedirs(macos_dir, exist_ok=True)
        os.makedirs(res_dir, exist_ok=True)

        with open(os.path.join(pachet, "Contents", "Info.plist"), "w", encoding="utf-8") as f:
            f.write(PLIST.format(nume=NUME_APP, versiune=_versiune()))

        lansator = os.path.join(macos_dir, "naocommander")
        with open(lansator, "w", encoding="utf-8") as f:
            f.write(LANSATOR.format(python=sys.executable,
                                    script=os.path.join(dosar_app, "porneste.py")))
        os.chmod(lansator, 0o755)

        with tempfile.TemporaryDirectory() as tmp:
            icns = _icona_macos(tmp)
            if icns:
                shutil.copy2(icns, os.path.join(res_dir, "nao.icns"))

        # macOS tine minte Info.plist-ul vechi; il anuntam ca s-a schimbat,
        # ca sa citeasca noua cerere de acces la reteaua locala.
        _reinregistreaza_macos(pachet)

        facute.append(("Applications", pachet))
    except PermissionError:
        ratate.append("Applications (nu am drepturi de scriere)")
    except Exception as e:
        ratate.append("Applications (%s)" % e)
    return facute, ratate


# ==================================================================
def instaleaza(dosar_app, **optiuni):
    sistem = platform.system()
    if sistem == "Windows":
        return instaleaza_windows(dosar_app, **optiuni)
    if sistem == "Darwin":
        return instaleaza_macos(dosar_app, **optiuni)
    return [], ["sistem neacceptat: %s" % sistem]


def dezinstaleaza():
    """Sterge scurtaturile. Codul si datele raman."""
    sterse = []
    sistem = platform.system()
    if sistem == "Windows":
        cai = [
            os.path.join(os.path.expanduser("~"), "Desktop", NUME_APP + ".lnk"),
            os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows",
                         "Start Menu", "Programs", NUME_APP + ".lnk"),
        ]
        for c in cai:
            if os.path.exists(c):
                try:
                    os.remove(c); sterse.append(c)
                except Exception:
                    pass
    elif sistem == "Darwin":
        for baza in ("/Applications", os.path.join(os.path.expanduser("~"), "Applications")):
            p = os.path.join(baza, NUME_APP + ".app")
            if os.path.exists(p):
                try:
                    shutil.rmtree(p); sterse.append(p)
                except Exception:
                    pass
    return sterse
