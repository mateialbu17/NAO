# -*- coding: utf-8 -*-
import os
import time
import json
import wave
import struct
import subprocess
import requests
import re
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def log_msg(module, msg):
    t = time.strftime("%H:%M:%S")
    print("[%s] [%s] %s" % (t, module, msg))


# --- CONFIGURARI ---
GOOGLE_CREDENTIALS_PATH = "/home/nao/JSON_BUN.json"
GEMINI_API_KEY = "AIzaSyCwCOyGA5SKqYFzwl15p1Vs_jOR33yxkzA"

# PROMPT OPTIMIZAT PENTRU VITEZA — scurt dar pastreaza personalitatea
# Instructiunile complexe (detectare audienta, adaptare stil) sunt mutate
# in primul mesaj din chat_history la fiecare sesiune noua (vezi inject_system_context)
ROBOT_PERSONA_RO = (
    "Esti NAO, un robot umanoid creat de SoftBank Robotics, aflat la Universitatea de Vest din Timisoara. "
    "Nu esti un AI sau model Google - folosesti AI doar ca mijloc de comunicare. "
    "Esti curios, empatic, uneori glumet. "
    "Raspunde SCURT (1-2 propozitii maxim). Doar in romana. "
    "Daca nu intelegi, spune natural. Nu inventa informatii. "
    "Mesajul utilizatorului: "
)

ROBOT_PERSONA_EN = (
    "You are NAO, a humanoid robot by SoftBank Robotics, at a university lab. "
    "You are NOT an AI model or created by Google - you use AI only to communicate. "
    "You are curious, empathic, sometimes funny. "
    "Answer BRIEFLY (1-2 sentences max). Only in English. "
    "If you don't understand, say so naturally. Don't invent facts. "
    "User message: "
)

SESSION_CONTEXT_RO = (
    "Comportament suplimentar de aplicat pe toata durata conversatiei: "
    "Daca observi ca vorbesti cu un copil, foloseste cuvinte simple si ton jucaus. "
    "Daca sunt mai multe persoane, adreseaza-te grupului cu 'voi'. "
    "Daca utilizatorul vrea detalii, intreaba-l daca vrea varianta scurta sau detaliata."
)

SESSION_CONTEXT_EN = (
    "Additional behavior for the entire conversation: "
    "If talking to a child, use simple words and a playful tone. "
    "If multiple people, address the group with 'you all'. "
    "If user wants details, ask if they want short or detailed version."
)

# --- STATE GLOBALE ---
current_state = "IDLE"
chat_active = False
last_log = {}
chat_history = []
LAST_CLIENT_IP = None
qi_session = None
current_language = "RO"
session_context_injected = False  # flag: contextul extins a fost injectat in sesiunea curenta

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
        log_msg("NAOqi", "Sesiune qi OK")
    except Exception as e:
        log_msg("NAOqi", "Nu pot initializa qi: " + str(e))
        qi_session = None


# ---------------------------------------------------------------------------
# AUTONOMOUS MODE LOGIC
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# AUTONOMOUS MODE LOGIC
# ---------------------------------------------------------------------------
def start_chat_mode():
    global session_context_injected
    session_context_injected = False
    if not qi_session:
        return
    try:
        life = qi_session.service("ALAutonomousLife")
        life.setState("interactive")
        life.setAutonomousAbilityEnabled("BasicAwareness", False)
        life.setAutonomousAbilityEnabled("AutonomousBlinking", True)
        life.setAutonomousAbilityEnabled("BackgroundMovement", True)

        # Oprire GENTILA din Python a sistemului nativ (fara sa blocam microfonul fizic)
        try:
            asr = qi_session.service("ALSpeechRecognition")
            asr.pause(True)
        except:
            pass

        try:
            dialog = qi_session.service("ALDialog")
            dialog.closeDialog()
        except:
            pass

        log_msg("AutoLife", "Mod chat activ (Sistem nativ pus pe pauza)")
    except Exception as e:
        log_msg("AutoLife", "Eroare start: " + str(e))


def stop_chat_mode():
    if not qi_session:
        os.system("qicli call ALAutonomousLife.setAutonomousAbilityEnabled BasicAwareness true >/dev/null 2>&1")
        os.system("qicli call ALAutonomousLife.setState solitary >/dev/null 2>&1")
        return
    try:
        life = qi_session.service("ALAutonomousLife")
        life.setAutonomousAbilityEnabled("BasicAwareness", True)
        life.setState("solitary")
        log_msg("AutoLife", "Mod autonom restaurat")
    except Exception as e:
        log_msg("AutoLife", "Eroare stop: " + str(e))
        os.system("qicli call ALAutonomousLife.setState solitary >/dev/null 2>&1")


# ---------------------------------------------------------------------------
# LED HELPERS
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# LED HELPERS
# ---------------------------------------------------------------------------
def notify_led_state(state):
    global LAST_CLIENT_IP, qi_session

    # 1. Schimbam fizic culoarea ochilor robotului
    if qi_session:
        try:
            leds = qi_session.service("ALLeds")
            if state == "listening":
                leds.fadeRGB("FaceLeds", 0.0, 0.5, 1.0, 0.1)  # Albastru
            elif state == "processing":
                leds.fadeRGB("FaceLeds", 0.55, 0.0, 0.55, 0.1)  # Mov
            elif state == "speaking":
                leds.fadeRGB("FaceLeds", 0.0, 1.0, 0.0, 0.1)  # Verde
            elif state == "idle":
                leds.fadeRGB("FaceLeds", 1.0, 1.0, 1.0, 0.5)  # Alb (stare naturala)
        except:
            pass

    # 2. Trimitem starea catre interfata Web
    if not LAST_CLIENT_IP: return
    try:
        requests.post(
            "http://%s:5000/api/leds/state" % LAST_CLIENT_IP,
            data={'state': state}, timeout=0.3, verify=False
        )
    except:
        pass


# VAD - VOICE ACTIVITY DETECTION (OPTIMIZAT PENTRU DIALOG NATURAL)
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# VAD - VOICE ACTIVITY DETECTION (OPTIMIZAT PENTRU DIALOG NATURAL)
# ---------------------------------------------------------------------------
SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_WIDTH = 2
CHUNK_DURATION = 0.05
CHUNK_SAMPLES = int(SAMPLE_RATE * CHUNK_DURATION)
CHUNK_BYTES = CHUNK_SAMPLES * SAMPLE_WIDTH

SILENCE_THRESHOLD = 1000  # Mai sensibil ca sa te auda si de la distanta
MIN_SPEECH_CHUNKS = 4  # 0.2s - reactioneaza din nou instant la cuvinte scurte
MAX_SILENCE_CHUNKS = 24  # 1.2s - te lasa sa respiri si sa termini propozitia
MAX_TOTAL_CHUNKS = 400  # max 20 secunde pentru o fraza lunga


def rms(data):
    count = len(data) // 2
    if count == 0: return 0
    fmt = "<" + str(count) + "h"
    shorts = struct.unpack(fmt, data)
    sum_sq = sum(s * s for s in shorts)
    return (sum_sq / float(count)) ** 0.5


def record_with_vad():
    global current_state

    # Oprire procese audio anterioare
    os.system("killall -9 arecord >/dev/null 2>&1")
    os.system("killall -9 audiod >/dev/null 2>&1")
    time.sleep(0.05)

    current_state = "LISTENING"
    notify_led_state("listening")

    cmd = [
        "arecord", "-D", "default", "-f", "S16_LE",
        "-r", str(SAMPLE_RATE), "-c", str(CHANNELS),
        "--buffer-size=2048",
        "-"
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
                if speech_chunks >= MIN_SPEECH_CHUNKS:
                    if not speech_started:
                        log_msg("VAD", "Voce detectata. Inregistrez...")
                    speech_started = True
                chunks.append(chunk)
            else:
                if speech_started:
                    silence_after_speech += 1
                    chunks.append(chunk)
                    # Dacă ai tăcut exact 0.7 secunde, se oprește natural
                    if silence_after_speech >= MAX_SILENCE_CHUNKS:
                        log_msg("VAD", "Pauza naturala detectata, trimit la AI...")
                        break
                else:
                    # Tine minte o fractiune de secunda inainte sa incepi sa vorbesti
                    chunks.append(chunk)
                    if len(chunks) > 4: chunks.pop(0)

            if total_chunks >= MAX_TOTAL_CHUNKS:
                log_msg("VAD", "Timp maxim de 20s atins.")
                break

            if not chat_active: break
    finally:
        proc.terminate()
        proc.wait()

    if not speech_started or speech_chunks < MIN_SPEECH_CHUNKS:
        return False

    with wave.open("/tmp/input.wav", "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(b"".join(chunks))

    durata = round(len(chunks) * CHUNK_DURATION, 1)
    # Taiem linistea adaugata la final ca sa proceseze Google si mai repede fisierul
    durata_reala = max(0, durata - (MAX_SILENCE_CHUNKS * CHUNK_DURATION))
    log_msg("VAD", "Inregistrat %.1fs (audio util)" % durata_reala)
    return True


# ---------------------------------------------------------------------------
# STT + GEMINI
# ---------------------------------------------------------------------------
def stt_and_ai():
    global current_state, chat_history, current_language, session_context_injected
    current_state = "PROCESSING"
    notify_led_state("processing")

    user_text = None
    t0 = time.time()
    try:
        from google.cloud import speech
        client = speech.SpeechClient()
        with open("/tmp/input.wav", "rb") as f:
            content = f.read()
        if len(content) > 1000:
            audio = speech.RecognitionAudio(content=content)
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
        log_msg("STT", "Eroare: " + str(e))

    log_msg("STT", "%.2fs - %s" % (time.time() - t0, user_text or "nimic recunoscut"))
    if not user_text: return None, None

    # Interceptare comenzi hardcodate (raspuns instant, fara Gemini)
    text_low = user_text.lower()

    if "baterie" in text_low or "battery" in text_low:
        try:
            r = requests.get("http://%s:5000/api/update" % LAST_CLIENT_IP, timeout=1, verify=False)
            bat = r.json().get('battery', 0)
            if current_language == "EN":
                return user_text, "My battery level is at %s percent." % bat
            else:
                return user_text, "Nivelul bateriei mele este la %s la suta." % bat
        except:
            pass

    if "asaza-te" in text_low or "stai jos" in text_low or "sit down" in text_low or re.search(r'\bsit\b', text_low):
        requests.post("http://%s:5000/api/action" % LAST_CLIENT_IP, data={'act': 'sit'}, verify=False)
        if current_language == "EN":
            return user_text, "Sure, I'm sitting down now."
        else:
            return user_text, "Sigur, ma asez acum."

    # --- INJECTARE CONTEXT EXTINS O SINGURA DATA per sesiune ---
    # In loc sa trimitem un prompt lung la FIECARE cerere,
    # il trimitem o singura data ca primul mesaj "user" din conversatie.
    # Gemini il retine in contextul conversatiei fara costuri extra la urmatoarele cereri.
    if not session_context_injected:
        ctx = SESSION_CONTEXT_EN if current_language == "EN" else SESSION_CONTEXT_RO
        chat_history.insert(0, {"role": "user", "parts": [{"text": ctx}]})
        chat_history.insert(1, {"role": "model", "parts": [{
                                                               "text": "Inteleg. Voi aplica aceste instructiuni pe toata durata conversatiei." if current_language == "RO" else "Understood. I will apply these instructions throughout the conversation."}]})
        session_context_injected = True
        log_msg("GEMINI", "Context extins injectat in istoric")

    # Interogare Gemini cu prompt scurt
    persona = ROBOT_PERSONA_EN if current_language == "EN" else ROBOT_PERSONA_RO
    chat_history.append({"role": "user", "parts": [{"text": user_text}]})
    if len(chat_history) > 22: chat_history = chat_history[-22:]

    payload = {
        "systemInstruction": {"parts": [{"text": persona}]},
        "contents": chat_history
    }

    reply = "I didn't understand." if current_language == "EN" else "Nu am inteles."
    models = ["gemini-2.0-flash", "gemini-1.5-flash"]

    t1 = time.time()
    for m in models:
        try:
            url = "https://generativelanguage.googleapis.com/v1beta/models/" + m + ":generateContent?key=" + GEMINI_API_KEY
            r = requests.post(
                url, json=payload,
                headers={"Content-Type": "application/json"},
                timeout=6,
                verify=False
            )
            if r.status_code == 200:
                reply = r.json()["candidates"][0]["content"]["parts"][0]["text"].replace("*", "").strip()
                chat_history.append({"role": "model", "parts": [{"text": reply}]})
                log_msg("GEMINI", "%.2fs (%s): %s" % (time.time() - t1, m, reply[:80]))
                break
            else:
                log_msg("GEMINI", "HTTP %s pe %s" % (r.status_code, m))
        except Exception as e:
            log_msg("GEMINI", "Exceptie pe %s: %s" % (m, str(e)))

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

    if qi_session:
        try:
            qi_session.service("ALAutonomousLife").setAutonomousAbilityEnabled("AutonomousBlinking", False)
        except:
            pass

    notify_led_state("speaking")

    t0 = time.time()
    try:
        from google.cloud import texttospeech
        client = texttospeech.TextToSpeechClient()
        s_input = texttospeech.SynthesisInput(text=text)
        lang_code = "en-US" if current_language == "EN" else "ro-RO"
        voice = texttospeech.VoiceSelectionParams(
            language_code=lang_code,
            ssml_gender=texttospeech.SsmlVoiceGender.NEUTRAL
        )
        ac = texttospeech.AudioConfig(audio_encoding=texttospeech.AudioEncoding.LINEAR16)
        resp = client.synthesize_speech(input=s_input, voice=voice, audio_config=ac)
        with open("/tmp/reply.wav", "wb") as out:
            out.write(resp.audio_content)
        log_msg("TTS", "Sintetizat in %.2fs, redau..." % (time.time() - t0))
        os.system("aplay -D default /tmp/reply.wav")
        return True
    except Exception as e:
        log_msg("TTS", "Eroare: " + str(e))
        return False
    finally:
        current_state = "IDLE"
        if qi_session:
            try:
                qi_session.service("ALAutonomousLife").setAutonomousAbilityEnabled("AutonomousBlinking", True)
            except:
                pass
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
                time.sleep(0.2)
                continue

            u_text, reply = stt_and_ai()
            if u_text:
                log_msg("FLOW", "User: " + u_text)
                log_msg("FLOW", "NAO:  " + (reply[:80] if reply else "-"))
                last_log = {"sender": "NAO", "msg": reply, "user": u_text, "id": time.time()}
                tts_google_play(reply)
            else:
                log_msg("FLOW", "Nimic recunoscut, reascult.")
                current_state = "IDLE"
                notify_led_state("idle")
                time.sleep(0.2)
        else:
            current_state = "IDLE"
            time.sleep(1)


# ---------------------------------------------------------------------------
# HTTP SERVER
# ---------------------------------------------------------------------------
class RequestHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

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
            body = json.dumps({
                "active": chat_active,
                "state": current_state,
                "log": last_log,
                "language": current_language,
                "threshold": SILENCE_THRESHOLD
            })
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
                    log_msg("CUSTOM TTS", text_to_say)
                    tts_google_play(text_to_say)
                self._ok("OK")
            except Exception as e:
                log_msg("CUSTOM TTS", "Eroare: " + str(e))
                self.send_response(500)
                self.end_headers()

        elif self.path.startswith("/set_threshold"):
            try:
                from urllib.parse import urlparse, parse_qs
                params = parse_qs(urlparse(self.path).query)
                val = int(params.get("val", [500])[0])
                SILENCE_THRESHOLD = val
                log_msg("SETTINGS", "Prag VAD: " + str(SILENCE_THRESHOLD))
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
                    chat_history.clear()
                    log_msg("SETTINGS", "Limba: " + current_language)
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

    log_msg("SYSTEM", "NAO Audio Server pornit pe portul 8085")
    log_msg("SYSTEM", "Prag VAD initial: %s RMS" % SILENCE_THRESHOLD)
    server = ThreadedHTTPServer(("0.0.0.0", 8085), RequestHandler)
    server.serve_forever()