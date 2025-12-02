# -*- coding: utf-8 -*-
# NAO WEB COMMANDER v40.0 (HEAD LOOK FIX + ALL FEATURES)

from flask import Flask, render_template, Response, request, jsonify
import time
import sys
import random
import threading
import datetime
import os
from collections import deque
# --- FIX PENTRU STRUCTURA TA ---
# Aflam folderul unde este app.py (ANAO_WEB)
current_folder = os.path.dirname(os.path.abspath(__file__))
# Aflam folderul parinte (NAO), unde ai aruncat SDK-ul
parent_folder = os.path.dirname(current_folder)

# Ii spunem Python-ului sa caute module si in folderul parinte
if parent_folder not in sys.path:
    sys.path.append(parent_folder)
# -------------------------------

try:
    from naoqi import ALProxy
    NAOQI_AVAILABLE = True
except ImportError:
    NAOQI_AVAILABLE = False
    print "ERROARE: Nu gasesc SDK-ul nici in folderul parinte!"
try:
    from naoqi import ALProxy

    NAOQI_AVAILABLE = True
except ImportError:
    NAOQI_AVAILABLE = False
    print "WARN: NAOQI lipsa."

app = Flask(__name__)

# --- CONFIGURARI ---
SONAR_OFFSET = 0.06
JOINT_NAMES = [
    "HeadYaw", "HeadPitch",
    "LShoulderPitch", "LShoulderRoll", "LElbowYaw", "LElbowRoll",
    "RShoulderPitch", "RShoulderRoll", "RElbowYaw", "RElbowRoll",
    "LHipYawPitch", "LHipRoll", "LHipPitch", "LKneePitch", "LAnklePitch", "LAnkleRoll",
    "RHipYawPitch", "RHipRoll", "RHipPitch", "RKneePitch", "RAnklePitch", "RAnkleRoll"
]
PROTECTION_THRESHOLD = 0.35
VOLUME_FILE = "last_volume.txt"
ROBOT_MUSIC_PATH = "/home/nao/song.mp3"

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

# === CONTROL SYSTEM ===
control_lock = threading.Lock()
last_command_time = 0
command_timeout = 0.5
current_move_cmd = {"x": 0.0, "y": 0.0, "t": 0.0}

# Flags
control_loop_active = False
control_loop_thread = None
remote_mode = False
remote_mode_transition_in_progress = False

# Setari
current_speed = 0.5
voice_enabled = False
obstacle_detected = False
chat_logs = []
active_camera_id = 0


def add_log(sender, msg):
    t = datetime.datetime.now().strftime("%H:%M:%S")
    chat_logs.append({"id": str(time.time()), "time": t, "sender": sender, "msg": msg})
    if len(chat_logs) > 50: chat_logs.pop(0)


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


def connect_robot(ip):
    global proxies, robot_ip, is_connected
    if not NAOQI_AVAILABLE: return False, "NAOQI SDK lipsa."
    ip = str(ip).strip().replace("http://", "").replace("/", "")

    try:
        temp_sys = ALProxy("ALSystem", ip, NAO_PORT)
        name = temp_sys.robotName()

        proxies["motion"] = ALProxy("ALMotion", ip, NAO_PORT)
        proxies["posture"] = ALProxy("ALRobotPosture", ip, NAO_PORT)
        proxies["tts"] = ALProxy("ALTextToSpeech", ip, NAO_PORT)
        proxies["video"] = ALProxy("ALVideoDevice", ip, NAO_PORT)
        proxies["memory"] = ALProxy("ALMemory", ip, NAO_PORT)
        proxies["behavior"] = ALProxy("ALBehaviorManager", ip, NAO_PORT)
        proxies["leds"] = ALProxy("ALLeds", ip, NAO_PORT)
        proxies["audio"] = ALProxy("ALAudioDevice", ip, NAO_PORT)
        proxies["system"] = temp_sys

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
        try:
            proxies["sonar"] = ALProxy("ALSonar", ip, NAO_PORT)
            try:
                proxies["sonar"].unsubscribe("WebSonar")
            except:
                pass
            proxies["sonar"].subscribe("WebSonar")
        except:
            pass

        saved_vol = load_volume_from_file()
        if saved_vol is not None:
            proxies["audio"].setOutputVolume(saved_vol)
        else:
            curr = proxies["audio"].getOutputVolume()
            save_volume_to_file(curr)

        robot_ip = ip
        is_connected = True
        save_history(ip)

        t = threading.Thread(target=voice_listen_loop)
        t.daemon = True
        t.start()

        return True, "Conectat: " + str(name)
    except Exception as e:
        is_connected = False
        return False, str(e)


# === BUCLA DE CONTROL (FIX HEAD LOOK) ===
def movement_control_loop():
    global obstacle_detected
    print "=== CONTROL LOOP STARTED ==="
    while True:
        with control_lock:
            should_continue = control_loop_active and remote_mode
        if not should_continue or not is_connected: break
        try:
            # 1. Resetare la 0 daca nu mai primim comenzi
            if time.time() - last_command_time > command_timeout:
                with control_lock:
                    current_move_cmd["x"] = 0.0
                    current_move_cmd["y"] = 0.0
                    current_move_cmd["t"] = 0.0

            # 2. Sonar
            obs_now = False
            if proxies["memory"]:
                try:
                    sl = proxies["memory"].getData("Device/SubDeviceList/US/Left/Sensor/Value")
                    sr = proxies["memory"].getData("Device/SubDeviceList/US/Right/Sensor/Value")
                    if (sl < PROTECTION_THRESHOLD and sl > 0.01) or (sr < PROTECTION_THRESHOLD and sr > 0.01):
                        obs_now = True
                except:
                    pass
            obstacle_detected = obs_now

            # 3. Calcul
            with control_lock:
                rx, ry, rt = current_move_cmd["x"], current_move_cmd["y"], current_move_cmd["t"]
                spd = current_speed
            fx, fy, ft = rx * spd, ry * spd, rt * spd
            if obs_now and fx > 0: fx = 0.0

            # 4. Miscare
            proxies["motion"].moveToward(fx, fy, ft)

            # 5. ACTUALIZARE CAP (FARA CONDITIE IF)
            # Acum se apeleaza mereu. Daca ft=0, capul revine la 0.
            update_head_orientation(rt)

        except:
            pass
        time.sleep(0.1)

    try:
        proxies["motion"].moveToward(0.0, 0.0, 0.0)
    except:
        pass
    print "=== CONTROL LOOP ENDED ==="


def remote_transition_worker(enable):
    global control_loop_active, control_loop_thread, remote_mode
    global remote_mode_transition_in_progress
    if not is_connected or not proxies["motion"]: return
    if remote_mode_transition_in_progress: return
    remote_mode_transition_in_progress = True
    try:
        if enable:
            print ">>>>> ACTIVATING REMOTE <<<<<"
            if proxies["life"]:
                try:
                    if proxies["life"].getState() != "disabled":
                        proxies["life"].setState("disabled")
                except:
                    pass
            if proxies["awareness"]:
                try:
                    proxies["awareness"].stopAwareness()
                except:
                    pass
            time.sleep(0.2)
            try:
                proxies["motion"].wakeUp()
                proxies["motion"].setSmartStiffnessEnabled(False)
                proxies["motion"].setStiffnesses("Body", 1.0)
                proxies["motion"].setStiffnesses("Head", 1.0)
                proxies["posture"].goToPosture("Stand", 0.5)
            except:
                pass
            with control_lock:
                remote_mode = True
                control_loop_active = True
            control_loop_thread = threading.Thread(target=movement_control_loop)
            control_loop_thread.daemon = True
            control_loop_thread.start()
        else:
            print ">>>>> DEACTIVATING REMOTE <<<<<"
            with control_lock:
                control_loop_active = False
                remote_mode = False
            time.sleep(0.5)
            try:
                proxies["motion"].stopMove()
                proxies["motion"].setSmartStiffnessEnabled(True)
            except:
                pass
            if proxies["life"]:
                try:
                    proxies["life"].setState("interactive")
                except:
                    pass
            if proxies["awareness"]:
                try:
                    proxies["awareness"].startAwareness()
                except:
                    pass
    finally:
        remote_mode_transition_in_progress = False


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
        proxies["motion"].stopMove()


# === DANS & MUZICA ===
def run_dance_routine():
    if not proxies["motion"] or not proxies["behavior"]: return
    try:
        proxies["motion"].stopMove()
        proxies["posture"].goToPosture("Stand", 0.7)
        if proxies["player"]:
            try:
                proxies["audio"].setOutputVolume(80)
                proxies["player"].post.playFile(ROBOT_MUSIC_PATH)
            except:
                pass
        moves = ["animations/Stand/Gestures/Wings_1", "animations/Stand/Emotions/Positive/Happy_4",
                 "animations/Stand/Gestures/Hey_1", "animations/Stand/Gestures/BowShort_1"]
        for move in moves:
            try:
                if not is_connected: break
                proxies["behavior"].runBehavior(move)
                time.sleep(0.5)
            except:
                pass
        if proxies["player"]:
            try:
                proxies["player"].stopAll()
            except:
                pass
        saved_vol = load_volume_from_file()
        if saved_vol: proxies["audio"].setOutputVolume(saved_vol)
        proxies["posture"].goToPosture("Stand", 0.5)
    except:
        pass


def perform_action(act):
    try:
        if act == 'stand':
            proxies["posture"].goToPosture("Stand", 0.5)
        elif act == 'sit':
            proxies["posture"].goToPosture("Sit", 0.5)
            proxies["motion"].rest()
        elif act == 'wave':
            if proxies["tts"]: proxies["tts"].say("Salut!")
            proxies["behavior"].startBehavior("animations/Stand/Gestures/Hey_1")
        elif act == 'shutdown':
            proxies["system"].shutdown()
        elif act == 'presentation':
            proxies["posture"].goToPosture("Stand", 0.7)
            proxies["tts"].say("Salut. Eu sunt Nao.")
            proxies["behavior"].startBehavior("animations/Stand/Gestures/Explain_1")
        elif act == 'dance_show':
            run_dance_routine()
    except:
        pass


# === FIX ORIENTARE CAP ===
def update_head_orientation(turn_speed):
    if not proxies["motion"]: return

    # Logica simpla:
    # Stanga (>0.1) -> +0.5 rad (Stanga)
    # Dreapta (<-0.1) -> -0.5 rad (Dreapta)
    # Centru -> 0.0 rad
    target = 0.5 if turn_speed > 0.1 else (-0.5 if turn_speed < -0.1 else 0.0)

    try:
        # Am marit viteza la 0.3 pentru reactie rapida
        proxies["motion"].setAngles(["HeadYaw"], [target], 0.3)
    except:
        pass


# === API ===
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
    global is_connected
    if remote_mode: remote_transition_worker(False)
    is_connected = False
    return jsonify({'status': 'ok'})


@app.route('/api/update')
def api_update():
    bat, chg = 0, False
    vol = 0
    if is_connected:
        if proxies["memory"]:
            try:
                v = proxies["memory"].getData("Device/SubDeviceList/Battery/Charge/Sensor/Value")
                bat = int(v * 100) if v <= 1.0 else int(v)
                chg = proxies["memory"].getData("Device/SubDeviceList/Battery/Current/Sensor/Value") > 0
            except:
                pass
        if proxies["audio"]:
            try:
                vol = proxies["audio"].getOutputVolume()
            except:
                pass
    return jsonify({
        'battery': bat, 'charging': chg, 'logs': chat_logs, 'voice_active': voice_enabled,
        'connected': is_connected, 'active_cam': "CAM", 'obs': obstacle_detected,
        'remote': remote_mode, 'volume': vol
    })


@app.route('/api/telemetry')
def api_telemetry():
    data = {'sonar_left': 0, 'sonar_right': 0, 'current': 0, 'joints': {}, 'warnings': []}
    if not is_connected or not proxies["memory"]: return jsonify(data)
    m = proxies["memory"]
    try:
        sl = m.getData("Device/SubDeviceList/US/Left/Sensor/Value")
        sr = m.getData("Device/SubDeviceList/US/Right/Sensor/Value")
        data['sonar_left'] = round(max(0.0, sl - SONAR_OFFSET), 2)
        data['sonar_right'] = round(max(0.0, sr - SONAR_OFFSET), 2)
        data['current'] = round(m.getData("Device/SubDeviceList/Battery/Current/Sensor/Value"), 2)
        bat = m.getData("Device/SubDeviceList/Battery/Charge/Sensor/Value")
        if bat < 0.15: data['warnings'].append("CRITIC: Baterie <15%")
        cpu_temp = m.getData("Device/SubDeviceList/Head/Temperature/Sensor/Value")
        if cpu_temp > 75: data['warnings'].append("HEAT: CPU " + str(cpu_temp) + "C")
    except:
        pass
    for joint in JOINT_NAMES:
        try:
            val = m.getData("Device/SubDeviceList/" + joint + "/Temperature/Sensor/Value")
            temp = int(val) if val is not None else 0
            data['joints'][joint] = temp
            if temp > 75: data['warnings'].append("HEAT: " + joint + " " + str(temp) + "C")
        except:
            data['joints'][joint] = 0
    return jsonify(data)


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
                proxies["audio"].setOutputVolume(v)
                save_volume_to_file(v)
            except:
                pass
    return jsonify({'status': 'ok'})


@app.route('/api/action', methods=['POST'])
def api_action():
    threading.Thread(target=perform_action, args=(request.form.get('act'),)).start()
    return jsonify({'status': 'ok'})


@app.route('/api/say', methods=['POST'])
def api_say():
    if proxies["tts"]: proxies["tts"].say(str(request.form.get('text').encode('utf-8')))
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
    try:
        handle = proxies["video"].subscribeCamera(name, curr, 1, 11, 15)
    except:
        try:
            handle = proxies["video"].subscribe(name, 1, 11, 15)
        except:
            return
    try:
        while True:
            if curr != active_camera_id:
                proxies["video"].unsubscribe(handle)
                curr = active_camera_id
                try:
                    handle = proxies["video"].subscribeCamera(name, curr, 1, 11, 15)
                except:
                    handle = proxies["video"].subscribe(name, 1, 11, 15)
            img = proxies["video"].getImageRemote(handle)
            if not img:
                time.sleep(0.01)
                continue
            try:
                from PIL import Image
                import io
                pil = Image.frombytes("RGB", (img[0], img[1]), img[6])
                buf = io.BytesIO()
                pil.save(buf, format='JPEG', quality=20)
                yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + buf.getvalue() + b'\r\n')
            except:
                pass
            time.sleep(0.05)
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