# -*- coding: utf-8 -*-
# NAO WEB COMMANDER v30.0 (Graceful Disconnect - Restore Autonomy)

from flask import Flask, render_template, Response, request, jsonify
import time
import sys
import random
import threading
import datetime
import os
from collections import deque

try:
    from naoqi import ALProxy

    NAOQI_AVAILABLE = True
except ImportError:
    NAOQI_AVAILABLE = False
    print "WARN: NAOQI lipsa."

app = Flask(__name__)

# --- CONFIGURARI ---
SONAR_OFFSET = 0.06
# Lista completa a motoarelor pentru citire temperatura
JOINT_NAMES = [
    "HeadYaw", "HeadPitch",
    "LShoulderPitch", "LShoulderRoll", "LElbowYaw", "LElbowRoll",
    "RShoulderPitch", "RShoulderRoll", "RElbowYaw", "RElbowRoll",
    "LHipYawPitch", "LHipRoll", "LHipPitch", "LKneePitch", "LAnklePitch", "LAnkleRoll",
    "RHipYawPitch", "RHipRoll", "RHipPitch", "RKneePitch", "RAnklePitch", "RAnkleRoll"
]
PROTECTION_THRESHOLD = 0.35
ROBOT_MUSIC_PATH = "/home/nao/song.mp3"
WALK_CONFIG_HIGH = [["StepHeight", 0.04]]

proxies = {
    "motion": None, "tts": None, "video": None, "memory": None,
    "audio": None, "leds": None, "behavior": None, "posture": None,
    "system": None, "asr": None, "sonar": None, "player": None,
    "awareness": None, "life": None
}

robot_ip = ""
is_connected = False
NAO_PORT = 9559
IP_HISTORY_FILE = "robot_history.txt"

sonar_buffer_l = deque(maxlen=5)
sonar_buffer_r = deque(maxlen=5)

current_speed = 0.5
voice_enabled = False
remote_mode = False
obstacle_detected = False
chat_logs = []

current_move_cmd = {"x": 0.0, "y": 0.0, "t": 0.0}
active_camera_id = 0

VOCABULARY = ["hello", "stop", "dance"]


def add_log(sender, msg):
    t = datetime.datetime.now().strftime("%H:%M:%S")
    chat_logs.append({"id": str(time.time()), "time": t, "sender": sender, "msg": msg})
    if len(chat_logs) > 50: chat_logs.pop(0)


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


def connect_robot(ip):
    global proxies, robot_ip, is_connected
    ip = str(ip).strip()
    try:
        # 1. Conectam Proxy-urile esentiale
        proxies["motion"] = ALProxy("ALMotion", ip, NAO_PORT)
        proxies["posture"] = ALProxy("ALRobotPosture", ip, NAO_PORT)
        proxies["tts"] = ALProxy("ALTextToSpeech", ip, NAO_PORT)
        proxies["video"] = ALProxy("ALVideoDevice", ip, NAO_PORT)
        proxies["memory"] = ALProxy("ALMemory", ip, NAO_PORT)
        proxies["behavior"] = ALProxy("ALBehaviorManager", ip, NAO_PORT)
        proxies["leds"] = ALProxy("ALLeds", ip, NAO_PORT)
        proxies["audio"] = ALProxy("ALAudioDevice", ip, NAO_PORT)
        proxies["system"] = ALProxy("ALSystem", ip, NAO_PORT)
        try:
            proxies["player"] = ALProxy("ALAudioPlayer", ip, NAO_PORT)
        except:
            pass

        try:
            proxies["awareness"] = ALProxy("ALBasicAwareness", ip, NAO_PORT)
        except:
            pass
        try:
            proxies["life"] = ALProxy("ALAutonomousLife", ip, NAO_PORT)
        except:
            pass

        # Configurare senzori (silentioasa)
        try:
            proxies["sonar"] = ALProxy("ALSonar", ip, NAO_PORT)
            proxies["sonar"].subscribe("WebSonar")
        except:
            pass

        try:
            ALProxy("ALListeningMovement", ip, NAO_PORT).setEnabled(False)
        except:
            pass
        try:
            ALProxy("ALBackgroundMovement", ip, NAO_PORT).setEnabled(False)
        except:
            pass

        # --- FIXUL ESTE AICI ---
        # Incercam WakeUp, dar daca esueaza (e.g. supraincalzire), NU OPRIM CONECTAREA
        # Doar afisam eroarea in consola si continuam, ca sa poti vedea Telemetria
        try:
            if proxies["motion"].getStiffnesses("Body")[0] < 0.1:
                proxies["motion"].wakeUp()
        except Exception as e:
            print "WARN: WakeUp a esuat (probabil supraincalzire): " + str(e)
            # Putem incerca sa il punem in Rest fortat daca WakeUp nu merge, pt siguranta
            try:
                proxies["motion"].rest()
            except:
                pass

        # Setari Breath
        try:
            proxies["motion"].setBreathEnabled("Body", False)
            proxies["motion"].setBreathEnabled("Head", False)
        except:
            pass

        robot_ip = ip
        is_connected = True
        save_history(ip)

        threading.Thread(target=voice_listen_loop).start()
        threading.Thread(target=protection_loop).start()

        return True, "Succes (Verifica Temp daca nu se misca)"
    except Exception as e:
        is_connected = False
        return False, str(e)

def protection_loop():
    global obstacle_detected
    while True:
        if is_connected and remote_mode and proxies["memory"] and proxies["motion"]:
            try:
                l = proxies["memory"].getData("Device/SubDeviceList/US/Left/Sensor/Value")
                r = proxies["memory"].getData("Device/SubDeviceList/US/Right/Sensor/Value")
                if (l > 0.01 and l < PROTECTION_THRESHOLD) or (r > 0.01 and r < PROTECTION_THRESHOLD):
                    obstacle_detected = True
                    if current_move_cmd["x"] > 0:
                        proxies["motion"].moveToward(0.0, current_move_cmd["y"], current_move_cmd["t"])
                else:
                    obstacle_detected = False
            except:
                pass
        else:
            obstacle_detected = False
        time.sleep(0.05)


def voice_listen_loop():
    while True:
        if is_connected and voice_enabled and proxies["memory"]:
            try:
                data = proxies["memory"].getData("WordRecognized")
                if data and data[1] > 0.45:
                    process_voice_command(data[0])
                    time.sleep(2.5)
            except:
                pass
        time.sleep(0.2)


def process_voice_command(w):
    w = w.lower()
    if "hello" in w:
        perform_action('wave')
    elif "sit" in w:
        perform_action('sit')
    elif "stand" in w:
        perform_action('stand')
    elif "stop" in w:
        if proxies["motion"]: proxies["motion"].stopMove()


def run_dance_routine():
    if not proxies["player"] or not proxies["behavior"]: return
    rasta_task_id = None
    try:
        proxies["motion"].stopMove()
        proxies["posture"].goToPosture("Stand", 0.7)
        proxies["player"].setMasterVolume(0.8)
        proxies["player"].post.playFile(ROBOT_MUSIC_PATH)
        if proxies["leds"]: rasta_task_id = proxies["leds"].post.rasta(60.0)

        moves = ["animations/Stand/Gestures/Wings_1", "animations/Stand/Emotions/Positive/Happy_4",
                 "animations/Stand/Gestures/Hey_1", "animations/Stand/Gestures/BowShort_1"]
        for move in moves:
            try:
                proxies["behavior"].runBehavior(move)
                time.sleep(0.2)
            except:
                pass

        if proxies["player"]: proxies["player"].stopAll()
        if proxies["leds"] and rasta_task_id is not None:
            try:
                proxies["leds"].stop(rasta_task_id)
            except:
                pass
            proxies["leds"].off("AllLeds")
            time.sleep(0.1)
            proxies["leds"].fadeRGB("FaceLeds", 0xFFFFFF, 0.5)
            proxies["leds"].fadeRGB("ChestLeds", 0x0000FF, 0.5)

        proxies["posture"].goToPosture("Stand", 0.5)
        add_log("NAO", "Show incheiat.")
    except Exception as e:
        if proxies["player"]: proxies["player"].stopAll()
        if proxies["leds"]: proxies["leds"].off("AllLeds"); proxies["leds"].fadeRGB("FaceLeds", 0xFFFFFF, 0.5)


def perform_action(act):
    try:
        if act == 'stand':
            proxies["posture"].goToPosture("Stand", 0.5)
        elif act == 'sit':
            proxies["posture"].goToPosture("Sit", 0.5)
            proxies["motion"].rest()
        elif act == 'wave':
            proxies["behavior"].startBehavior("animations/Stand/Gestures/Hey_1")
        elif act == 'shutdown':
            proxies["system"].shutdown()
        elif act == 'presentation':
            proxies["posture"].goToPosture("Stand", 0.7)
            proxies["tts"].say("Salut. Eu sunt Nao.")
            proxies["behavior"].startBehavior("animations/Stand/Gestures/Explain_1")
        elif act == 'dance_show':
            threading.Thread(target=run_dance_routine).start()
    except:
        pass


def update_head_orientation(turn_speed, move_x):
    if not proxies["motion"]: return
    target_pitch = 0.1
    target_yaw = 0.0
    if turn_speed > 0.1:
        target_yaw = 0.5
    elif turn_speed < -0.1:
        target_yaw = -0.5
    try:
        proxies["motion"].setAngles(["HeadYaw", "HeadPitch"], [target_yaw, target_pitch], 0.2)
    except:
        pass


# --- RUTE API ---
@app.route('/')
def index(): return render_template('index.html')


@app.route('/api/history')
def api_history(): return jsonify(load_history())


@app.route('/api/connect', methods=['POST'])
def api_connect():
    ip = request.form.get('ip')
    s, m = connect_robot(ip)
    return jsonify({'status': 'ok' if s else 'error', 'msg': m})


# --- DISCONNECT CU RESTAURARE STARE ---
@app.route('/api/disconnect', methods=['POST'])
def api_disconnect():
    global is_connected, remote_mode, proxies

    # Daca era conectat, incercam sa il aducem la starea initiala (Autonomous Life ON)
    if is_connected:
        try:
            # 1. Resetam capul
            if proxies["motion"]:
                proxies["motion"].setAngles(["HeadYaw", "HeadPitch"], [0.0, 0.0], 0.2)
                # Repornim respiratia
                proxies["motion"].setBreathEnabled("Body", True)
                proxies["motion"].setBreathEnabled("Head", True)

            # 2. Repornim reflexele (Awareness & Listening)
            if proxies["awareness"]:
                proxies["awareness"].startAwareness()

            try:
                ALProxy("ALListeningMovement", robot_ip, NAO_PORT).setEnabled(True)
            except:
                pass

            try:
                ALProxy("ALBackgroundMovement", robot_ip, NAO_PORT).setEnabled(True)
            except:
                pass

            # 3. Repornim Autonomous Life (Daca era disabled)
            if proxies["life"]:
                proxies["life"].setState("interactive")

            # 4. Curatam subscriptia la sonar
            proxies["sonar"].unsubscribe("WebSonar")
        except:
            pass

    # Reseteaza variabilele interne
    is_connected = False
    remote_mode = False

    # Goleste proxy-urile
    for k in proxies: proxies[k] = None

    return jsonify({'status': 'ok'})


@app.route('/api/update')
def api_update():
    bat = 0
    charging = False
    if is_connected and proxies["memory"]:
        try:
            v = proxies["memory"].getData("Device/SubDeviceList/Battery/Charge/Sensor/Value")
            bat = int(v * 100) if v <= 1.0 else int(v)
            curr = proxies["memory"].getData("Device/SubDeviceList/Battery/Current/Sensor/Value")
            charging = (curr > 0.0)
        except:
            pass
    cam_name = "SUS" if active_camera_id == 0 else "JOS"
    return jsonify({'battery': bat, 'charging': charging, 'logs': chat_logs,
                    'voice_active': voice_enabled, 'connected': is_connected,
                    'active_cam': cam_name, 'obs': obstacle_detected, 'remote': remote_mode})


@app.route('/api/telemetry')
@app.route('/api/telemetry')
def api_telemetry():
    # Structura de date extinsa pentru noua interfata
    data = {
        'sonar_left': 0, 'sonar_right': 0, 'current': 0,
        'joints': {},  # Aici vom pune temperaturile pe motoare
        'warnings': []  # Lista de erori text
    }

    if is_connected and proxies["memory"]:
        m = proxies["memory"]

        # 1. SONAR & CONSUM CURENT (Standard)
        try:
            sl = m.getData("Device/SubDeviceList/US/Left/Sensor/Value")
            sr = m.getData("Device/SubDeviceList/US/Right/Sensor/Value")
            # Aplicam calibrarea sonarului
            data['sonar_left'] = round(max(0.0, sl - SONAR_OFFSET), 2)
            data['sonar_right'] = round(max(0.0, sr - SONAR_OFFSET), 2)

            data['current'] = round(m.getData("Device/SubDeviceList/Battery/Current/Sensor/Value"), 2)
        except:
            pass

        # 2. VERIFICARI CRITICE (Baterie & CPU)
        try:
            bat = m.getData("Device/SubDeviceList/Battery/Charge/Sensor/Value")
            if bat < 0.15:
                data['warnings'].append("CRITIC: Baterie scazuta (<15%)")
            elif bat < 0.30:
                data['warnings'].append("WARN: Baterie < 30%")

            cpu_temp = m.getData("Device/SubDeviceList/Head/Temperature/Sensor/Value")
            # Salvam temp CPU in lista de joints ca 'Head' generic daca vrei, sau separat
            if cpu_temp > 75:
                data['warnings'].append("HEAT: CPU supraincalzit (" + str(cpu_temp) + "C)")
        except:
            pass

        # 3. CITIRE TEMPERATURI MOTOARE (Iteram prin lista globala)
        for joint in JOINT_NAMES:
            try:
                # Cheia standard in ALMemory: Device/SubDeviceList/{JointName}/Temperature/Sensor/Value
                key = "Device/SubDeviceList/" + joint + "/Temperature/Sensor/Value"
                temp = int(m.getData(key))
                data['joints'][joint] = temp

                # Generam warning daca un motor arde (peste 70 grade)
                if temp > 70:
                    data['warnings'].append("HEAT: " + joint + " (" + str(temp) + "C)")
            except:
                data['joints'][joint] = 0

    return jsonify(data)


@app.route('/api/move_vector', methods=['POST'])
@app.route('/api/move_vector', methods=['POST'])
@app.route('/api/move_vector', methods=['POST'])
@app.route('/api/move_vector', methods=['POST'])
def api_move_vector():
    global current_move_cmd
    if not proxies["motion"]: return jsonify({'status': 'error'})
    try:
        raw_x = float(request.form.get('x'))
        raw_y = float(request.form.get('y'))
        raw_t = float(request.form.get('t'))

        # Citim daca tasta SPACE este apasata (vine din Javascript)
        is_high_step = (request.form.get('high_step') == 'true')

        current_move_cmd = {"x": raw_x, "y": raw_y, "t": raw_t}

        if remote_mode and obstacle_detected and raw_x > 0:
            final_x = 0.0
        else:
            final_x = raw_x

        if remote_mode:
            update_head_orientation(raw_t, raw_x)

            # Daca SPACE e apasat, ridica picioarele (High Step)
            if is_high_step:
                proxies["motion"].moveToward(final_x, raw_y, raw_t, WALK_CONFIG_HIGH)
            else:
                proxies["motion"].moveToward(final_x, raw_y, raw_t)
        else:
            proxies["motion"].moveToward(final_x, raw_y, raw_t)

        return jsonify({'status': 'ok'})
    except:
        return jsonify({'status': 'err'})


@app.route('/api/action', methods=['POST'])
def api_action():
    act = request.form.get('act')
    add_log("TU", "Comanda: " + act)
    threading.Thread(target=lambda: perform_action(act)).start()
    return jsonify({'status': 'ok'})


@app.route('/api/say', methods=['POST'])
def api_say():
    txt = request.form.get('text')
    if proxies["tts"]:
        add_log("TU", "Zic: " + txt)
        proxies["tts"].say(str(txt.encode('utf-8')))
    return jsonify({'status': 'ok'})


@app.route('/api/toggle_voice', methods=['POST'])
def api_toggle_voice():
    global voice_enabled
    voice_enabled = (request.form.get('state') == 'true')
    return jsonify({'status': 'ok'})


@app.route('/api/toggle_protection', methods=['POST'])
def api_toggle_protection():
    global remote_mode
    target_state = (request.form.get('state') == 'true')
    remote_mode = target_state
    threading.Thread(target=remote_transition_worker, args=(remote_mode,)).start()
    return jsonify({'status': 'ok'})


# --- LOGICA NOUA DE TRANZITIE (Fara asezare) ---
def remote_transition_worker(enable):
    if not is_connected or not proxies["motion"]: return

    if enable:
        # === ACTIVARE REMOTE ===
        # Oprim reflexele, dar NU Oprim Life complet (ca sa nu cada)
        if proxies["awareness"]:
            try:
                proxies["awareness"].stopAwareness()
            except:
                pass
        try:
            ALProxy("ALListeningMovement", robot_ip, NAO_PORT).setEnabled(False)
        except:
            pass
        try:
            ALProxy("ALBackgroundMovement", robot_ip, NAO_PORT).setEnabled(False)
        except:
            pass

        try:
            proxies["motion"].setBreathEnabled("Body", False)
            proxies["motion"].setBreathEnabled("Head", False)
        except:
            pass

        try:
            proxies["motion"].wakeUp()
        except:
            pass

        try:
            proxies["motion"].setStiffnesses("Head", 1.0)
        except:
            pass
        try:
            proxies["motion"].setAngles(["HeadYaw", "HeadPitch"], [0.0, 0.1], 0.2)
        except:
            pass

    else:
        # === DEZACTIVARE REMOTE (Revenire) ===
        try:
            proxies["motion"].setAngles(["HeadYaw", "HeadPitch"], [0.0, 0.0], 0.2)
        except:
            pass

        if proxies["awareness"]:
            try:
                proxies["awareness"].startAwareness()
            except:
                pass
        try:
            ALProxy("ALListeningMovement", robot_ip, NAO_PORT).setEnabled(True)
        except:
            pass
        try:
            ALProxy("ALBackgroundMovement", robot_ip, NAO_PORT).setEnabled(True)
        except:
            pass

        try:
            proxies["motion"].setBreathEnabled("Body", True)
        except:
            pass


@app.route('/api/settings', methods=['POST'])
def api_settings():
    global current_speed
    t = request.form.get('type')
    v = int(request.form.get('val'))
    if t == 'speed':
        current_speed = float(v) / 100.0
    elif t == 'vol' and proxies["audio"]:
        proxies["audio"].setOutputVolume(v)
    return jsonify({'status': 'ok'})


@app.route('/api/behaviors')
def api_behaviors():
    if not proxies["behavior"]: return jsonify([])
    try:
        all_b = proxies["behavior"].getInstalledBehaviors()
        clean = [b for b in all_b if "boot" not in b]
        return jsonify(clean)
    except:
        return jsonify([])


@app.route('/api/run_behavior', methods=['POST'])
def api_run_behavior():
    b = request.form.get('name')
    threading.Thread(target=lambda: proxies["behavior"].startBehavior(b)).start()
    return jsonify({'status': 'ok'})


@app.route('/api/switch_camera', methods=['POST'])
def api_switch_camera():
    global active_camera_id
    active_camera_id = 1 - active_camera_id
    return jsonify({'status': 'ok', 'cam_id': active_camera_id})


def gen_frames():
    if not is_connected or not proxies["video"]: return
    name = "web_stream_" + str(random.randint(1, 9999))
    curr = active_camera_id

    # Pastram Rezolutia 2 (VGA - 640x480) pentru claritate
    # Cerem 30 FPS
    try:
        handle = proxies["video"].subscribeCamera(name, curr, 1, 11, 30)
    except:
        try:
            handle = proxies["video"].subscribe(name, 1, 11, 30)
        except:
            return
    try:
        while True:
            if curr != active_camera_id:
                proxies["video"].unsubscribe(handle)
                curr = active_camera_id
                try:
                    handle = proxies["video"].subscribeCamera(name, curr, 1, 11, 30)
                except:
                    handle = proxies["video"].subscribe(name, 1, 11, 30)

            img = proxies["video"].getImageRemote(handle)
            if not img:
                # Sleep extrem de mic pentru a nu bloca procesorul, dar a lasa loc la retea
                time.sleep(0.001)
                continue

            try:
                from PIL import Image
                import io
                pil = Image.frombytes("RGB", (img[0], img[1]), img[6])
                buf = io.BytesIO()

                # --- TRUCUL DE VITEZA ---
                # quality=20 scade drastic marimea fisierului (kb), deci ajunge instant la browser
                # Rezolutia ramane 640x480
                pil.save(buf, format='JPEG', quality=20)

                yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + buf.getvalue() + b'\r\n')
            except:
                pass
    except:
        pass
    finally:
        try:
            proxies["video"].unsubscribe(handle)
        except:
            pass


@app.route('/video_feed')
def video_feed(): return Response(gen_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, threaded=True)