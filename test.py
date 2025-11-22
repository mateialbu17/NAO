#- * - coding: utf - 8 -
#*-
# NAO User-Friendly Control Center v12.9 (FIXED & ENHANCED)
# FIX: Crash 0xC0000005 (Camera Thread Safety)
# ADD: Voice Chat & Chat Log (Tab 3)
# OPT: Vocabular fix pentru recunoastere vocala

import threading
import time
import Tkinter as tk
import tkMessageBox
import ttk
import ScrolledText  # Adaugat pentru Chat Log

try:
    from PIL import Image, ImageTk

    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

try:
    from naoqi import ALProxy

    NAOQI_AVAILABLE = True
except Exception as e:
    NAOQI_AVAILABLE = False
    print "[EROARE CRITICA] Biblioteca 'naoqi' lipsa:", e

# --- Constante ---
NAO_PORT = 9559
PRESET_SPEEDS = {'slow': 0.3, 'medium': 0.6, 'fast': 1.0}
PRESET_VOLUMES = {'mute': 0, 'low': 30, 'medium': 60, 'high': 90}
IP_HISTORY_FILE = "robot_history.txt"
SETTINGS_FILE = "app_settings.txt"

# --- VOCABULAR FIX PENTRU PRECIZIE ---
VOCABULARY_LIST = [
    "hello", "hi", "buna", "salut",
    "sit down", "stai jos",
    "stand up", "ridica te",
    "disco", "party",
    "stop", "opreste",
    "introduce yourself"
]

# --- SISTEM DE TRADUCERE (v12.8) ---
LANG_STRINGS = {
    'ro': {
        'app_title_connect': "NAO Connect v12.9",
        'connect_title': "NAO CONTROL V12.9",
        'app_title_main': "NAO Commander v12.9",
        'app_title_main_test': "NAO Commander v12.9 (MOD TEST)",
        'stand_up': "RIDICA-TE", 'sit_down': "ASEAZA-TE",
        'wave_hello': "SALUT",
        'shutdown_button': "OPRIRE ROBOT",
        'disconnect': "DECONECTARE (Sleep Sigur)",
        'connect_ip_label': "Introduceti IP-ul Robotului:",
        'connect_test_mode': "Intrare in Mod Test...",
        'connect': "CONECTARE",
        'connect_history_label': "Istoric:",
        'connect_no_history': " (Niciun istoric gasit) ",
        'connect_connecting_to': "Conectare la {}...",
        'connect_connecting': "Conectare...",
        'connect_ip_error': "Te rog introdu un IP valid.",
        'error': "Eroare",
        'dashboard_title': "NAO COMMANDER",
        'battery_label': "Baterie: ", 'robot_label': "Robot: ",
        'battery_charging': " (Incarcare...)",
        'battery_label_default': "Baterie: --%", 'robot_label_default': "Robot: --",
        'tab_control': " Control & Postura ", 'tab_actions': " Actiuni (Choregraphe) ",
        'tab_fun': " Distractie & Voce ", 'tab_camera': " Camera ",
        'control_move_title': " CONTROL MISCARE ",
        'control_instructions': "W/A/S/D - Miscare\nSPACE - Stop",
        'control_settings_toggle': "⚙️ Setari Avansate",
        'control_speed_label': "Viteza (W/S/A/D):",
        'control_volume_label': "Volum Robot:",
        'speed_slow': "Inceata", 'speed_medium': "Medie", 'speed_fast': "Rapida",
        'vol_mute': "Mut", 'vol_low': "Incet", 'vol_medium': "Mediu", 'vol_high': "Tare",
        'control_posture_title': " POSTURI & ACTIUNI ",
        'shutdown_confirm_title': "Confirmare Oprire",
        'shutdown_confirm_body': "Esti sigur ca vrei sa OPRESTI COMPLET robotul?\n(Shutdown)\n\nRobotul va trebui pornit manual de la butonul de pe piept.",
        'shutdown_tts': "Ma opresc. La revedere.",
        'actions_search_label': "Cauta Comportament:", 'actions_load_list': "Reincarca Lista",
        'actions_run_selected': "Ruleaza Selectia",
        'actions_select_behavior_error': "Te rog selecteaza un comportament din lista.",
        'fun_speak_title': " VORBESTE (TEXT) ", 'fun_speak_label': "Scrie ce vrei sa spuna robotul:",
        'fun_speak_button': "Vorbeste", 'fun_visual_title': " EFECTE VIZUALE ",
        'fun_chat_title': " VOICE CHAT (MICROFON) ", 'fun_chat_toggle_on': "PORNESTE ASCULTAREA",
        'fun_chat_toggle_off': "OPRESTE ASCULTAREA",
        'fun_disco_button': "Disco Mode",
        'camera_start': "PORNESTE CAMERA", 'camera_stop': "OPRESTE CAMERA",
        'camera_note': "Nota: Stream-ul camerei consuma resurse (Safe Mode).",
        'camera_no_pillow': "Biblioteca 'Pillow' (PIL) lipseste.\nNu se poate afisa camera.\nVa rugam instalati: pip install Pillow==6.2.2"
    },
    'en': {
        'app_title_connect': "NAO Connect v12.9",
        'connect_title': "NAO CONTROL V12.9",
        'app_title_main': "NAO Commander v12.9",
        'app_title_main_test': "NAO Commander v12.9 (TEST MODE)",
        'stand_up': "STAND UP", 'sit_down': "SIT DOWN",
        'wave_hello': "WAVE",
        'shutdown_button': "SHUT DOWN",
        'disconnect': "DISCONNECT (Safe Rest)",
        'connect_ip_label': "Enter Robot IP (or 'test'):",
        'connect_test_mode': "Entering Test Mode...",
        'connect': "CONNECT",
        'connect_history_label': "History:",
        'connect_no_history': " (No history found) ",
        'connect_connecting_to': "Connecting to {}...",
        'connect_connecting': "Connecting...",
        'connect_ip_error': "Please enter a valid IP.",
        'error': "Error",
        'dashboard_title': "NAO COMMANDER",
        'battery_label': "Battery: ", 'robot_label': "Robot: ",
        'battery_charging': " (Charging...)",
        'battery_label_default': "Battery: --%", 'robot_label_default': "Robot: --",
        'tab_control': " Control & Posture ", 'tab_actions': " Actions (Choregraphe) ",
        'tab_fun': " Fun & Voice ", 'tab_camera': " Camera ",
        'control_move_title': " MOTION CONTROL ",
        'control_instructions': "W/A/S/D - Move\nSPACE - Stop",
        'control_settings_toggle': "⚙️ Advanced Settings",
        'control_speed_label': "Speed (W/S/A/D):",
        'control_volume_label': "Robot Volume:",
        'speed_slow': "Slow", 'speed_medium': "Medium", 'speed_fast': "Fast",
        'vol_mute': "Mute", 'vol_low': "Low", 'vol_medium': "Medium", 'vol_high': "High",
        'control_posture_title': " POSTURES & ACTIONS ",
        'shutdown_confirm_title': "Shutdown Confirmation",
        'shutdown_confirm_body': "Are you sure you want to COMPLETELY SHUT DOWN the robot?\n(Shutdown)\n\nThe robot must be manually turned on via its chest button.",
        'shutdown_tts': "Shutting down. Goodbye.",
        'actions_search_label': "Search Behavior:", 'actions_load_list': "Reload List",
        'actions_run_selected': "Run Selected",
        'actions_select_behavior_error': "Please select a behavior from the list.",
        'fun_speak_title': " SPEAK (TEXT) ", 'fun_speak_label': "Type what you want the robot to say:",
        'fun_speak_button': "Speak", 'fun_visual_title': " VISUAL EFFECTS ",
        'fun_chat_title': " VOICE CHAT (MIC) ", 'fun_chat_toggle_on': "START LISTENING",
        'fun_chat_toggle_off': "STOP LISTENING",
        'fun_disco_button': "Disco Mode",
        'camera_start': "START CAMERA", 'camera_stop': "STOP CAMERA",
        'camera_note': "Note: Camera streaming is resource-intensive (Safe Mode).",
        'camera_no_pillow': "Library 'Pillow' (PIL) is missing.\nCamera feed cannot be displayed.\nPlease install: pip install Pillow==6.2.2"
    }
}
g_settings = {'lang': 'ro'}
CURRENT_LANG = g_settings['lang']

# --- Variabile globale ---
motion, posture, tts, battery, memory, behavior, audio, leds, system, video, asr = (None,) * 11  # Adaugat 'asr'
is_running = True
is_charging = False
x_vel, y_vel, r_vel = 0.0, 0.0, 0.0
robot_name = "NAO"
battery_level = "N/A"
g_robot_history = []
root_global = None

# Variabile Camera (Thread Safe)
g_video_handle = None
g_video_label = None
g_camera_thread_running = False
g_latest_tk_image = None
g_latest_pil_image = None  # FIX CRASH
g_camera_lock = threading.Lock()  # FIX CRASH

# Variabile Voce
IN_TEST_MODE = False
g_current_speed_key = 'medium'
g_current_volume_key = 'medium'
g_voice_enabled = False
g_chat_widget = None


# --- Clasa Dummy Proxy (pentru Modul Test) ---
class DummyProxy(object):
    def __init__(self, proxy_name="Dummy"):
        self._proxy_name = proxy_name

    def __getattr__(self, name):
        def dummy_method(*args, **kwargs):
            if name == 'getBatteryCharge': return 88
            if name == 'robotName': return "TestRobot"
            if name == 'getOutputVolume': return 60
            if name == 'getInstalledBehaviors': return ["Test-Behavior-1", "animations/Stand/Gestures/Hey_1"]
            if name == 'robotIsWakeUp': return True
            if name == 'getPostureFamily': return "Standing"
            if name == 'getData' and args:
                if "WordRecognized" in args[0]: return ["hello", 0.5]  # Simulare voce
                return 0.0
            return None

        return dummy_method


# -------------------------------
# FUNCTII SETARI
# -------------------------------
def load_app_settings():
    global g_settings, CURRENT_LANG
    try:
        with open(SETTINGS_FILE, 'r') as f:
            for line in f:
                if '=' in line:
                    key, val = line.strip().split('=', 1)
                    g_settings[key] = val
    except IOError:
        pass
    CURRENT_LANG = g_settings.get('lang', 'ro')


def save_app_settings():
    global g_settings
    try:
        with open(SETTINGS_FILE, 'w') as f:
            for key, val in g_settings.items():
                f.write(key + '=' + val + '\n')
    except Exception as e:
        print "Eroare la salvare setari:", e


def tr(key): return LANG_STRINGS[CURRENT_LANG].get(key, key)


def set_language(lang, root):
    global CURRENT_LANG, is_running, g_settings
    CURRENT_LANG = lang
    g_settings['lang'] = lang
    save_app_settings()
    if is_running and (motion or IN_TEST_MODE):
        open_dashboard(root)
    else:
        start_gui(root)


# -------------------------------
# FUNCTII ISTORIC IP-URI
# -------------------------------
def save_robot_to_history(ip_to_save, name_to_save):
    history_list = []
    try:
        with open(IP_HISTORY_FILE, 'r') as f:
            for line in f:
                if ';' in line: history_list.append(dict(zip(['ip', 'name'], line.strip().split(';', 1))))
    except IOError:
        pass
    history_list = [entry for entry in history_list if entry['ip'] != ip_to_save]
    history_list.append({'ip': ip_to_save, 'name': name_to_save})
    try:
        with open(IP_HISTORY_FILE, 'w') as f:
            for entry in history_list: f.write(entry['ip'] + ';' + entry['name'] + '\n')
    except Exception as e:
        print "Eroare la salvare istoric IP:", e


def load_robot_history(listbox):
    global g_robot_history
    g_robot_history = []
    listbox.delete(0, tk.END)
    try:
        with open(IP_HISTORY_FILE, 'r') as f:
            for line in f:
                if ';' in line: g_robot_history.append(dict(zip(['ip', 'name'], line.strip().split(';', 1))))
        g_robot_history.reverse()
        if not g_robot_history:
            listbox.insert(tk.END, tr('connect_no_history'))
            listbox.config(fg="#888")
        else:
            listbox.config(fg="white")
            for entry in g_robot_history: listbox.insert(tk.END, "{} ({})".format(entry['name'], entry['ip']))
    except IOError:
        listbox.insert(tk.END, tr('connect_no_history'))
        listbox.config(fg="#888")


def on_history_connect(event, status_label, root):
    global g_robot_history
    try:
        widget = event.widget
        selected_index = widget.curselection()[0]
        robot_data = g_robot_history[selected_index]
        ip_to_connect = robot_data['ip']
        status_label.config(text=tr('connect_connecting_to').format(ip_to_connect), fg="#FFC107")
        threading.Thread(target=connect_to_nao, args=(ip_to_connect, status_label, root)).start()
    except (IndexError, tk.TclError):
        pass


# -------------------------------
# FUNCTII ROBOT DE BAZA
# -------------------------------
def connect_to_nao(ip, status_label, root):
    global motion, posture, tts, battery, memory, behavior, audio, leds, system, video, asr
    global robot_name, is_running, g_current_volume_key
    try:
        root.after(0, lambda: status_label.config(text=tr('connect_connecting'), fg="#FFC107"))
        motion = ALProxy("ALMotion", ip, NAO_PORT)
        posture = ALProxy("ALRobotPosture", ip, NAO_PORT)
        tts = ALProxy("ALTextToSpeech", ip, NAO_PORT)
        battery = ALProxy("ALBattery", ip, NAO_PORT)
        memory = ALProxy("ALMemory", ip, NAO_PORT)
        behavior = ALProxy("ALBehaviorManager", ip, NAO_PORT)
        audio = ALProxy("ALAudioDevice", ip, NAO_PORT)
        leds = ALProxy("ALLeds", ip, NAO_PORT)
        system = ALProxy("ALSystem", ip, NAO_PORT)
        video = ALProxy("ALVideoDevice", ip, NAO_PORT)

        # Configurare ASR (Recunoastere Vocala)
        try:
            asr = ALProxy("ALSpeechRecognition", ip, NAO_PORT)
            asr.pause(True)
            try:
                asr.setLanguage("English")
            except:
                pass
            try:
                asr.setVocabulary(VOCABULARY_LIST, False)
            except:
                pass
            asr.pause(False)
        except:
            asr = None
            print "ASR Warning: Modul Speech nu este disponibil."

        current_posture = posture.getPostureFamily()
        if current_posture == "Standing":
            motion.wakeUp()
            motion.setStiffnesses("Body", 1.0)
            motion.moveInit()
        try:
            robot_name = system.robotName()
        except:
            robot_name = "NAO"
        try:
            vol = audio.getOutputVolume()
            if vol < 15:
                g_current_volume_key = 'mute'
            elif vol < 45:
                g_current_volume_key = 'low'
            elif vol < 75:
                g_current_volume_key = 'medium'
            else:
                g_current_volume_key = 'high'
        except:
            g_current_volume_key = 'medium'

        is_running = True
        threading.Thread(target=robot_movement_loop).start()
        threading.Thread(target=telemetry_loop, args=(root,)).start()
        root.after(100, video_updater_loop)
        save_robot_to_history(ip, robot_name)
        root.after(0, lambda: open_dashboard(root))
    except Exception as e:
        root.after(0, lambda: status_label.config(text="Eroare: " + str(e)[:40], fg="red"))


def start_test_mode(status_label, root):
    global motion, posture, tts, battery, memory, behavior, audio, leds, system, video, asr
    global robot_name, battery_level, is_running, IN_TEST_MODE
    IN_TEST_MODE = True
    motion = DummyProxy("ALMotion")
    posture = DummyProxy("ALRobotPosture")
    tts = DummyProxy("ALTextToSpeech")
    battery = DummyProxy("ALBattery")
    memory = DummyProxy("ALMemory")
    behavior = DummyProxy("ALBehaviorManager")
    audio = DummyProxy("ALAudioDevice")
    leds = DummyProxy("ALLeds")
    system = DummyProxy("ALSystem")
    video = DummyProxy("ALVideoDevice")
    asr = DummyProxy("ALSpeechRecognition")
    robot_name = "TestRobot"
    is_running = True
    threading.Thread(target=robot_movement_loop).start()
    threading.Thread(target=telemetry_loop, args=(root,)).start()
    root.after(100, video_updater_loop)
    root.after(0, lambda: open_dashboard(root))


def robot_movement_loop():
    global is_running
    while is_running:
        if motion:
            try:
                if motion.robotIsWakeUp(): motion.moveToward(x_vel, y_vel, r_vel)
            except:
                pass
        time.sleep(0.05)


def telemetry_loop(root):
    global battery_level, is_charging
    while is_running:
        if battery and memory:
            try:
                battery_level = str(battery.getBatteryCharge()) + "%"
                try:
                    current = memory.getData("Device/SubDeviceList/Battery/Current/Sensor/Value")
                    is_charging = (current > 0.0)
                except:
                    is_charging = False
            except:
                battery_level, is_charging = "Err", False
        time.sleep(2)
        try:
            root.after(0, update_telemetry, root)
        except:
            pass


def update_telemetry(root):
    try:
        if hasattr(root, 'bat_lbl'):
            text = tr('battery_label') + battery_level
            if is_charging: text += tr('battery_charging')
            root.bat_lbl.config(text=text, fg="#FFC107")
        else:
            root.bat_lbl.config(text=text, fg="white")
        if hasattr(root, 'name_lbl'):
            root.name_lbl.config(text=tr('robot_label') + robot_name)
    except:
        pass


# -------------------------------
# ACTIUNI (Posturi & Comportamente)
# -------------------------------
def stand_up():
    def sequence():
        if not posture or not motion: return
        try:
            posture.goToPosture("Stand", 0.5)
            motion.setStiffnesses("Body", 1.0)
            motion.moveInit()
        except Exception as e:
            print "Eroare la 'stand_up' (posture):", e

    threading.Thread(target=sequence).start()


def sit_down():
    def sequence():
        if not posture or not motion: return
        motion.stopMove()
        posture.goToPosture("Sit", 0.5)
        motion.rest()

    threading.Thread(target=sequence).start()


def shutdown_robot():
    if not system: return
    if tkMessageBox.askyesno(tr('shutdown_confirm_title'), tr('shutdown_confirm_body')):
        def shutdown_sequence():
            if tts:
                try:
                    tts.say(tr('shutdown_tts'))
                except:
                    pass
            time.sleep(1.0)
            try:
                system.shutdown()
            except:
                pass

        global is_running
        is_running = False
        if motion:
            try:
                motion.stopMove()
            except:
                pass
        threading.Thread(target=shutdown_sequence).start()
        start_gui(root_global)


def load_behaviors(listbox):
    if not behavior: return
    listbox.delete(0, tk.END)
    try:
        names = behavior.getInstalledBehaviors()
        names.sort()
        listbox.full_list = names
        for name in names: listbox.insert(tk.END, name)
    except Exception as e:
        print "Eroare la incarcare comportamente:", e


def on_behavior_search(event):
    search_term = event.widget.get().lower()
    listbox = root_global.behavior_listbox
    if hasattr(listbox, 'full_list'):
        listbox.delete(0, tk.END)
        for name in listbox.full_list:
            if search_term in name.lower(): listbox.insert(tk.END, name)


def run_selected_behavior(listbox):
    try:
        selected_index = listbox.curselection()[0]
        name = listbox.get(selected_index)

        def run():
            if motion: motion.stopMove()
            if behavior: behavior.startBehavior(name)

        threading.Thread(target=run).start()
    except IndexError:
        tkMessageBox.showinfo(tr('error'), tr('actions_select_behavior_error'))
    except Exception as e:
        tkMessageBox.showerror(tr('error'), str(e))


# -------------------------------
# FUNCTII (Distractie & Salut & Voice Chat)
# -------------------------------
def robot_say():
    try:
        text_to_say = root_global.tts_entry.get()
        if text_to_say and tts:
            update_chat_log("TU", text_to_say)
            threading.Thread(target=tts.say, args=(text_to_say,)).start()
            update_chat_log("NAO", "(rostit)")
        root_global.focus_set()
    except Exception as e:
        print "Eroare TTS:", e


def disco_leds():
    if leds: threading.Thread(target=leds.rasta, args=(3.0,)).start()


def robot_wave_hello():
    def sequence():
        if not tts or not audio or not behavior or not motion: return
        try:
            current_volume = audio.getOutputVolume()
            audio.setOutputVolume(90)
            if not motion.robotIsWakeUp():
                stand_up()
                time.sleep(3.0)
            motion.stopMove()
            tts.post.say("Hello everyone, my name is NAO")
            behavior.startBehavior("animations/Stand/Gestures/Hey_1")
            time.sleep(2.5)
            audio.setOutputVolume(current_volume)
        except Exception as e:
            try:
                audio.setOutputVolume(current_volume)
            except:
                pass

    threading.Thread(target=sequence).start()


# --- LOGICA CHAT SI VOCE (NOU) ---
def update_chat_log(sender, message):
    """Adauga mesaj in Chat Log (Safe GUI Update)."""
    if not g_chat_widget: return

    def _gui_update():
        try:
            g_chat_widget.config(state='normal')
            g_chat_widget.insert(tk.END, "[{}] {}: {}\n".format(time.strftime("%H:%M"), sender, message))
            g_chat_widget.see(tk.END)
            g_chat_widget.config(state='disabled')
        except:
            pass

    if root_global: root_global.after(0, _gui_update)


def toggle_voice_chat():
    global g_voice_enabled
    if g_voice_enabled:
        g_voice_enabled = False
        if hasattr(root_global, 'btn_voice'):
            root_global.btn_voice.config(text=tr('fun_chat_toggle_on'), bg="#4CAF50")
        try:
            asr.unsubscribe("NAO_App_Voice")
        except:
            pass
    else:
        if not asr:
            tkMessageBox.showerror("Eroare", "Modulul voce nu este disponibil.")
            return
        g_voice_enabled = True
        if hasattr(root_global, 'btn_voice'):
            root_global.btn_voice.config(text=tr('fun_chat_toggle_off'), bg="#F44336")
        try:
            try:
                asr.unsubscribe("NAO_App_Voice")
            except:
                pass
            asr.subscribe("NAO_App_Voice")
            threading.Thread(target=voice_listen_loop).start()
        except Exception as e:
            print "Eroare start voce:", e
            g_voice_enabled = False


def voice_listen_loop():
    update_chat_log("SYSTEM", "Ascult... (Comenzi: hello, sit down, disco)")
    while g_voice_enabled and is_running:
        try:
            data = memory.getData("WordRecognized")
            if data and isinstance(data, list) and len(data) >= 2:
                word = data[0]
                conf = data[1]
                if conf > 0.42:  # Prag incredere
                    update_chat_log("TU (VOCE)", word)
                    process_voice_cmd(word)
                    time.sleep(2.0)  # Pauza sa nu se repete
            time.sleep(0.2)
        except:
            pass


def process_voice_cmd(word):
    w = word.lower()
    resp = ""
    if "hello" in w or "salut" in w:
        resp = "Hello!"
        robot_wave_hello()
    elif "sit" in w or "jos" in w:
        resp = "OK, sitting down."
        sit_down()
    elif "stand" in w or "ridica" in w:
        resp = "Standing up."
        stand_up()
    elif "disco" in w:
        resp = "Party time!"
        disco_leds()
    elif "stop" in w:
        resp = "Stopping."
        if motion: motion.stopMove()
    elif "introduce" in w:
        resp = "I am NAO."
        if tts: tts.say("I am Nao robot.")

    if resp: update_chat_log("NAO", resp)


# --- Functii pentru setari VITEZA si VOLUM ---
def set_speed_preset(key):
    global g_current_speed_key
    g_current_speed_key = key
    update_speed_buttons()
    if hasattr(root_global, 'speed_slider'):
        root_global.speed_slider.set(PRESET_SPEEDS.get(key, 0.5) * 100)


def set_volume_preset(key):
    global g_current_volume_key
    vol = PRESET_VOLUMES.get(key, 60)
    g_current_volume_key = key
    if audio:
        try:
            audio.setOutputVolume(vol)
        except:
            pass
    update_volume_buttons()
    if hasattr(root_global, 'volume_slider'):
        root_global.volume_slider.set(vol)


def set_slider_speed(val):
    global g_current_speed_key
    g_current_speed_key = 'custom'
    update_speed_buttons()


def set_slider_volume(val):
    global g_current_volume_key
    g_current_volume_key = 'custom'
    if audio:
        try:
            audio.setOutputVolume(int(val))
        except:
            pass
    update_volume_buttons()


def update_speed_buttons():
    global root_global, g_current_speed_key
    active_color = "#2196F3";
    inactive_color = "#555"
    if hasattr(root_global, 'speed_buttons'):
        for key, btn in root_global.speed_buttons.items():
            if key == 'custom': continue
            btn.config(bg=(active_color if key == g_current_speed_key else inactive_color))


def update_volume_buttons():
    global root_global, g_current_volume_key
    active_color = "#4CAF50";
    inactive_color = "#555"
    if hasattr(root_global, 'volume_buttons'):
        for key, btn in root_global.volume_buttons.items():
            if key == 'custom': continue
            btn.config(bg=(active_color if key == g_current_volume_key else inactive_color))


def toggle_widget(widget):
    if widget.winfo_viewable():
        widget.pack_forget()
    else:
        widget.pack(fill='x', pady=5)


# -------------------------------
# FUNCTII CAMERA (SAFE)
# -------------------------------
def start_camera_stream():
    global g_video_handle, g_camera_thread_running
    if not video or g_camera_thread_running: return
    if IN_TEST_MODE:
        tkMessageBox.showinfo("Mod Test", "Camera nu este disponibila in Modul Test.")
        return
    try:
        g_video_handle = video.subscribeCamera("py_client", 0, 1, 11, 15)
        g_camera_thread_running = True
        threading.Thread(target=camera_loop).start()
    except Exception as e:
        print "Eroare pornire camera:", e


def stop_camera_stream():
    global g_video_handle, g_camera_thread_running
    if not video or not g_camera_thread_running: return
    try:
        if g_video_handle: video.unsubscribe(g_video_handle)
    except Exception as e:
        print "Eroare oprire camera:", e
    g_video_handle = None
    g_camera_thread_running = False
    if g_video_label:
        g_video_label.config(image=None)
        g_video_label.image = None


def camera_loop():
    global g_video_label, g_video_handle, g_camera_thread_running, g_latest_pil_image
    while g_camera_thread_running and g_video_handle:
        try:
            img_data = video.getImageRemote(g_video_handle)
            if img_data:
                width, height = img_data[0], img_data[1]
                raw_bytes = img_data[6]
                pil_image = Image.frombytes('RGB', (width, height), raw_bytes)
                # Thread-safe update
                with g_camera_lock:
                    g_latest_pil_image = pil_image
            time.sleep(1.0 / 20)
        except:
            g_camera_thread_running = False


def video_updater_loop():
    global g_latest_pil_image, g_latest_tk_image
    if not is_running: return

    local_pil_image = None
    # Copiem imaginea sub lock
    with g_camera_lock:
        if g_latest_pil_image:
            local_pil_image = g_latest_pil_image.copy()

    # Conversie in Main Thread (Prevenire Crash)
    if g_camera_thread_running and g_video_label and local_pil_image:
        try:
            if g_video_label.winfo_exists():
                g_latest_tk_image = ImageTk.PhotoImage(local_pil_image)
                g_video_label.config(image=g_latest_tk_image)
                g_video_label.image = g_latest_tk_image
        except tk.TclError:
            pass

    root_global.after(50, video_updater_loop)


# -------------------------------
# GUI (Dashboard v12.9)
# -------------------------------
def open_dashboard(root):
    global root_global, g_video_label, g_latest_tk_image, g_chat_widget
    root_global = root
    g_latest_tk_image = None
    g_chat_widget = None

    for w in root.winfo_children(): w.destroy()
    root.title(tr('app_title_main_test') if IN_TEST_MODE else tr('app_title_main'))
    root.geometry("800x750")  # Putin mai inalt pentru chat
    root.configure(bg="#222")

    style = ttk.Style()
    try:
        style.theme_create("dark_notebook", parent="alt", settings={
            "TNotebook": {"configure": {"background": "#222", "borderwidth": 0}},
            "TNotebook.Tab": {
                "configure": {"padding": [10, 5], "font": ('Arial', 10, 'bold'), "background": "#444",
                              "foreground": "#ccc", "borderwidth": 0},
                "map": {"background": [("selected", "#2196F3")], "foreground": [("selected", "white")]}
            }
        })
    except tk.TclError:
        pass
    style.theme_use("dark_notebook")

    # --- Header ---
    hdr = tk.Frame(root, bg="#333", height=60);
    hdr.pack(fill="x")
    tk.Label(hdr, text=tr('dashboard_title'), font=("Arial", 20, "bold"), bg="#333", fg="white").pack(side="left",
                                                                                                      padx=20, pady=10)
    lang_frame = tk.Frame(hdr, bg="#333");
    lang_frame.pack(side="left", padx=10)
    btn_ro = tk.Button(lang_frame, text="RO", relief="flat", font=("Arial", 9, "bold"),
                       bg=("#2196F3" if CURRENT_LANG == 'ro' else "#555"), fg="white", activebackground="#2196F3",
                       activeforeground="white", command=lambda: set_language('ro', root))
    btn_ro.pack(side="left", padx=2, ipadx=5)
    btn_en = tk.Button(lang_frame, text="EN", relief="flat", font=("Arial", 9, "bold"),
                       bg=("#2196F3" if CURRENT_LANG == 'en' else "#555"), fg="white", activebackground="#2196F3",
                       activeforeground="white", command=lambda: set_language('en', root))
    btn_en.pack(side="left", padx=2, ipadx=5)
    root.bat_lbl = tk.Label(hdr, text=tr('battery_label_default'), font=("Arial", 12), bg="#444", fg="white", width=25)
    root.bat_lbl.pack(side="right", padx=20, pady=10)
    root.name_lbl = tk.Label(hdr, text=tr('robot_label_default'), font=("Arial", 12), bg="#333", fg="#ccc")
    root.name_lbl.pack(side="right", padx=10, pady=10)

    # --- Footer ---
    footer_frame = tk.Frame(root, bg="#222")
    footer_frame.pack(side="bottom", fill="x", pady=10, padx=20)
    tk.Button(footer_frame, text=tr('disconnect'), bg="#757575", fg="white", font=("Arial", 12, "bold"),
              relief="flat", activebackground="#555", activeforeground="white",
              command=lambda: disconnect_and_rest(root)).pack(side="left", expand=True, padx=10, ipady=10)
    tk.Button(footer_frame, text=tr('shutdown_button'), bg="#D32F2F", fg="white", font=("Arial", 12, "bold"),
              relief="flat", activebackground="#AA2222", activeforeground="white",
              command=shutdown_robot).pack(side="right", expand=True, padx=10, ipady=10)

    # --- TAB-URI ---
    notebook = ttk.Notebook(root)
    tab1 = tk.Frame(notebook, bg="#222");
    tab2 = tk.Frame(notebook, bg="#222");
    tab3 = tk.Frame(notebook, bg="#222");
    tab4 = tk.Frame(notebook, bg="#222")
    notebook.add(tab1, text=tr('tab_control'));
    notebook.add(tab2, text=tr('tab_actions'))
    notebook.add(tab3, text=tr('tab_fun'));
    notebook.add(tab4, text=tr('tab_camera'))
    notebook.pack(fill="both", expand=True, padx=20, pady=(20, 10))
    root.notebook = notebook

    # --- TAB 1: Control ---
    left_ctrl = tk.LabelFrame(tab1, text=tr('control_move_title'), bg="#222", fg="white", font=("Arial", 12, "bold"),
                              bd=2, relief="groove")
    left_ctrl.pack(side="left", fill="both", expand=True, padx=(0, 10))
    tk.Label(left_ctrl, text=tr('control_instructions'), bg="#222", fg="#aaa", font=("Consolas", 14), pady=20).pack()

    sld_v = tk.Frame(left_ctrl, bg="#222");
    sld_v.pack(fill="x", padx=20, pady=10)
    tk.Label(sld_v, text=tr('control_speed_label'), bg="#222", fg="white").pack(anchor="w", pady=(0, 5))
    speed_frame = tk.Frame(sld_v, bg="#222");
    speed_frame.pack(fill="x")
    root_global.speed_buttons = {
        'slow': mk_toggle_btn(speed_frame, tr('speed_slow'), "#2196F3", lambda: set_speed_preset('slow')),
        'medium': mk_toggle_btn(speed_frame, tr('speed_medium'), "#2196F3", lambda: set_speed_preset('medium')),
        'fast': mk_toggle_btn(speed_frame, tr('speed_fast'), "#2196F3", lambda: set_speed_preset('fast'))
    }
    root_global.speed_buttons['slow'].pack(side="left", fill="x", expand=True, padx=2)
    root_global.speed_buttons['medium'].pack(side="left", fill="x", expand=True, padx=2)
    root_global.speed_buttons['fast'].pack(side="left", fill="x", expand=True, padx=2)
    root_global.speed_slider = tk.Scale(sld_v, from_=10, to=100, resolution=5, orient="horizontal", bg="#333",
                                        fg="white", highlightthickness=0, troughcolor="#555",
                                        activebackground="#2196F3", command=set_slider_speed)
    root_global.speed_slider.set(PRESET_SPEEDS[g_current_speed_key] * 100)
    btn_settings_speed = mk_toggle_btn(speed_frame, u"⚙️", "#757575", lambda: toggle_widget(root_global.speed_slider))
    btn_settings_speed.pack(side="left", fill="x", padx=2)

    sld_vol = tk.Frame(left_ctrl, bg="#222");
    sld_vol.pack(fill="x", padx=20, pady=10)
    tk.Label(sld_vol, text=tr('control_volume_label'), bg="#222", fg="white").pack(anchor="w", pady=(0, 5))
    vol_frame = tk.Frame(sld_vol, bg="#222");
    vol_frame.pack(fill="x")
    root_global.volume_buttons = {
        'mute': mk_toggle_btn(vol_frame, tr('vol_mute'), "#4CAF50", lambda: set_volume_preset('mute')),
        'low': mk_toggle_btn(vol_frame, tr('vol_low'), "#4CAF50", lambda: set_volume_preset('low')),
        'medium': mk_toggle_btn(vol_frame, tr('vol_medium'), "#4CAF50", lambda: set_volume_preset('medium')),
        'high': mk_toggle_btn(vol_frame, tr('vol_high'), "#4CAF50", lambda: set_volume_preset('high'))
    }
    root_global.volume_buttons['mute'].pack(side="left", fill="x", expand=True, padx=2)
    root_global.volume_buttons['low'].pack(side="left", fill="x", expand=True, padx=2)
    root_global.volume_buttons['medium'].pack(side="left", fill="x", expand=True, padx=2)
    root_global.volume_buttons['high'].pack(side="left", fill="x", expand=True, padx=2)
    root_global.volume_slider = tk.Scale(sld_vol, from_=0, to=100, resolution=5, orient="horizontal", bg="#333",
                                         fg="white", highlightthickness=0, troughcolor="#555",
                                         activebackground="#4CAF50", command=set_slider_volume)
    if audio: root_global.volume_slider.set(audio.getOutputVolume())
    btn_settings_vol = mk_toggle_btn(vol_frame, u"⚙️", "#757575", lambda: toggle_widget(root_global.volume_slider))
    btn_settings_vol.pack(side="left", fill="x", padx=2)
    update_speed_buttons();
    update_volume_buttons()

    right_posture = tk.LabelFrame(tab1, text=tr('control_posture_title'), bg="#222", fg="white",
                                  font=("Arial", 12, "bold"), bd=2, relief="groove")
    right_posture.pack(side="right", fill="both", expand=True, padx=(10, 0))
    mk_btn(right_posture, tr('stand_up'), "#4CAF50", stand_up).pack(fill='x', padx=20, pady=10, ipady=10)
    mk_btn(right_posture, tr('sit_down'), "#FF9800", sit_down).pack(fill='x', padx=20, pady=10, ipady=10)
    mk_btn(right_posture, tr('wave_hello'), "#2196F3", robot_wave_hello).pack(fill='x', padx=20, pady=10, ipady=10)

    # --- TAB 2: Actiuni ---
    tab2.columnconfigure(0, weight=1);
    tab2.columnconfigure(1, weight=1);
    tab2.rowconfigure(2, weight=1)
    tk.Label(tab2, text=tr('actions_search_label'), font=("Arial", 11), bg="#222", fg="#ccc").grid(row=0, column=0,
                                                                                                   columnspan=2,
                                                                                                   pady=(10, 0),
                                                                                                   sticky="w", padx=10)
    search_entry = tk.Entry(tab2, font=("Arial", 14), bg="#444", fg="white", relief="flat")
    search_entry.grid(row=1, column=0, columnspan=2, sticky="ew", padx=10, pady=(5, 10))
    search_entry.bind("<KeyRelease>", on_behavior_search)
    list_frame = tk.Frame(tab2, bg="#333", bd=1);
    list_frame.grid(row=2, column=0, columnspan=2, sticky="nsew", padx=10)
    scrollbar = tk.Scrollbar(list_frame, orient="vertical")
    behavior_listbox = tk.Listbox(list_frame, bg="#444", fg="white", font=("Consolas", 12), selectbackground="#2196F3",
                                  yscrollcommand=scrollbar.set, relief="flat")
    scrollbar.config(command=behavior_listbox.yview);
    scrollbar.pack(side="right", fill="y")
    behavior_listbox.pack(side="left", fill="both", expand=True)
    root_global.behavior_listbox = behavior_listbox
    load_behaviors(behavior_listbox)
    mk_btn(tab2, tr('actions_load_list'), "#2196F3", lambda: load_behaviors(behavior_listbox)).grid(row=3, column=0,
                                                                                                    sticky="ew",
                                                                                                    padx=10, pady=10,
                                                                                                    ipady=10)
    mk_btn(tab2, tr('actions_run_selected'), "#4CAF50", lambda: run_selected_behavior(behavior_listbox)).grid(row=3,
                                                                                                              column=1,
                                                                                                              sticky="ew",
                                                                                                              padx=10,
                                                                                                              pady=10,
                                                                                                              ipady=10)

    # --- TAB 3: Distractie & Voce (ACTUALIZAT) ---
    tts_frame = tk.LabelFrame(tab3, text=tr('fun_speak_title'), bg="#222", fg="white", font=("Arial", 12, "bold"), bd=2,
                              relief="groove")
    tts_frame.pack(fill="x", padx=10, pady=10)
    tk.Label(tts_frame, text=tr('fun_speak_label'), bg="#222", fg="#ccc").pack(padx=10, anchor="w")
    root_global.tts_entry = tk.Entry(tts_frame, font=("Arial", 14), bg="#444", fg="white", relief="flat")
    root_global.tts_entry.pack(fill="x", padx=10, pady=5, ipady=5)
    mk_btn(tts_frame, tr('fun_speak_button'), "#2196F3", robot_say).pack(fill="x", padx=10, pady=(0, 10), ipady=5)

    # CHAT LOG FRAME (NOU)
    chat_frame = tk.LabelFrame(tab3, text=tr('fun_chat_title'), bg="#222", fg="white", font=("Arial", 12, "bold"), bd=2,
                               relief="groove")
    chat_frame.pack(fill="both", expand=True, padx=10, pady=5)

    # Scrolled Text pentru Log
    g_chat_widget = ScrolledText.ScrolledText(chat_frame, state='disabled', bg="#333", fg="white",
                                              font=("Consolas", 10), height=8)
    g_chat_widget.pack(fill="both", expand=True, padx=10, pady=5)

    # Buton Toggle Voice
    root_global.btn_voice = mk_btn(chat_frame, tr('fun_chat_toggle_on'), "#4CAF50", toggle_voice_chat)
    root_global.btn_voice.pack(fill="x", padx=10, pady=5)

    led_frame = tk.LabelFrame(tab3, text=tr('fun_visual_title'), bg="#222", fg="white", font=("Arial", 12, "bold"),
                              bd=2, relief="groove")
    led_frame.pack(fill="x", padx=10, pady=10)
    mk_btn(led_frame, tr('fun_disco_button'), "#E91E63", disco_leds).pack(padx=10, pady=15, ipady=5)

    # --- TAB 4: Camera ---
    if PIL_AVAILABLE:
        cam_btn_frame = tk.Frame(tab4, bg="#222");
        cam_btn_frame.pack(fill="x", pady=10)
        mk_btn(cam_btn_frame, tr('camera_start'), "#4CAF50", start_camera_stream).pack(side="left", fill='x',
                                                                                       expand=True, padx=10, ipady=10)
        mk_btn(cam_btn_frame, tr('camera_stop'), "#FF9800", stop_camera_stream).pack(side="left", fill='x', expand=True,
                                                                                     padx=10, ipady=10)
        g_video_label = tk.Label(tab4, bg="black", width=320, height=240)
        g_video_label.pack(fill="both", expand=True, padx=20, pady=20)
        tk.Label(tab4, text=tr('camera_note'), bg="#222", fg="#777").pack(side="bottom")
    else:
        tk.Label(tab4, text=tr('camera_no_pillow'), font=("Arial", 12, "bold"), bg="#444", fg="#FFC107",
                 justify="center").pack(expand=True, padx=20, pady=20)

    root.bind("<KeyPress>", on_key_press);
    root.bind("<KeyRelease>", on_key_release);
    root.focus_set()


# --- Helpers ---
def mk_btn(parent, text, color, cmd):
    btn = tk.Button(parent, text=text, bg=color, fg="white", font=("Arial", 10, "bold"), relief="flat", borderwidth=0,
                    highlightthickness=1, highlightbackground=parent.cget("bg"), highlightcolor="#2196F3", command=cmd,
                    activebackground="#333", activeforeground="white", padx=15, pady=5)
    btn.bind("<Enter>", lambda e: e.widget.config(highlightbackground="#2196F3"))
    btn.bind("<Leave>", lambda e: e.widget.config(highlightbackground=parent.cget("bg")))
    return btn


def mk_toggle_btn(parent, text, color, cmd):
    btn = tk.Button(parent, text=text, bg="#555", fg="white", font=("Arial", 9, "bold"), relief="flat", borderwidth=0,
                    highlightthickness=1, highlightbackground=parent.cget("bg"), highlightcolor=color, command=cmd,
                    activebackground=color, activeforeground="white", padx=10, pady=5)
    btn.bind("<Enter>", lambda e: e.widget.config(highlightbackground=color))
    btn.bind("<Leave>", lambda e: e.widget.config(highlightbackground=parent.cget("bg")))
    return btn


def disconnect_and_rest(root):
    global is_running, x_vel, y_vel, r_vel, g_camera_thread_running, IN_TEST_MODE, g_voice_enabled
    is_running = False;
    IN_TEST_MODE = False;
    g_camera_thread_running = False;
    g_voice_enabled = False
    x_vel, y_vel, r_vel = 0.0, 0.0, 0.0

    def rest_and_switch():
        if motion:
            try:
                if g_video_handle: video.unsubscribe(g_video_handle)
            except:
                pass
            try:
                motion.stopMove();
                posture.goToPosture("Sit", 0.5);
                motion.rest()
            except:
                pass
            try:
                asr.unsubscribe("NAO_App_Voice")
            except:
                pass
        root.after(0, lambda: start_gui(root))

    threading.Thread(target=rest_and_switch).start()


def on_key_press(event):
    global x_vel, y_vel, r_vel
    if event.widget.winfo_class() in ['Entry', 'Text']: return
    k = event.keysym.lower()
    current_speed = PRESET_SPEEDS.get(g_current_speed_key, 0.5)
    if k == 'w':
        x_vel = current_speed
    elif k == 's':
        x_vel = -current_speed
    elif k == 'a':
        r_vel = current_speed
    elif k == 'd':
        r_vel = -current_speed
    elif k == 'space':
        x_vel = y_vel = r_vel = 0.0


def on_key_release(event):
    if event.widget.winfo_class() in ['Entry', 'Text']: return
    global x_vel, y_vel, r_vel
    k = event.keysym.lower()
    if k in ['w', 's']: x_vel = 0.0
    if k in ['a', 'd']: r_vel = 0.0


# -------------------------------
# START GUI v12.4
# -------------------------------
def start_gui(existing_root=None):
    global root_global, is_running, IN_TEST_MODE
    is_running = False;
    IN_TEST_MODE = False
    root = existing_root if existing_root else tk.Tk()
    root_global = root
    root.title(tr('app_title_connect'));
    root.geometry("400x500");
    root.configure(bg="#222")
    for w in root.winfo_children(): w.destroy()

    frame = tk.Frame(root, bg="#333", padx=20, pady=20);
    frame.pack(expand=True, fill="both", padx=20, pady=20)
    lang_frame = tk.Frame(frame, bg="#333");
    lang_frame.pack(anchor="ne")
    btn_ro = tk.Button(lang_frame, text="RO", relief="flat", font=("Arial", 9, "bold"),
                       bg=("#2196F3" if CURRENT_LANG == 'ro' else "#555"), fg="white", activebackground="#2196F3",
                       activeforeground="white", command=lambda: set_language('ro', root))
    btn_ro.pack(side="left", padx=2, ipadx=5)
    btn_en = tk.Button(lang_frame, text="EN", relief="flat", font=("Arial", 9, "bold"),
                       bg=("#2196F3" if CURRENT_LANG == 'en' else "#555"), fg="white", activebackground="#2196F3",
                       activeforeground="white", command=lambda: set_language('en', root))
    btn_en.pack(side="left", padx=2, ipadx=5)

    tk.Label(frame, text=tr('connect_title'), font=("Arial", 18, "bold"), bg="#333", fg="white").pack(pady=(0, 20))
    tk.Label(frame, text=tr('connect_ip_label'), bg="#333", fg="#ccc", font=("Arial", 12)).pack(anchor="w")
    ip_entry = tk.Entry(frame, font=("Arial", 14), justify='center', bg="#555", fg="white", relief="flat",
                        insertbackground="white")
    ip_entry.pack(fill="x", pady=5, ipady=5)
    status_label = tk.Label(frame, text="", fg="red", bg="#333", font=("Arial", 10));
    status_label.pack()

    def attempt_connection(event=None):
        ip = ip_entry.get()
        if not ip: status_label.config(text=tr('connect_ip_error'), fg="red"); return
        if ip.lower() == "test":
            status_label.config(text=tr('connect_test_mode'), fg="#00FF00")
            start_test_mode(status_label, root)
        else:
            threading.Thread(target=connect_to_nao, args=(ip, status_label, root)).start()

    btn = tk.Button(frame, text=tr('connect'), bg="#2196F3", fg="white", font=("Arial", 12, "bold"), relief="flat",
                    activeforeground="white", activebackground="#1976D2", command=attempt_connection)
    btn.pack(fill="x", pady=10, ipady=5)
    ip_entry.bind("<Return>", attempt_connection)

    tk.Label(frame, text=tr('connect_history_label'), bg="#333", fg="#ccc", font=("Arial", 12)).pack(anchor="w",
                                                                                                     pady=(10, 5))
    hist_frame = tk.Frame(frame, bg="#555", bd=1);
    hist_frame.pack(fill="both", expand=True)
    scrollbar = tk.Scrollbar(hist_frame, orient="vertical")
    hist_listbox = tk.Listbox(hist_frame, bg="#444", fg="white", font=("Consolas", 11), selectbackground="#2196F3",
                              relief="flat", borderwidth=0, yscrollcommand=scrollbar.set, height=5)
    scrollbar.config(command=hist_listbox.yview);
    scrollbar.pack(side="right", fill="y")
    hist_listbox.pack(side="left", fill="both", expand=True)
    hist_listbox.bind("<Double-Button-1>", lambda e: on_history_connect(e, status_label, root))
    load_robot_history(hist_listbox)
    if not existing_root: root.mainloop()


if __name__ == "__main__":
    load_app_settings()
    if not PIL_AVAILABLE and NAOQI_AVAILABLE:
        root = tk.Tk();
        root.withdraw()
        tkMessageBox.showerror("Dependinta Lipsa",
                               "Biblioteca 'Pillow' (PIL) nu este gasita.\n\nFunctia de camera nu va merge.\nVa rugam rulati:\n\npip install Pillow==6.2.2")
        root.destroy()
    start_gui()