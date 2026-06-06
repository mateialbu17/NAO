# -*- coding: utf-8 -*-
# NAO WEB COMMANDER v85.0 - THE ULTIMATE NATIVE SILENCER

from flask import Flask, render_template, Response, request, jsonify
import time
import sys
import random
import threading
import datetime
import os
import json
import urllib
import urllib2
import logging
import traceback
from logging.handlers import RotatingFileHandler

LOG_FILE = "nao_debug.log"
PROFILES_FILE = "autism_profiles.json"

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

CHAT_SERVER_PORT = 8085
SONAR_OFFSET = 0.06
PROTECTION_THRESHOLD = 0.35
VOLUME_FILE = "last_volume.txt"
TIMINGS_FILE = "behavior_timings.json"

JOINT_NAMES = [
    "HeadYaw", "HeadPitch",
    "LShoulderPitch", "LShoulderRoll", "LElbowYaw", "LElbowRoll",
    "RShoulderPitch", "RShoulderRoll", "RElbowYaw", "RElbowRoll",
    "LHipYawPitch", "LHipRoll", "LHipPitch", "LKneePitch", "LAnklePitch", "LAnkleRoll",
    "RHipYawPitch", "RHipRoll", "RHipPitch", "RKneePitch", "RAnklePitch", "RAnkleRoll"
]

current_folder = os.path.dirname(os.path.abspath(__file__))
parent_folder = os.path.dirname(current_folder)
if parent_folder not in sys.path: sys.path.append(parent_folder)

try:
    from naoqi import ALProxy

    NAOQI_AVAILABLE = True
except ImportError:
    NAOQI_AVAILABLE = False
    print "WARN: NAOQI lipsa."

app = Flask(__name__)

proxies = {
    "motion": None, "tts": None, "video": None, "memory": None,
    "audio": None, "leds": None, "behavior": None, "posture": None,
    "system": None, "sonar": None, "player": None, "life": None,
    "dialog": None, "asr": None, "face": None, "awareness": None, "tracker": None
}

robot_ip = ""
is_connected = False
NAO_PORT = 9559
IP_HISTORY_FILE = "robot_history.txt"

control_lock = threading.Lock()
last_command_time = 0
current_move_cmd = {"x": 0.0, "y": 0.0, "t": 0.0}
control_loop_active = False
control_loop_thread = None
remote_mode = False
remote_mode_transition_in_progress = False
current_speed = 0.5
obstacle_detected = False
active_camera_id = 0

action_state = {"active": False, "name": "", "start_ts": 0, "duration": 0, "stop_flag": False}
voice_enabled = False
chat_logs = []
tickle_active = False
tracking_enabled = False
global_face_data = None


def load_profiles():
    if os.path.exists(PROFILES_FILE):
        try:
            with open(PROFILES_FILE, "r") as f:
                return json.load(f)
        except:
            pass
    return []


def save_profiles(profiles):
    try:
        with open(PROFILES_FILE, "w") as f:
            json.dump(profiles, f, indent=2, ensure_ascii=False)
    except Exception as e:
        log("Eroare salvare profile: " + str(e), "ERROR")


# ============================================================
# ROBOT CONNECT
# ============================================================
def connect_robot(ip):
    global proxies, robot_ip, is_connected, voice_enabled, tracking_enabled
    if not NAOQI_AVAILABLE: return False, "NAOQI SDK lipsa."
    ip = str(ip).strip().replace("http://", "").replace("/", "")
    log("=== CONECTARE la IP: %s ===" % ip)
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

        # DEZACTIVAM VOCEA NATIVA LA CONECTARE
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
        save_history(ip)
        send_chat_command("stop")
        voice_enabled = False
        tracking_enabled = False

        log("=== CONECTARE REUSITA ===")
        return True, "Conectat: " + str(name)
    except Exception as e:
        is_connected = False
        log_exception("connect_robot", e)
        return False, str(e)


# ============================================================
# NOUL WATCHDOG PENTRU SILENTIEREA NATIVA (EXECUTOR DE FUNDAL)
# Acest thread se asigura ca AutonomousLife nu reporneste niciodata vocea
# cat timp chat-ul Gemini este activ pe ecran.
# ============================================================
def native_silencer_watchdog():
    global voice_enabled, is_connected
    while True:
        if is_connected and voice_enabled:
            try:
                # Fortam MUTE la Dialogul Nativ din 3 in 3 secunde!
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


# ============================================================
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
    if is_connected:
        try:
            proxies["face"].subscribe("WebFaceTrack", 200, 0.0)
        except:
            pass
        if proxies["awareness"]:
            try:
                proxies["awareness"].startAwareness()
                proxies["awareness"].setEngagementMode("FullyEngaged")
                proxies["awareness"].setTrackingMode("Head")
                proxies["awareness"].setStimulusDetectionEnabled("Sound", True)
                proxies["awareness"].setStimulusDetectionEnabled("Face", True)
                tracking_enabled = True
                log("BasicAwareness activat. NAO urmareste sunetul si fetele.")
                return
            except Exception as e:
                log("Avertisment BasicAwareness: " + str(e), "WARN")

        if proxies["tracker"]:
            try:
                proxies["tracker"].registerTarget("Face", 0.15)
                proxies["tracker"].track("Face")
                tracking_enabled = True
            except:
                pass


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
                            resp = urllib2.urlopen(url, timeout=0.5)
                            state = json.loads(resp.read()).get("state", "IDLE")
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
        if is_connected:
            try:
                url = "http://%s:%s/status" % (robot_ip, CHAT_SERVER_PORT)
                resp = urllib2.urlopen(url, timeout=1.0)
                data = json.loads(resp.read())
                remote_logs = data.get("logs", [])
                formatted_logs = []
                for l in remote_logs:
                    t_str = datetime.datetime.fromtimestamp(float(l["id"])).strftime("%H:%M:%S")
                    formatted_logs.append({"sender": l["sender"], "msg": l["msg"], "time": t_str, "id": str(l["id"])})
                chat_logs = formatted_logs

                # Sincronizare stare buton
                if voice_enabled and not data.get("active", False) and not data.get("autism_active", False):
                    voice_enabled = False
            except:
                pass
        time.sleep(1.0)


t_poll = threading.Thread(target=poll_chat_logs_loop)
t_poll.daemon = True
t_poll.start()


# ============================================================
# UTILS
# ============================================================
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
            with open(TIMINGS_FILE, "r") as f:
                data = json.load(f)
        except:
            pass
    data[name] = round(duration, 2)
    try:
        with open(TIMINGS_FILE, "w") as f:
            json.dump(data, f, indent=4)
    except:
        pass


def save_volume_to_file(vol):
    try:
        with open(VOLUME_FILE, "w") as f:
            f.write(str(vol))
    except:
        pass


def load_volume_from_file():
    try:
        if os.path.exists(VOLUME_FILE):
            with open(VOLUME_FILE, "r") as f: return int(f.read().strip())
    except:
        pass
    return None


def save_history(ip):
    try:
        lines = []
        if os.path.exists(IP_HISTORY_FILE):
            with open(IP_HISTORY_FILE, "r") as f: lines = f.readlines()
        lines = [l for l in lines if ip not in l]
        lines.append(ip + "\n")
        with open(IP_HISTORY_FILE, "w") as f:
            f.writelines(lines)
    except:
        pass


def load_history():
    ips = []
    if os.path.exists(IP_HISTORY_FILE):
        try:
            with open(IP_HISTORY_FILE, "r") as f:
                ips = [l.strip() for l in f.readlines()]
        except:
            pass
    return list(reversed(ips))


def send_chat_command(command):
    if not robot_ip: return False
    try:
        url = "http://%s:%s/%s" % (robot_ip, CHAT_SERVER_PORT, command)
        urllib2.urlopen(url, timeout=1.0)
        return True
    except:
        return False


def send_google_tts_command(text):
    if not robot_ip: return False
    try:
        encoded_text = urllib.quote(text)
        url = "http://%s:%s/say_custom?text=%s" % (robot_ip, CHAT_SERVER_PORT, encoded_text)
        urllib2.urlopen(url, timeout=1.0)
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
        urllib2.urlopen("http://%s:%s%s" % (robot_ip, CHAT_SERVER_PORT, endpoint), timeout=2.0)
        return jsonify({'status': 'ok'})
    except:
        return jsonify({'status': 'err'})


# ============================================================
# ROUTES
# ============================================================
@app.route('/')
def index(): return render_template('index.html')


@app.route('/api/history')
def api_history(): return jsonify(load_history())


@app.route('/api/connect', methods=['POST'])
def api_connect():
    s, m = connect_robot(request.form.get('ip'))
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
        try:
            resp = urllib2.urlopen("http://%s:%s/status" % (robot_ip, CHAT_SERVER_PORT), timeout=0.5)
            status_json = json.loads(resp.read())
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


@app.route('/api/action', methods=['POST'])
def api_action():
    if action_state["active"]: return jsonify({'status': 'busy', 'msg': 'Ruleaza deja o actiune!'})
    threading.Thread(target=perform_action, args=(request.form.get('act'),)).start()
    return jsonify({'status': 'ok'})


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


@app.route('/api/settings', methods=['POST'])
def api_settings():
    global current_speed
    t = request.form.get('type')
    try:
        v = int(request.form.get('val'))
    except:
        v = 0
    if t == 'speed':
        with control_lock:
            current_speed = float(v) / 100.0
    elif t == 'vol':
        if proxies["audio"]:
            try:
                proxies["audio"].setOutputVolume(v); save_volume_to_file(v)
            except:
                pass
    return jsonify({'status': 'ok'})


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
    # Opreste evaluarea autism daca era activa
    try:
        urllib2.urlopen("http://%s:%s/autism/stop" % (robot_ip, CHAT_SERVER_PORT), timeout=2)
        log("Evaluare autism oprita automat la pornirea chat-ului normal.")
    except: pass
    if voice_enabled: send_chat_command("stop"); voice_enabled = False
    ok = send_chat_command("start")
    if ok:
        voice_enabled = True
        enable_tracking_internal()
    return jsonify({'status': 'ok' if ok else 'error'})


@app.route('/api/chat/stop')
def chat_stop():
    global voice_enabled
    send_chat_command("stop")
    disable_tracking_internal()
    voice_enabled = False
    return jsonify({'status': 'ok'})


@app.route('/api/autism/start')
def autism_start():
    global voice_enabled
    if not robot_ip: return jsonify({'status': 'error', 'msg': 'Robot neconectat'})
    try:
        # Opreste chat-ul normal daca era activ
        if voice_enabled:
            send_chat_command("stop")
            voice_enabled = False
            log("Chat normal oprit automat la pornirea evaluarii autism.")
        urllib2.urlopen("http://%s:%s/autism/start" % (robot_ip, CHAT_SERVER_PORT), timeout=3)
        enable_tracking_internal()
        return jsonify({'status': 'ok'})
    except Exception as e:
        return jsonify({'status': 'error', 'msg': str(e)})


@app.route('/api/autism/stop')
def autism_stop():
    if robot_ip:
        try:
            urllib2.urlopen("http://%s:%s/autism/stop" % (robot_ip, CHAT_SERVER_PORT), timeout=3)
        except:
            pass
    disable_tracking_internal()
    return jsonify({'status': 'ok'})


@app.route('/api/chat/status')
def chat_status():
    if not robot_ip: return jsonify({'active': False, 'state': 'IDLE', 'log': {}})
    try:
        url = "http://%s:%s/status" % (robot_ip, CHAT_SERVER_PORT)
        resp = urllib2.urlopen(url, timeout=1.0)
        return jsonify(json.loads(resp.read()))
    except:
        return jsonify({'active': False, 'state': 'IDLE', 'log': {}})


@app.route('/api/chat/threshold')
def chat_threshold():
    val = request.args.get('val', 500)
    if robot_ip:
        try:
            urllib2.urlopen("http://%s:%s/set_threshold?val=%s" % (robot_ip, CHAT_SERVER_PORT, val), timeout=1.0)
        except:
            pass
    return jsonify({'status': 'ok'})


@app.route('/api/chat/language')
def chat_language():
    lang = request.args.get('lang', 'RO')
    if robot_ip:
        try:
            urllib2.urlopen("http://%s:%s/set_language?lang=%s" % (robot_ip, CHAT_SERVER_PORT, lang), timeout=1.0)
        except:
            pass
    return jsonify({'status': 'ok'})


@app.route('/api/autism/status')
def autism_status():
    if not robot_ip: return jsonify({'autism_active': False, 'autism_phase': 'idle', 'autism_result': {}})
    try:
        url = "http://%s:%s/status" % (robot_ip, CHAT_SERVER_PORT)
        resp = urllib2.urlopen(url, timeout=1.0)
        data = json.loads(resp.read())
        return jsonify({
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
    data = request.get_json()
    if not data: return jsonify({'status': 'error', 'msg': 'No data'}), 400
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
            p['evaluari'].append(evaluare)
            save_profiles(profiles)
            return jsonify({'status': 'ok', 'evaluare': evaluare})
    return jsonify({'status': 'error', 'msg': 'Profil negasit'}), 404


@app.route('/api/profiles/<int:profile_id>/chat', methods=['POST'])
def add_chat_log(profile_id):
    """Salveaza transcrierea unei sesiuni de chat normal in profil."""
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


def gen_frames():
    if not is_connected or not proxies["video"]: return
    name = "web_stream_" + str(random.randint(1, 9999))
    curr = active_camera_id
    try:
        handle = proxies["video"].subscribeCamera(name, curr, 1, 11, 15)
    except:
        try:
            handle = proxies["video"].subscribe(name, 1, 11, 15)
        except:
            return
    try:
        from PIL import Image, ImageDraw
        import io
        while True:
            if curr != active_camera_id:
                proxies["video"].unsubscribe(handle)
                curr = active_camera_id
                try:
                    handle = proxies["video"].subscribeCamera(name, curr, 1, 11, 15)
                except:
                    handle = proxies["video"].subscribe(name, 1, 11, 15)

            img = proxies["video"].getImageRemote(handle)
            if img:
                w, h = img[0], img[1]
                pil = Image.frombytes("RGB", (w, h), img[6])

                if tracking_enabled and global_face_data and isinstance(global_face_data, list) and len(
                        global_face_data) >= 2:
                    faces = global_face_data[1]
                    if isinstance(faces, list) and len(faces) > 0:
                        shape = faces[0][0]
                        if len(shape) >= 4:
                            alpha, beta, sizeX, sizeY = shape[-4], shape[-3], shape[-2], shape[-1]

                            x = (w / 2.0) - (alpha / 1.06) * w
                            y = (h / 2.0) + (beta / 0.83) * h
                            dx = (sizeX / 1.06) * w
                            dy = (sizeY / 0.83) * h

                            draw = ImageDraw.Draw(pil)
                            draw.rectangle([x - dx / 2, y - dy / 2, x + dx / 2, y + dy / 2], outline="#0ea5e9", width=4)

                buf = io.BytesIO()
                pil.save(buf, format='JPEG', quality=20)
                yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + buf.getvalue() + b'\r\n')
            time.sleep(0.1)
    except Exception as e:
        log("Eroare video: " + str(e), "ERROR")
    finally:
        try:
            proxies["video"].unsubscribe(handle)
        except:
            pass


@app.route('/video_feed')
def video_feed(): return Response(gen_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')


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
        with open(LOG_FILE, "r") as f:
            content = f.read()
        return Response(content, mimetype='text/plain')
    except:
        return "Log gol.", 404


@app.route('/api/autism/pause', methods=['POST', 'GET'])
def autism_pause():
    return proxy_req('/autism/pause')


@app.route('/api/autism/resume', methods=['POST', 'GET'])
def autism_resume():
    return proxy_req('/autism/resume')


@app.route('/api/profiles/delete/<prof_id>', methods=['GET', 'POST'])
def remove_profile_entry(prof_id):
    try:
        with open(PROFILES_FILE, "r") as f:
            profiles = json.load(f)
        profiles = [p for p in profiles if str(p.get('id')) != str(prof_id)]
        with open(PROFILES_FILE, "w") as f:
            json.dump(profiles, f, indent=2)
        return jsonify({'status': 'ok'})
    except Exception as e:
        return jsonify({'status': 'err', 'error': str(e)})


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, threaded=True)