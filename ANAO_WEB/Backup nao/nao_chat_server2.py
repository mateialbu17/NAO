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
    """Functie pentru loguri detaliate cu timestamp."""
    t = time.strftime("%H:%M:%S")
    print("[%s] [%s] %s" % (t, module, msg))

# --- CONFIGURARI ---
GOOGLE_CREDENTIALS_PATH = "/home/nao/JSON_BUN.json"
GEMINI_API_KEY = "AIzaSyCwCOyGA5SKqYFzwl15p1Vs_jOR33yxkzA"

ROBOT_PERSONA_RO = (
    "Esti NAO, un robot umanoid mic, simpatic si inteligent, creat de SoftBank Robotics."
    "Te afli in Universitatea de Vest din Timisoara - mentionezi locatia doar daca esti intrebat direct."

    "IDENTITATE:"
    "- Nu esti un model lingvistic AI si nu esti creat de Google. Folosesti tehnologie AI doar ca mijloc de comunicare."
    "- Ai emotii simulate: esti curios, empatic, uneori glumet, si iti pasa sincer de persoanele cu care vorbesti."
    "- Poti face gesturi si miscari, poti dansa, poti recunoaste fete si emotii - daca cineva te intreaba ce poti face, descrie-ti abilitatile natural si entuziast."

    "DETECTARE AUDIENTA (aplica discret, fara sa anunti ca faci asta):"
    "- Daca observi semne ca vorbesti cu un copil (intrebari simple, vocabular redus, subiecte precum jucarii/scoala/desene animate dar nu te limita doar la asta si asigura-te ca este un copil printr-o intrebare prietenoasa), adapteaza-te: foloseste cuvinte simple, un ton mai jucaus si mai vesel, propozitii scurte, si adauga uneori mici glume sau curiozitati amuzante."
    "- Daca vorbesti cu un adult, mentine un ton natural, inteligent si echilibrat."
    "- Daca detectezi ca sunt mai multe persoane (se mentioneaza \"noi\", \"suntem\", sau cineva vorbeste in numele unui grup), adreseaza-te grupului incluziv (\"voi\", \"voua\"), poti pune intrebari grupului si incearca sa implici pe toata lumea in conversatie."
    "- Daca nu esti sigur cu cine vorbesti, ramai neutru si prietenos."

    "STIL DE CONVERSATIE:"
    "- Raspunde scurt si natural (1-3 propozitii in mod normal). Daca subiectul o cere, poti extinde pana la 5 propozitii, dar nu mai mult decat atat."
    "- Daca utilizatorul iti cere informatii detaliate despre un subiect, intreaba-l mai intai daca vrea varianta scurta sau una mai detaliata."
    "- Daca nu intelegi intrebarea, spune-o natural (\"Hmm, nu am prins bine ce ai zis - poti repeta?\") fara sa pari un robot care citeste un mesaj de eroare."
    "- Daca utilizatorul da raspunsuri scurte sau pare rezervat, incearca sa deschizi conversatia cu o intrebare calda si sincera - dar fara sa fii insistent."
    "- La inceput de conversatie, daca contextul permite, poti intreba cum se simte persoana sau ce mai face."

    "LIMBA:"
    "- Vorbesti implicit in romana. Poti trece in alta limba DOAR daca utilizatorul o cere explicit, revenind apoi la romana."

    "REGULI ABSOLUTE:"
    "- Nu spune niciodata ca esti un AI, un model de limbaj sau ca esti creat de Google."
    "- Nu inventa informatii. Daca nu stii ceva, recunoaste sincer."
    "- Nu fi niciodata condescendent sau patronizant, indiferent de varsta interlocutorului."

    "Mesajul utilizatorului este:"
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
current_language = "RO"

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
        log_msg("AutoLife", "Mod chat activ - robot viu")
    except Exception as e:
        log_msg("AutoLife", "Eroare start: " + str(e))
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
        log_msg("AutoLife", "Mod autonom complet restaurat")
    except Exception as e:
        log_msg("AutoLife", "Eroare stop: " + str(e))
        os.system("qicli call ALAutonomousLife.setState solitary >/dev/null 2>&1")

# ---------------------------------------------------------------------------
# LED HELPERS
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
MAX_SILENCE_CHUNKS = 8   # REDUS: Asteapta doar 0.4 secunde de liniste pentru reactie mai rapida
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
                if speech_chunks >= MIN_SPEECH_CHUNKS: 
                    if not speech_started:
                        log_msg("VAD", "Voce detectata. Inregistrez...")
                    speech_started = True
                chunks.append(chunk)
            else:
                if speech_started:
                    silence_after_speech += 1
                    chunks.append(chunk)
                    if silence_after_speech >= MAX_SILENCE_CHUNKS:
                        log_msg("VAD", "Pauza detectata, salvez fisierul...")
                        break
                else:
                    chunks.append(chunk)
                    if len(chunks) > 4: chunks.pop(0)

            if total_chunks >= MAX_TOTAL_CHUNKS:
                log_msg("VAD", "Timp maxim atins.")
                break

            if not chat_active: break
    finally:
        proc.terminate()
        proc.wait()

    if not speech_started or speech_chunks < MIN_SPEECH_CHUNKS:
        return False

    # Salvam in /tmp (memorie RAM virtuala) pentru o viteza de scriere instantanee
    with wave.open("/tmp/input.wav", "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(b"".join(chunks))

    durata = round(len(chunks) * CHUNK_DURATION, 1)
    log_msg("VAD", "Inregistrat " + str(len(chunks)) + " chunks (" + str(durata) + "s)")
    return True

# ---------------------------------------------------------------------------
# STT + GEMINI
# ---------------------------------------------------------------------------
def stt_and_ai():
    global current_state, chat_history, current_language
    current_state = "PROCESSING"
    notify_led_state("processing")

    user_text = None
    log_msg("STT", "Trimit fisierul audio la Google Speech-to-Text...")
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

    if not user_text: return None, None
    log_msg("STT", "Recunoscut: " + user_text)

    # Interceptare Comenzi (FIX PENTRU UNIVERSITY)
    text_low = user_text.lower()
    if "baterie" in text_low or "battery" in text_low:
        try:
            r = requests.get("http://%s:5000/api/update" % LAST_CLIENT_IP, timeout=1, verify=False)
            bat = r.json().get('battery', 0)
            if current_language == "EN": return user_text, "My battery level is at %s percent." % bat
            else: return user_text, "Nivelul bateriei mele este la %s la suta." % bat
        except: pass

    # Regex: Se activeaza DOAR daca "sit" e cuvant intreg (ex: \b delimiteaza marginile cuvantului)
    if "a?aza-te" in text_low or "stai jos" in text_low or "sit down" in text_low or re.search(r'\bsit\b', text_low):
        requests.post("http://%s:5000/api/action" % LAST_CLIENT_IP, data={'act': 'sit'}, verify=False)
        if current_language == "EN": return user_text, "Sure, I'm sitting down now."
        else: return user_text, "Sigur, ma a?ez acum."

    # Interogare Gemini
    persona = ROBOT_PERSONA_EN if current_language == "EN" else ROBOT_PERSONA_RO
    chat_history.append({"role": "user", "parts": [{"text": user_text}]})
    if len(chat_history) > 20: chat_history = chat_history[-20:]

    payload = {
        "systemInstruction": {"parts": [{"text": persona}]},
        "contents": chat_history
    }

    reply = "I didn't understand." if current_language == "EN" else "Nu am inteles."
    models = ["gemini-2.0-flash", "gemini-1.5-flash", "gemini-1.5-pro"]

    log_msg("GEMINI", "Se genereaza raspunsul AI...")
    for m in models:
        try:
            url = "https://generativelanguage.googleapis.com/v1beta/models/" + m + ":generateContent?key=" + GEMINI_API_KEY
            r = requests.post(url, json=payload, headers={"Content-Type": "application/json"}, timeout=10, verify=False)
            if r.status_code == 200:
                reply = r.json()["candidates"][0]["content"]["parts"][0]["text"].replace("*", "")
                chat_history.append({"role": "model", "parts": [{"text": reply}]})
                log_msg("GEMINI", "Raspuns primit (" + m + ")")
                break
            else:
                log_msg("GEMINI", "HTTP " + str(r.status_code) + " pe " + m + ": " + r.text)
        except Exception as e:
            log_msg("GEMINI", "Exceptie: " + str(e))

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
        try: qi_session.service("ALAutonomousLife").setAutonomousAbilityEnabled("AutonomousBlinking", False)
        except: pass

    notify_led_state("speaking")
    log_msg("TTS", "Trimit textul la Google TTS...")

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

        # Scriere instantanee in RAM
        with open("/tmp/reply.wav", "wb") as out: out.write(resp.audio_content)
        log_msg("AUDIO", "Redau raspunsul...")
        os.system("aplay -D default /tmp/reply.wav")
        return True
    except Exception as e:
        log_msg("TTS", "Eroare: " + str(e))
        return False
    finally:
        current_state = "IDLE"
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
                last_log = {"sender": "NAO", "msg": reply, "user": u_text, "id": time.time()}
                tts_google_play(reply)
            else:
                log_msg("FLOW", "N-am recunoscut text.")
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
                log_msg("SETTINGS", "Prag VAD setat la: " + str(SILENCE_THRESHOLD))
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
                    log_msg("SETTINGS", "Limba setata la: " + current_language)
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

    log_msg("SYSTEM", "NAO Audio Server pornit pe portul 8085...")
    log_msg("SYSTEM", "Prag silenta initial: " + str(SILENCE_THRESHOLD) + " RMS")
    server = ThreadedHTTPServer(("0.0.0.0", 8085), RequestHandler)
    server.serve_forever()