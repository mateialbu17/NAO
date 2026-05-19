# -*- coding: utf-8 -*-
import os
import time
import json
import wave
import struct
import subprocess
import requests
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# --- CONFIGURARI ---
GOOGLE_CREDENTIALS_PATH = "/home/nao/JSON_BUN.json"
GEMINI_API_KEY = "AIzaSyCwCOyGA5SKqYFzwl15p1Vs_jOR33yxkzA"

ROBOT_PERSONA_RO = (
    "Instructiuni stricte: "
    "Esti NAO, un robot umanoid mic, simpatic si inteligent. "
    "Te afli intr-un laborator universitar. "
    "NU spune niciodata ca esti un model lingvistic AI sau ca esti creat de Google. "
    "Ai emotii simulate, esti politicos si uneori glumet. "
    "Raspunde scurt, concis (maxim 2 fraze), natural si DOAR in limba romana. "
    "Intrebarea utilizatorului este: "
)

ROBOT_PERSONA_EN = (
    "Strict instructions: "
    "You are NAO, a small, friendly and intelligent humanoid robot. "
    "You are in a university laboratory. "
    "NEVER say you are an AI language model or that you were created by Google. "
    "You have simulated emotions, you are polite and sometimes funny. "
    "Answer briefly, concisely (maximum 2 sentences), naturally and ONLY in English. "
    "The user's question is: "
)

# --- STATE GLOBALE ---
current_state = "IDLE"
chat_active = False
last_log = {}
chat_history = []
LAST_CLIENT_IP = None
qi_session = None
current_language = "RO"  # "RO" sau "EN"

os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = GOOGLE_CREDENTIALS_PATH

# ---------------------------------------------------------------------------
# INITIALIZARE SESIUNE QI
# ---------------------------------------------------------------------------
def init_naoqi():
    global qi_session
    try:
        import qi
        qi_session = qi.Session()
        qi_session.connect("tcp://127.0.0.1:9559")
        print("[NAOqi] Sesiune qi OK")
    except Exception as e:
        print("[NAOqi] Nu pot initializa qi: " + str(e))
        qi_session = None

# ---------------------------------------------------------------------------
# AUTONOMOUS MODE LOGIC (Interactiv dar "viu")
# ---------------------------------------------------------------------------
def start_chat_mode():
    if not qi_session:
        os.system("qicli call ALAutonomousLife.setState interactive >/dev/null 2>&1")
        os.system("qicli call ALAutonomousLife.setAutonomousAbilityEnabled BasicAwareness false >/dev/null 2>&1")
        return
    try:
        life = qi_session.service("ALAutonomousLife")
        life.setState("interactive")
        life.setAutonomousAbilityEnabled("BasicAwareness", False)
        life.setAutonomousAbilityEnabled("AutonomousBlinking", True)
        life.setAutonomousAbilityEnabled("BackgroundMovement", True)
        print("[AutonomousLife] Mod chat activ - robot viu, dar nu intoarce capul aiurea")
    except Exception as e:
        print("[AutonomousLife] Eroare start: " + str(e))
        os.system("qicli call ALAutonomousLife.setState interactive >/dev/null 2>&1")

def stop_chat_mode():
    if not qi_session:
        os.system("qicli call ALAutonomousLife.setAutonomousAbilityEnabled BasicAwareness true >/dev/null 2>&1")
        os.system("qicli call ALAutonomousLife.setState solitary >/dev/null 2>&1")
        return
    try:
        life = qi_session.service("ALAutonomousLife")
        life.setAutonomousAbilityEnabled("BasicAwareness", True)
        life.setState("solitary")
        print("[AutonomousLife] Mod autonom complet restaurat")
    except Exception as e:
        print("[AutonomousLife] Eroare stop: " + str(e))
        os.system("qicli call ALAutonomousLife.setState solitary >/dev/null 2>&1")

# ---------------------------------------------------------------------------
# LED HELPERS (VIA LAPTOP IP)
# ---------------------------------------------------------------------------
def notify_led_state(state):
    global LAST_CLIENT_IP
    if not LAST_CLIENT_IP: return
    try:
        url = "http://%s:5000/api/leds/state" % LAST_CLIENT_IP
        requests.post(url, data={'state': state}, timeout=0.5, verify=False)
    except: pass

# ---------------------------------------------------------------------------
# VAD - VOICE ACTIVITY DETECTION
# ---------------------------------------------------------------------------
SAMPLE_RATE    = 16000
CHANNELS       = 1
SAMPLE_WIDTH   = 2
CHUNK_DURATION = 0.05
CHUNK_SAMPLES  = int(SAMPLE_RATE * CHUNK_DURATION)
CHUNK_BYTES    = CHUNK_SAMPLES * SAMPLE_WIDTH

SILENCE_THRESHOLD = 500
MIN_SPEECH_CHUNKS  = 6
MAX_SILENCE_CHUNKS = 12
MAX_TOTAL_CHUNKS   = 200

def rms(data):
    count = len(data) // 2
    if count == 0: return 0
    fmt = "<" + str(count) + "h"
    shorts = struct.unpack(fmt, data)
    sum_sq = sum(s * s for s in shorts)
    return (sum_sq / float(count)) ** 0.5

def record_with_vad():
    global current_state

    os.system("killall -9 arecord >/dev/null 2>&1")
    os.system("killall -9 audiod >/dev/null 2>&1")
    time.sleep(0.1)

    current_state = "LISTENING"
    notify_led_state("listening")
    print("[VAD] Ascult... (vorbeste acum)")

    cmd = [
        "arecord", "-D", "default", "-f", "S16_LE",
        "-r", str(SAMPLE_RATE), "-c", str(CHANNELS),
        "--buffer-size=4096", "-"
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    chunks = []
    speech_chunks = 0
    silence_after_speech = 0
    speech_started = False
    total_chunks = 0

    try:
        while True:
            chunk = proc.stdout.read(CHUNK_BYTES)
            if not chunk or len(chunk) < CHUNK_BYTES: break

            total_chunks += 1
            energy = rms(chunk)

            if energy > SILENCE_THRESHOLD:
                speech_chunks += 1
                silence_after_speech = 0
                if speech_chunks >= MIN_SPEECH_CHUNKS: speech_started = True
                chunks.append(chunk)
            else:
                if speech_started:
                    silence_after_speech += 1
                    chunks.append(chunk)
                    if silence_after_speech >= MAX_SILENCE_CHUNKS:
                        print("[VAD] Pauza detectata, stop.")
                        break
                else:
                    chunks.append(chunk)
                    if len(chunks) > 4: chunks.pop(0)

            if total_chunks >= MAX_TOTAL_CHUNKS:
                print("[VAD] Timp maxim atins.")
                break

            if not chat_active: break
    finally:
        proc.terminate()
        proc.wait()

    if not speech_started or speech_chunks < MIN_SPEECH_CHUNKS:
        print("[VAD] Prea putina vorbire.")
        return False

    with wave.open("/home/nao/input.wav", "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(b"".join(chunks))

    durata = round(len(chunks) * CHUNK_DURATION, 1)
    print("[VAD] Inregistrat " + str(len(chunks)) + " chunks (" + str(durata) + "s)")
    return True

# ---------------------------------------------------------------------------
# STT + GEMINI
# ---------------------------------------------------------------------------
def stt_and_ai():
    global current_state, chat_history, current_language
    current_state = "PROCESSING"
    notify_led_state("processing")

    user_text = None
    try:
        from google.cloud import speech
        client = speech.SpeechClient()
        with open("/home/nao/input.wav", "rb") as f:
            content = f.read()
        if len(content) > 1000:
            audio = speech.RecognitionAudio(content=content)
            # Limba STT se schimba in functie de setarea curenta
            lang_code = "en-US" if current_language == "EN" else "ro-RO"
            cfg = speech.RecognitionConfig(
                encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
                sample_rate_hertz=SAMPLE_RATE,
                language_code=lang_code
            )
            resp = client.recognize(config=cfg, audio=audio)
            if resp.results:
                user_text = resp.results[0].alternatives[0].transcript
    except Exception as e:
        print("[STT] Eroare: " + str(e))

    if not user_text: return None, None

    # Interceptare Comenzi
    text_low = user_text.lower()
    if "baterie" in text_low or "battery" in text_low:
        try:
            r = requests.get("http://%s:5000/api/update" % LAST_CLIENT_IP, timeout=1, verify=False)
            bat = r.json().get('battery', 0)
            if current_language == "EN":
                return user_text, "My battery level is at %s percent." % bat
            else:
                return user_text, "Nivelul bateriei mele este la %s la suta." % bat
        except: pass

    if "a?aza-te" in text_low or "stai jos" in text_low or "sit down" in text_low or "sit" in text_low:
        requests.post("http://%s:5000/api/action" % LAST_CLIENT_IP, data={'act': 'sit'}, verify=False)
        if current_language == "EN":
            return user_text, "Sure, I'm sitting down now."
        else:
            return user_text, "Sigur, ma a?ez acum."

    # Selectare persona in functie de limba
    persona = ROBOT_PERSONA_EN if current_language == "EN" else ROBOT_PERSONA_RO

    # Interogare Gemini
    chat_history.append({"role": "user", "parts": [{"text": user_text}]})
    if len(chat_history) > 20: chat_history = chat_history[-20:]

    payload = {
        "systemInstruction": {"parts": [{"text": persona}]},
        "contents": chat_history
    }

    if current_language == "EN":
        reply = "I didn't understand."
    else:
        reply = "Nu am inteles."

    models = ["gemini-2.0-flash", "gemini-1.5-flash", "gemini-1.5-pro"]

    for m in models:
        try:
            url = "https://generativelanguage.googleapis.com/v1beta/models/" + m + ":generateContent?key=" + GEMINI_API_KEY
            r = requests.post(url, json=payload, headers={"Content-Type": "application/json"}, timeout=10, verify=False)
            if r.status_code == 200:
                reply = r.json()["candidates"][0]["content"]["parts"][0]["text"].replace("*", "")
                chat_history.append({"role": "model", "parts": [{"text": reply}]})
                break
            else:
                print("[GEMINI EROARE] HTTP " + str(r.status_code) + " pe " + m + ": " + r.text)
        except Exception as e:
            print("[GEMINI EXCEPTIE] " + str(e))

    default_reply = "I didn't understand." if current_language == "EN" else "Nu am inteles."
    if reply == default_reply and chat_history and chat_history[-1]["role"] == "user":
        chat_history.pop()

    return user_text, reply

# ---------------------------------------------------------------------------
# TTS
# ---------------------------------------------------------------------------
def tts_google_play(text):
    global current_state, current_language
    current_state = "SPEAKING"

    # 1. Oprim clipitul autonom temporar ca sa nu ne strice culoarea
    if qi_session:
        try: qi_session.service("ALAutonomousLife").setAutonomousAbilityEnabled("AutonomousBlinking", False)
        except: pass

    notify_led_state("speaking")

    try:
        from google.cloud import texttospeech
        client = texttospeech.TextToSpeechClient()
        s_input = texttospeech.SynthesisInput(text=text)

        # Limba TTS se schimba in functie de setarea curenta
        lang_code = "en-US" if current_language == "EN" else "ro-RO"
        voice = texttospeech.VoiceSelectionParams(
            language_code=lang_code,
            ssml_gender=texttospeech.SsmlVoiceGender.NEUTRAL
        )
        ac = texttospeech.AudioConfig(audio_encoding=texttospeech.AudioEncoding.LINEAR16)
        resp = client.synthesize_speech(input=s_input, voice=voice, audio_config=ac)

        with open("/home/nao/reply.wav", "wb") as out: out.write(resp.audio_content)
        print("[AUDIO] Redau raspunsul...")
        os.system("aplay -D default /home/nao/reply.wav")
        return True
    except Exception as e:
        print("[TTS] Eroare: " + str(e))
        return False
    finally:
        current_state = "IDLE"

        # 2. Reactivam clipitul autonom dupa ce a terminat de vorbit
        if qi_session:
            try: qi_session.service("ALAutonomousLife").setAutonomousAbilityEnabled("AutonomousBlinking", True)
            except: pass

        notify_led_state("idle")

# ---------------------------------------------------------------------------
# BUCLA PRINCIPALA
# ---------------------------------------------------------------------------
def chat_loop():
    global chat_active, last_log, current_state
    while True:
        if chat_active:
            got_speech = record_with_vad()
            if not got_speech:
                current_state = "IDLE"
                notify_led_state("idle")
                time.sleep(0.3)
                continue

            u_text, reply = stt_and_ai()
            if u_text:
                print("[User] " + u_text)
                print("[NAO]  " + reply)
                last_log = {"sender": "NAO", "msg": reply, "user": u_text, "id": time.time()}
                tts_google_play(reply)
            else:
                print("[VAD] N-am recunoscut text.")
                current_state = "IDLE"
                notify_led_state("idle")
                time.sleep(0.3)
        else:
            current_state = "IDLE"
            time.sleep(1)

# ---------------------------------------------------------------------------
# HTTP SERVER
# ---------------------------------------------------------------------------
class RequestHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): pass

    def do_GET(self):
        global chat_active, current_state, SILENCE_THRESHOLD, LAST_CLIENT_IP, current_language
        LAST_CLIENT_IP = self.client_address[0]

        if self.path == "/start":
            init_naoqi()
            chat_active = True
            start_chat_mode()
            self._ok("OK")

        elif self.path == "/stop":
            chat_active = False
            current_state = "IDLE"
            notify_led_state("idle")
            stop_chat_mode()
            self._ok("OK")

        elif self.path == "/status":
            body = json.dumps({"active": chat_active, "state": current_state, "log": last_log, "language": current_language})
            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))

        elif self.path.startswith("/say_custom"):
            try:
                from urllib.parse import urlparse, parse_qs
                params = parse_qs(urlparse(self.path).query)
                text_to_say = params.get("text", [""])[0]
                if text_to_say:
                    print("[Custom TTS] " + text_to_say)
                    tts_google_play(text_to_say)
                self._ok("OK")
            except Exception as e:
                print("[Custom TTS] Eroare: " + str(e))
                self.send_response(500)
                self.end_headers()

        elif self.path.startswith("/set_threshold"):
            try:
                from urllib.parse import urlparse, parse_qs
                params = parse_qs(urlparse(self.path).query)
                val = int(params.get("val", [500])[0])
                SILENCE_THRESHOLD = val
                print("[VAD] Prag nou: " + str(SILENCE_THRESHOLD))
                self._ok("Threshold set to " + str(val))
            except:
                self.send_response(400)
                self.end_headers()

        elif self.path.startswith("/set_language"):
            try:
                from urllib.parse import urlparse, parse_qs
                params = parse_qs(urlparse(self.path).query)
                lang = params.get("lang", ["RO"])[0].upper()
                if lang in ("RO", "EN"):
                    current_language = lang
                    chat_history.clear()  # resetam istoricul la schimbarea limbii
                    print("[LANG] Limba setata: " + current_language)
                self._ok("OK")
            except:
                self.send_response(400)
                self.end_headers()

        else:
            self.send_response(404)
            self.end_headers()

    def _ok(self, msg="OK"):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(msg.encode("utf-8"))

class ThreadedHTTPServer(HTTPServer):
    allow_reuse_address = True

if __name__ == "__main__":
    t_chat = Thread(target=chat_loop)
    t_chat.daemon = True
    t_chat.start()

    print("NAO Audio Server (VAD + Autonomous Mode) pornit pe portul 8085...")
    print("Prag silenta initial: " + str(SILENCE_THRESHOLD) + " RMS")
    server = ThreadedHTTPServer(("0.0.0.0", 8085), RequestHandler)
    server.serve_forever()