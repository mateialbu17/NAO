#- * - coding: utf - 8 -
#-
# NAO Commander v13.0 - ULTIMATE EDITION
# FUNCTIONALITATE: 100% INTEGRATA (v12.9 Logic)
# DESIGN: CUSTOM DARK THEME (Python 2.7 Compatible)

import threading
import time
import Tkinter as tk
import tkMessageBox
import ttk
import ScrolledText
import subprocess
import ftplib

# --- DEPENDINTE ---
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
    print "[WARN] Naoqi lipsa. Ruleaza in mod restrictionat."

# --- CONSTANTE DESIGN (THEME) ---
THEME = {
    "bg": "#212121",  # Fundal principal (Dark Grey)
    "panel_bg": "#303030",  # Fundal panouri/carduri
    "fg": "#ECEFF1",  # Text Principal (Alb-Gri)
    "accent": "#00ADB5",  # Culoare principala (Cyan)
    "danger": "#E91E63",  # Rosu (Stop/Shutdown)
    "success": "#4CAF50",  # Verde (Start)
    "warning": "#FFC107",  # Galben
    "font_main": ("Segoe UI", 10),
    "font_bold": ("Segoe UI", 10, "bold"),
    "font_title": ("Segoe UI", 14, "bold"),
    "font_header": ("Segoe UI", 22, "bold")
}

# --- CONSTANTE LOGICE ---
NAO_PORT = 9559
PRESET_SPEEDS = {'slow': 0.3, 'medium': 0.6, 'fast': 1.0}
PRESET_VOLUMES = {'mute': 0, 'low': 30, 'medium': 60, 'high': 90}
IP_HISTORY_FILE = "robot_history.txt"
SETTINGS_FILE = "app_settings.txt"

VOCABULARY_LIST = [
    "hello", "hi", "buna", "salut",
    "sit down", "stai jos", "stand up", "ridica te",
    "disco", "party", "stop", "opreste", "introduce yourself"
]

# --- VARIABILE GLOBALE ---
motion, posture, tts, battery, memory, behavior, audio, leds, system, video, asr = (None,) * 11
is_running = True
is_charging = False
x_vel, y_vel, r_vel = 0.0, 0.0, 0.0
robot_name = "NAO"
battery_level = "--%"
g_robot_history = []
root_global = None
g_connected_ip = ""

# Globale Camera (Safe Threading)
g_video_handle = None
g_video_label = None
g_camera_thread_running = False
g_latest_pil_image = None
g_latest_tk_image = None
g_camera_lock = threading.Lock()

# Globale Voce
IN_TEST_MODE = False
g_current_speed_key = 'medium'
g_current_volume_key = 'medium'
g_voice_enabled = False
g_chat_widget = None

# --- TRADUCERI ---
LANG_STRINGS = {
    'ro': {
        'title': "NAO COMMANDER",
        'connect': "CONECTARE", 'disconnect': "DECONECTARE",
        'shutdown': "OPRIRE TOTALA",
        'tabs': ["CONTROL", "ACTIUNI", "VOCE & AI", "CAMERA"],
        'batt': "Baterie", 'rob': "Robot",
        'stand': "RIDICA-TE", 'sit': "ASEAZA-TE", 'wave': "SALUT",
        'speak': "Trimite Text", 'listen_on': "ASCULTA (Microfon)", 'listen_off': "STOP ASCULTARE",
        'cam_start': "PORNESTE VIDEO", 'cam_stop': "OPRESTE VIDEO",
        'log': "JURNAL COMUNICARE", 'behaviors': "Comportamente Instalate"
    },
    'en': {
        'title': "NAO COMMANDER",
        'connect': "CONNECT", 'disconnect': "DISCONNECT",
        'shutdown': "SHUTDOWN",
        'tabs': ["CONTROL", "ACTIONS", "VOICE & AI", "CAMERA"],
        'batt': "Battery", 'rob': "Robot",
        'stand': "STAND UP", 'sit': "SIT DOWN", 'wave': "WAVE",
        'speak': "Send Text", 'listen_on': "LISTEN (Mic)", 'listen_off': "STOP LISTENING",
        'cam_start': "START VIDEO", 'cam_stop': "STOP VIDEO",
        'log': "COMMUNICATION LOG", 'behaviors': "Installed Behaviors"
    }
}
g_settings = {'lang': 'ro'}


def tr(key): return LANG_STRINGS[g_settings['lang']].get(key, key)


# --- HELPERE VIZUALE (SKINNING MANUAL) ---
def create_styled_button(parent, text, command, bg_color=THEME["panel_bg"], fg_color=THEME["fg"], width=None):
    """Creeaza un buton modern (Flat) care isi schimba culoarea la hover."""
    btn = tk.Button(parent, text=text, command=command,
                    bg=bg_color, fg=fg_color,
                    activebackground=fg_color, activeforeground=bg_color,
                    relief="flat", borderwidth=0,
                    font=THEME["font_bold"], padx=15, pady=8)
    if width: btn.configure(width=width)

    # Hover Effects
    def on_enter(e): btn['bg'] = fg_color; btn['fg'] = bg_color

    def on_leave(e): btn['bg'] = bg_color; btn['fg'] = fg_color

    btn.bind("<Enter>", on_enter)
    btn.bind("<Leave>", on_leave)
    return btn


def create_card(parent, title):
    """Creeaza un container cu bordura si titlu (Card UI)."""
    frame = tk.LabelFrame(parent, text="  " + title + "  ", bg=THEME["bg"], fg=THEME["accent"],
                          font=THEME["font_bold"], relief="solid", bd=1)
    return frame


# --- DUMMY PROXY (TEST) ---
class DummyProxy(object):
    def __init__(self, name="Dummy"):
        self._name = name

    def __getattr__(self, name):
        def method(*args, **kwargs):
            if name == 'getBatteryCharge': return 88
            if name == 'robotName': return "SimulatedNAO"
            if name == 'getData' and args and "WordRecognized" in args[0]: return ["hello", 0.5]
            return None

        return method


# --- LOGICA DE CONECTARE & SYSTEM ---
def load_app_settings():
    try:
        with open(SETTINGS_FILE, 'r') as f:
            for line in f:
                if '=' in line: g_settings[line.split('=')[0]] = line.split('=')[1].strip()
    except:
        pass


def save_app_settings():
    try:
        with open(SETTINGS_FILE, 'w') as f:
            for k, v in g_settings.items(): f.write(k + '=' + v + '\n')
    except:
        pass


def set_language(lang, root):
    g_settings['lang'] = lang;
    save_app_settings()
    if is_running:
        open_dashboard(root)
    else:
        start_gui(root)


def connect_to_nao(ip, status_lbl, root):
    global motion, posture, tts, battery, memory, behavior, audio, leds, system, video, asr
    global robot_name, is_running, g_connected_ip

    status_lbl.config(text="Conectare in curs...", fg=THEME["warning"])
    root.update()

    try:
        motion = ALProxy("ALMotion", ip, NAO_PORT)
        posture = ALProxy("ALRobotPosture", ip, NAO_PORT)
        tts = ALProxy("ALTextToSpeech", ip, NAO_PORT)
        battery = ALProxy("ALBattery", ip, NAO_PORT)
        memory = ALProxy("ALMemory", ip, NAO_PORT)
        behavior = ALProxy("ALBehaviorManager", ip, NAO_PORT)
        audio = ALProxy("ALAudioDevice", ip, NAO_PORT)
        system = ALProxy("ALSystem", ip, NAO_PORT)
        video = ALProxy("ALVideoDevice", ip, NAO_PORT)

        try:
            asr = ALProxy("ALSpeechRecognition", ip, NAO_PORT)
            asr.pause(True)
            asr.setLanguage("English")
            asr.setVocabulary(VOCABULARY_LIST, False)
            asr.pause(False)
        except:
            asr = None

        if posture.getPostureFamily() == "Standing":
            motion.wakeUp();
            motion.setStiffnesses("Body", 1.0);
            motion.moveInit()

        robot_name = system.robotName()
        g_connected_ip = ip
        is_running = True

        threading.Thread(target=robot_movement_loop).start()
        threading.Thread(target=telemetry_loop).start()
        root.after(100, video_updater_loop)

        save_history(ip, robot_name)
        root.after(500, lambda: open_dashboard(root))

    except Exception as e:
        status_lbl.config(text="Eroare: " + str(e)[:40], fg=THEME["danger"])


def start_test_mode(root):
    global motion, posture, tts, is_running, IN_TEST_MODE, robot_name
    IN_TEST_MODE = True;
    is_running = True;
    robot_name = "TEST-MODE"
    motion = posture = tts = DummyProxy()
    threading.Thread(target=robot_movement_loop).start()
    root.after(500, lambda: open_dashboard(root))


# --- LOGICA CONTROL ---
def robot_movement_loop():
    while is_running:
        if motion and not IN_TEST_MODE:
            try:
                if motion.robotIsWakeUp(): motion.moveToward(x_vel, y_vel, r_vel)
            except:
                pass
        time.sleep(0.1)


def telemetry_loop():
    global battery_level
    while is_running:
        if battery:
            try:
                battery_level = str(battery.getBatteryCharge()) + "%"
            except:
                battery_level = "Err"
        time.sleep(2)
        if root_global: root_global.after(0, update_telemetry_gui)


def update_telemetry_gui():
    try:
        if hasattr(root_global, 'lbl_bat'): root_global.lbl_bat.config(text=battery_level)
    except:
        pass


# --- FUNCTII ACTIUNI ---
def stand_up():
    threading.Thread(target=lambda: posture.goToPosture("Stand", 0.5) if posture else None).start()
    if motion: motion.setStiffnesses("Body", 1.0)


def sit_down():
    def seq():
        if motion: motion.stopMove()
        if posture: posture.goToPosture("Sit", 0.5)
        if motion: motion.rest()

    threading.Thread(target=seq).start()


def robot_wave():
    def seq():
        if tts: tts.post.say("Hello!")
        if behavior: behavior.startBehavior("animations/Stand/Gestures/Hey_1")

    threading.Thread(target=seq).start()


def robot_speak():
    try:
        txt = root_global.ent_tts.get()
        if txt and tts:
            log_chat("TU", txt)
            threading.Thread(target=tts.say, args=(txt,)).start()
            log_chat("NAO", "...")
            root_global.ent_tts.delete(0, tk.END)
    except:
        pass


# --- FUNCTII VOCE & CHAT ---
def toggle_voice():
    global g_voice_enabled
    if g_voice_enabled:
        g_voice_enabled = False
        root_global.btn_voice.config(text=tr('listen_on'), bg=THEME["accent"])
        try:
            asr.unsubscribe("NAO_App")
        except:
            pass
    else:
        if not asr and not IN_TEST_MODE: tkMessageBox.showerror("Err", "Fara modul voce"); return
        g_voice_enabled = True
        root_global.btn_voice.config(text=tr('listen_off'), bg=THEME["danger"])
        try:
            try:
                asr.unsubscribe("NAO_App")
            except:
                pass
            asr.subscribe("NAO_App")
            threading.Thread(target=listen_loop).start()
        except:
            pass


def listen_loop():
    log_chat("SYSTEM", "Ascultare pornita...")
    while g_voice_enabled and is_running:
        try:
            data = memory.getData("WordRecognized")
            if data and data[1] > 0.42:
                w = data[0]
                log_chat("VOCE", w)
                process_voice(w)
                time.sleep(2.0)
            time.sleep(0.2)
        except:
            pass


def process_voice(w):
    w = w.lower()
    if "hello" in w:
        robot_wave()
    elif "sit" in w:
        sit_down()
    elif "stand" in w:
        stand_up()
    elif "stop" in w:
        motion.stopMove() if motion else None


def log_chat(sender, msg):
    if not g_chat_widget: return

    def _u():
        g_chat_widget.config(state='normal')
        t = time.strftime("%H:%M")
        tag = "ai" if sender == "NAO" else "user"
        g_chat_widget.insert(tk.END, "[{}] {}: {}\n".format(t, sender, msg), tag)
        g_chat_widget.see(tk.END)
        g_chat_widget.config(state='disabled')

    root_global.after(0, _u)


# --- CAMERA (SAFE) ---
def toggle_camera(enable):
    global g_camera_thread_running, g_video_handle
    if enable:
        if IN_TEST_MODE: return
        try:
            g_video_handle = video.subscribeCamera("py_gui", 0, 1, 11, 15)
            g_camera_thread_running = True
            threading.Thread(target=camera_worker).start()
        except:
            pass
    else:
        g_camera_thread_running = False
        time.sleep(0.2)
        try:
            video.unsubscribe(g_video_handle)
        except:
            pass
        if g_video_label: g_video_label.config(image=None)


def camera_worker():
    global g_latest_pil_image
    while g_camera_thread_running:
        try:
            img = video.getImageRemote(g_video_handle)
            if img:
                pil = Image.frombytes('RGB', (img[0], img[1]), img[6])
                with g_camera_lock: g_latest_pil_image = pil
            time.sleep(0.05)
        except:
            break


def video_updater_loop():
    global g_latest_tk_image
    if is_running:
        img = None
        with g_camera_lock:
            if g_latest_pil_image: img = g_latest_pil_image.copy()
        if img and g_video_label and g_video_label.winfo_exists():
            try:
                g_latest_tk_image = ImageTk.PhotoImage(img)
                g_video_label.config(image=g_latest_tk_image)
            except:
                pass
        root_global.after(60, video_updater_loop)


# --- INPUT HANDLERS ---
def set_spd(val): global g_current_speed_key; g_current_speed_key = 'custom'


def set_vol(val):
    if audio: audio.setOutputVolume(int(val))


def on_key(e):
    global x_vel, y_vel, r_vel
    k = e.keysym.lower()
    spd = PRESET_SPEEDS.get(g_current_speed_key, 0.5)
    if k == 'w':
        x_vel = spd
    elif k == 's':
        x_vel = -spd
    elif k == 'a':
        r_vel = spd
    elif k == 'd':
        r_vel = -spd
    elif k == 'space':
        x_vel = y_vel = r_vel = 0


def off_key(e):
    if e.keysym.lower() in 'wsad':
        global x_vel, y_vel, r_vel
        x_vel = 0;
        y_vel = 0;
        r_vel = 0


def load_behaviors():
    if not behavior or not root_global: return
    root_global.lb_behav.delete(0, tk.END)
    try:
        for b in behavior.getInstalledBehaviors(): root_global.lb_behav.insert(tk.END, b)
    except:
        pass


def run_sel_behavior():
    try:
        sel = root_global.lb_behav.get(root_global.lb_behav.curselection())
        threading.Thread(target=lambda: behavior.startBehavior(sel)).start()
    except:
        pass


def save_history(ip, name):
    try:
        with open(IP_HISTORY_FILE, "a") as f:
            f.write(ip + ";" + name + "\n")
    except:
        pass


def disconnect():
    global is_running
    is_running = False
    toggle_camera(False)
    start_gui(root_global)


def shutdown():
    if tkMessageBox.askyesno("Confirm", "Opresti robotul?"):
        if system: system.shutdown()
        disconnect()


# ---------------------------------------------------------
# INTERFATA GRAFICA - MODERN DASHBOARD
# ---------------------------------------------------------
def open_dashboard(root):
    global root_global, g_video_label, g_chat_widget
    root_global = root

    for w in root.winfo_children(): w.destroy()

    root.title(tr('title'))
    root.geometry("960x720")
    root.configure(bg=THEME["bg"])

    # --- HEADER (Dark Bar) ---
    header = tk.Frame(root, bg=THEME["bg"], height=80)
    header.pack(fill="x", padx=20, pady=15)

    # Logo / Titlu
    tk.Label(header, text="NAO COMMANDER", font=THEME["font_header"],
             bg=THEME["bg"], fg=THEME["accent"]).pack(side="left")

    # Status Panel (Dreapta)
    status_panel = tk.Frame(header, bg=THEME["bg"])
    status_panel.pack(side="right")

    # Battery Display (Mare)
    tk.Label(status_panel, text=tr('batt').upper(), font=("Segoe UI", 8), bg=THEME["bg"], fg="#777").grid(row=0,
                                                                                                          column=0,
                                                                                                          sticky="e")
    root.lbl_bat = tk.Label(status_panel, text=battery_level, font=("Consolas", 18, "bold"), bg=THEME["bg"],
                            fg=THEME["warning"])
    root.lbl_bat.grid(row=1, column=0, sticky="e", padx=(0, 20))

    tk.Label(status_panel, text="IP / NAME", font=("Segoe UI", 8), bg=THEME["bg"], fg="#777").grid(row=0, column=1,
                                                                                                   sticky="e")
    tk.Label(status_panel, text=robot_name, font=("Consolas", 12), bg=THEME["bg"], fg=THEME["fg"]).grid(row=1, column=1,
                                                                                                        sticky="e")

    # --- TABS (Notebook Custom) ---
    style = ttk.Style()
    style.theme_use('alt')
    # Fortam culorile sa arate "Flat" si "Dark"
    style.configure('TNotebook', background=THEME["bg"], borderwidth=0)
    style.configure('TNotebook.Tab', background=THEME["panel_bg"], foreground=THEME["fg"],
                    padding=[25, 12], font=THEME["font_bold"], borderwidth=0)
    style.map('TNotebook.Tab', background=[('selected', THEME["accent"])], foreground=[('selected', 'white')])

    nb = ttk.Notebook(root)
    nb.pack(fill="both", expand=True, padx=20, pady=(0, 10))

    # Tab Frames
    t1 = tk.Frame(nb, bg=THEME["bg"]);
    nb.add(t1, text=tr('tabs')[0])
    t2 = tk.Frame(nb, bg=THEME["bg"]);
    nb.add(t2, text=tr('tabs')[1])
    t3 = tk.Frame(nb, bg=THEME["bg"]);
    nb.add(t3, text=tr('tabs')[2])
    t4 = tk.Frame(nb, bg=THEME["bg"]);
    nb.add(t4, text=tr('tabs')[3])

    # === TAB 1: CONTROL ===
    t1.columnconfigure(0, weight=1);
    t1.columnconfigure(1, weight=1)

    # Card: Miscare
    card_move = create_card(t1, "DEPLASARE")
    card_move.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)

    tk.Label(card_move, text="Tastatura: W A S D", font=("Consolas", 12), bg=THEME["bg"], fg="#777").pack(pady=20)

    tk.Label(card_move, text="Viteza", bg=THEME["bg"], fg=THEME["fg"]).pack(anchor="w", padx=15)
    s_spd = tk.Scale(card_move, from_=10, to=100, orient="horizontal", bg=THEME["bg"], fg=THEME["fg"],
                     troughcolor="#444", activebackground=THEME["accent"], highlightthickness=0, command=set_spd)
    s_spd.set(PRESET_SPEEDS[g_current_speed_key] * 100)
    s_spd.pack(fill="x", padx=15, pady=5)
    root_global.speed_slider = s_spd

    tk.Label(card_move, text="Volum", bg=THEME["bg"], fg=THEME["fg"]).pack(anchor="w", padx=15, pady=(15, 0))
    s_vol = tk.Scale(card_move, from_=0, to=100, orient="horizontal", bg=THEME["bg"], fg=THEME["fg"],
                     troughcolor="#444", activebackground=THEME["accent"], highlightthickness=0, command=set_vol)
    if audio: s_vol.set(audio.getOutputVolume())
    s_vol.pack(fill="x", padx=15, pady=5)

    # Card: Postura
    card_post = create_card(t1, "POSTURA")
    card_post.grid(row=0, column=1, sticky="nsew", padx=10, pady=10)

    create_styled_button(card_post, tr('stand'), stand_up, bg_color=THEME["success"]).pack(fill="x", padx=20, pady=10)
    create_styled_button(card_post, tr('sit'), sit_down, bg_color=THEME["warning"], fg_color="#222").pack(fill="x",
                                                                                                          padx=20,
                                                                                                          pady=10)
    create_styled_button(card_post, tr('wave'), robot_wave, bg_color=THEME["accent"]).pack(fill="x", padx=20, pady=10)

    # === TAB 2: ACTIUNI ===
    tk.Label(t2, text=tr('behaviors'), bg=THEME["bg"], fg="#777").pack(anchor="w", padx=10, pady=5)

    lb_frame = tk.Frame(t2, bg=THEME["panel_bg"])
    lb_frame.pack(fill="both", expand=True, padx=10)
    sb = tk.Scrollbar(lb_frame)
    sb.pack(side="right", fill="y")

    lb = tk.Listbox(lb_frame, bg=THEME["panel_bg"], fg=THEME["fg"], font=("Consolas", 11),
                    selectbackground=THEME["accent"], relief="flat", borderwidth=0, yscrollcommand=sb.set)
    lb.pack(side="left", fill="both", expand=True)
    sb.config(command=lb.yview)
    root_global.lb_behav = lb
    load_behaviors()

    btn_row = tk.Frame(t2, bg=THEME["bg"])
    btn_row.pack(fill="x", pady=10)
    create_styled_button(btn_row, "EXECUTA", run_sel_behavior, bg_color=THEME["accent"]).pack(side="right", padx=10)
    create_styled_button(btn_row, "REFRESH", load_behaviors, bg_color=THEME["panel_bg"]).pack(side="right", padx=10)

    # === TAB 3: VOCE & AI ===
    t3.columnconfigure(0, weight=1);
    t3.columnconfigure(1, weight=2)

    card_voice = create_card(t3, "CONTROL VOCAL")
    card_voice.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)

    root_global.ent_tts = tk.Entry(card_voice, bg="#333", fg="white", font=THEME["font_main"], relief="flat",
                                   insertbackground="white")
    root_global.ent_tts.pack(fill="x", padx=15, pady=(20, 10), ipady=6)
    create_styled_button(card_voice, tr('speak'), robot_speak, bg_color=THEME["accent"]).pack(fill="x", padx=15, pady=5)

    tk.Label(card_voice, text="--- MICROFON ---", bg=THEME["bg"], fg="#555").pack(pady=15)

    root_global.btn_voice = create_styled_button(card_voice, tr('listen_on'), toggle_voice, bg_color=THEME["accent"])
    root_global.btn_voice.pack(fill="x", padx=15, pady=5)

    card_log = create_card(t3, tr('log'))
    card_log.grid(row=0, column=1, sticky="nsew", padx=5, pady=5)

    g_chat_widget = ScrolledText.ScrolledText(card_log, state='disabled', bg="#121212", fg=THEME["fg"],
                                              font=("Consolas", 10), borderwidth=0)
    g_chat_widget.pack(fill="both", expand=True, padx=5, pady=5)
    g_chat_widget.tag_config("user", foreground=THEME["success"])
    g_chat_widget.tag_config("ai", foreground=THEME["accent"])

    # === TAB 4: CAMERA ===
    ctrl_cam = tk.Frame(t4, bg=THEME["bg"])
    ctrl_cam.pack(pady=10)
    create_styled_button(ctrl_cam, tr('cam_start'), lambda: toggle_camera(True), bg_color=THEME["success"]).pack(
        side="left", padx=5)
    create_styled_button(ctrl_cam, tr('cam_stop'), lambda: toggle_camera(False), bg_color=THEME["danger"]).pack(
        side="left", padx=5)

    vid_cont = tk.Frame(t4, bg="black", bd=2, relief="sunken")
    vid_cont.pack(fill="both", expand=True, padx=20, pady=10)
    g_video_label = tk.Label(vid_cont, bg="black")
    g_video_label.pack(expand=True)

    # --- FOOTER ---
    footer = tk.Frame(root, bg=THEME["bg"])
    footer.pack(side="bottom", fill="x", pady=15, padx=20)

    create_styled_button(footer, tr('disconnect'), disconnect, bg_color="#444").pack(side="left")
    create_styled_button(footer, tr('shutdown'), shutdown, bg_color=THEME["danger"]).pack(side="right")

    root.bind("<KeyPress>", on_key);
    root.bind("<KeyRelease>", off_key)


# ---------------------------------------------------------
# LOGIN SCREEN (SKINNED)
# ---------------------------------------------------------
def start_gui(old_root=None):
    global root_global
    r = old_root if old_root else tk.Tk()
    root_global = r

    r.title("NAO Connect")
    r.geometry("400x550")
    r.configure(bg=THEME["bg"])

    for w in r.winfo_children(): w.destroy()

    # Logo Text
    tk.Label(r, text="NAO\nCOMMANDER", font=("Segoe UI", 26, "bold"),
             bg=THEME["bg"], fg=THEME["accent"]).pack(pady=(50, 30))

    # IP Input
    input_frame = tk.Frame(r, bg=THEME["bg"])
    input_frame.pack(fill="x", padx=50)

    tk.Label(input_frame, text="ROBOT IP ADDRESS", font=("Segoe UI", 8, "bold"), bg=THEME["bg"], fg="#777").pack(
        anchor="w")
    ent_ip = tk.Entry(input_frame, font=("Consolas", 16), bg="#333", fg="white",
                      insertbackground="white", relief="flat", justify="center")
    ent_ip.pack(fill="x", pady=(5, 20), ipady=8)

    lbl_status = tk.Label(r, text="", font=THEME["font_main"], bg=THEME["bg"], fg=THEME["danger"])
    lbl_status.pack()

    def do_con():
        ip = ent_ip.get().strip()
        if not ip: lbl_status.config(text="Introdu un IP!"); return
        if ip == "test":
            start_test_mode(r)
        else:
            threading.Thread(target=connect_to_nao, args=(ip, lbl_status, r)).start()

    create_styled_button(r, "CONNECT", do_con, bg_color=THEME["accent"], width=20).pack(pady=10)

    # Istoric
    tk.Label(r, text="ISTORIC CONEXIUNI", font=("Segoe UI", 8, "bold"), bg=THEME["bg"], fg="#555").pack(pady=(30, 5))
    lb_hist = tk.Listbox(r, bg=THEME["bg"], fg="#888", font=("Consolas", 10), relief="flat", highlightthickness=0,
                         height=5)
    lb_hist.pack(fill="x", padx=60)

    try:
        with open(IP_HISTORY_FILE, 'r') as f:
            for l in f: lb_hist.insert(0, l.split(';')[0])
    except:
        pass

    def on_hist(e):
        try:
            ent_ip.delete(0, tk.END); ent_ip.insert(0, lb_hist.get(lb_hist.curselection()))
        except:
            pass

    lb_hist.bind('<<ListboxSelect>>', on_hist)
    ent_ip.bind('<Return>', lambda e: do_con())

    if not old_root: r.mainloop()


if __name__ == "__main__":
    load_app_settings()
    if not PIL_AVAILABLE and NAOQI_AVAILABLE:
        root = tk.Tk();
        root.withdraw()
        tkMessageBox.showerror("Err", "Lipseste PIL (Pillow). Camera nu va merge.")
        root.destroy()
    start_gui()