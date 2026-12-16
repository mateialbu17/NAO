from flask import Flask, render_template, Response, request, jsonify
import time
import sys
import random
import re
import threading
import datetime
import os
import json
import urllib.request
import urllib.parse
import logging
import traceback
import shutil
import codecs
from logging.handlers import RotatingFileHandler

import cai
import setari

# Datele merg in dosarul utilizatorului cand aplicatia e instalata
# intr-un loc protejat, si raman langa cod in varianta portabila.
LOG_FILE = cai.fisier("nao_debug.log")
PROFILES_FILE = cai.fisier("autism_profiles.json")

logger = logging.getLogger("NAO")
logger.setLevel(logging.DEBUG)
handler = RotatingFileHandler(LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
handler.setLevel(logging.DEBUG)
formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
handler.setFormatter(formatter)
logger.addHandler(handler)
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(formatter)
logger.addHandler(console_handler)

# Nivelul de detaliu al logului se poate schimba din Setari -> Avansat.
_NIVELE_LOG = {"DEBUG": logging.DEBUG, "INFO": logging.INFO,
               "WARN": logging.WARNING, "ERROR": logging.ERROR}


def aplica_nivel_log():
    nivel = _NIVELE_LOG.get(setari.ia("avansat.nivel_log", "INFO"), logging.INFO)
    handler.setLevel(nivel)
    console_handler.setLevel(max(nivel, logging.INFO))


aplica_nivel_log()

def log(msg, level="INFO"):
    if level == "DEBUG":
        logger.debug(msg)
    elif level == "WARN":
        logger.warning(msg)
    elif level == "ERROR":
        logger.error(msg)
    else:
        logger.info(msg)

def log_exception(context, e):
    logger.error("[EXCEPTIE] %s: %s" % (context, str(e)))
    logger.error(traceback.format_exc())

AUDIO_FILES = {
    "guitar": "/home/nao/guitar.mp3", "sax": "/home/nao/sax.mp3",
    "zombie": "/home/nao/zombie.mp3", "disco": "/home/nao/disco.mp3",
    "squats": "/home/nao/workout.mp3", "taichi": "/home/nao/meditation.mp3",
    "dance_show": "/home/nao/song.mp3", "selfie": "/home/nao/camera.mp3",
    "dance_complex": "/home/nao/song2.mp3", "dance_kids": "/home/nao/funny_song.mp3"
}

# Porturile si pragurile vin din Setari. Erau valori fixe in cod, deci nu se
# puteau schimba fara editarea fisierului.
CHAT_SERVER_PORT = setari.ia("robot.port_server", 8085)
SONAR_OFFSET = 0.06
PROTECTION_THRESHOLD = setari.ia("implicite.prag_protectie", 0.35)
VOLUME_FILE = cai.fisier("last_volume.txt")
TIMINGS_FILE = cai.fisier("behavior_timings.json")

JOINT_NAMES = [
    "HeadYaw", "HeadPitch",
    "LShoulderPitch", "LShoulderRoll", "LElbowYaw", "LElbowRoll",
    "RShoulderPitch", "RShoulderRoll", "RElbowYaw", "RElbowRoll",
    "LHipYawPitch", "LHipRoll", "LHipPitch", "LKneePitch", "LAnklePitch", "LAnkleRoll",
    "RHipYawPitch", "RHipRoll", "RHipPitch", "RKneePitch", "RAnklePitch", "RAnkleRoll"
]

from nao_bridge import (ALProxy, BridgeError, bridge_available, bridge_status,
                        get_camera_frame, STATUS_MESSAGES, set_logger)

# Erorile puntii ajung in nao_debug.log. Fara asta dispar in blocurile
# "except: pass" din cod si nu se mai vede de ce nu a mers o comanda.
set_logger(log)

NAOQI_AVAILABLE = True

app = Flask(__name__)

# Sectiunea de setari sta in blueprint-ul ei, ca sa nu creasca app.py.
import rute_setari  # noqa: E402  (dupa definirea log-ului, are nevoie de el)
import sesiuni  # noqa: E402

rute_setari.set_logger(log)
app.register_blueprint(rute_setari.setari_bp)
sesiuni.set_logger(log)
app.register_blueprint(sesiuni.bp)
import ecran_elev  # noqa: E402
app.register_blueprint(ecran_elev.bp)
try:
    sesiuni.sterge_nesalvate()      # inregistrari ramase nesalvate de data trecuta
except Exception:
    pass

proxies = {
    "motion": None, "tts": None, "video": None, "memory": None,
    "audio": None, "leds": None, "behavior": None, "posture": None,
    "system": None, "sonar": None, "player": None, "life": None,
    "dialog": None, "asr": None, "face": None, "awareness": None, "tracker": None
}

robot_ip = ""
is_connected = False
NAO_PORT = setari.ia("robot.port_naoqi", 9559)
IP_HISTORY_FILE = cai.fisier("robot_history.txt")

control_lock = threading.Lock()
last_command_time = 0
current_move_cmd = {"x": 0.0, "y": 0.0, "t": 0.0}
control_loop_active = False
control_loop_thread = None
remote_mode = False
remote_mode_transition_in_progress = False
current_speed = setari.ia("implicite.viteza", 50) / 100.0
obstacle_detected = False
active_camera_id = 0

action_state = {"active": False, "name": "", "start_ts": 0, "duration": 0, "stop_flag": False}
voice_enabled = False
chat_logs = []
tickle_active = False
tracking_enabled = False
global_face_data = None

def load_profiles():

    for path in (PROFILES_FILE, PROFILES_FILE + ".bak"):
        if os.path.exists(path):
            try:
                with codecs.open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                log("Profile corupt la %s: %s" % (path, str(e)), "ERROR")
    return []

def save_profiles(profiles):

    try:
        data = json.dumps(profiles, indent=2, ensure_ascii=False).encode("utf-8")
    except Exception as e:
        log("Eroare serializare profile (nu am scris nimic): " + str(e), "ERROR")
        return
    try:

        tmp = PROFILES_FILE + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if os.path.exists(PROFILES_FILE):
            try:
                shutil.copy2(PROFILES_FILE, PROFILES_FILE + ".bak")
            except:
                pass
            os.remove(PROFILES_FILE)
        os.rename(tmp, PROFILES_FILE)
    except Exception as e:
        log("Eroare salvare profile: " + str(e), "ERROR")

# ============================================================
# MOD ADMIN (robot simulat)
# ============================================================
# Tot ce tine de modul admin sta in aceasta sectiune si in fisierele
# nao_simulator.py / gemini_client.py. Cand admin_mode este False,
# aplicatia se comporta exact ca inainte.

ADMIN_KEYWORDS = ("admin", "simulator", "demo")

# Pentru fila Sistem: cand s-a facut conectarea.
stare_sistem = {"conectat_la": None}

admin_mode = False
admin_chat_history = []
admin_chat_feed = []
admin_autism = {
    "activ": False, "faza": "idle", "index": 0,
    "raspunsuri": [], "rezultat": {}, "paused": False,
}


def connect_admin():
    """Porneste aplicatia cu robotul simulat."""
    global proxies, robot_ip, is_connected, voice_enabled, tracking_enabled
    global admin_mode, admin_chat_history, admin_chat_feed

    import nao_simulator

    log("=== MOD ADMIN: robot simulat, fara hardware ===")
    proxies = nao_simulator.construieste_proxyuri()
    robot_ip = "admin"
    is_connected = True
    admin_mode = True
    stare_sistem["conectat_la"] = time.time()
    voice_enabled = False
    tracking_enabled = False
    admin_chat_history = []
    admin_chat_feed = []
    admin_autism.update({"activ": False, "faza": "idle", "index": 0,
                         "raspunsuri": [], "rezultat": {}, "paused": False,
                         "etapa": "", "eroare": None,
                         "generatie": admin_autism.get("generatie", 0) + 1})
    try:
        proxies["motion"].post.wakeUp()
    except Exception:
        pass
    aplica_setari_implicite()
    return True, "Mod dezvoltator: robot simulat (NAO-SIMULAT)"


def admin_cadru_placeholder():
    """Imagine statica pentru fereastra camerei, cat timp nu exista robot."""
    from PIL import Image, ImageDraw
    import io
    img = Image.new("RGB", (320, 240), (17, 20, 24))
    d = ImageDraw.Draw(img)
    d.rectangle([8, 8, 311, 231], outline=(14, 165, 233))
    d.text((60, 100), "MOD ADMIN", fill=(14, 165, 233))
    d.text((42, 118), "camera indisponibila", fill=(130, 140, 150))
    d.text((30, 136), "vezi randarea 3D a robotului", fill=(130, 140, 150))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=70)
    return buf.getvalue()


def admin_status_dict():
    """Aceeasi forma ca /status de pe robot, ca interfata sa nu stie diferenta."""
    import gemini_client
    ultimul = admin_chat_feed[-1] if admin_chat_feed else {}
    return {
        "active": voice_enabled,
        "state": "LISTENING" if voice_enabled else "IDLE",
        "log": ultimul,
        "language": "RO",
        "threshold": 800,
        "autism_active": admin_autism["activ"],
        "autism_phase": admin_autism["faza"],
        "autism_q": min(admin_autism["index"] + 1, len(gemini_client.INTREBARI_AUTISM)),
        "autism_total": len(gemini_client.INTREBARI_AUTISM),
        "autism_result": admin_autism["rezultat"],
        "autism_paused": admin_autism["paused"],
        "autism_stage": admin_autism.get("etapa", ""),
        "autism_error": admin_autism.get("eroare"),
    }


def admin_chat_command(comanda):
    """Inlocuieste cererea HTTP catre robot cand lucram fara robot."""
    global admin_chat_history, admin_chat_feed
    if comanda == "start":
        admin_chat_history = []
        admin_chat_feed = []
        try:
            proxies["leds"].fadeRGB("FaceLeds", 0.0, 0.0, 1.0, 0.1)
        except Exception:
            pass
        log("Mod admin: conversatie pornita (scrie mesajele in fereastra de chat).")
    elif comanda == "stop":
        try:
            proxies["leds"].fadeRGB("FaceLeds", 1.0, 1.0, 1.0, 0.5)
        except Exception:
            pass
        log("Mod admin: conversatie oprita.")
    return True


def admin_spune(text):
    """Robotul simulat 'rosteste' textul: apare in randare si aprinde LED-urile."""
    try:
        proxies["tts"].say(text)
        proxies["leds"].fadeRGB("FaceLeds", 0.0, 1.0, 0.0, 0.1)
    except Exception:
        pass


def aplica_setari_implicite():
    """Duce valorile din Setari -> Comportamente implicite catre robot.

    Inainte, viteza, volumul, limba conversatiei si pragul microfonului se
    reseteau la fiecare pornire a aplicatiei si trebuiau potrivite din nou de
    fiecare data. Acum se aplica singure dupa conectare.
    """
    global current_speed, tracking_enabled
    implicite = setari.toate().get("implicite", {})

    with control_lock:
        current_speed = implicite.get("viteza", 50) / 100.0

    if proxies["audio"]:
        try:
            proxies["audio"].setOutputVolume(int(implicite.get("volum", 60)))
        except Exception as e:
            log("Nu am putut aplica volumul implicit: %s" % e, "WARN")

    if robot_ip and not admin_mode:
        for adresa in (
            "/set_language?lang=%s" % implicite.get("limba_conversatie", "RO"),
            "/set_threshold?val=%s" % int(implicite.get("prag_vad", 130)),
        ):
            try:
                urllib.request.urlopen(
                    "http://%s:%s%s" % (robot_ip, CHAT_SERVER_PORT, adresa), timeout=2.0)
            except Exception:
                pass  # serverul vechi de pe robot nu cunoaste rutele astea

    if implicite.get("face_tracking_auto"):
        try:
            enable_tracking_internal()
            tracking_enabled = True
        except Exception as e:
            log("Nu am putut porni urmarirea faciala automat: %s" % e, "WARN")


def connect_robot(ip):
    global proxies, robot_ip, is_connected, voice_enabled, tracking_enabled
    global admin_mode
    ip = str(ip).strip().replace("http://", "").replace("/", "")
    admin_mode = False

    # --- MOD ADMIN: robot simulat, fara hardware ---
    # Se activeaza scriind "admin" in loc de IP. Restul aplicatiei nu se schimba:
    # primeste aceleasi proxy-uri, doar ca ele raspund din memorie.
    if ip.lower() in ADMIN_KEYWORDS:
        return connect_admin()

    log("=== CONECTARE la IP: %s ===" % ip)
    status = bridge_status(ip)
    if status != "ok":
        msg = STATUS_MESSAGES.get(status, "Serverul de pe robot nu raspunde.")
        log("Conectare esuata (%s): %s" % (status, msg), "ERROR")
        return False, msg
    try:
        proxies["system"] = ALProxy("ALSystem", ip, NAO_PORT)
        name = proxies["system"].robotName()
        proxies["motion"] = ALProxy("ALMotion", ip, NAO_PORT)
        proxies["posture"] = ALProxy("ALRobotPosture", ip, NAO_PORT)
        proxies["tts"] = ALProxy("ALTextToSpeech", ip, NAO_PORT)
        proxies["video"] = ALProxy("ALVideoDevice", ip, NAO_PORT)
        proxies["memory"] = ALProxy("ALMemory", ip, NAO_PORT)
        proxies["behavior"] = ALProxy("ALBehaviorManager", ip, NAO_PORT)
        proxies["leds"] = ALProxy("ALLeds", ip, NAO_PORT)
        proxies["audio"] = ALProxy("ALAudioDevice", ip, NAO_PORT)
        try:
            proxies["player"] = ALProxy("ALAudioPlayer", ip, NAO_PORT)
        except:
            pass
        try:
            proxies["life"] = ALProxy("ALAutonomousLife", ip, NAO_PORT)
        except:
            pass
        try:
            proxies["sonar"] = ALProxy("ALSonar", ip, NAO_PORT)
        except:
            pass
        try:
            proxies["face"] = ALProxy("ALFaceDetection", ip, NAO_PORT)
        except:
            pass
        try:
            proxies["awareness"] = ALProxy("ALBasicAwareness", ip, NAO_PORT)
        except:
            pass
        try:
            proxies["tracker"] = ALProxy("ALTracker", ip, NAO_PORT)
        except:
            pass

        try:
            proxies["asr"] = ALProxy("ALSpeechRecognition", ip, NAO_PORT)
            proxies["asr"].pause(True)
        except:
            pass
        try:
            proxies["dialog"] = ALProxy("ALDialog", ip, NAO_PORT)
            proxies["dialog"].closeDialog()
        except:
            pass

        try:
            if proxies["life"]: proxies["life"].setState("interactive")
        except:
            pass

        robot_ip = ip
        is_connected = True
        stare_sistem["conectat_la"] = time.time()
        save_history(ip)
        send_chat_command("stop")
        voice_enabled = False
        tracking_enabled = False

        aplica_setari_implicite()

        log("=== CONECTARE REUSITA ===")
        return True, "Conectat: " + str(name)
    except Exception as e:
        is_connected = False
        log_exception("connect_robot", e)
        return False, str(e)

def native_silencer_watchdog():
    global voice_enabled, is_connected
    while True:
        if is_connected and voice_enabled:
            try:

                if proxies["dialog"]:
                    proxies["dialog"].closeDialog()
                if proxies["asr"]:
                    proxies["asr"].pause(True)
                    proxies["asr"].setAudioExpression(False)
                    proxies["asr"].setVisualExpression(False)
            except Exception:
                pass
        time.sleep(3.0)

t_silencer = threading.Thread(target=native_silencer_watchdog)
t_silencer.daemon = True
t_silencer.start()

def perform_action(act):
    if not is_connected: return
    log("--- ACTIUNE START: %s ---" % act)
    try:
        if act == 'stand':
            set_action_active("Ridicare", 12)
            proxies["motion"].wakeUp()
            proxies["posture"].goToPosture("Stand", 0.8)
            set_action_idle()

        elif act == 'sit':
            set_action_active("Asezare", 12)
            proxies["posture"].goToPosture("Sit", 0.8)
            set_action_idle()

        elif act == 'wave':
            set_action_active("Salut", 4)
            send_google_tts_command("Salut, sunt NAO!")
            proxies["behavior"].startBehavior("animations/Stand/Gestures/Hey_1")
            wait_safe(3)
            set_action_idle()

        elif act == 'shutdown':
            proxies["system"].shutdown()

        elif act == 'dance_show':
            set_action_active("Show Dans", 13)
            t_start = time.time()
            if proxies["motion"] and proxies["behavior"]:
                proxies["motion"].stopMove()
                proxies["posture"].goToPosture("Stand", 0.7)
                play_music_file("dance_show")
                for move in ["animations/Stand/Gestures/Wings_1", "animations/Stand/Emotions/Positive/Happy_4"]:
                    if action_state["stop_flag"]: break
                    try:
                        proxies["behavior"].runBehavior(move); wait_safe(0.5)
                    except:
                        pass
                stop_music()
                proxies["posture"].goToPosture("Stand", 0.5)
            if not action_state["stop_flag"]: log_action_time("dance_show", time.time() - t_start)
            set_action_idle()

        elif act == 'dance_complex':
            set_action_active("Dans Complex", 25)
            t_start = time.time()
            play_music_file("dance_complex")
            proxies["posture"].goToPosture("StandInit", 0.7)
            behaviors = [
                "animations/Stand/Emotions/Positive/Winner_1",
                "animations/Stand/Gestures/Excited_1",
                "animations/Stand/Emotions/Positive/Enthusiastic_1",
                "animations/Stand/Gestures/ShowSky_1"
            ]
            for b in behaviors:
                if action_state["stop_flag"]: break
                try:
                    proxies["behavior"].runBehavior(b)
                except:
                    pass
            stop_music()
            proxies["posture"].goToPosture("StandInit", 0.5)
            if not action_state["stop_flag"]: log_action_time("dance_complex", time.time() - t_start)
            set_action_idle()

        elif act == 'dance_kids':
            set_action_active("Dans Copii (Funny)", 20)
            t_start = time.time()
            play_music_file("dance_kids")
            proxies["posture"].goToPosture("StandInit", 0.7)
            behaviors = [
                "animations/Stand/Gestures/Hide_1",
                "animations/Stand/Emotions/Positive/Mocker_1",
                "animations/Stand/Emotions/Positive/Hysterical_1"
            ]
            for b in behaviors:
                if action_state["stop_flag"]: break
                try:
                    proxies["behavior"].runBehavior(b)
                except:
                    pass
            stop_music()
            proxies["posture"].goToPosture("StandInit", 0.5)
            if not action_state["stop_flag"]: log_action_time("dance_kids", time.time() - t_start)
            set_action_idle()

        elif act == 'handshake':
            set_action_active("Strangere de mana", 8)
            proxies["posture"].goToPosture("StandInit", 0.7)
            send_google_tts_command("Salut! Dă-mi mâna.")
            wait_safe(1.5)
            proxies["motion"].setAngles(["RShoulderPitch", "RShoulderRoll", "RElbowRoll", "RElbowYaw", "RHand"],
                                        [0.2, -0.1, 0.3, 0.5, 0.8], 0.2)
            wait_safe(2.5)
            for _ in range(3):
                if action_state["stop_flag"]: break
                proxies["motion"].setAngles("RShoulderPitch", 0.0, 0.3);
                wait_safe(0.3)
                proxies["motion"].setAngles("RShoulderPitch", 0.3, 0.3);
                wait_safe(0.3)
            send_google_tts_command("Îmi pare foarte bine de cunoștință!")
            proxies["posture"].goToPosture("StandInit", 0.5)
            set_action_idle()

        elif act == 'squats':
            set_action_active("10 Genoflexiuni", 52.83)
            t_start = time.time()
            play_music_file("squats")
            proxies["posture"].goToPosture("Stand", 0.8)
            proxies["motion"].setStiffnesses("Body", 1.0)
            for i in range(10):
                if not wait_safe(0.1): break
                proxies["posture"].goToPosture("Crouch", 1.0)
                if not wait_safe(0.5): break
                proxies["posture"].goToPosture("Stand", 1.0)
                if not wait_safe(0.5): break
            stop_music()
            if not action_state["stop_flag"]: log_action_time("squats", time.time() - t_start)
            set_action_idle()

        elif act == 'taichi':
            set_action_active("Tai Chi Zen", 21)
            t_start = time.time()
            play_music_file("taichi")
            proxies["posture"].goToPosture("Stand", 0.5)
            proxies["motion"].setStiffnesses("Body", 1.0)
            proxies["motion"].setAngles(["LShoulderPitch", "RShoulderPitch"], [-1.2, -1.2], 0.05)
            proxies["motion"].setAngles(["LElbowRoll", "RElbowRoll"], [-0.1, 0.1], 0.05)
            if not wait_safe(4.0): stop_music(); set_action_idle(); return
            proxies["motion"].setAngles(["LShoulderPitch", "RShoulderPitch"], [1.0, 1.0], 0.05)
            if not wait_safe(4.0): stop_music(); set_action_idle(); return
            proxies["motion"].setAngles(["LShoulderPitch", "RShoulderPitch"], [0.0, 0.0], 0.05)
            proxies["motion"].setAngles(["LShoulderRoll", "RShoulderRoll"], [1.3, -1.3], 0.05)
            proxies["motion"].setAngles(["HeadYaw"], [0.5], 0.05)
            if not wait_safe(4.0): stop_music(); set_action_idle(); return
            proxies["motion"].setAngles(["LShoulderRoll", "RShoulderRoll"], [0.0, 0.0], 0.05)
            proxies["motion"].setAngles(["LShoulderPitch", "RShoulderPitch"], [1.5, 1.5], 0.05)
            proxies["motion"].setAngles(["HeadYaw"], [0.0], 0.05)
            wait_safe(4.0)
            stop_music()
            proxies["posture"].goToPosture("Stand", 0.5)
            if not action_state["stop_flag"]: log_action_time("taichi", time.time() - t_start)
            set_action_idle()

        elif act == 'guitar':
            set_action_active("Concert Chitara", 20.0)
            t_start = time.time()
            play_music_file("guitar")
            proxies["posture"].goToPosture("Stand", 0.5)
            proxies["motion"].setStiffnesses("Body", 1.0)
            proxies["leds"].fadeRGB("FaceLeds", 1.0, 0.0, 0.0, 0.1)
            ln = ["LShoulderPitch", "LShoulderRoll", "LElbowYaw", "LElbowRoll", "LWristYaw"]
            la = [-0.1, 0.2, -1.5, -0.6, -1.5]
            proxies["motion"].setAngles(ln, la, 0.2)
            proxies["motion"].setAngles(["RShoulderPitch", "RShoulderRoll", "RElbowYaw", "RElbowRoll"],
                                        [0.8, 0.1, 1.5, 0.5], 0.2)
            if not wait_safe(1.0): stop_music(); set_action_idle(); return
            t_end = time.time() + 20.0
            while time.time() < t_end:
                if action_state["stop_flag"]: break
                proxies["motion"].setAngles(["RElbowRoll", "HeadPitch"] + ln, [0.8, 0.2] + la, 0.35);
                wait_safe(0.4)
                proxies["motion"].setAngles(["RElbowRoll", "HeadPitch"] + ln, [0.3, -0.1] + la, 0.35);
                wait_safe(0.4)
            stop_music()
            proxies["leds"].fadeRGB("FaceLeds", 1.0, 1.0, 1.0, 0.5)
            proxies["posture"].goToPosture("Stand", 0.5)
            set_action_idle()

        elif act == 'sax':
            set_action_active("Saxofon Jazz", 22.5)
            t_start = time.time()
            play_music_file("sax")
            proxies["posture"].goToPosture("Stand", 0.5)
            proxies["motion"].setStiffnesses("Body", 1.0)
            proxies["leds"].fadeRGB("FaceLeds", 0.0, 0.0, 1.0, 0.1)
            nm = ["LShoulderPitch", "LShoulderRoll", "LElbowYaw", "LElbowRoll", "LWristYaw", "RShoulderPitch",
                  "RShoulderRoll", "RElbowYaw", "RElbowRoll", "RWristYaw"]
            ag = [0.5, 0.1, -0.5, -1.5, -1.5, 0.5, -0.1, 0.5, 1.5, 0.0]
            proxies["motion"].setAngles(nm, ag, 0.2)
            if not wait_safe(1.5): stop_music(); set_action_idle(); return
            for i in range(6):
                if action_state["stop_flag"]: break
                proxies["motion"].setAngles(["HipRoll", "HeadRoll"], [0.20, -0.2], 0.08);
                wait_safe(1.5)
                proxies["motion"].setAngles(["HipRoll", "HeadRoll"], [-0.20, 0.2], 0.08);
                wait_safe(1.5)
            stop_music()
            proxies["leds"].fadeRGB("FaceLeds", 1.0, 1.0, 1.0, 0.5)
            proxies["posture"].goToPosture("Stand", 0.5)
            set_action_idle()

        elif act == 'zombie':
            set_action_active("Zombie Walk", 10.0)
            t_start = time.time()
            play_music_file("zombie")
            proxies["posture"].goToPosture("Stand", 0.8)
            proxies["motion"].setStiffnesses("Body", 1.0)
            proxies["motion"].setAngles(["LShoulderPitch", "RShoulderPitch"], [-0.1, -0.1], 0.2)
            proxies["motion"].setAngles(["LElbowRoll", "RElbowRoll"], [0.0, 0.0], 0.2)
            proxies["motion"].setAngles(["LHand", "RHand"], [0.5, 0.5], 0.2)
            wait_safe(1.5)
            proxies["motion"].moveToward(0.5, 0.0, 0.0)
            for i in range(10):
                if action_state["stop_flag"]: break
                proxies["motion"].setAngles(["LShoulderPitch", "RShoulderPitch"], [-0.1, -0.1], 0.5);
                wait_safe(1.0)
            proxies["motion"].stopMove()
            stop_music()
            proxies["posture"].goToPosture("Stand", 0.5)
            set_action_idle()

        elif act == 'selfie':
            set_action_active("Selfie", 5)
            play_music_file("selfie")
            proxies["posture"].goToPosture("Stand", 0.5)
            send_google_tts_command("Selfie!")
            proxies["motion"].setAngles(["RShoulderPitch", "RShoulderRoll", "RElbowRoll", "RHand"],
                                        [-0.5, -0.2, 1.5, 1.0], 0.2)
            wait_safe(2.0)
            send_google_tts_command("Cheese!")
            wait_safe(1.0)
            stop_music()
            proxies["posture"].goToPosture("Stand", 0.5)
            set_action_idle()

        elif act == 'disco':
            set_action_active("Disco", 8.03)
            t_start = time.time()
            play_music_file("disco")
            if proxies["leds"]:
                send_google_tts_command("Party!")
                for _ in range(20):
                    if action_state["stop_flag"]: break
                    r = random.random();
                    g = random.random();
                    b = random.random()
                    proxies["leds"].fadeRGB("FaceLeds", r, g, b, 0.1)
                    wait_safe(0.2)
                proxies["leds"].fadeRGB("FaceLeds", 1.0, 1.0, 1.0, 0.5)
            stop_music()
            set_action_idle()

    except Exception as e:
        log_exception("perform_action(%s)" % act, e)
        stop_music()
        set_action_idle()

def enable_tracking_internal():
    global tracking_enabled
    if not is_connected:
        return

    try:
        proxies["face"].subscribe("WebFaceTrack", 200, 0.0)
    except Exception as e:
        log("Abonare ALFaceDetection esuata: %s" % e, "WARN")

    life_state = ""
    if proxies["life"]:
        try:
            life_state = str(proxies["life"].getState())
        except Exception:
            pass

    # ALBasicAwareness face parte din abilitatile autonome. Serverul de pe robot
    # pune Autonomous Life pe "disabled" ca sa taie vocea nativa, iar in starea
    # asta startAwareness nu misca de fapt capul: apelul reuseste, dar nu se
    # intampla nimic. Inainte codul se oprea aici si nu mai incerca ALTracker,
    # care functioneaza independent de Autonomous Life.
    if life_state != "disabled" and proxies["awareness"]:
        try:
            proxies["awareness"].startAwareness()
            proxies["awareness"].setEngagementMode("FullyEngaged")
            proxies["awareness"].setTrackingMode("Head")
            proxies["awareness"].setStimulusDetectionEnabled("Sound", True)
            proxies["awareness"].setStimulusDetectionEnabled("Face", True)
            tracking_enabled = True
            log("Urmarire faciala: BasicAwareness activat.")
            return
        except Exception as e:
            log("BasicAwareness indisponibil (%s), incerc ALTracker." % e, "WARN")

    if proxies["tracker"]:
        try:
            if proxies["motion"]:
                try:
                    proxies["motion"].setStiffnesses("Head", 1.0)
                except Exception:
                    pass
            proxies["tracker"].registerTarget("Face", 0.15)
            proxies["tracker"].track("Face")
            tracking_enabled = True
            log("Urmarire faciala: ALTracker activat (Autonomous Life = %s)."
                % (life_state or "necunoscut"))
            return
        except Exception as e:
            log("ALTracker a esuat: %s" % e, "ERROR")

    tracking_enabled = False
    log("Urmarirea faciala nu a putut fi pornita.", "ERROR")

def disable_tracking_internal():
    global tracking_enabled
    if is_connected:
        try:
            proxies["face"].unsubscribe("WebFaceTrack")
        except:
            pass
        if proxies["awareness"]:
            try:
                proxies["awareness"].stopAwareness()
            except:
                pass
        if proxies["tracker"]:
            try:
                proxies["tracker"].stopTracker()
                proxies["tracker"].unregisterAllTargets()
            except:
                pass
        tracking_enabled = False

def face_memory_worker():
    global global_face_data
    while True:
        if is_connected and tracking_enabled and proxies["memory"]:
            try:
                global_face_data = proxies["memory"].getData("FaceDetected")
            except:
                global_face_data = None
        else:
            global_face_data = None
        time.sleep(0.1)

threading.Thread(target=face_memory_worker).start()

def remote_transition_worker(enable):
    global control_loop_active, control_loop_thread, remote_mode, remote_mode_transition_in_progress
    if not is_connected or not proxies["motion"]: return
    if remote_mode_transition_in_progress: return
    remote_mode_transition_in_progress = True
    try:
        if enable:
            if proxies["life"]:
                try:
                    proxies["life"].setState("disabled")
                except:
                    pass
            time.sleep(0.2)
            try:
                proxies["motion"].wakeUp()
                proxies["motion"].setStiffnesses("Body", 1.0)
                proxies["posture"].goToPosture("Stand", 0.5)
            except:
                pass
            with control_lock:
                remote_mode = True;
                control_loop_active = True
            control_loop_thread = threading.Thread(target=movement_control_loop)
            control_loop_thread.daemon = True
            control_loop_thread.start()
        else:
            with control_lock:
                control_loop_active = False;
                remote_mode = False
            time.sleep(0.4)
            try:
                proxies["motion"].stopMove()
            except:
                pass
            if proxies["life"]:
                try:
                    proxies["life"].setState("interactive")
                except:
                    pass
    finally:
        remote_mode_transition_in_progress = False

def movement_control_loop():
    global obstacle_detected
    while True:
        with control_lock:
            should_continue = control_loop_active and remote_mode
        if not should_continue or not is_connected: break
        try:
            if time.time() - last_command_time > 0.5:
                with control_lock:
                    current_move_cmd["x"] = 0.0;
                    current_move_cmd["y"] = 0.0;
                    current_move_cmd["t"] = 0.0
            obs_now = False
            if proxies["memory"]:
                try:
                    vals = proxies["memory"].getListData(
                        ["Device/SubDeviceList/US/Left/Sensor/Value", "Device/SubDeviceList/US/Right/Sensor/Value"])
                    if vals and len(vals) == 2:
                        sl, sr = vals[0], vals[1]
                        if sl and 0.01 < sl < PROTECTION_THRESHOLD: obs_now = True
                        if sr and 0.01 < sr < PROTECTION_THRESHOLD: obs_now = True
                except:
                    pass
            obstacle_detected = obs_now
            with control_lock:
                rx, ry, rt = current_move_cmd["x"], current_move_cmd["y"], current_move_cmd["t"]
                spd = current_speed
            fx, fy, ft = rx * spd, ry * spd, rt * spd
            if obs_now and fx > 0: fx = 0.0
            proxies["motion"].moveToward(fx, fy, ft)
            ht = 0.5 if rt > 0.1 else (-0.5 if rt < -0.1 else 0.0)
            try:
                proxies["motion"].setAngles(["HeadYaw"], [ht], 0.3)
            except:
                pass
        except:
            pass
        time.sleep(0.1)
    try:
        proxies["motion"].moveToward(0.0, 0.0, 0.0)
    except:
        pass

def tickle_monitor_loop():
    global tickle_active
    while True:
        if is_connected and tickle_active and proxies["memory"] and proxies["behavior"]:
            try:
                if proxies["behavior"].isBehaviorRunning("animations/Stand/Emotions/Positive/Laugh_1"):
                    time.sleep(0.5)
                    continue

                vals = proxies["memory"].getListData([
                    "Device/SubDeviceList/Head/Touch/Front/Sensor/Value",
                    "Device/SubDeviceList/Head/Touch/Middle/Sensor/Value",
                    "Device/SubDeviceList/Head/Touch/Rear/Sensor/Value"])

                if vals and len(vals) == 3:
                    if any(v and v > 0.5 for v in vals):
                        chat_busy = False
                        try:
                            url = "http://%s:%s/status" % (robot_ip, CHAT_SERVER_PORT)
                            resp = urllib.request.urlopen(url, timeout=0.5)
                            state = json.loads(resp.read().decode("utf-8")).get("state", "IDLE")
                            if state in ("LISTENING", "PROCESSING", "SPEAKING"): chat_busy = True
                        except:
                            pass

                        if not chat_busy:
                            proxies["behavior"].post.runBehavior("animations/Stand/Emotions/Positive/Laugh_1")
                            time.sleep(1.0)
            except Exception as e:
                pass
        time.sleep(0.2)

t_tickle = threading.Thread(target=tickle_monitor_loop)
t_tickle.daemon = True
t_tickle.start()

def poll_chat_logs_loop():
    global chat_logs, voice_enabled, is_connected
    while True:
        if is_connected and not admin_mode:
            try:
                url = "http://%s:%s/status" % (robot_ip, CHAT_SERVER_PORT)
                resp = urllib.request.urlopen(url, timeout=1.0)
                data = json.loads(resp.read().decode("utf-8"))
                remote_logs = data.get("logs", [])
                formatted_logs = []
                for l in remote_logs:
                    t_str = datetime.datetime.fromtimestamp(float(l["id"])).strftime("%H:%M:%S")
                    formatted_logs.append({"sender": l["sender"], "msg": l["msg"], "time": t_str, "id": str(l["id"])})
                chat_logs = formatted_logs

                if voice_enabled and not data.get("active", False) and not data.get("autism_active", False):
                    voice_enabled = False
            except:
                pass
        time.sleep(1.0)

t_poll = threading.Thread(target=poll_chat_logs_loop)
t_poll.daemon = True
t_poll.start()

def play_music_file(key_name):
    if not proxies["player"]: return
    path = AUDIO_FILES.get(key_name, "/home/nao/song.mp3")
    try:
        proxies["player"].stopAll()
        if proxies["audio"]:
            v = proxies["audio"].getOutputVolume()
            proxies["audio"].setOutputVolume(v)
        proxies["player"].post.playFile(path)
    except:
        pass

def stop_music():
    if proxies["player"]:
        try:
            proxies["player"].stopAll()
        except:
            pass

def log_action_time(name, duration):
    data = {}
    if os.path.exists(TIMINGS_FILE):
        try:
            with open(TIMINGS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except:
            pass
    data[name] = round(duration, 2)
    try:
        with open(TIMINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)
    except:
        pass

def save_volume_to_file(vol):
    try:
        with open(VOLUME_FILE, "w", encoding="utf-8") as f:
            f.write(str(vol))
    except:
        pass

def load_volume_from_file():
    try:
        if os.path.exists(VOLUME_FILE):
            with open(VOLUME_FILE, "r", encoding="utf-8") as f: return int(f.read().strip())
    except:
        pass
    return None

def save_history(ip):
    try:
        lines = []
        if os.path.exists(IP_HISTORY_FILE):
            with open(IP_HISTORY_FILE, "r", encoding="utf-8") as f: lines = f.readlines()
        lines = [l for l in lines if ip not in l]
        lines.append(ip + "\n")
        with open(IP_HISTORY_FILE, "w", encoding="utf-8") as f:
            f.writelines(lines)
    except:
        pass

def load_history():
    ips = []
    if os.path.exists(IP_HISTORY_FILE):
        try:
            with open(IP_HISTORY_FILE, "r", encoding="utf-8") as f:
                ips = [l.strip() for l in f.readlines()]
        except:
            pass
    return list(reversed(ips))

def send_chat_command(command):
    if admin_mode:
        return admin_chat_command(command)
    if not robot_ip:
        log("Comanda '%s' nu a fost trimisa: robot neconectat." % command, "ERROR")
        return False
    url = "http://%s:%s/%s" % (robot_ip, CHAT_SERVER_PORT, command)
    try:
        # 1 secunda era prea putin pe WiFi si comanda esua in tacere.
        urllib.request.urlopen(url, timeout=5.0)
        log("Comanda '%s' trimisa catre robot." % command)
        return True
    except Exception as e:
        log("Comanda '%s' catre %s a esuat: %s" % (command, url, e), "ERROR")
        return False

def send_google_tts_command(text):
    if not robot_ip: return False
    try:
        encoded_text = urllib.parse.quote(text)
        url = "http://%s:%s/say_custom?text=%s" % (robot_ip, CHAT_SERVER_PORT, encoded_text)
        urllib.request.urlopen(url, timeout=1.0)
        return True
    except:
        return False

def wait_safe(seconds):
    steps = int(seconds / 0.1)
    for _ in range(steps):
        if action_state["stop_flag"]: return False
        time.sleep(0.1)
    rem = seconds % 0.1
    if rem > 0: time.sleep(rem)
    if action_state["stop_flag"]: return False
    return True

def set_action_active(name, duration):
    action_state["active"] = True;
    action_state["name"] = name
    action_state["start_ts"] = time.time();
    action_state["duration"] = duration
    action_state["stop_flag"] = False

def set_action_idle():
    action_state["active"] = False;
    action_state["name"] = ""
    action_state["stop_flag"] = False

def proxy_req(endpoint):
    if not robot_ip: return jsonify({'status': 'err'})
    try:
        urllib.request.urlopen("http://%s:%s%s" % (robot_ip, CHAT_SERVER_PORT, endpoint), timeout=2.0)
        return jsonify({'status': 'ok'})
    except:
        return jsonify({'status': 'err'})

@app.route('/')
def index(): return render_template('index.html')

@app.route('/api/history')
def api_history(): return jsonify(load_history())

@app.route('/api/connect', methods=['POST'])
def api_connect():
    import admin_acces
    ip = (request.form.get('ip') or '').strip()

    if ip.lower() in ADMIN_KEYWORDS:
        # Daca nimeni nu a configurat o parola de admin la instalare, modul
        # admin pur si simplu nu exista. Raspundem exact ca pentru un robot
        # inexistent, ca sa nu se ghiceasca faptul ca ar fi ceva ascuns.
        if not admin_acces.este_activat():
            log("Cineva a incercat modul admin, dar nu e configurat.", "WARN")
            return jsonify({'status': 'error',
                            'msg': STATUS_MESSAGES['down']})

        parola = request.form.get('parola') or ''
        if not parola:
            return jsonify({'status': 'need_password',
                            'msg': 'Modul dezvoltator e protejat cu parolă: scrie-o mai sus.'})

        reusit, motiv = admin_acces.verifica(parola, request.remote_addr)
        if not reusit:
            log("Acces admin refuzat de la %s: %s" % (request.remote_addr, motiv), "WARN")
            asteptare = admin_acces.blocat(request.remote_addr)
            if asteptare:
                return jsonify({'status': 'error',
                                'msg': 'Prea multe incercari. Mai asteapta %d secunde.' % asteptare})
            return jsonify({'status': 'need_password', 'msg': 'Parola gresita.'})
        log("Acces admin acceptat de la %s." % request.remote_addr)

    s, m = connect_robot(ip)
    return jsonify({'status': 'ok' if s else 'error', 'msg': m})

@app.route('/api/disconnect', methods=['POST'])
def api_disconnect():
    global is_connected, voice_enabled, tracking_enabled
    if voice_enabled: send_chat_command("stop"); voice_enabled = False
    if remote_mode: remote_transition_worker(False)
    disable_tracking_internal()
    try:
        if proxies["asr"]: proxies["asr"].pause(False)
    except:
        pass
    is_connected = False
    return jsonify({'status': 'ok'})

@app.route('/api/telemetry')
def api_telemetry():
    data = {'sonar_left': 0, 'sonar_right': 0, 'current': 0, 'joints': {}, 'warnings': [], 'systems': {}}
    if not is_connected or not proxies["memory"]: return jsonify(data)
    try:
        keys = ["Device/SubDeviceList/US/Left/Sensor/Value", "Device/SubDeviceList/US/Right/Sensor/Value",
                "Device/SubDeviceList/Battery/Current/Sensor/Value", "Device/SubDeviceList/Battery/Charge/Sensor/Value",
                "Device/SubDeviceList/Head/Temperature/Sensor/Value"]
        for joint in JOINT_NAMES: keys.append("Device/SubDeviceList/" + joint + "/Temperature/Sensor/Value")
        vals = proxies["memory"].getListData(keys)
        if vals and len(vals) == len(keys):
            sl, sr, current, bat, cpu_temp = vals[0:5]
            data['sonar_left'] = round(max(0.0, (sl or 1.0) - SONAR_OFFSET), 2)
            data['sonar_right'] = round(max(0.0, (sr or 1.0) - SONAR_OFFSET), 2)
            data['current'] = round(current or 0.0, 2)
            if bat is not None and bat < 0.15: data['warnings'].append("CRITIC: Baterie <15%")
            if cpu_temp is not None and cpu_temp > 75: data['warnings'].append("HEAT: CPU " + str(cpu_temp) + "C")
            for i, joint in enumerate(JOINT_NAMES):
                temp = int(vals[5 + i]) if vals[5 + i] is not None else 0
                data['joints'][joint] = temp
                if temp > 75: data['warnings'].append("HEAT: " + joint + " " + str(temp) + "C")

        life_state = "unknown"
        if proxies["life"]:
            try:
                life_state = proxies["life"].getState()
            except:
                pass

        autism_active = False
        if admin_mode:
            autism_active = admin_autism["activ"]
        try:
            if admin_mode: raise RuntimeError("mod admin")
            resp = urllib.request.urlopen("http://%s:%s/status" % (robot_ip, CHAT_SERVER_PORT), timeout=0.5)
            status_json = json.loads(resp.read().decode("utf-8"))
            autism_active = status_json.get("autism_active", False)
        except:
            pass

        data['systems'] = {
            'autonomous_life': life_state,
            'face_tracking': tracking_enabled,
            'gemini_chat': voice_enabled,
            'tickle_sensor': tickle_active,
            'autism_active': autism_active
        }
    except:
        pass
    return jsonify(data)

@app.route('/api/update')
def api_update():
    bat, chg, vol = 0, False, 0
    if is_connected:
        if proxies["memory"]:
            try:
                vals = proxies["memory"].getListData(["Device/SubDeviceList/Battery/Charge/Sensor/Value",
                                                      "Device/SubDeviceList/Battery/Current/Sensor/Value"])
                if vals and len(vals) == 2:
                    v, c = vals[0], vals[1]
                    if v is not None: bat = int(v * 100) if v <= 1.0 else int(v)
                    if c is not None: chg = c > 0
            except:
                pass
        if proxies["audio"]:
            try:
                vol = proxies["audio"].getOutputVolume()
            except:
                pass
    elapsed = 0
    if action_state["active"]: elapsed = time.time() - action_state["start_ts"]
    return jsonify({
        'battery': bat, 'charging': chg, 'logs': chat_logs, 'voice_active': voice_enabled,
        'connected': is_connected, 'active_cam': "CAM", 'obs': obstacle_detected,
        'remote': remote_mode, 'volume': vol,
        'action': {'active': action_state["active"], 'name': action_state["name"],
                   'duration': action_state["duration"], 'elapsed': elapsed}
    })

ACTIUNI_CUNOSCUTE = {
    'stand', 'sit', 'wave', 'shutdown', 'dance_show', 'dance_complex',
    'dance_kids', 'handshake', 'squats', 'taichi', 'guitar', 'sax',
    'zombie', 'selfie', 'disco',
}

actiune_lock = threading.Lock()


@app.route('/api/action', methods=['POST'])
def api_action():
    act = (request.form.get('act') or '').strip()
    if not act:
        return jsonify({'status': 'error', 'msg': 'Nu am primit numele actiunii.'})
    if act not in ACTIUNI_CUNOSCUTE:
        return jsonify({'status': 'error', 'msg': 'Actiune necunoscuta: %s' % act})
    if not is_connected:
        return jsonify({'status': 'error', 'msg': 'Robot neconectat.'})

    # Marcam robotul ocupat AICI, sincron, sub lacat. Inainte, marcajul se
    # facea in firul de lucru, deci doua apasari rapide treceau amandoua de
    # verificare si porneau doua actiuni care se luptau pe aceleasi
    # articulatii ale robotului.
    with actiune_lock:
        if action_state["active"]:
            return jsonify({'status': 'busy', 'msg': 'Ruleaza deja o actiune!'})
        action_state["active"] = True
        action_state["name"] = act
        action_state["start_ts"] = time.time()
        action_state["duration"] = 0
        action_state["stop_flag"] = False

    t = threading.Thread(target=perform_action_sigur, args=(act,))
    t.daemon = True
    t.start()
    return jsonify({'status': 'ok'})


def perform_action_sigur(act):
    """Ruleaza actiunea si elibereaza robotul chiar daca apare o eroare.

    Fara asta, o exceptie neprinsa ar lasa action_state['active'] pe True
    pentru totdeauna si niciun buton nu ar mai porni nimic."""
    try:
        perform_action(act)
    except Exception as e:
        log_exception("actiunea %s" % act, e)
    finally:
        if action_state["active"]:
            set_action_idle()

@app.route('/api/stop_action', methods=['POST'])
def api_stop_action():
    if action_state["active"]:
        action_state["stop_flag"] = True
        if proxies["motion"]:
            try:
                proxies["motion"].stopMove()
            except:
                pass
        if proxies["player"]:
            try:
                proxies["player"].stopAll()
            except:
                pass
        return jsonify({'status': 'ok', 'msg': 'Oprire...'})
    return jsonify({'status': 'ok', 'msg': 'Nimic de oprit.'})

@app.route('/api/move_vector', methods=['POST'])
def api_move_vector():
    global last_command_time
    if not remote_mode: return jsonify({'status': 'err'})
    with control_lock:
        current_move_cmd["x"] = float(request.form.get('x', 0))
        current_move_cmd["y"] = float(request.form.get('y', 0))
        current_move_cmd["t"] = float(request.form.get('t', 0))
    last_command_time = time.time()
    return jsonify({'status': 'ok'})

@app.route('/api/toggle_protection', methods=['POST'])
def api_toggle_protection():
    st = (request.form.get('state') == 'true')
    threading.Thread(target=remote_transition_worker, args=(st,)).start()
    return jsonify({'status': 'ok'})

@app.route('/api/toggle_tickle', methods=['POST'])
def api_toggle_tickle():
    global tickle_active
    tickle_active = (request.form.get('state') == 'true')
    return jsonify({'status': 'ok'})

@app.route('/api/toggle_tracking', methods=['POST'])
def toggle_tracking():
    state = (request.form.get('state') == 'true')
    if not is_connected: return jsonify({'status': 'err'})
    if state:
        enable_tracking_internal()
    else:
        disable_tracking_internal()
    return jsonify({'status': 'ok'})

@app.route('/api/behaviors')
def api_behaviors():
    """Lista comportamentelor instalate pe robot.

    Ruta asta lipsea complet, desi interfata o apela: fila Sistem ramanea goala
    la fiecare deschidere si butonul Refresh nu facea nimic.
    """
    if not is_connected or not proxies["behavior"]:
        return jsonify([])
    try:
        nume = proxies["behavior"].getBehaviorNames()
        return jsonify(sorted(nume) if isinstance(nume, list) else [])
    except Exception as e:
        log("Nu am putut citi lista de behaviors: %s" % e, "WARN")
        return jsonify([])


@app.route('/api/run_behavior', methods=['POST'])
def api_run_behavior():
    """Porneste un behavior de pe robot. Lipsea, ca si /api/behaviors."""
    nume = (request.form.get('name') or '').strip()
    if not nume:
        return jsonify({'status': 'error', 'msg': 'Lipseste numele.'}), 400
    if not is_connected or not proxies["behavior"]:
        return jsonify({'status': 'error', 'msg': 'Robot neconectat.'}), 409
    try:
        # Numai comportamente pe care robotul le are instalate. Fara verificare,
        # orice text ajuns aici pleaca mai departe catre NAOqi.
        disponibile = proxies["behavior"].getBehaviorNames() or []
        if nume not in disponibile:
            return jsonify({'status': 'error',
                            'msg': 'Robotul nu are behavior-ul %r.' % nume}), 404
        proxies["behavior"].post.runBehavior(nume)
        log("Behavior pornit din fila Sistem: %s" % nume)
        return jsonify({'status': 'ok'})
    except Exception as e:
        log_exception("api_run_behavior", e)
        return jsonify({'status': 'error', 'msg': str(e)}), 500


@app.route('/api/settings', methods=['POST'])
def api_settings():
    global current_speed
    t = request.form.get('type')
    brut = request.form.get('val')
    try:
        f = float(brut)
        # "1e999" devine infinit, iar int(infinit) arunca OverflowError si
        # raspundea cu eroare 500 in loc de un mesaj civilizat.
        if f != f or f in (float("inf"), float("-inf")):
            raise ValueError("valoare in afara intervalului")
        v = int(f)
    except (TypeError, ValueError, OverflowError):
        # Inainte, orice text invalid devenea tacut 0: viteza 0 inseamna robot
        # care nu se misca, iar volum 0 inseamna robot mut, fara niciun mesaj.
        return jsonify({'status': 'error', 'msg': 'Valoare invalida: %r' % brut}), 400

    v = max(0, min(100, v))          # ambele setari sunt procente
    if t == 'speed':
        with control_lock:
            current_speed = float(v) / 100.0
    elif t == 'vol':
        if proxies["audio"]:
            try:
                proxies["audio"].setOutputVolume(v)
                save_volume_to_file(v)
            except Exception as e:
                log("Nu am putut seta volumul: %s" % e, "WARN")
                return jsonify({'status': 'error', 'msg': 'Robotul nu a acceptat volumul.'})
    else:
        return jsonify({'status': 'error', 'msg': 'Setare necunoscuta: %r' % t}), 400
    return jsonify({'status': 'ok', 'val': v})

@app.route('/api/say', methods=['POST'])
def api_say():
    text = request.form.get('text', '')
    if text: send_google_tts_command(text)
    return jsonify({'status': 'ok'})

@app.route('/api/toggle_voice', methods=['POST'])
def api_toggle_voice():
    global voice_enabled
    st = (request.form.get('state') == 'true')
    cmd = "start" if st else "stop"
    success = send_chat_command(cmd)
    if success:
        voice_enabled = st;
        return jsonify({'status': 'ok'})
    else:
        return jsonify({'status': 'error', 'msg': 'Eroare Chat Server'})

@app.route('/api/chat/start')
def chat_start():
    global voice_enabled
    if not robot_ip: return jsonify({'status': 'error', 'msg': 'Robot neconectat'})

    if admin_mode:
        admin_autism["activ"] = False
        admin_autism["faza"] = "idle"
    else:
        try:
            urllib.request.urlopen("http://%s:%s/autism/stop" % (robot_ip, CHAT_SERVER_PORT), timeout=2)
            log("Evaluare autism oprita automat la pornirea chat-ului normal.")
        except: pass
    if voice_enabled: send_chat_command("stop"); voice_enabled = False
    ok = send_chat_command("start")
    if ok:
        voice_enabled = True
        enable_tracking_internal()
        return jsonify({'status': 'ok'})
    return jsonify({
        'status': 'error',
        'msg': 'Serverul de pe robot nu a acceptat comanda de pornire. '
               'Ruleaza 4_verifica_robot ca sa vezi ce se intampla.'
    })

@app.route('/api/chat/stop')
def chat_stop():
    global voice_enabled
    send_chat_command("stop")
    disable_tracking_internal()
    voice_enabled = False
    return jsonify({'status': 'ok'})

# ============================================================
# INREGISTRAREA CU CAMERA ROBOTULUI
# ============================================================
# Robotul doar filmeaza (robot/screening_media.py). La finalul screeningului
# dashboard-ul descarca video-ul, sunetul si jurnalul, le aliniaza, analizeaza
# contactul vizual pe calculator si reface analiza Gemini cu el. Pana atunci
# interfata vede faza "analyzing", cu etapa curenta.
inreg_robot = None      # {"sid", "stare": inregistrare|lucru|gata, "etapa", "rezultat", "eroare"}


def _robot_get(cale, timeout=5):
    return urllib.request.urlopen("http://%s:%s%s" % (robot_ip, CHAT_SERVER_PORT, cale), timeout=timeout)


def _descarca_de_pe_robot(sid, nume, tinta, etapa):
    with _robot_get("/sesiune/%s/%s" % (sid, nume), timeout=20) as r, open(tinta + ".part", "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        primit = 0
        while True:
            bucata = r.read(256 * 1024)
            if not bucata:
                break
            f.write(bucata)
            primit += len(bucata)
            if total and nume == "video.avi":
                etapa("Se descarcă video-ul de pe robot (%d%%, %.0f MB)..." % (100 * primit / total, total / 1e6))
    os.replace(tinta + ".part", tinta)


def _raspunsuri_din_jurnal(sid):
    """Transcrierile raspunsurilor, in ordinea intrebarilor (din jurnalul robotului)."""
    jurnal = sesiuni._citeste(sid, "events.json", {}) or {}
    pe = {}
    for e in jurnal.get("events", []):
        m = re.match(r"^q(\d+)_answer$", e.get("name", ""))
        if m and (e.get("meta") or {}).get("transcript"):
            pe[int(m.group(1))] = e["meta"]["transcript"]
    return [pe[k] for k in sorted(pe)]


def _lucreaza_inreg_robot(st, rezultat_robot):
    import gemini_client
    import analiza
    sid = st["sid"]
    etapa = lambda text: st.update(etapa=text)
    rezultat, eroare = None, None
    try:
        # 1. fisierele sunt gata pe robot dupa ce se inchide jurnalul
        etapa("Se așteaptă înregistrarea de pe robot...")
        fisiere = {}
        for _ in range(40):
            try:
                info = (json.loads(_robot_get("/status", 3).read().decode("utf-8")).get("inregistrare") or {})
            except Exception:
                info = {}
            fisiere = info.get("fisiere") or {}
            if info.get("stare") == "eroare":
                raise RuntimeError("Robotul nu a putut filma: %s" % (info.get("mesaj") or "eroare necunoscuta"))
            if "events.json" in fisiere and "video.avi" in fisiere:
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("Robotul nu are fisierele inregistrarii (video.avi, events.json).")
        # 2. descarcarea
        dosar = sesiuni.cale(sid, "robot")
        os.makedirs(dosar, exist_ok=True)
        for nume in ("events.json", "audio.wav", "video.avi"):
            if nume in fisiere:
                _descarca_de_pe_robot(sid, nume, os.path.join(dosar, nume), etapa)
        try:
            _robot_get("/sesiune/%s/sterge" % sid, 5).read()       # pe robot nu mai ramane nimic
        except Exception:
            pass
        # 3. video redabil + evenimente pe timpul video-ului, apoi analiza video
        etapa("Se pregătește video-ul robotului...")
        ok, mesaj = sesiuni.finalizeaza_robot(sid, dosar, etapa)
        contact = None
        rezultate, motiv = sesiuni.asteapta_contactul(sid, etapa=etapa)
        if rezultate:
            contact = analiza.contact_pentru_evaluare(rezultate)
            contact["sesiune"] = sid
        else:
            eroare = "Contactul vizual nu a putut fi folosit: %s." % motiv
        # 4. analiza Gemini pe calculator, cu raspunsurile din jurnal si contactul vizual
        raspunsuri = _raspunsuri_din_jurnal(sid) or (rezultat_robot or {}).get("raspunsuri") or []
        if raspunsuri:
            etapa("Gemini analizează răspunsurile%s..." % (" și contactul vizual" if contact else ""))
            rezultat, err = gemini_client.analizeaza_autism(raspunsuri, contact)
            if err:
                eroare = "Analiza Gemini pe calculator a eșuat (%s); rămâne rezultatul robotului." % err
                rezultat = None
            elif rezultat:
                rezultat["raspunsuri"] = raspunsuri
                rezultat["sesiune"] = sid
        else:
            eroare = "Jurnalul robotului nu conține transcrierile răspunsurilor; rămâne rezultatul robotului."
        if not rezultat:
            rezultat = dict(rezultat_robot or {})
            rezultat["sesiune"] = sid
            if contact:
                contact = dict(contact, scor=None, motiv="analiza Gemini cu contactul vizual nu a rulat")
                rezultat["contact_vizual"] = contact
    except Exception as e:
        log("Inregistrarea robotului: %s" % e, "ERROR")
        eroare = "Înregistrarea robotului nu a putut fi folosită: %s" % e
        rezultat = dict(rezultat_robot or {})
        if os.path.isdir(sesiuni.cale(sid)) and not sesiuni._fisier_video(sid):
            sesiuni.sterge_dosarul(sid)
        else:
            rezultat["sesiune"] = sid
    if inreg_robot is st:
        st.update(stare="gata", rezultat=rezultat, eroare=eroare, etapa="")


def _cu_inregistrarea(d):
    """Completeaza starea venita de la robot cu etapele inregistrarii (daca exista)."""
    st = inreg_robot
    if not st:
        return d
    if st["stare"] == "inregistrare" and d.get("autism_phase") == "done":
        st["stare"] = "lucru"
        threading.Thread(target=_lucreaza_inreg_robot, args=(st, d.get("autism_result") or {}),
                         daemon=True).start()
    if st["stare"] == "inregistrare":
        info = d.get("inregistrare") or {}
        if info.get("stare") == "eroare" and not st.get("anuntat"):
            st["anuntat"] = True
            d["autism_error"] = "Camera robotului nu filmează: %s" % (info.get("mesaj") or "")
        elif not d.get("suport_inregistrare") and d.get("autism_active") and not st.get("anuntat"):
            st["anuntat"] = True
            d["autism_error"] = ("Serverul de pe robot e vechi și nu poate filma. "
                                 "Rulează „Trimite pe robot” din Setări, apoi reîncearcă.")
    elif st["stare"] == "lucru":
        d["autism_phase"] = "analyzing"
        d["autism_active"] = True
        d["autism_stage"] = st.get("etapa") or "Se analizează înregistrarea..."
    elif st["stare"] == "gata":
        d["autism_phase"] = "done"
        d["autism_result"] = st.get("rezultat") or d.get("autism_result") or {}
        if st.get("eroare"):
            d["autism_error"] = st["eroare"]
    return d


# ------------------------------------------------------------------
# Calibrarea contactului vizual (calibrare.py): pe robot sau cu camera laptopului
# ------------------------------------------------------------------
cal_robot = None   # {"sid", "protocol", "stare": inregistrare|lucru|gata|eroare, "etapa", "eroare"}


def _cal_stare():
    """Starea calibrarii pentru ecranul elevului si pentru dashboard."""
    import calibrare
    st = cal_robot
    if st is None:
        return calibrare.stare_publica()
    pasi = calibrare.protocol(st["protocol"])["pasi"]
    rob = {}
    if st["stare"] == "inregistrare" and robot_ip:
        try:
            rob = (json.loads(_robot_get("/status", 1.5).read().decode("utf-8")).get("calibrare") or {})
        except Exception:
            rob = st.get("ultima") or {}
        st["ultima"] = rob
        if rob.get("faza") == "gata" and rob.get("sid") == st["sid"]:
            st["stare"] = "lucru"
            sesiuni._actualizeaza_meta(st["sid"], salvata=True)   # o evaluare pornita imediat nu o mai sterge
            threading.Thread(target=_cal_finalizeaza_robot, args=(st,), daemon=True).start()
        elif rob.get("faza") in ("eroare", "oprit") and rob.get("sid") == st["sid"]:
            st.update(stare="eroare", eroare=rob.get("mesaj") or "calibrarea s-a oprit")
    i = rob.get("pas", -1) if st["stare"] == "inregistrare" else len(pasi) - 1
    pas = pasi[i] if 0 <= i < len(pasi) else None
    faza = {"inregistrare": rob.get("faza") or "pornire", "lucru": "procesare",
            "gata": "gata", "eroare": "eroare"}[st["stare"]]
    return {"activ": st["stare"] == "inregistrare", "faza": faza, "protocol": st["protocol"],
            "titlu": calibrare.protocol(st["protocol"])["titlu"], "pas": i, "total": len(pasi),
            "ecran": pas and pas["ecran"], "spune": pas and pas["spune"], "tinta": pas and pas["tinta"],
            "test": pas and pas["test"], "durata": pas and pas["durata"], "ramas": rob.get("ramas", 0),
            "voce_ecran": False, "generatie": rob.get("generatie", 0), "sid": st["sid"],
            "etapa": st.get("etapa"), "mesaj": st.get("eroare") or rob.get("mesaj"), "mod": "robot"}


ecran_elev.furnizor_stare = _cal_stare


def _cal_finalizeaza_robot(st):
    sid = st["sid"]
    etapa = lambda text: st.update(etapa=text)    # noqa: E731
    try:
        etapa("Se așteaptă înregistrarea de pe robot...")
        fisiere = {}
        for _ in range(40):
            try:
                info = (json.loads(_robot_get("/status", 3).read().decode("utf-8")).get("inregistrare") or {})
            except Exception:
                info = {}
            fisiere = info.get("fisiere") or {}
            if "events.json" in fisiere and "video.avi" in fisiere:
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("Robotul nu are fișierele calibrării (video.avi, events.json).")
        dosar = sesiuni.cale(sid, "robot")
        os.makedirs(dosar, exist_ok=True)
        for nume in ("events.json", "audio.wav", "video.avi"):
            if nume in fisiere:
                _descarca_de_pe_robot(sid, nume, os.path.join(dosar, nume), etapa)
        try:
            _robot_get("/sesiune/%s/sterge" % sid, 5).read()
        except Exception:
            pass
        sesiuni._actualizeaza_meta(sid, salvata=True)
        etapa("Se pregătește video-ul robotului...")
        sesiuni.finalizeaza_robot(sid, dosar, etapa)
        etapa("Calibrarea se analizează în pagina Sesiuni.")
        st["stare"] = "gata"
    except Exception as e:
        log("Calibrarea pe robot: %s" % e, "ERROR")
        st.update(stare="eroare", eroare=str(e))
        if os.path.isdir(sesiuni.cale(sid)) and not sesiuni._fisier_video(sid):
            sesiuni.sterge_dosarul(sid)


@app.route('/api/calibrare/protocoale')
def cal_protocoale():
    import calibrare
    return jsonify({n: {"titlu": p["titlu"], "descriere": p["descriere"], "pasi": len(p["pasi"]),
                        "durata": calibrare.durata_estimata(n)} for n, p in calibrare.PROTOCOALE.items()})


@app.route('/api/calibrare/stare')
def cal_stare():
    # ecran_voce: un ecran al elevului rosteste deja instructiunile (dashboard-ul nu le mai rosteste)
    return jsonify(dict(_cal_stare(), ecran_voce=ecran_elev.ecran_cu_voce(), voce_google=ecran_elev.voce_google()))


@app.route('/api/calibrare/start', methods=['POST'])
def cal_start():
    """mod=robot: robotul spune pasii si filmeaza. mod=webcam: pasii ruleaza pe laptop,
    in sesiunea webcam deja pornita din pagina (sid), iar ecranul elevului rosteste instructiunile."""
    import calibrare
    global cal_robot
    d = request.get_json(silent=True) or {}
    protocol = d.get("protocol") or "pacient"
    try:
        pasi = calibrare.pasi_pentru_robot(protocol)
    except ValueError as e:
        return jsonify({'status': 'error', 'msg': str(e)})
    if calibrare.STARE.get("activ") or (cal_robot and cal_robot["stare"] in ("inregistrare", "lucru")):
        return jsonify({'status': 'error', 'msg': 'O calibrare rulează deja.'})
    if d.get("mod") == "webcam":
        sid = d.get("sid")
        try:
            sesiuni.cale(sid)
        except (ValueError, TypeError):
            return jsonify({'status': 'error', 'msg': 'Sesiunea webcam nu există.'})
        sesiuni._actualizeaza_meta(sid, **calibrare.meta_sesiune(protocol))
        cal_robot = None

        def ruleaza():
            ok = calibrare.ruleaza_local(sid, protocol, sesiuni, voce_ecran=True)
            if ok:
                sesiuni._actualizeaza_meta(sid, salvata=True)
                sesiuni.termina("calibrare terminata")
            else:
                sesiuni.anuleaza("calibrare oprita")
        threading.Thread(target=ruleaza, daemon=True).start()
        return jsonify({'status': 'ok', 'sid': sid})
    if admin_mode or not robot_ip:
        return jsonify({'status': 'error', 'msg': 'Robotul nu e conectat: folosește camera laptopului.'})
    try:
        stare_rob = json.loads(_robot_get("/status", 3).read().decode("utf-8"))
    except Exception as e:
        return jsonify({'status': 'error', 'msg': 'Robotul nu răspunde: %s' % e})
    if not stare_rob.get("suport_calibrare"):
        return jsonify({'status': 'error', 'msg': 'Serverul de pe robot e vechi și nu știe calibrarea. '
                                                  'Rulează „Trimite pe robot” din Setări, apoi reîncearcă.'})
    sid = sesiuni.start_robot(d.get("profil_id"), d.get("profil"))
    sesiuni._actualizeaza_meta(sid, **calibrare.meta_sesiune(protocol))
    try:
        cerere = urllib.request.Request(
            "http://%s:%s/calibrare/start" % (robot_ip, CHAT_SERVER_PORT),
            data=json.dumps({"sesiune": sid, "pasi": pasi}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        r = json.loads(urllib.request.urlopen(cerere, timeout=5).read().decode("utf-8"))
        if r.get("status") != "ok":
            raise RuntimeError(r.get("msg") or "robotul a refuzat")
    except Exception as e:
        sesiuni.sterge_dosarul(sid)
        return jsonify({'status': 'error', 'msg': str(e)})
    cal_robot = {"sid": sid, "protocol": protocol, "stare": "inregistrare", "etapa": "", "eroare": None}

    def urmareste(st=cal_robot):
        # descarcarea porneste si daca nimeni nu are deschis dashboard-ul sau ecranul elevului
        while cal_robot is st and st["stare"] == "inregistrare":
            try:
                _cal_stare()
            except Exception:
                pass
            time.sleep(1.0)
    threading.Thread(target=urmareste, daemon=True).start()
    return jsonify({'status': 'ok', 'sid': sid})


@app.route('/api/calibrare/cadru', methods=['POST'])
def cal_cadru():
    """Un cadru din camera laptopului (JPEG), pentru pasii adaptivi ai calibrarii scurte.
    Raspunsul vine dupa cel putin ~0.18 s: asa pagina trimite cam 5 cadre pe secunda fara temporizatoare
    (care in browser incetinesc cand fereastra dashboard-ului e in spatele ecranului elevului)."""
    import calibrare
    t0 = time.time()
    try:
        t_client = float(request.headers.get("X-Timp") or 0) / 1000.0
    except ValueError:
        t_client = None
    try:
        rez = calibrare.primeste_cadru(request.get_data(cache=False), t_client)
    except Exception as e:
        rez = {"eroare": str(e)}
    if rez is None:
        return jsonify({'status': 'stop'})
    ramas = 0.18 - (time.time() - t0)
    if ramas > 0:
        time.sleep(ramas)
    return jsonify(dict(rez, status='ok'))


@app.route('/api/calibrare/stop', methods=['POST'])
def cal_stop():
    import calibrare
    global cal_robot
    if calibrare.STARE.get("activ"):
        calibrare.opreste_local()
    st, cal_robot = cal_robot, None
    if st and st["stare"] == "inregistrare":
        try:
            _robot_get("/calibrare/stop", 3).read()
        except Exception:
            pass
        sesiuni.sterge_dosarul(st["sid"])
    return jsonify({'status': 'ok'})


@app.route('/api/calibrare/profil/<profil_id>', methods=['GET', 'DELETE'])
def cal_profil(profil_id):
    import calibrare
    if request.method == 'DELETE':
        return jsonify({'status': 'ok', 'sters': calibrare.sterge_profil(profil_id)})
    # calibrarea folosita acum (fixata sau ultima calibrare scurta; validarile nu conteaza)
    return jsonify({'profil': calibrare.profil_inainte(profil_id, '99999999_999999')})


@app.route('/api/profiluri/<profil_id>/calibrari', methods=['GET', 'POST'])
def profil_calibrari(profil_id):
    """Calibrarile unui pacient: tabelul cu valorile generale si diferentele; POST alege calibrarea
    folosita ({"fixeaza": sid sau null}) sau da un nume uneia ({"sesiune": sid, "eticheta": "..."})."""
    import calibrare
    if request.method == 'POST':
        d = request.get_json(silent=True) or {}
        if 'fixeaza' in d:
            ok = calibrare.fixeaza_calibrarea(profil_id, d.get('fixeaza'))
        else:
            ok = calibrare.eticheteaza_calibrarea(profil_id, d.get('sesiune'), d.get('eticheta'))
        if not ok:
            return jsonify({'status': 'error', 'msg': 'Calibrarea nu există.'}), 404
    return jsonify(dict(calibrare.tabel_calibrari(profil_id), status='ok'))


@app.route('/api/ecran/retea', methods=['GET', 'POST', 'DELETE'])
def ecran_retea():
    """Serverul separat pentru tableta: doar ecranul elevului si fisa, cu cod."""
    if request.method == 'POST':
        try:
            return jsonify(dict(ecran_elev.porneste_retea(), status='ok'))
        except Exception as e:
            return jsonify({'status': 'error', 'msg': str(e)})
    if request.method == 'DELETE':
        return jsonify(ecran_elev.opreste_retea())
    return jsonify(ecran_elev.info_retea())


@app.route('/api/autism/start')
def autism_start():
    global voice_enabled, inreg_robot
    if not robot_ip: return jsonify({'status': 'error', 'msg': 'Robot neconectat'})
    try:

        if voice_enabled:
            send_chat_command("stop")
            voice_enabled = False
            log("Chat normal oprit automat la pornirea evaluarii autism.")
        if admin_mode:
            admin_porneste_autism()
            enable_tracking_internal()
        else:
            # pe robot, privirea spre copil o conduce chiar serverul de pe robot
            cale = "/autism/start"
            inreg_robot = None
            if request.args.get('inreg') == '1':
                sid = sesiuni.start_robot(request.args.get('profil_id'), request.args.get('profil'))
                inreg_robot = {"sid": sid, "stare": "inregistrare", "etapa": "", "rezultat": None, "eroare": None}
                cale += "?sesiune=" + sid
            urllib.request.urlopen("http://%s:%s%s" % (robot_ip, CHAT_SERVER_PORT, cale), timeout=3)
        return jsonify({'status': 'ok'})
    except Exception as e:
        return jsonify({'status': 'error', 'msg': str(e)})

@app.route('/api/autism/stop')
def autism_stop():
    if admin_mode:
        admin_autism["activ"] = False
        admin_autism["faza"] = "idle"
        admin_autism["paused"] = False
        sesiuni.anuleaza("evaluare oprita")
        disable_tracking_internal()
        return jsonify({'status': 'ok'})
    global inreg_robot
    sesiuni.anuleaza("evaluare oprita")
    st, inreg_robot = inreg_robot, None
    if st and st["stare"] != "gata":           # screening oprit: nu se pastreaza nimic
        sesiuni.sterge_dosarul(st["sid"])
        try:
            _robot_get("/sesiune/%s/sterge" % st["sid"], 3).read()
        except Exception:
            pass
    if robot_ip:
        try:
            urllib.request.urlopen("http://%s:%s/autism/stop" % (robot_ip, CHAT_SERVER_PORT), timeout=3)
        except:
            pass
    disable_tracking_internal()
    return jsonify({'status': 'ok'})

@app.route('/api/chat/status')
def chat_status():
    if admin_mode: return jsonify(admin_status_dict())
    if not robot_ip: return jsonify({'active': False, 'state': 'IDLE', 'log': {}})
    try:
        url = "http://%s:%s/status" % (robot_ip, CHAT_SERVER_PORT)
        resp = urllib.request.urlopen(url, timeout=1.0)
        return jsonify(_cu_inregistrarea(json.loads(resp.read().decode("utf-8"))))
    except:
        return jsonify({'active': False, 'state': 'IDLE', 'log': {}})

@app.route('/api/chat/threshold')
def chat_threshold():
    val = request.args.get('val', 500)
    if robot_ip:
        try:
            urllib.request.urlopen("http://%s:%s/set_threshold?val=%s" % (robot_ip, CHAT_SERVER_PORT, val), timeout=1.0)
        except:
            pass
    return jsonify({'status': 'ok'})

@app.route('/api/chat/language')
def chat_language():
    lang = request.args.get('lang', 'RO')
    if robot_ip:
        try:
            urllib.request.urlopen("http://%s:%s/set_language?lang=%s" % (robot_ip, CHAT_SERVER_PORT, lang), timeout=1.0)
        except:
            pass
    return jsonify({'status': 'ok'})

@app.route('/api/autism/status')
def autism_status():
    if admin_mode: return jsonify(admin_status_dict())
    if not robot_ip: return jsonify({'autism_active': False, 'autism_phase': 'idle', 'autism_result': {}})
    try:
        url = "http://%s:%s/status" % (robot_ip, CHAT_SERVER_PORT)
        resp = urllib.request.urlopen(url, timeout=1.0)
        data = _cu_inregistrarea(json.loads(resp.read().decode("utf-8")))
        return jsonify({
            'autism_stage': data.get('autism_stage', ''),
            'autism_error': data.get('autism_error'),
            'autism_active': data.get('autism_active', False),
            'autism_phase': data.get('autism_phase', 'idle'),
            'autism_q': data.get('autism_q', 0),
            'autism_total': data.get('autism_total', 10),
            'autism_result': data.get('autism_result', {}),
            'autism_paused': data.get('autism_paused', False),
            'state': data.get('state', 'IDLE'),
            'log': data.get('log', {})
        })
    except:
        return jsonify({'autism_active': False, 'autism_phase': 'idle', 'autism_result': {}})

@app.route('/api/profiles', methods=['GET'])
def get_profiles():
    return jsonify(load_profiles())

@app.route('/api/profiles', methods=['POST'])
def create_profile():
    # Accepta si JSON, si formular. Inainte, un tip gresit de continut
    # producea o pagina HTML de eroare in loc de un raspuns JSON, iar
    # interfata nu avea ce mesaj sa afiseze.
    data = request.get_json(silent=True) or request.form.to_dict()
    if not data:
        return jsonify({'status': 'error', 'msg': 'Nu am primit datele profilului.'}), 400
    if not (data.get('nume', '').strip() or data.get('prenume', '').strip()):
        return jsonify({'status': 'error',
                        'msg': 'Completeaza cel putin numele sau prenumele.'}), 400
    profiles = load_profiles()
    profile = {
        'id': int(time.time() * 1000),
        'nume': data.get('nume', ''),
        'prenume': data.get('prenume', ''),
        'varsta': data.get('varsta', ''),
        'created_at': time.strftime("%Y-%m-%d %H:%M:%S"),
        'evaluari': []
    }
    profiles.append(profile)
    save_profiles(profiles)
    return jsonify({'status': 'ok', 'profile': profile})

@app.route('/api/profiles/<int:profile_id>/evaluare', methods=['POST'])
def add_evaluare(profile_id):
    data = request.get_json()
    if not data: return jsonify({'status': 'error'}), 400
    profiles = load_profiles()
    for p in profiles:
        if p['id'] == profile_id:
            evaluare = {
                'data': time.strftime("%Y-%m-%d %H:%M:%S"),
                'scor_total': data.get('scor_total', 0),
                'procent': data.get('procent', 0),
                'nivel': data.get('nivel', ''),
                'scoruri_pe_intrebari': data.get('scoruri_pe_intrebari', []),
                'observatii': data.get('observatii', []),
                'mesaj_final': data.get('mesaj_final', ''),
                'transcriere': data.get('transcriere', [])
            }
            for camp in ('scor_maxim', 'scor_contact_vizual', 'contact_vizual', 'raspunsuri'):
                if data.get(camp) is not None:
                    evaluare[camp] = data[camp]
            sid = (data.get('contact_vizual') or {}).get('sesiune') or data.get('sesiune')
            if sid and sesiuni.marcheaza_salvata(sid, dict(evaluare, profil_id=profile_id)):
                evaluare['sesiune'] = sid
            p['evaluari'].append(evaluare)
            save_profiles(profiles)
            return jsonify({'status': 'ok', 'evaluare': evaluare})
    return jsonify({'status': 'error', 'msg': 'Profil negasit'}), 404

@app.route('/api/profiles/<int:profile_id>/chat', methods=['POST'])
def add_chat_log(profile_id):
    data = request.get_json()
    if not data: return jsonify({'status': 'error'}), 400
    profiles = load_profiles()
    for p in profiles:
        if p['id'] == profile_id:
            if 'chat_sessions' not in p:
                p['chat_sessions'] = []
            session = {
                'data': time.strftime("%Y-%m-%d %H:%M:%S"),
                'mesaje': data.get('mesaje', []),
                'durata': data.get('durata', '')
            }
            p['chat_sessions'].append(session)
            save_profiles(profiles)
            return jsonify({'status': 'ok'})
    return jsonify({'status': 'error', 'msg': 'Profil negasit'}), 404

@app.route('/api/switch_camera', methods=['POST'])
def api_switch_camera():
    global active_camera_id
    active_camera_id = 1 - active_camera_id
    return jsonify({'status': 'ok', 'cam_id': active_camera_id})

def _face_box():
    if not tracking_enabled:
        return None
    if not global_face_data or not isinstance(global_face_data, list) or len(global_face_data) < 2:
        return None
    faces = global_face_data[1]
    if not isinstance(faces, list) or not faces:
        return None
    shape = faces[0][0]
    if len(shape) < 4:
        return None
    return shape[-4], shape[-3], shape[-2], shape[-1]


# ------------------------------------------------------------------
# Fluxul video
#
# Inainte, fiecare fereastra deschisa pe dashboard cerea cadre separat de la
# robot, iar prima eroare de retea oprea fluxul definitiv: imaginea ramanea
# inghetata pana la reincarcarea paginii.
#
# Acum exista un singur fir care aduce cadre de la robot si le pune intr-un
# tampon. Toate ferestrele citesc din acelasi tampon, deci robotul e intrebat
# o singura data indiferent cate ferestre sunt deschise, iar o eroare de retea
# inseamna doar cateva cadre pierdute, nu un flux mort.
# ------------------------------------------------------------------
_video = {
    "cadru": None,        # ultimul cadru JPEG
    "numar": 0,           # creste la fiecare cadru nou; asa stiu cititorii ca e altul
    "eroare": "",
    "cititori": 0,
    "fir": None,
}
_video_lock = threading.Lock()
_video_cadru_nou = threading.Condition(_video_lock)


def _cadru_de_asteptare(mesaj):
    """Imagine desenata local, cand robotul nu trimite nimic."""
    from PIL import Image, ImageDraw
    import io
    img = Image.new("RGB", (320, 240), (17, 20, 24))
    d = ImageDraw.Draw(img)
    d.rectangle([8, 8, 311, 231], outline=(245, 158, 11))
    d.text((14, 108), mesaj[:44], fill=(245, 158, 11))
    d.text((14, 126), "incerc din nou...", fill=(130, 140, 150))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=70)
    return buf.getvalue()


def _deseneaza_chenar(kind, payload, box, calitate):
    """Adauga chenarul de urmarire faciala. Recomprima doar cand chiar e nevoie."""
    from PIL import Image, ImageDraw
    import io
    if kind == "jpeg":
        pil = Image.open(io.BytesIO(payload)).convert("RGB")
        w, h = pil.size
    else:
        w, h, raw = payload
        pil = Image.frombytes("RGB", (w, h), bytes(raw))
    if box:
        alpha, beta, size_x, size_y = box
        x = (w / 2.0) - (alpha / 1.06) * w
        y = (h / 2.0) + (beta / 0.83) * h
        dx = (size_x / 1.06) * w
        dy = (size_y / 0.83) * h
        ImageDraw.Draw(pil).rectangle(
            [x - dx / 2, y - dy / 2, x + dx / 2, y + dy / 2],
            outline="#0ea5e9", width=4)
    buf = io.BytesIO()
    pil.save(buf, format="JPEG", quality=int(calitate))
    return buf.getvalue()


def _fir_camera():
    """Aduce cadre de la robot cat timp cineva se uita la ele."""
    esecuri = 0
    while True:
        with _video_lock:
            if _video["cititori"] <= 0 or not is_connected or not robot_ip:
                _video["fir"] = None
                _video["cadru"] = None
                return

        video = setari.toate().get("video", {})
        fps = max(1, min(25, int(video.get("fps", 10))))
        calitate = int(video.get("calitate", 55))
        rezolutie = int(video.get("rezolutie", 1))
        inceput = time.time()

        try:
            kind, payload = get_camera_frame(
                robot_ip, active_camera_id,
                rezolutie=rezolutie, calitate=calitate)
            esecuri = 0
        except Exception as e:
            esecuri += 1
            # Primele incercari esuate nu merita un rand de log la fiecare
            # cadru: pe o retea aglomerata s-ar umple fisierul in cateva minute.
            if esecuri in (1, 10) or esecuri % 100 == 0:
                log("Camera nu raspunde (incercarea %d): %s" % (esecuri, e), "WARN")
            with _video_lock:
                _video["eroare"] = str(e)
                _video["cadru"] = _cadru_de_asteptare("camera nu raspunde")
                _video["numar"] += 1
                _video_cadru_nou.notify_all()
            time.sleep(min(3.0, 0.3 * esecuri))  # asteptare tot mai lunga
            continue

        if kind is None:
            time.sleep(0.3)
            continue

        box = _face_box()
        if kind == "jpeg" and box is None:
            cadru = payload            # merge asa cum a venit, fara recomprimare
        else:
            try:
                cadru = _deseneaza_chenar(kind, payload, box, calitate)
            except Exception as e:
                log("Nu am putut desena chenarul fetei: %s" % e, "WARN")
                cadru = payload if kind == "jpeg" else None
                if cadru is None:
                    continue

        with _video_lock:
            _video["cadru"] = cadru
            _video["numar"] += 1
            _video["eroare"] = ""
            _video_cadru_nou.notify_all()

        # Ritmul tine cont de cat a durat aducerea cadrului. Inainte era o
        # pauza fixa de 0.1s adaugata peste timpul de retea, deci fluxul era
        # mereu mai lent decat cel cerut.
        ramas = (1.0 / fps) - (time.time() - inceput)
        if ramas > 0:
            time.sleep(ramas)


def gen_frames():
    if not is_connected or not robot_ip:
        return
    if admin_mode:
        cadru = admin_cadru_placeholder()
        while is_connected and admin_mode:
            yield (b'--frame\r\nContent-Type: image/jpeg\r\n'
                   b'Content-Length: ' + str(len(cadru)).encode() + b'\r\n\r\n'
                   + cadru + b'\r\n')
            time.sleep(0.5)
        return

    with _video_lock:
        _video["cititori"] += 1
        if _video["fir"] is None:
            _video["fir"] = threading.Thread(target=_fir_camera, daemon=True)
            _video["fir"].start()
    vazut = -1
    try:
        while is_connected and robot_ip and not admin_mode:
            with _video_lock:
                if _video["numar"] == vazut:
                    # Asteptam un cadru nou in loc sa interogam intr-o bucla.
                    _video_cadru_nou.wait(timeout=5.0)
                cadru = _video["cadru"]
                vazut = _video["numar"]
            if not cadru:
                time.sleep(0.2)
                continue
            yield (b'--frame\r\nContent-Type: image/jpeg\r\n'
                   b'Content-Length: ' + str(len(cadru)).encode() + b'\r\n\r\n'
                   + cadru + b'\r\n')
    finally:
        with _video_lock:
            _video["cititori"] = max(0, _video["cititori"] - 1)
            _video_cadru_nou.notify_all()


@app.route('/video_feed')
def video_feed():
    return Response(gen_frames(),
                    mimetype='multipart/x-mixed-replace; boundary=frame',
                    headers={'Cache-Control': 'no-store, no-cache, must-revalidate',
                             'Pragma': 'no-cache'})

@app.route('/api/leds/state', methods=['POST'])
def set_led_state():
    state = request.form.get('state')
    if not is_connected or not proxies["leds"]: return jsonify({'status': 'err'})
    try:
        if state == 'listening':
            proxies["leds"].fadeRGB("FaceLeds", 0.0, 0.5, 1.0, 0.1)
        elif state == 'processing':
            proxies["leds"].fadeRGB("FaceLeds", 0.55, 0.0, 0.55, 0.1)
        elif state == 'speaking':
            proxies["leds"].fadeRGB("FaceLeds", 0.0, 1.0, 0.0, 0.1)
        elif state == 'idle':
            proxies["leds"].fadeRGB("FaceLeds", 0.0, 0.0, 0.0, 0.5)
        return jsonify({'status': 'ok'})
    except:
        return jsonify({'status': 'err'})

@app.route('/api/logs')
def api_logs():
    try:
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            content = f.read()
        return Response(content, mimetype='text/plain')
    except:
        return "Log gol.", 404

@app.route('/api/autism/pause', methods=['POST', 'GET'])
def autism_pause():
    sesiuni.pauza()
    if admin_mode:
        if admin_autism["activ"] and admin_autism["faza"] == "waiting_answer":
            admin_autism["paused"] = True
        return jsonify({'status': 'ok'})
    return proxy_req('/autism/pause')

@app.route('/api/autism/resume', methods=['POST', 'GET'])
def autism_resume():
    sesiuni.reluare()
    if admin_mode:
        admin_autism["paused"] = False
        return jsonify({'status': 'ok'})
    return proxy_req('/autism/resume')

@app.route('/api/profiles/delete/<prof_id>', methods=['GET', 'POST'])
def remove_profile_entry(prof_id):
    try:
        profiles = load_profiles()
        profiles = [p for p in profiles if str(p.get('id')) != str(prof_id)]
        save_profiles(profiles)
        return jsonify({'status': 'ok'})
    except Exception as e:
        return jsonify({'status': 'err', 'error': str(e)})

@app.route('/api/sesiuni/<sid>/reanalizeaza', methods=['POST'])
def reanalizeaza_sesiunea(sid):
    """Analiza Gemini din nou, cu raspunsurile salvate si contactul vizual
    procesat acum. Actualizeaza evaluarea din sesiune si din fisa profilului."""
    import gemini_client
    import analiza
    ev = sesiuni.citeste_evaluarea(sid)
    if not ev or not ev.get('raspunsuri'):
        return jsonify({'status': 'error', 'msg': 'Sesiunea nu are o evaluare salvată cu răspunsuri.'}), 400
    rez_video = sesiuni._citeste(sid, "rezultate.json", None)
    contact = None
    if rez_video:
        contact = analiza.contact_pentru_evaluare(rez_video)
        contact['sesiune'] = sid
    rezultat, eroare = gemini_client.analizeaza_autism(ev['raspunsuri'], contact)
    if eroare or not rezultat:
        return jsonify({'status': 'error', 'msg': 'Analiza Gemini a eșuat: %s' % (eroare or 'răspuns gol')})
    nou = dict(ev)
    for camp in ('scor_total', 'procent', 'nivel', 'scoruri_pe_intrebari', 'observatii', 'mesaj_final',
                 'scor_maxim', 'scor_contact_vizual', 'contact_vizual'):
        if camp in rezultat:
            nou[camp] = rezultat[camp]
        elif camp in ('scor_contact_vizual', 'contact_vizual'):
            nou.pop(camp, None)
    nou['reanalizat'] = time.strftime("%Y-%m-%d %H:%M:%S")
    sesiuni.scrie_evaluarea(sid, nou)
    profiles = load_profiles()
    for p in profiles:
        for i, e in enumerate(p.get('evaluari', [])):
            if e.get('sesiune') == sid:
                actualizata = dict(nou)
                actualizata.pop('profil_id', None)
                p['evaluari'][i] = actualizata
    save_profiles(profiles)
    return jsonify({'status': 'ok', 'evaluare': nou})


# ============================================================
# RUTE MOD ADMIN
# ============================================================
# Toate raspund cu eroare cand nu esti in mod admin, deci nu pot
# afecta functionarea cu robotul real.

def admin_porneste_autism():
    import gemini_client
    admin_autism.update({"activ": True, "faza": "waiting_answer", "index": 0,
                         "raspunsuri": [], "rezultat": {}, "paused": False,
                         "etapa": "", "eroare": None,
                         "generatie": admin_autism.get("generatie", 0) + 1})
    admin_chat_feed.append({"sender": "NAO", "msg": gemini_client.INTRO_AUTISM,
                            "user": "", "id": time.time(),
                            "autism_q": 1,
                            "autism_total": len(gemini_client.INTREBARI_AUTISM)})
    admin_spune(gemini_client.INTRO_AUTISM)
    prima = gemini_client.INTREBARI_AUTISM[0]
    # jurnalul sesiunii inregistrate (daca se inregistreaza): intro, intrebarea 1, raspunsul 1
    t = sesiuni.robotul_spune("intro", gemini_client.INTRO_AUTISM)
    t = sesiuni.robotul_spune("q1_ask", prima, dupa=t)
    sesiuni.inceput("q1_think", la=t)
    admin_chat_feed.append({"sender": "NAO", "msg": prima, "user": "", "id": time.time(),
                            "autism_q": 1,
                            "autism_total": len(gemini_client.INTREBARI_AUTISM)})
    log("Mod admin: evaluare autism pornita.")


@app.route('/admin/robot')
def admin_robot_view():
    if not admin_mode:
        return ("Randarea 3D este disponibila doar in modul admin. "
                "Deconecteaza-te si scrie 'admin' in loc de IP."), 403
    return render_template('admin_robot.html')


@app.route('/api/admin/state')
def admin_state():
    """Starea robotului simulat, pentru randarea 3D."""
    if not admin_mode:
        return jsonify({'admin': False})
    import nao_simulator
    st = nao_simulator.get_simulator().stare.instantaneu()
    st['admin'] = True
    st['actiune'] = {
        'activa': action_state["active"],
        'nume': action_state["name"],
        'durata': action_state["duration"],
        'scurs': (time.time() - action_state["start_ts"]) if action_state["active"] else 0,
    }
    st['remote'] = remote_mode
    st['chat'] = voice_enabled
    st['autism'] = admin_autism["activ"]
    return jsonify(st)


@app.route('/api/admin/info')
def admin_info():
    import admin_acces
    import gemini_client
    return jsonify({
        'admin': admin_mode and admin_acces.este_activat(),
        'cheie_gemini': gemini_client.cheie_disponibila(),
    })


@app.route('/api/admin/chat', methods=['POST'])
def admin_chat():
    """Trimite un mesaj scris catre Gemini, cu persona robotului."""
    global admin_chat_history
    if not admin_mode:
        return jsonify({'status': 'error', 'msg': 'Disponibil doar in modul admin.'})

    import gemini_client
    mesaj = (request.form.get('text') or '').strip()
    if not mesaj:
        return jsonify({'status': 'error', 'msg': 'Mesaj gol.'})

    # Daca evaluarea autism ruleaza, mesajul este raspuns la intrebarea curenta.
    if admin_autism["activ"]:
        if admin_autism["faza"] != "waiting_answer":
            return jsonify({'status': 'error', 'msg': 'Evaluarea se analizează; așteaptă rezultatul.'})
        if admin_autism["paused"]:
            return jsonify({'status': 'error', 'msg': 'Evaluarea e pe pauză.'})
        return admin_raspuns_autism(mesaj)

    admin_chat_feed.append({"sender": "NAO", "msg": "", "user": mesaj, "id": time.time()})
    try:
        proxies["leds"].fadeRGB("FaceLeds", 0.6, 0.0, 1.0, 0.1)
    except Exception:
        pass

    raspuns, model, eroare = gemini_client.raspunde(mesaj, admin_chat_history, "RO")
    if eroare:
        log("Mod admin, Gemini: %s" % eroare, "ERROR")
    else:
        admin_chat_history.append({"role": "user", "parts": [{"text": mesaj}]})
        admin_chat_history.append({"role": "model", "parts": [{"text": raspuns}]})
        if len(admin_chat_history) > 22:
            admin_chat_history = admin_chat_history[-22:]

    admin_chat_feed.append({"sender": "NAO", "msg": raspuns, "user": "", "id": time.time()})
    admin_spune(raspuns)
    return jsonify({'status': 'ok', 'raspuns': raspuns, 'model': model, 'eroare': eroare})


def admin_raspuns_autism(text):
    """Un raspuns scris la intrebarea curenta din evaluare."""
    import gemini_client
    intrebari = gemini_client.INTREBARI_AUTISM
    admin_autism["raspunsuri"].append(text)
    idx = admin_autism["index"]
    sesiuni.raspuns(idx + 1, text)
    admin_chat_feed.append({"sender": "NAO", "msg": "", "user": text, "id": time.time(),
                            "autism_q": idx + 1, "autism_total": len(intrebari)})

    if idx < len(intrebari) - 1:
        incurajare = gemini_client.INCURAJARI[idx % len(gemini_client.INCURAJARI)]
        admin_autism["index"] = idx + 1
        urmatoarea = intrebari[admin_autism["index"]]
        mesaj = incurajare + " " + urmatoarea
        admin_chat_feed.append({"sender": "NAO", "msg": mesaj, "user": "", "id": time.time(),
                                "autism_q": admin_autism["index"] + 1,
                                "autism_total": len(intrebari)})
        admin_spune(mesaj)
        n = admin_autism["index"] + 1
        t = sesiuni.robotul_spune("q%d_ask" % n, mesaj)
        sesiuni.inceput("q%d_think" % n, la=t)
        return jsonify({'status': 'ok', 'raspuns': mesaj, 'autism': True})

    final = "Multumesc pentru discutie! Ai fost minunat."
    sid = sesiuni.id_activ()          # sesiunea inregistrata, daca exista
    admin_autism["faza"] = "analyzing"
    admin_autism["etapa"] = ""
    admin_autism["eroare"] = None
    admin_spune(final)
    t = sesiuni.robotul_spune("outro", final)
    sesiuni.punct("session_end", la=t)
    sesiuni.termina("evaluare terminata")
    admin_chat_feed.append({"sender": "NAO", "msg": final, "user": "", "id": time.time(),
                            "autism_q": len(intrebari), "autism_total": len(intrebari)})
    # analiza ruleaza in fundal: cu inregistrare, asteapta intai contactul vizual
    generatie = admin_autism.get("generatie", 0)
    threading.Thread(target=_analiza_finala_admin,
                     args=(list(admin_autism["raspunsuri"]), sid, generatie), daemon=True).start()
    return jsonify({'status': 'ok', 'raspuns': final, 'autism': True})


def _analiza_finala_admin(raspunsuri, sid, generatie):
    """Analiza Gemini a evaluarii; cand sesiunea s-a inregistrat, prompt-ul
    contine si contactul vizual masurat din video."""
    import gemini_client
    import analiza
    oprita = lambda: admin_autism.get("generatie", 0) != generatie or admin_autism["faza"] != "analyzing"

    def etapa(text):
        if not oprita():
            admin_autism["etapa"] = text

    contact = None
    if sid:
        rezultate, motiv = sesiuni.asteapta_contactul(sid, etapa=etapa, anulat=oprita)
        if oprita():
            return
        if rezultate:
            contact = analiza.contact_pentru_evaluare(rezultate)
            contact["sesiune"] = sid
        else:
            log("Evaluare: fara contact vizual (%s); analizez doar raspunsurile." % motiv, "WARNING")
            admin_autism["eroare"] = "Contactul vizual nu a putut fi folosit: %s." % motiv
    etapa("Gemini analizează răspunsurile%s..." % (" și contactul vizual" if contact else ""))
    rezultat, eroare = gemini_client.analizeaza_autism(raspunsuri, contact)
    if oprita():
        return
    if rezultat:
        rezultat["raspunsuri"] = raspunsuri
        if sid:
            rezultat["sesiune"] = sid      # ca salvarea sa pastreze si video-ul
    if eroare:
        log("Mod admin, analiza autism: %s" % eroare, "ERROR")
        admin_autism["eroare"] = "Analiza Gemini a eșuat: %s" % eroare
    admin_autism["rezultat"] = rezultat
    admin_autism["etapa"] = ""
    admin_autism["faza"] = "done"
    admin_autism["activ"] = False
    if rezultat:
        admin_chat_feed.append({"sender": "NAO", "msg": "", "user": "", "id": time.time(),
                                "autism_result": rezultat})


@app.route('/api/admin/feed')
def admin_feed():
    """Toata conversatia din modul admin, pentru panoul de chat."""
    if not admin_mode:
        return jsonify({'mesaje': []})
    return jsonify({'mesaje': admin_chat_feed[-60:], 'autism': admin_autism["activ"]})


# ============================================================
# FILA SISTEM
# ============================================================
# Pe robotul real, fiecare valoare se citeste separat si orice esec lasa doar
# acel camp gol (None). In modul dezvoltator, valorile vin din simulator.

def _apel_sigur(functie, implicit=None):
    try:
        return functie()
    except Exception:
        return implicit


@app.route('/api/sistem')
def api_sistem():
    if not is_connected:
        return jsonify({'conectat': False})
    t0 = time.time()
    mem = proxies.get("memory")
    chei = ["Device/SubDeviceList/Battery/Charge/Sensor/Value",
            "Device/SubDeviceList/Battery/Current/Sensor/Value",
            "Device/SubDeviceList/Battery/Temperature/Sensor/Value",
            "Device/SubDeviceList/Head/Temperature/Sensor/Value"]
    chei += ["Device/SubDeviceList/%s/Temperature/Sensor/Value" % j for j in JOINT_NAMES]
    valori = _apel_sigur(lambda: mem.getListData(chei), None) if mem else None
    latenta = round((time.time() - t0) * 1000)
    if not valori or len(valori) != len(chei):
        valori = [None] * len(chei)

    if admin_mode:
        import nao_simulator
        resurse = nao_simulator.resurse_simulate()
    else:
        resurse = {}
        try:
            r = urllib.request.urlopen("http://%s:%s/sistem" % (robot_ip, CHAT_SERVER_PORT), timeout=0.8)
            resurse = json.loads(r.read().decode("utf-8"))
        except Exception:
            resurse = {}       # serverul vechi de pe robot nu are ruta asta

    def nr(v, zec=1):
        return round(float(v), zec) if isinstance(v, (int, float)) else None

    temperaturi = [(j, valori[4 + i]) for i, j in enumerate(JOINT_NAMES)
                   if isinstance(valori[4 + i], (int, float))]
    temperaturi.sort(key=lambda x: -x[1])

    sistem = proxies.get("system")
    viata = _apel_sigur(lambda: proxies["life"].getState(), None) if proxies.get("life") else None
    treaz = _apel_sigur(lambda: proxies["motion"].robotIsWakeUp(), None) if proxies.get("motion") else None
    in_rulare = _apel_sigur(lambda: proxies["behavior"].getRunningBehaviors(), []) if proxies.get("behavior") else []

    google = _apel_sigur(setari.cale_google_json, "")
    cheie_gemini = bool(_apel_sigur(lambda: setari._citeste_brut().get("gemini_api_key"), ""))

    conectat_la = stare_sistem.get("conectat_la")
    return jsonify({
        'conectat': True,
        'mod': 'dezvoltator' if admin_mode else 'robot',
        'robot': {
            'nume': _apel_sigur(lambda: sistem.robotName(), None) if sistem else None,
            'naoqi': _apel_sigur(lambda: sistem.systemVersion(), None) if sistem else None,
            'adresa': robot_ip,
            'conectat_de': int(time.time() - conectat_la) if conectat_la else None,
            'uptime': resurse.get('uptime'),
            'procese': resurse.get('procese'),
            'latenta_ms': latenta,
        },
        'resurse': {
            'baterie': nr(valori[0] * 100 if isinstance(valori[0], (int, float)) else None, 0),
            'curent': nr(valori[1], 2),
            'temp_baterie': nr(valori[2]),
            'temp_cpu': nr(valori[3]),
            'cpu': nr(resurse.get('cpu')),
            'ram': nr(resurse.get('ram')),
            'wifi': nr(resurse.get('wifi'), 0),
        },
        'articulatii_calde': [{'nume': j, 'temp': round(t, 1)} for j, t in temperaturi[:6]],
        'servicii': [
            {'id': 'motoare', 'nume': 'Motoare (rigiditate)', 'stare': None if treaz is None else bool(treaz),
             'detaliu': None if treaz is None else ('pornite' if treaz else 'oprite')},
            {'id': 'viata', 'nume': 'Autonomous Life', 'stare': None if viata is None else viata != 'disabled',
             'detaliu': viata},
            {'id': 'urmarire', 'nume': 'Urmărire față', 'stare': bool(tracking_enabled)},
            {'id': 'conversatie', 'nume': 'Conversație Gemini', 'stare': bool(voice_enabled)},
            {'id': 'gadilat', 'nume': 'Senzor gâdilat', 'stare': bool(tickle_active)},
            {'id': 'remote', 'nume': 'Deplasare activă', 'stare': bool(remote_mode)},
            {'id': 'punte', 'nume': 'Server pe robot (punte NAOqi)', 'stare': True if admin_mode else
             _apel_sigur(lambda: bridge_status(robot_ip, 0.8) == "ok", None)},
            {'id': 'gemini', 'nume': 'Cheie Gemini (calculator)', 'stare': cheie_gemini,
             'detaliu': 'prezenta' if cheie_gemini else 'lipsa'},
            {'id': 'google', 'nume': 'Cheie Google STT/TTS (calculator)', 'stare': bool(google),
             'detaliu': 'prezenta' if google else 'lipsa'},
        ],
        'comportamente_active': in_rulare if isinstance(in_rulare, list) else [],
    })


@app.route('/api/sistem/actiune', methods=['POST'])
def api_sistem_actiune():
    """Comenzi rapide din fila Sistem. Lista e inchisa: nu se poate apela orice."""
    if not is_connected:
        return jsonify({'status': 'error', 'msg': 'Robot neconectat.'})
    act = (request.form.get('act') or '').strip()
    valoare = (request.form.get('valoare') or '').strip()

    def ruleaza():
        try:
            if act == 'trezeste':
                proxies["motion"].wakeUp()
            elif act == 'repaus':
                proxies["motion"].rest()
            elif act == 'viata' and valoare in ('disabled', 'solitary', 'interactive', 'safeguard'):
                proxies["life"].setState(valoare)
            log("Sistem: %s %s" % (act, valoare))
        except Exception as e:
            log("Sistem: %s a esuat: %s" % (act, e), "WARN")

    if act not in ('trezeste', 'repaus', 'viata'):
        return jsonify({'status': 'error', 'msg': 'Comanda necunoscuta.'})
    threading.Thread(target=ruleaza, daemon=True).start()
    return jsonify({'status': 'ok'})


# ============================================================
# OPRIRE AUTOMATA cand se inchide ultima fila
# ============================================================
# Fiecare fila deschisa (dashboard-ul, fereastra 3D) trimite un semnal la
# 10 secunde si, cand se inchide, un "plec" (navigator.sendBeacon). Daca nu
# mai ramane nicio fila, dupa o scurta pauza (cat sa nu se opreasca la un
# simplu refresh) robotul e lasat in siguranta si procesul se inchide.
#
# Se activeaza doar cand aplicatia e pornita din scurtatura (porneste.py).
# Rulata cu "python app.py", ramane pornita ca pana acum.

PREZENTA = {"activ": False, "file": {}, "vazut": False}
_lock_prezenta = threading.Lock()
GRATIE_INCHIDERE = 8      # s de la inchiderea ultimei file pana la oprire
FARA_SEMNAL = 180         # s fara semnal => fila e considerata inchisa
# (browserele rar trimit semnale din filele din fundal, cel mult o data pe minut)


@app.route('/api/prezenta', methods=['POST'])
def api_prezenta():
    fila = (request.form.get('fila') or '')[:64]
    if fila:
        with _lock_prezenta:
            if request.form.get('plec') == '1':
                PREZENTA["file"].pop(fila, None)
            else:
                PREZENTA["file"][fila] = time.monotonic()
                PREZENTA["vazut"] = True
    return ('', 204)


def _lucru_in_desfasurare():
    """Nu oprim aplicatia in mijlocul unei procesari, instalari sau actiuni pe robot."""
    if action_state.get("active"):
        return "o actiune pe robot"
    if any(t.is_alive() for t in sesiuni._in_lucru.values()):
        return "procesarea unei sesiuni"
    if sesiuni._instalare.get("stare") == "lucru":
        return "instalarea motorului de analiza"
    return None


def inchide_curat():
    """Lasa robotul intr-o stare sigura inainte de oprire (ca la Deconectare)."""
    global voice_enabled
    if not is_connected or admin_mode:
        return
    for pas in (lambda: send_chat_command("stop") if voice_enabled else None,
                lambda: remote_transition_worker(False) if remote_mode else None,
                lambda: proxies["motion"].stopMove() if proxies["motion"] else None,
                disable_tracking_internal):
        try:
            pas()
        except Exception:
            pass
    voice_enabled = False


def _veghe_prezenta():
    ultim_tic = time.monotonic()
    fara_file_din = None
    amanat_pentru = None
    while True:
        time.sleep(1)
        acum = time.monotonic()
        if acum - ultim_tic > 30:
            # calculatorul a dormit: filele n-au avut cum sa trimita semnale
            with _lock_prezenta:
                for k in PREZENTA["file"]:
                    PREZENTA["file"][k] = acum
            fara_file_din = None
        ultim_tic = acum

        with _lock_prezenta:
            for k, t in list(PREZENTA["file"].items()):
                if acum - t > FARA_SEMNAL:
                    del PREZENTA["file"][k]
            deschise, vazut = len(PREZENTA["file"]), PREZENTA["vazut"]
        if deschise or not vazut:
            fara_file_din = None
            continue
        if fara_file_din is None:
            fara_file_din = acum
        if acum - fara_file_din < GRATIE_INCHIDERE:
            continue
        motiv = _lucru_in_desfasurare()
        if motiv:
            if amanat_pentru != motiv:
                log("Nicio fila deschisa, dar astept sa se termine %s." % motiv)
                amanat_pentru = motiv
            continue
        log("Nicio fila deschisa: aplicatia se opreste.")
        inchide_curat()
        logging.shutdown()
        os._exit(0)


def porneste_oprirea_automata():
    if PREZENTA["activ"]:
        return
    PREZENTA["activ"] = True
    threading.Thread(target=_veghe_prezenta, daemon=True).start()


@app.route('/api/ping')
def api_ping():
    """Semnatura aplicatiei. porneste.py o foloseste ca sa deosebeasca serverul
    nostru de alt program de pe acelasi port (pe macOS, portul 5000 e luat de
    AirPlay Receiver, care raspunde cu 403). Versiunea ii spune daca serverul
    pornit e unul vechi, ramas de dinainte de o actualizare."""
    return jsonify({'app': 'nao-commander', 'versiune': cai.VERSIUNE})


@app.route('/api/oprire', methods=['POST'])
def api_oprire():
    """Opreste aplicatia. Doar de pe acest calculator: porneste.py o cheama
    cand gaseste pornita o versiune veche, ca sa porneasca cea noua."""
    if request.remote_addr not in ('127.0.0.1', '::1'):
        return jsonify({'status': 'error'}), 403

    def mai_tarziu():
        time.sleep(0.4)
        log("Oprire ceruta de o versiune noua a aplicatiei.")
        inchide_curat()
        logging.shutdown()
        os._exit(0)
    threading.Thread(target=mai_tarziu, daemon=True).start()
    return jsonify({'status': 'ok'})


if __name__ == '__main__':
    # Inainte, aplicatia asculta pe 0.0.0.0, adica oricine din aceeasi retea
    # putea deschide dashboard-ul si comanda robotul, fara nicio parola. Acum
    # asculta doar local; accesul din retea se activeaza explicit din
    # Setari -> Robot si retea, cu avertismentul de acolo.
    gazda = '0.0.0.0' if setari.ia("robot.acces_retea", False) else '127.0.0.1'
    port = setari.ia("robot.port_dashboard", 5000)
    log("Dashboard pe http://%s:%d" % (gazda, port))
    try:
        # vocea romaneasca a calibrarii (Google, ca pe robot): frazele se genereaza o data, in fundal
        import calibrare as _cal
        import voce as _voce
        _voce.pregateste(_cal.fraze())
    except Exception as _e:
        log("Vocea Google pentru calibrare nu s-a pregatit: %s" % _e, "WARNING")
    app.run(host=gazda, port=port, threaded=True)
