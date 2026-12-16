"""Trimite serverul pe robot, il porneste si il face sa porneasca singur la boot.

Copiaza robot/naofinal2.py si cheia Google pe NAO prin SSH, scrie cheile din
config.json in fisierul de pe robot, apoi instaleaza un serviciu care porneste
serverul odata cu robotul si il reporneste daca se opreste din greseala.

Rulare:
    python deploy_robot.py                 trimite, porneste si activeaza la boot
    python deploy_robot.py 192.168.1.10    la fel, cu IP-ul dat direct
    python deploy_robot.py --status        arata daca serverul ruleaza
    python deploy_robot.py --stop          opreste serverul si dezactiveaza pornirea la boot
    python deploy_robot.py --no-autostart  trimite si porneste, dar fara pornire la boot
"""

import json
import os
import posixpath
import sys
import time

try:
    import paramiko
except ImportError:
    print("Lipseste paramiko. Ruleaza intai 1_instaleaza (sau: pip install -r requirements.txt)")
    sys.exit(1)

HERE = os.path.dirname(os.path.abspath(__file__))
ROBOT_SCRIPT = os.path.join(HERE, "robot", "naofinal2.py")
ROBOT_LOGGER = os.path.join(HERE, "robot", "session_logger.py")
# module de langa naofinal2.py: jurnalul sesiunii, inregistrarea si privirea spre copil
ROBOT_MODULE = [os.path.join(HERE, "robot", n) for n in ("session_logger.py", "screening_media.py")]
import cai
CONFIG_FILE = cai.fisier("config.json")

REMOTE_DIR = "/home/nao"

# Fisierele audio folosite de comportamente (vezi AUDIO_FILES din app.py).
AUDIO_NAMES = ["guitar.mp3", "sax.mp3", "zombie.mp3", "disco.mp3", "workout.mp3",
               "meditation.mp3", "song.mp3", "camera.mp3", "song2.mp3", "funny_song.mp3"]
AUDIO_EXT = (".mp3", ".wav", ".ogg")

# Pachetele Python de pe robot. Ordinea si versiunile conteaza: google-auth
# peste 2.45 cere `cryptography`, care nu are varianta precompilata pentru
# robot (32 de biti) si nu se poate compila acolo. Il instalam intai, fixat,
# iar `pip` nu il mai inlocuieste cand instaleaza restul.
PIP_STEPS = [
    ["google-auth==2.45.0"],
    ["requests", "google-cloud-speech", "google-cloud-texttospeech"],
]

# Probleme intalnite in timpul deploy-ului; daca raman, iesirea e cu cod 3.
_AVERTISMENTE = []
_ERORI_GRAVE = []      # robotul porneste, dar nu poate auzi/vorbi
REMOTE_SCRIPT = posixpath.join(REMOTE_DIR, "naofinal2.py")
REMOTE_KEY = posixpath.join(REMOTE_DIR, "google_key.json")
REMOTE_LOG = posixpath.join(REMOTE_DIR, "naofinal2.log")

SERVICE = "naochat"
SYSTEM_UNIT = "/etc/systemd/system/%s.service" % SERVICE
USER_UNIT_DIR = posixpath.join(REMOTE_DIR, ".config", "systemd", "user")
USER_UNIT = posixpath.join(USER_UNIT_DIR, "%s.service" % SERVICE)
WATCHDOG = posixpath.join(REMOTE_DIR, "naochat_watchdog.sh")


# ------------------------------------------------------------------
# ajutoare SSH
# ------------------------------------------------------------------
def shell_quote(text):
    return "'" + text.replace("'", "'\\''") + "'"


def run(client, cmd, timeout=25):
    """Ruleaza o comanda pe robot. Returneaza (cod_iesire, iesire)."""
    stdin, stdout, stderr = client.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    code = stdout.channel.recv_exit_status()
    return code, (out + err).strip()


def sudo_run(client, cmd, password, timeout=25):
    """Ruleaza o comanda ca root, trimitand parola pe stdin."""
    stdin, stdout, stderr = client.exec_command(
        "sudo -S -p '' sh -c %s" % shell_quote(cmd), timeout=timeout
    )
    try:
        stdin.write(password + "\n")
        stdin.flush()
    except Exception:
        pass
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    code = stdout.channel.recv_exit_status()
    return code, (out + err).strip()


def mkdir_p(sftp, path):
    current = ""
    for part in path.strip("/").split("/"):
        current += "/" + part
        try:
            sftp.stat(current)
        except IOError:
            try:
                sftp.mkdir(current)
            except IOError:
                pass


def write_remote_file(client, path, content, executable=False):
    sftp = client.open_sftp()
    try:
        parent = posixpath.dirname(path)
        if parent:
            mkdir_p(sftp, parent)
        with sftp.open(path, "w") as f:
            f.write(content)
        if executable:
            sftp.chmod(path, 0o755)
    finally:
        sftp.close()


# ------------------------------------------------------------------
# continut fisiere
# ------------------------------------------------------------------
DEFAULT_CONFIG = {
    "gemini_api_key": "",
    "google_credentials_file": "google_key.json",
    "robot_user": "nao",
    "robot_password": "",
}


def load_config():
    """Citeste config.json. Daca lipseste, porneste de la valorile implicite:
    configurarea se face o singura data pe calculator, nu pe fiecare robot."""
    if not os.path.exists(CONFIG_FILE):
        print("Nu exista config.json; folosesc valorile implicite (il creez cand e nevoie).")
        return dict(DEFAULT_CONFIG)
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    for k, v in DEFAULT_CONFIG.items():
        cfg.setdefault(k, v)
    return cfg


def apply_env(config):
    """Wizardul trimite datele prin variabile de mediu, ca parola sa nu ajunga
    nici pe disc, nici in linia de comanda."""
    if os.environ.get("NAO_GEMINI_KEY"):
        config["gemini_api_key"] = os.environ["NAO_GEMINI_KEY"].strip()
    if os.environ.get("NAO_GOOGLE_JSON"):
        config["google_credentials_file"] = os.environ["NAO_GOOGLE_JSON"].strip()
    return config


def save_config(config):
    os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2, ensure_ascii=False)


def resolve_local_google_key(config):
    """Gaseste fisierul de credentiale Google de pe calculator.

    Cauta in dosarul de date si langa cod (la o instalare ele sunt diferite),
    iar daca numele din config nu exista, ia orice .json de tip service account.
    """
    folders = []
    for f in (cai.dosar_date(), HERE):
        if f not in folders:
            folders.append(f)
    name = (config.get("google_credentials_file") or "").strip()
    if name:
        if os.path.isabs(name):
            if os.path.exists(name):
                return name
        else:
            for f in folders:
                cand = os.path.join(f, name)
                if os.path.exists(cand):
                    return cand
    for f in folders:
        try:
            names = sorted(os.listdir(f))
        except OSError:
            continue
        for n in names:
            if not n.lower().endswith(".json") or n in ("config.json", "config.example.json"):
                continue
            try:
                with open(os.path.join(f, n), "r", encoding="utf-8") as fh:
                    if '"service_account"' in fh.read(4000):
                        return os.path.join(f, n)
            except Exception:
                continue
    return ""


KEY_SOURCES = [
    "/home/nao/naofinal2.py",
    "/home/nao/naofinal2.py.backup",
    "/home/nao/nao_chat_server.py",
    "/home/nao/nao_chat_server2.py",
    "/home/nao/nao_gemini_voice.py",
    "/home/nao/nao.py",
]


def read_existing_robot_config(client):
    """Cauta cheia Gemini si calea Google in toate scripturile de pe robot.

    Cheia poate fi in oricare dintre versiunile mai vechi ale serverului
    (nao_chat_server.py, naofinal2.py.backup etc.), nu doar in cea curenta.
    Luam prima valoare nevida gasita.
    """
    import re
    found = {"gemini": "", "google_path": "", "sursa": ""}
    for path in KEY_SOURCES:
        code, out = run(client, "cat %s 2>/dev/null" % path)
        if code != 0 or not out:
            continue
        if not found["gemini"]:
            m = re.search(r'GEMINI_API_KEY\s*=\s*"([^"]+)"', out)
            if m and m.group(1).strip():
                found["gemini"] = m.group(1).strip()
                found["sursa"] = path
        if not found["google_path"]:
            m = re.search(r'GOOGLE_CREDENTIALS_PATH\s*=\s*"([^"]+)"', out)
            if m and m.group(1).strip():
                found["google_path"] = m.group(1).strip()
        if found["gemini"] and found["google_path"]:
            break
    return found


def find_google_key_on_robot(client, hinted_path):
    """Cauta pe robot fisierul de credentiale Google deja existent."""
    candidates = []
    if hinted_path:
        candidates.append(hinted_path)
    candidates += [REMOTE_KEY, posixpath.join(REMOTE_DIR, "JSON_BUN.json")]
    for path in candidates:
        if run(client, "test -f %s" % shell_quote(path))[0] == 0:
            return path
    out = run(
        client,
        "grep -l service_account %s/*.json 2>/dev/null | head -n 1" % REMOTE_DIR,
    )[1].strip()
    return out.split("\n")[0].strip() if out else ""


def prepare_script(gemini, google_path):
    """Pune cheile in copia care pleaca spre robot."""
    with open(ROBOT_SCRIPT, "r", encoding="utf-8") as f:
        src = f.read()

    out = []
    for line in src.split("\n"):
        if line.startswith("GEMINI_API_KEY"):
            out.append('GEMINI_API_KEY = "%s"' % gemini)
        elif line.startswith("GOOGLE_CREDENTIALS_PATH"):
            out.append('GOOGLE_CREDENTIALS_PATH = "%s"' % google_path)
        else:
            out.append(line)
    return "\n".join(out)


def unit_text(runner, user_service):
    """Unitatea systemd. Restart=always o reporneste daca se opreste din greseala."""
    lines = [
        "[Unit]",
        "Description=NAO Chat Server (punte dashboard)",
        "After=network.target",
        "",
        "[Service]",
        "Type=simple",
        "WorkingDirectory=%s" % REMOTE_DIR,
        # La boot, robotul poate porni versiunea veche a serverului (autoload.ini +
        # launcher.py), care ocupa portul 8085. O oprim inainte sa pornim noi.
        "ExecStartPre=-/bin/sh -c 'pkill -f nao_chat_server.py; fuser -k 8085/tcp; sleep 2'",
        "ExecStart=/bin/sh -c 'exec %s %s >> %s 2>&1'" % (runner, REMOTE_SCRIPT, REMOTE_LOG),
        "Restart=always",
        "RestartSec=10",
    ]
    if not user_service:
        lines.append("User=nao")
    lines += [
        "",
        "[Install]",
        "WantedBy=%s" % ("default.target" if user_service else "multi-user.target"),
        "",
    ]
    return "\n".join(lines)


def watchdog_text(runner):
    """Rezerva daca systemd lipseste: porneste serverul daca nu ruleaza."""
    return "\n".join([
        "#!/bin/sh",
        "if pgrep -f naofinal2.py > /dev/null 2>&1; then",
        "    exit 0",
        "fi",
        "cd %s" % REMOTE_DIR,
        "nohup %s %s >> %s 2>&1 &" % (runner, REMOTE_SCRIPT, REMOTE_LOG),
        "",
    ])


# ------------------------------------------------------------------
# instalare autostart
# ------------------------------------------------------------------
OLD_SERVER_NAMES = ["naofinal2.py", "nao_chat_server.py", "nao_chat_server", "launcher.py"]


PROBE_PATH = "/tmp/nao_probe.py"
PROBE_SRC = '''import json, sys
out = {"python": sys.version.split()[0]}
for mod in ("qi", "requests"):
    try:
        __import__(mod)
        out[mod] = True
    except Exception:
        out[mod] = False
try:
    from google.cloud import speech
    out["google"] = True
except Exception:
    out["google"] = False
print("PROBE" + json.dumps(out))
'''


def runner_candidates(client):
    """Cauta toate variantele de interpretor Python 3 de pe robot.

    Pe NAO, runpy3 NU este o comanda din PATH, ci un script la o cale lunga
    de forma /home/nao/.local/share/PackageManager/apps/python3nao/bin/runpy3.sh
    """
    found = []
    listed = run(
        client,
        "ls -1 /home/nao/.local/share/PackageManager/apps/*/bin/runpy3.sh 2>/dev/null",
    )[1]
    for line in listed.split("\n"):
        line = line.strip()
        if line and line not in found:
            found.append(line)

    for cmd in ["command -v runpy3", "command -v runpy3.sh", "command -v python3"]:
        out = run(client, cmd)[1].strip().split("\n")[0].strip()
        if out and out not in found:
            found.append(out)

    for path in ["/usr/bin/python3", "/usr/local/bin/python3"]:
        if path not in found and run(client, "test -x %s" % path)[0] == 0:
            found.append(path)
    return found


def probe_runner(client, runner):
    """Ruleaza un script de test cu interpretorul dat si vede ce module are."""
    out = run(client, "%s %s 2>&1" % (runner, PROBE_PATH), timeout=60)[1]
    for line in out.split("\n"):
        line = line.strip()
        if line.startswith("PROBE"):
            try:
                return json.loads(line[5:])
            except Exception:
                return None
    return None


def detect_runner(client):
    """Alege interpretorul care chiar are qi + google.cloud, nu doar primul gasit."""
    write_remote_file(client, PROBE_PATH, PROBE_SRC)
    candidates = runner_candidates(client)
    if not candidates:
        print("  nu am gasit niciun Python 3 pe robot, incerc /usr/bin/python3")
        return "/usr/bin/python3", None

    best = None
    best_info = None
    for cand in candidates:
        info = probe_runner(client, cand)
        if info is None:
            print("  %s -> nu raspunde" % cand)
            continue
        eticheta = "python %s | qi=%s google=%s requests=%s" % (
            info.get("python"), info.get("qi"), info.get("google"), info.get("requests"))
        complet = info.get("qi") and info.get("google") and info.get("requests")
        print("  %s -> %s%s" % (cand, eticheta, "  <== potrivit" if complet else ""))
        if complet:
            return cand, info
        if best is None:
            best, best_info = cand, info

    print("  (modulele lipsa le instalez mai jos)")
    return best or candidates[0], best_info


def ensure_python_packages(client, runner, info):
    """Instaleaza pe robot pachetele lipsa (qi vine cu Python 3 for NAO)."""
    if info and info.get("qi") and info.get("google") and info.get("requests"):
        print("  pachetele Python de pe robot sunt deja instalate")
        return info
    if info is None or not info.get("qi"):
        print("")
        print("  PROBLEMA: Python 3 de pe robot nu are modulul 'qi'.")
        print("  Instaleaza 'Python 3 for NAO' din pagina robotului (Store -> +),")
        print("  asteapta sa apara ca instalat, apoi ruleaza din nou.")
        sys.exit(2)

    print("  instalez pachetele Python pe robot (2-4 minute, are nevoie de internet) ...")
    for pachete in PIP_STEPS:
        cmd = ("%s -m pip install --user --disable-pip-version-check "
               "--only-binary=:all: %s 2>&1" % (runner, " ".join(pachete)))
        code, out = run(client, cmd, timeout=900)
        if code != 0:
            print("  pip a esuat pentru: %s" % " ".join(pachete))
            for linie in out.strip().split("\n")[-6:]:
                print("    " + linie)
            _AVERTISMENTE.append("Pachetele Python nu s-au instalat pe robot (pip a esuat).")
            _ERORI_GRAVE.append("pip")
            return info
        print("    ok: %s" % " ".join(pachete))

    nou = probe_runner(client, runner) or info
    if not (nou.get("google") and nou.get("requests")):
        _AVERTISMENTE.append("Dupa instalare, robotul tot nu poate importa pachetele Google.")
        _ERORI_GRAVE.append("pip")
    return nou


def audio_dirs():
    return [os.path.join(HERE, "robot", "audio"), os.path.join(cai.dosar_date(), "audio")]


def local_audio_files():
    """Fisierele audio de pe calculator: {nume: cale}. Primul dosar are prioritate."""
    gasite = {}
    for dosar in audio_dirs():
        if not os.path.isdir(dosar):
            continue
        for nume in sorted(os.listdir(dosar)):
            if nume.lower().endswith(AUDIO_EXT) and nume not in gasite:
                gasite[nume] = os.path.join(dosar, nume)
    return gasite


def send_audio(client):
    """Trimite fisierele audio pe robot. Sare peste cele care exista deja (aceeasi marime)."""
    fisiere = local_audio_files()
    sftp = client.open_sftp()
    try:
        if not fisiere:
            print("  audio: niciun fisier in robot/audio (sar peste)")
        trimise = sarite = 0
        for nume, cale in fisiere.items():
            remote = posixpath.join(REMOTE_DIR, nume)
            try:
                if sftp.stat(remote).st_size == os.path.getsize(cale):
                    sarite += 1
                    continue
            except IOError:
                pass
            print("  trimit %s (%.1f MB) ..." % (nume, os.path.getsize(cale) / 1e6))
            sftp.put(cale, remote)
            trimise += 1
        if fisiere:
            print("  audio: %d trimise, %d erau deja pe robot" % (trimise, sarite))

        lipsa = []
        for nume in AUDIO_NAMES:
            try:
                sftp.stat(posixpath.join(REMOTE_DIR, nume))
            except IOError:
                lipsa.append(nume)
        if lipsa:
            print("  ATENTIE: lipsesc de pe robot: %s" % ", ".join(lipsa))
            print("           Comportamentele care le folosesc nu vor reda muzica.")
            print("           Fisierele lipsesc din pachetul de instalare (app/robot/audio).")
            _AVERTISMENTE.append("Lipsesc fisiere audio: %s" % ", ".join(lipsa))
    finally:
        sftp.close()


def pull_audio(client):
    """Aduce fisierele audio de pe un robot VECHI in robot/audio, ca sa intre in installer."""
    tinta = audio_dirs()[0]
    try:
        os.makedirs(tinta, exist_ok=True)
        with open(os.path.join(tinta, ".proba"), "w") as f:
            f.write("x")
        os.remove(os.path.join(tinta, ".proba"))
    except OSError:
        tinta = audio_dirs()[1]
        os.makedirs(tinta, exist_ok=True)

    sftp = client.open_sftp()
    try:
        nume_pe_robot = [n for n in sftp.listdir(REMOTE_DIR) if n.lower().endswith(AUDIO_EXT)]
        if not nume_pe_robot:
            print("Nu am gasit fisiere audio (%s) in %s pe robot." % ("/".join(AUDIO_EXT), REMOTE_DIR))
            return
        for nume in sorted(nume_pe_robot):
            remote = posixpath.join(REMOTE_DIR, nume)
            local = os.path.join(tinta, nume)
            marime = sftp.stat(remote).st_size
            if os.path.exists(local) and os.path.getsize(local) == marime:
                print("  %s: exista deja" % nume)
                continue
            print("  aduc %s (%.1f MB) ..." % (nume, marime / 1e6))
            sftp.get(remote, local)
        lipsa = [n for n in AUDIO_NAMES if n not in nume_pe_robot]
        print("")
        print("Gata. Fisierele sunt in: %s" % tinta)
        if lipsa:
            print("ATENTIE: aplicatia asteapta si: %s (nu erau pe acest robot)" % ", ".join(lipsa))
        print("Pachetul de instalare le contine acum si le trimite singur pe fiecare robot nou.")
    finally:
        sftp.close()


def is_running(client):
    return run(client, "pgrep -f naofinal2.py")[1].strip()


def port_holder(client):
    """Ce proces tine portul 8085. Incearca mai multe unelte, robotii difera."""
    for cmd in [
        "fuser 8085/tcp 2>/dev/null",
        "ss -lptn 'sport = :8085' 2>/dev/null | tail -n +2",
        "netstat -tlnp 2>/dev/null | grep ':8085'",
        "lsof -ti tcp:8085 2>/dev/null",
    ]:
        out = run(client, cmd)[1].strip()
        if out:
            return out.replace("\n", " ")[:120]
    return ""


PING_PATH = "/tmp/nao_ping.py"
PING_SRC = '''import urllib.request
try:
    print("PING" + urllib.request.urlopen(
        "http://127.0.0.1:8085/naoqi/ping", timeout=5).read().decode())
except Exception as e:
    print("PING_ERR " + str(e))
'''


def _ping_once(client, runner):
    for interp in [runner, "/usr/bin/python3", "python3"]:
        out = run(client, "%s %s 2>&1" % (interp, PING_PATH), timeout=40)[1]
        for line in out.split("\n"):
            line = line.strip()
            if line.startswith("PING{"):
                return ("naoqi" in line), line[4:]
            if line.startswith("PING_ERR"):
                return False, line[9:].strip()
    out = run(client, "curl -s --max-time 5 http://127.0.0.1:8085/naoqi/ping")[1]
    return ("naoqi" in out), (out or "niciun raspuns")


def bridge_answers_on_robot(client, runner, asteptare=45):
    """Intreaba robotul, de pe robot, daca puntea raspunde.

    Incearca repetat: la pornire robotul se ridica in picioare (motion.wakeUp),
    ceea ce dureaza cateva secunde. Nu inseamna ca serverul e mort.

    Nu foloseste 'python -c', fiindca runpy3.sh este un script de shell care
    nu accepta acest argument. Scriem un fisier si il rulam.
    """
    write_remote_file(client, PING_PATH, PING_SRC)
    limita = time.time() + asteptare
    ultim = "niciun raspuns"
    incercare = 0
    while time.time() < limita:
        incercare += 1
        ok, ultim = _ping_once(client, runner)
        if ok:
            return True, ultim
        if incercare == 1:
            print("  inca nu raspunde, astept sa termine de pornit ...")
        time.sleep(4)
    return False, ultim


def install_autostart(client, password, runner):
    """Incearca, in ordine: systemd de sistem, systemd de utilizator, cron.

    Returneaza (metoda, detaliu).
    """
    has_systemd = run(client, "command -v systemctl")[0] == 0

    if has_systemd and password:
        unit = unit_text(runner, user_service=False)
        code, _ = sudo_run(
            client,
            "cat > %s << 'UNITEOF'\n%s\nUNITEOF" % (SYSTEM_UNIT, unit),
            password,
        )
        if code == 0:
            sudo_run(client, "systemctl daemon-reload", password)
            sudo_run(client, "systemctl enable %s" % SERVICE, password)
            sudo_run(client, "systemctl restart %s" % SERVICE, password)
            time.sleep(3)
            if is_running(client):
                return "systemd", "serviciu de sistem %s" % SERVICE
            print("   serviciul de sistem nu a pornit procesul, incerc alta metoda...")

    if has_systemd:
        write_remote_file(client, USER_UNIT, unit_text(runner, user_service=True))
        run(client, "systemctl --user daemon-reload")
        code_en, _ = run(client, "systemctl --user enable %s" % SERVICE)
        run(client, "systemctl --user restart %s" % SERVICE)
        if password:
            sudo_run(client, "loginctl enable-linger nao", password)
        lingering = run(client, "loginctl show-user nao -p Linger")[1].lower()
        time.sleep(3)
        if code_en == 0 and is_running(client):
            if "yes" in lingering:
                return "systemd-user", "serviciu de utilizator, pornire la boot activa"
            return "systemd-user-nolinger", "serviciu de utilizator, dar lipseste 'linger'"

    write_remote_file(client, WATCHDOG, watchdog_text(runner), executable=True)
    if run(client, "command -v crontab")[0] == 0:
        cron = "@reboot %s\n*/1 * * * * %s\n" % (WATCHDOG, WATCHDOG)
        code, _ = run(
            client,
            "(crontab -l 2>/dev/null | grep -v naochat_watchdog; printf %s) | crontab -"
            % shell_quote(cron),
        )
        if code == 0:
            run(client, WATCHDOG)
            time.sleep(3)
            if is_running(client):
                return "cron", "cron @reboot plus verificare din minut in minut"

    return None, "nu am gasit nici systemd, nici cron pe robot"


def remove_autostart(client, password):
    if password:
        sudo_run(client, "systemctl disable --now %s" % SERVICE, password)
        sudo_run(client, "rm -f %s" % SYSTEM_UNIT, password)
        sudo_run(client, "systemctl daemon-reload", password)
    run(client, "systemctl --user disable --now %s" % SERVICE)
    run(client, "rm -f %s" % USER_UNIT)
    run(client, "crontab -l 2>/dev/null | grep -v naochat_watchdog | crontab -")
    run(client, "pkill -f naofinal2.py")


# ------------------------------------------------------------------
# conectare
# ------------------------------------------------------------------
def connect(config, ip):
    user = config.get("robot_user") or "nao"
    password = config.get("robot_password") or os.environ.get("NAO_ROBOT_PASSWORD") or ""
    # Fara parola in config, incercam intai parola implicita a robotului ("nao").
    incercari = [password] if password else ["nao"]

    print("Ma conectez la %s@%s ..." % (user, ip))
    while True:
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        pw = incercari[-1]
        try:
            client.connect(ip, username=user, password=pw, timeout=10)
            return client, pw
        except paramiko.AuthenticationException:
            client.close()
            if len(incercari) >= 3 or not sys.stdin.isatty():
                print("Parola respinsa pentru %s@%s." % (user, ip))
                sys.exit(1)
            import getpass
            incercari.append(getpass.getpass("Parola pentru %s@%s: " % (user, ip)))
        except Exception as e:
            print("Nu m-am putut conecta: %s" % e)
            print("Verifica IP-ul si ca robotul e pornit si in aceeasi retea.")
            sys.exit(1)


def ask_ip(args):
    for a in args:
        if not a.startswith("--"):
            return a
    return input("IP-ul robotului: ").strip()


# ------------------------------------------------------------------
# comenzi
# ------------------------------------------------------------------
def cmd_status(client):
    import re
    running = is_running(client)
    print("")
    if running:
        print("Serverul RULEAZA (PID %s)." % running.split("\n")[0])
    else:
        print("Serverul NU ruleaza.")

    print("")
    print("--- Chei si credentiale ---")
    sursa = run(client, "cat %s 2>/dev/null" % REMOTE_SCRIPT)[1]
    m = re.search(r'GEMINI_API_KEY\s*=\s*"([^"]*)"', sursa)
    cheie = m.group(1) if m else ""
    if cheie:
        print("  cheia Gemini: PREZENTA (se termina in ...%s)" % cheie[-4:])
    else:
        print("  cheia Gemini: LIPSA -> robotul nu va raspunde la vorbire!")
        print("     Pune-o in config.json si ruleaza din nou 3_trimite_pe_robot")

    m = re.search(r'GOOGLE_CREDENTIALS_PATH\s*=\s*"([^"]*)"', sursa)
    cale = m.group(1) if m else ""
    if cale and run(client, "test -f %s" % shell_quote(cale))[0] == 0:
        marime = run(client, "stat -c %%s %s" % shell_quote(cale))[1].strip()
        print("  credentiale Google: OK (%s, %s octeti)" % (cale, marime))
    else:
        print("  credentiale Google: LIPSESC la %s" % (cale or "(necompletat)"))
        print("     Fara ele robotul nu aude si nu vorbeste.")

    print("")
    print("--- Ce spune serverul despre el ---")
    write_remote_file(client, PING_PATH.replace("ping", "stat"), '''import urllib.request
try:
    print("STAT" + urllib.request.urlopen(
        "http://127.0.0.1:8085/status", timeout=5).read().decode())
except Exception as e:
    print("STAT_ERR " + str(e))
''')
    for interp in ["/usr/bin/python3", "python3"]:
        out = run(client, "%s %s 2>&1" % (interp, PING_PATH.replace("ping", "stat")), timeout=30)[1]
        gasit = False
        for line in out.split("\n"):
            line = line.strip()
            if line.startswith("STAT{"):
                try:
                    d = json.loads(line[4:])
                    print("  conversatie pornita : %s" % d.get("active"))
                    print("  stare curenta       : %s" % d.get("state"))
                    print("  limba               : %s" % d.get("language"))
                    print("  evaluare autism     : %s" % d.get("autism_active"))
                except Exception:
                    print("  " + line[:200])
                gasit = True
                break
            if line.startswith("STAT_ERR"):
                print("  nu raspunde: %s" % line[9:])
                gasit = True
                break
        if gasit:
            break

    print("")
    print("--- Erori recente (vorbire, Google, Gemini) ---")
    erori = run(
        client,
        "grep -iE 'ERROR|WARN|exceptie|esuat|Eroare' /home/nao/nao_chat_advanced.log 2>/dev/null | tail -n 40",
    )[1]
    # Logul pastreaza si erorile de dinainte de ultima repornire; le aratam
    # doar pe cele de cand ruleaza serverul actual, ca sa nu sperie degeaba.
    pornit = ""
    if running:
        pid = running.split("\n")[0].strip()
        pornit = run(client, "date -d @$(stat -c %%Y /proc/%s) '+%%Y-%%m-%%d %%H:%%M:%%S' 2>/dev/null"
                     % pid)[1].strip()
    linii = [l for l in erori.split("\n") if l.strip()]
    if re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$", pornit):
        vechi = [l for l in linii if l[:19] < pornit]
        linii = [l for l in linii if l[:19] >= pornit]
        print("  (serverul ruleaza din %s%s)" % (
            pornit, "; %d erori mai vechi ascunse" % len(vechi) if vechi else ""))
    for l in linii[-12:]:
        print(l)
    if not linii:
        print("  (nicio eroare de cand a pornit serverul)")

    for label, cmd in [
        ("serviciu de sistem", "systemctl is-enabled %s 2>/dev/null" % SERVICE),
        ("serviciu de utilizator", "systemctl --user is-enabled %s 2>/dev/null" % SERVICE),
        ("cron", "crontab -l 2>/dev/null | grep -c naochat_watchdog"),
    ]:
        out = run(client, cmd)[1].strip()
        activ = out.isdigit() and int(out) > 0 if label == "cron" else out == "enabled"
        if activ:
            print("Pornire la boot: %s -> %s" % (label, "activa" if label == "cron" else out))

    holder = port_holder(client)
    print("Pe portul 8085: %s" % (holder or "nimic"))

    procese = run(client, "ps aux | grep -E 'naofinal2|nao_chat_server|launcher' | grep -v grep")[1]
    if procese:
        print("")
        print("Procese legate de server:")
        for linie in procese.split("\n")[:6]:
            print("  " + linie.strip()[:150])

    print("")
    print("Ultimele linii din log:")
    print(run(client, "tail -n 10 %s" % REMOTE_LOG)[1] or "  (log gol)")


def cmd_deploy(client, password, config, autostart):
    print("Ma uit ce e deja pe robot ...")
    existing = read_existing_robot_config(client)

    gemini = config.get("gemini_api_key", "").strip()
    if gemini:
        print("  cheia Gemini: o iau din config.json")
    elif existing["gemini"]:
        gemini = existing["gemini"]
        print("  cheia Gemini: o pastrez pe cea gasita in %s" % existing["sursa"])
    else:
        print("  Nu am cheie Gemini nici in config.json, nici pe robot.")
        if sys.stdin.isatty():
            gemini = input("  Lipeste cheia Gemini (se salveaza o singura data pe acest calculator; "
                           "Enter ca sa sari): ").strip()
            if gemini:
                config["gemini_api_key"] = gemini
                save_config(config)
        if not gemini:
            print("  ATENTIE: conversatia nu va functiona pana nu pui cheia in config.json.")

    local_key = resolve_local_google_key(config)

    if local_key and os.path.exists(local_key):
        google_path = REMOTE_KEY
        print("  credentiale Google: le trimit de pe calculator")
    else:
        google_path = find_google_key_on_robot(client, existing["google_path"])
        if google_path:
            print("  credentiale Google: folosesc fisierul deja de pe robot (%s)" % google_path)
        else:
            google_path = REMOTE_KEY
            print("  ATENTIE: nu am gasit credentialele Google nici local, nici pe robot.")
            print("           Vocea si ascultarea nu vor functiona.")

    print("Eliberez portul 8085 ...")
    run(client, "systemctl --user stop %s 2>/dev/null" % SERVICE)
    if password:
        sudo_run(client, "systemctl stop %s 2>/dev/null" % SERVICE, password)

    # Robotul poate porni la boot o versiune veche a serverului (prin autoload.ini
    # si launcher.py). Aceea ocupa portul 8085 si noul server nu mai poate porni.
    for name in OLD_SERVER_NAMES:
        run(client, "pkill -f %s" % name)
    run(client, "fuser -k 8085/tcp 2>/dev/null")
    time.sleep(2)

    holder = port_holder(client)
    if holder:
        print("  ATENTIE: portul 8085 e inca ocupat de: %s" % holder)
        if password:
            sudo_run(client, "fuser -k 8085/tcp", password)
            time.sleep(1)
            holder = port_holder(client)
        if holder:
            print("  Nu am reusit sa eliberez portul. Serverul nou nu va putea porni.")
    else:
        print("  portul 8085 e liber")

    print("Salvez o copie a versiunii vechi de pe robot ...")
    run(client, "cp %s %s.backup 2>/dev/null" % (REMOTE_SCRIPT, REMOTE_SCRIPT))

    print("Copiez naofinal2.py ...")
    write_remote_file(client, REMOTE_SCRIPT, prepare_script(gemini, google_path))
    for modul in ROBOT_MODULE:
        if os.path.exists(modul):
            print("Copiez %s ..." % os.path.basename(modul))
            with open(modul, encoding="utf-8") as f:
                write_remote_file(client, posixpath.join(REMOTE_DIR, os.path.basename(modul)), f.read())

    if local_key and os.path.exists(local_key):
        print("Copiez cheia Google ...")
        sftp = client.open_sftp()
        sftp.put(local_key, REMOTE_KEY)
        sftp.close()

    print("Caut interpretorul Python de pe robot ...")
    runner, info = detect_runner(client)
    print("Folosesc: %s" % runner)
    print("Verific pachetele Python de pe robot ...")
    info = ensure_python_packages(client, runner, info)

    print("Trimit fisierele audio ...")
    send_audio(client)

    if not autostart:
        print("Pornesc serverul (fara pornire la boot) ...")
        client.exec_command(
            "cd %s && nohup %s naofinal2.py >> %s 2>&1 &" % (REMOTE_DIR, runner, REMOTE_LOG)
        )
        time.sleep(4)
        method, detail = None, "dezactivat de tine prin --no-autostart"
    else:
        print("Instalez pornirea automata ...")
        method, detail = install_autostart(client, password, runner)
        if method is None and not is_running(client):
            print("  %s; pornesc serverul doar pentru acum" % detail)
            client.exec_command(
                "cd %s && nohup %s naofinal2.py >> %s 2>&1 &" % (REMOTE_DIR, runner, REMOTE_LOG)
            )
            time.sleep(4)
            _AVERTISMENTE.append("Robotul nu porneste serverul singur la boot (fara systemd/cron).")

    running = is_running(client)
    print("")
    if not running:
        print("Serverul NU a pornit. Ultimele linii din log:")
        print(run(client, "tail -n 20 %s" % REMOTE_LOG)[1])
        print(run(client, "tail -n 10 /home/nao/nao_chat_advanced.log")[1])
        return False

    print("Serverul ruleaza pe robot (PID %s)." % running.split("\n")[0])

    print("Verific ca puntea raspunde ...")
    ok, raspuns_punte = bridge_answers_on_robot(client, runner)
    if ok:
        print("  puntea NAOqi raspunde corect")
    else:
        print("")
        print("  PROBLEMA: serverul ruleaza, dar puntea nu raspunde.")
        print("  Raspuns primit: %s" % raspuns_punte[:300])
        holder = port_holder(client)
        if holder:
            print("  Pe portul 8085 este: %s" % holder)
        print("")
        print("  Ultimele linii din log:")
        print(run(client, "tail -n 20 %s" % REMOTE_LOG)[1])
        print("")
        print("  Cel mai probabil o versiune veche a serverului ocupa portul.")
        print("  Verifica pe robot ce porneste la boot:")
        print("    ssh nao@IP  ->  cat /home/nao/autoload.ini ; cat /home/nao/launcher.py")
        return False

    if method in ("systemd", "systemd-user"):
        print("Pornire la boot: DA (%s)." % detail)
        print("Se reporneste singur in ~10 secunde daca se opreste din greseala.")
    elif method == "systemd-user-nolinger":
        print("Pornire la boot: INCERT (%s)." % detail)
        print("Ruleaza o data pe robot:  sudo loginctl enable-linger nao")
    elif method == "cron":
        print("Pornire la boot: DA (%s)." % detail)
    else:
        print("Pornire la boot: NU (%s)." % detail)

    print("")
    print("Acum porneste aplicatia NAO Commander (scurtatura de pe desktop / din Applications).")


def cmd_test_chat(ip):
    """Trimite comanda de pornire exact cum o trimite dashboard-ul, direct de pe PC.

    Asa vedem daca problema e intre calculator si robot, sau in interfata web.
    """
    import urllib.request

    def cere(cale, timeout=6.0):
        url = "http://%s:8085%s" % (ip, cale)
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                return True, r.read().decode("utf-8", "replace")
        except Exception as e:
            return False, str(e)

    print("")
    print("1. Verific ca serverul raspunde ...")
    ok, raspuns = cere("/status")
    if not ok:
        print("   ESUAT: %s" % raspuns)
        print("   Calculatorul nu ajunge la robot pe portul 8085.")
        print("   Verifica firewall-ul Windows si ca sunteti pe aceeasi retea.")
        return
    print("   OK")

    print("2. Trimit /start (ca butonul din dashboard) ...")
    t0 = time.time()
    ok, raspuns = cere("/start")
    durata = time.time() - t0
    if not ok:
        print("   ESUAT dupa %.1fs: %s" % (durata, raspuns))
        return
    print("   OK, robotul a raspuns in %.2f secunde" % durata)

    print("3. Astept si verific daca robotul chiar a pornit conversatia ...")
    pornit = False
    for _ in range(6):
        time.sleep(1.5)
        ok, raspuns = cere("/status")
        if ok:
            try:
                d = json.loads(raspuns)
                if d.get("active"):
                    pornit = True
                    print("   conversatie pornita: True | stare: %s" % d.get("state"))
                    break
            except Exception:
                pass

    print("")
    if pornit:
        print("REZULTAT: partea PC -> robot functioneaza.")
        print("Robotul asculta acum. Vorbeste-i si urmareste LED-urile ochilor.")
        print("Daca din dashboard tot nu merge, problema e in interfata web.")
    else:
        print("REZULTAT: robotul a primit comanda dar nu a pornit conversatia.")
        print("Ruleaza 4_verifica_robot si uita-te la erorile recente.")

    print("")
    print("Opresc conversatia de test ...")
    cere("/stop")
    print("Gata.")


def main():
    args = sys.argv[1:]
    config = apply_env(load_config())
    ip = ask_ip(args)
    if not ip:
        print("Fara IP nu pot continua.")
        sys.exit(1)

    if "--test-chat" in args:
        cmd_test_chat(ip)
        return

    if "--ia-cheia" in args or "--get-key" in args:
        client, _ = connect(config, ip)
        try:
            gasit = read_existing_robot_config(client)
        finally:
            client.close()
        if not gasit["gemini"]:
            print("Nu am gasit nicio cheie Gemini pe robot.")
            return
        config["gemini_api_key"] = gasit["gemini"]
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2, ensure_ascii=False)
        print("Cheia Gemini a fost copiata de pe robot in config.json (...%s)."
              % gasit["gemini"][-4:])
        print("Acum poti folosi chat-ul din modul admin, fara robot.")
        return

    client, password = connect(config, ip)
    rezultat = None
    try:
        if "--ia-audio" in args:
            pull_audio(client)
        elif "--status" in args:
            cmd_status(client)
        elif "--stop" in args:
            print("Opresc serverul si dezactivez pornirea la boot ...")
            remove_autostart(client, password)
            time.sleep(1)
            still = is_running(client)
            print("Gata." if not still else "Procesul inca ruleaza (PID %s)." % still)
        else:
            rezultat = cmd_deploy(client, password, config, autostart="--no-autostart" not in args)
    finally:
        client.close()

    if rezultat is False:
        sys.exit(1)
    if _AVERTISMENTE:
        print("")
        print("Terminat, dar cu probleme:")
        for a in _AVERTISMENTE:
            print("  - " + a)
        sys.exit(4 if _ERORI_GRAVE else 3)


if __name__ == "__main__":
    main()
