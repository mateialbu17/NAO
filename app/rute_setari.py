"""Rutele HTTP ale sectiunii de setari.

Stau intr-un blueprint separat ca app.py sa nu creasca cu inca 400 de linii:
in app.py se adauga o singura linie de inregistrare.

Nimic de aici nu atinge robotul in mod normal. Singura exceptie e
/api/setari/cheie/trimite-robot, care se conecteaza prin SSH pentru a inlocui
cheia Gemini din naofinal2.py si a reporni serverul de pe robot.
"""

import json
import os
import platform
import re
import shutil
import subprocess
import time

from flask import Blueprint, Response, jsonify, request

import admin_acces
import cai
import setari

setari_bp = Blueprint("setari_bp", __name__)

_log = None


def set_logger(func):
    """Primeste functia de logare din app.py, ca erorile sa nu dispara."""
    global _log
    _log = func


def _jurnal(mesaj, nivel="INFO"):
    if _log:
        try:
            _log(mesaj, nivel)
            return
        except Exception:
            pass
    print("[setari] %s" % mesaj)


def _corp():
    """Datele cererii, indiferent daca vin ca JSON sau ca formular."""
    date = request.get_json(silent=True)
    if isinstance(date, dict):
        return date
    return request.form.to_dict()


# ==================================================================
# citire si scriere setari
# ==================================================================
@setari_bp.route("/api/setari", methods=["GET"])
def api_setari_citeste():
    date = setari.date_robot()
    return jsonify({
        "status": "ok",
        "setari": setari.toate(),
        "robot_user": date["user"],
        "google_credentials_file": date["google_credentials_file"],
        "secrete": {
            # Valorile nu pleaca niciodata intregi catre browser.
            "gemini": {
                "setata": bool(setari.cheie_gemini()),
                "previzualizare": setari.previzualizare_secret(setari.cheie_gemini()),
            },
            "parola_ssh": {"setata": bool(date["parola"])},
            "parola_dev": {"setata": admin_acces.este_activat()},
        },
        "diagnostic": setari.diagnostic(),
    })


@setari_bp.route("/api/setari", methods=["POST"])
def api_setari_scrie():
    modificari = _corp()
    modificari.pop("secrete", None)  # secretele au rutele lor

    user = modificari.pop("robot_user", None)
    if user is not None:
        setari.seteaza_date_robot(user=user)

    if not modificari:
        return jsonify({"status": "ok", "setari": setari.toate()})

    reusit, erori, noi = setari.salveaza(modificari)
    if not reusit:
        return jsonify({"status": "error", "msg": " ".join(erori)}), 400
    return jsonify({"status": "ok", "setari": noi})


# ==================================================================
# cheia Gemini
# ==================================================================
@setari_bp.route("/api/setari/cheie/verifica", methods=["POST"])
def api_verifica_cheia():
    """Verificare reala la Google, fara sa salveze nimic."""
    cheie = (_corp().get("cheie") or "").strip()
    if not cheie:
        return jsonify({"status": "gol", "msg": "Nu ai scris nicio cheie."})
    import instalare
    stare, mesaj = instalare.valideaza_cheia(cheie)
    fel = "ok" if stare is True else ("necunoscut" if stare is None else "gresita")
    return jsonify({"status": fel, "msg": mesaj})


@setari_bp.route("/api/setari/cheie", methods=["POST"])
def api_salveaza_cheia():
    cheie = (_corp().get("cheie") or "").strip()

    # O cheie Gemini incepe intotdeauna cu AIza. Verificam ca sa prindem
    # greselile de copiere inainte sa ajunga in fisier.
    if cheie and not re.fullmatch(r"[A-Za-z0-9_\-]{20,120}", cheie):
        return jsonify({"status": "error",
                        "msg": "Cheia contine caractere care nu apar intr-o cheie "
                               "Google. Ai copiat si un spatiu sau o ghilimea?"}), 400

    setari.seteaza_cheie_gemini(cheie)
    _jurnal("Cheia Gemini a fost %s din interfata." % ("schimbata" if cheie else "stearsa"))
    return jsonify({
        "status": "ok",
        "setata": bool(cheie),
        "previzualizare": setari.previzualizare_secret(cheie),
        # Cheia de pe robot e alta: sta scrisa in naofinal2.py. Interfata
        # foloseste steagul asta ca sa arate avertismentul.
        "robot_neactualizat": bool(cheie),
    })


@setari_bp.route("/api/setari/cheie/trimite-robot", methods=["POST"])
def api_trimite_cheia_pe_robot():
    """Inlocuieste cheia Gemini in naofinal2.py de pe robot si reporneste serverul.

    Nu retrimite tot scriptul: e o modificare punctuala, mult mai rapida si
    fara riscul de a suprascrie o versiune mai noua de pe robot.
    """
    date = _corp()
    ip = (date.get("ip") or "").strip()
    parola = date.get("parola") or setari.date_robot()["parola"]
    user = setari.date_robot()["user"]
    cheie = setari.cheie_gemini()

    if not ip:
        return jsonify({"status": "error", "msg": "Scrie IP-ul robotului."}), 400
    if not cheie:
        return jsonify({"status": "error",
                        "msg": "Nu exista nicio cheie salvata. Pune-o intai mai sus."}), 400
    if not parola:
        return jsonify({"status": "need_password",
                        "msg": "Am nevoie de parola SSH a robotului."})

    try:
        import paramiko
    except ImportError:
        return jsonify({"status": "error",
                        "msg": "Lipseste paramiko. Ruleaza din nou instalarea."}), 500

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(ip, username=user, password=parola, timeout=10)
    except Exception as e:
        _jurnal("Nu m-am putut conecta la robot pentru cheie: %s" % e, "WARN")
        return jsonify({"status": "error",
                        "msg": "Nu m-am putut conecta la %s@%s: %s" % (user, ip, e)}), 502

    def ruleaza(comanda, timeout=25):
        _, iesire, erori = client.exec_command(comanda, timeout=timeout)
        text = iesire.read().decode("utf-8", "replace")
        cod = iesire.channel.recv_exit_status()
        return cod, text + erori.read().decode("utf-8", "replace")

    try:
        cale = "/home/nao/naofinal2.py"
        if ruleaza("test -f %s" % cale)[0] != 0:
            return jsonify({"status": "error",
                            "msg": "Nu gasesc naofinal2.py pe robot. Ruleaza intai "
                                   "3_trimite_pe_robot.bat."}), 404

        # Copie de siguranta inainte de orice modificare.
        ruleaza("cp -f %s %s.inainte-de-cheie" % (cale, cale))

        # Un script mic pe robot rescrie linia. Cheia se trimite intr-un fisier
        # separat, nu in linia de comanda: asa nu ajunge in istoricul shell-ului
        # si nu conteaza ce caractere contine.
        script = (
            "import re\n"
            "cale = %r\n"
            "cheie = open('/tmp/_cheia.txt').read().strip()\n"
            "sursa = open(cale).read()\n"
            "noua, cate = re.subn(r'^GEMINI_API_KEY\\s*=.*$',\n"
            "                     'GEMINI_API_KEY = \"' + cheie + '\"',\n"
            "                     sursa, count=1, flags=re.M)\n"
            "open(cale, 'w').write(noua)\n"
            "print('SCHIMBATE=%%d' %% cate)\n" % cale
        )

        sftp = client.open_sftp()
        try:
            with sftp.open("/tmp/_pune_cheia.py", "w") as f:
                f.write(script)
            with sftp.open("/tmp/_cheia.txt", "w") as f:
                f.write(cheie)
            sftp.chmod("/tmp/_cheia.txt", 0o600)
        finally:
            sftp.close()

        cod, iesire_text = ruleaza("python3 /tmp/_pune_cheia.py")
        ruleaza("rm -f /tmp/_pune_cheia.py /tmp/_cheia.txt")

        if cod != 0 or "SCHIMBATE=1" not in iesire_text:
            return jsonify({"status": "error",
                            "msg": "Nu am putut inlocui cheia in naofinal2.py. %s"
                                   % iesire_text.strip()[:200]}), 500

        # Repornirea serverului, in ordinea in care exista sansa sa mearga.
        repornit = False
        for comanda in ("systemctl --user restart naochat",
                        "echo %s | sudo -S systemctl restart naochat"
                        % parola.replace("'", "'\\''")):
            if ruleaza(comanda, timeout=30)[0] == 0:
                repornit = True
                break
        if not repornit:
            ruleaza("pkill -f naofinal2.py")  # watchdog-ul il porneste la loc
            time.sleep(2)

        _jurnal("Cheia Gemini a fost trimisa pe robotul %s." % ip)
        return jsonify({
            "status": "ok",
            "msg": "Cheia a fost pusa pe robot si serverul a fost repornit."
                   if repornit else
                   "Cheia a fost pusa pe robot. Serverul se reporneste in ~10 secunde.",
        })
    except Exception as e:
        _jurnal("Eroare la trimiterea cheii pe robot: %s" % e, "ERROR")
        return jsonify({"status": "error", "msg": "A esuat: %s" % e}), 500
    finally:
        try:
            client.close()
        except Exception:
            pass


# ==================================================================
# credentialele Google
# ==================================================================
@setari_bp.route("/api/setari/google-json", methods=["POST"])
def api_google_json():
    """Primeste fisierul .json de service account si il pune langa config.json."""
    fisier = request.files.get("fisier")
    if not fisier or not fisier.filename:
        return jsonify({"status": "error", "msg": "Nu ai ales niciun fisier."}), 400
    if not fisier.filename.lower().endswith(".json"):
        return jsonify({"status": "error", "msg": "Trebuie sa fie un fisier .json."}), 400

    continut = fisier.read()
    if len(continut) > 64 * 1024:
        return jsonify({"status": "error", "msg": "Fisierul e prea mare pentru un "
                                                  "fisier de credentiale."}), 400
    try:
        date = json.loads(continut.decode("utf-8"))
    except Exception:
        return jsonify({"status": "error", "msg": "Fisierul nu e un JSON valid."}), 400
    if date.get("type") != "service_account":
        return jsonify({"status": "error",
                        "msg": "Asta nu e un fisier de tip service account. Descarca-l "
                               "din Google Cloud Console, de la Service Accounts."}), 400

    destinatie = cai.fisier("google_key.json")
    with open(destinatie, "wb") as f:
        f.write(continut)
    setari.seteaza_date_robot(google_file="google_key.json")
    _jurnal("Fisierul de credentiale Google a fost inlocuit din interfata.")
    return jsonify({"status": "ok", "cale": destinatie,
                    "cont": date.get("client_email", "")})


# ==================================================================
# parola modului dezvoltator
# ==================================================================
@setari_bp.route("/api/setari/parola-dev", methods=["POST"])
def api_parola_dev():
    """Activeaza, schimba sau dezactiveaza modul dezvoltator.

    Daca exista deja o parola, e nevoie de ea ca sa se poata schimba. Altfel
    oricine deschide aplicatia ar putea sa si-o puna singur.
    """
    date = _corp()
    curenta = date.get("curenta") or ""
    noua = date.get("noua") or ""

    if admin_acces.este_activat():
        reusit, motiv = admin_acces.verifica(curenta, request.remote_addr)
        if not reusit:
            _jurnal("Schimbare parola dezvoltator refuzata: %s" % motiv, "WARN")
            asteptare = admin_acces.blocat(request.remote_addr)
            if asteptare:
                return jsonify({"status": "error",
                                "msg": "Prea multe incercari. Mai asteapta %d secunde."
                                       % asteptare}), 429
            return jsonify({"status": "error", "msg": "Parola actuala e gresita."}), 403

    if noua and len(noua) < 6:
        return jsonify({"status": "error",
                        "msg": "Parola trebuie sa aiba cel putin 6 caractere."}), 400

    admin_acces.seteaza_parola(noua)
    _jurnal("Modul dezvoltator a fost %s." % ("activat" if noua else "dezactivat"))
    return jsonify({"status": "ok", "activ": bool(noua)})


# ==================================================================
# parola SSH a robotului
# ==================================================================
@setari_bp.route("/api/setari/parola-ssh", methods=["POST"])
def api_parola_ssh():
    date = _corp()
    if date.get("sterge"):
        setari.seteaza_date_robot(parola="")
        return jsonify({"status": "ok", "setata": False})
    parola = date.get("parola") or ""
    setari.seteaza_date_robot(parola=parola)
    return jsonify({"status": "ok", "setata": bool(parola)})


# ==================================================================
# date: dosar, export, import, log, istoric, fise
# ==================================================================
@setari_bp.route("/api/setari/deschide-dosar", methods=["POST"])
def api_deschide_dosar():
    """Deschide dosarul de date in exploratorul de fisiere al sistemului."""
    dosar = cai.dosar_date()
    sistem = platform.system()
    try:
        if sistem == "Windows":
            os.startfile(dosar)  # noqa: S606  (cale interna, nu vine de la utilizator)
        elif sistem == "Darwin":
            subprocess.Popen(["open", dosar])
        else:
            subprocess.Popen(["xdg-open", dosar])
        return jsonify({"status": "ok", "cale": dosar})
    except Exception as e:
        return jsonify({"status": "error", "msg": "Nu am putut deschide dosarul: %s" % e,
                        "cale": dosar}), 500


@setari_bp.route("/api/setari/export")
def api_export_setari():
    """Setarile, fara nicio parola si fara cheia Gemini.

    Un fisier de configurare pe care il poti trimite unui coleg fara sa-i dai
    si cheia ta de API.
    """
    date = setari.date_robot()
    pachet = {
        "_nota": "Export NAO Commander. Cheile si parolele NU sunt incluse.",
        "setari": setari.toate(),
        "robot_user": date["user"],
        "google_credentials_file": date["google_credentials_file"],
    }
    text = json.dumps(pachet, indent=2, ensure_ascii=False)
    return Response(text, mimetype="application/json", headers={
        "Content-Disposition": 'attachment; filename="setari-nao-commander.json"'})


@setari_bp.route("/api/setari/import", methods=["POST"])
def api_import_setari():
    fisier = request.files.get("fisier")
    if not fisier:
        return jsonify({"status": "error", "msg": "Nu ai ales niciun fisier."}), 400
    try:
        pachet = json.loads(fisier.read().decode("utf-8"))
    except Exception:
        return jsonify({"status": "error", "msg": "Fisierul nu e un JSON valid."}), 400

    sectiune = pachet.get("setari", pachet)
    reusit, erori, noi = setari.salveaza(sectiune)
    if not reusit:
        return jsonify({"status": "error", "msg": " ".join(erori)}), 400
    if pachet.get("robot_user"):
        setari.seteaza_date_robot(user=pachet["robot_user"])
    return jsonify({"status": "ok", "setari": noi})


@setari_bp.route("/api/setari/log/goleste", methods=["POST"])
def api_goleste_log():
    try:
        with open(cai.fisier("nao_debug.log"), "w", encoding="utf-8") as f:
            f.write("")
        return jsonify({"status": "ok"})
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 500


@setari_bp.route("/api/setari/istoric/goleste", methods=["POST"])
def api_goleste_istoric():
    try:
        cale = cai.fisier("robot_history.txt")
        if os.path.exists(cale):
            os.remove(cale)
        return jsonify({"status": "ok"})
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 500


@setari_bp.route("/api/setari/fise/export")
def api_export_fise():
    """Fisele de evaluare, ca fisier descarcabil.

    Sunt date despre persoane reale, deci nu se trimit nicaieri automat:
    utilizatorul le descarca explicit, cand vrea el.
    """
    try:
        with open(cai.fisier("autism_profiles.json"), "r", encoding="utf-8") as f:
            text = f.read()
    except Exception:
        text = "[]"
    nume = "fise-evaluare-%s.json" % time.strftime("%Y-%m-%d")
    return Response(text, mimetype="application/json", headers={
        "Content-Disposition": 'attachment; filename="%s"' % nume})


@setari_bp.route("/api/setari/fise/sterge-tot", methods=["POST"])
def api_sterge_fise():
    """Sterge toate fisele. Se pastreaza o copie, ca stergerea sa fie reversibila."""
    if (_corp().get("confirmare") or "").upper() != "STERGE":
        return jsonify({"status": "error", "msg": "Lipseste confirmarea."}), 400
    cale = cai.fisier("autism_profiles.json")
    try:
        if os.path.exists(cale):
            shutil.copy2(cale, cale + ".inainte-de-stergere")
        with open(cale, "w", encoding="utf-8") as f:
            f.write("[]")
        _jurnal("Toate fisele de evaluare au fost sterse din interfata.", "WARN")
        return jsonify({"status": "ok", "copie": cale + ".inainte-de-stergere"})
    except Exception as e:
        return jsonify({"status": "error", "msg": str(e)}), 500


# ==================================================================
# revenire la valorile prestabilite
# ==================================================================
@setari_bp.route("/api/setari/reset", methods=["POST"])
def api_reset():
    """Sterge tot: setari, cheia Gemini, parolele. Cere confirmare explicita."""
    if (_corp().get("confirmare") or "").upper() != "RESETEAZA":
        return jsonify({"status": "error", "msg": "Lipseste confirmarea."}), 400
    noi = setari.reset_complet()
    _jurnal("Setarile au fost readuse la valorile prestabilite. Cheia Gemini a fost stearsa.",
            "WARN")
    return jsonify({
        "status": "ok",
        "setari": noi,
        "msg": "Totul a fost resetat. Cheia Gemini a fost stearsa si trebuie pusa din nou.",
    })
