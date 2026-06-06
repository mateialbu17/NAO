# -*- coding: utf-8 -*-
import os
import time
import json
import wave
import struct
import subprocess
import requests
import re
import logging
from logging.handlers import TimedRotatingFileHandler
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ============================================================
# SISTEM AVANSAT DE LOGGING
# ============================================================
LOG_FILE = "/home/nao/nao_chat_advanced.log"
logger = logging.getLogger("NAO_CHAT")
logger.setLevel(logging.DEBUG)
try:
    th = TimedRotatingFileHandler(LOG_FILE, when="midnight", interval=1, backupCount=1, encoding="utf-8")
    th.setFormatter(logging.Formatter("%(asctime)s.%(msecs)03d [%(threadName)s] [%(levelname)s] %(message)s",
                                      datefmt="%Y-%m-%d %H:%M:%S"))
    logger.addHandler(th)
except:
    pass

ch = logging.StreamHandler()
ch.setFormatter(logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s", datefmt="%H:%M:%S"))
logger.addHandler(ch)


def log_msg(module, msg, level="INFO"):
    fmt_msg = "[{}] {}".format(module, msg)
    if level == "DEBUG":
        logger.debug(fmt_msg)
    elif level == "WARN":
        logger.warning(fmt_msg)
    elif level == "ERROR":
        logger.error(fmt_msg)
    else:
        logger.info(fmt_msg)


GOOGLE_CREDENTIALS_PATH = "/home/nao/JSON_BUN.json"
GEMINI_API_KEY = "AIzaSyCwCOyGA5SKqYFzwl15p1Vs_jOR33yxkzA"

# --- CONTEXT STT (Vocabular fortat pentru Google) ---
CUSTOM_VOCABULARY = [
    "Universitatea de Vest", "UVT", "Timi?oara", "rector", "rectorul", "decan",
    "profesor", "studen?i", "NAO", "robot", "autism", "Florin", "Pintea"
]

ROBOT_PERSONA_RO = "Esti NAO, un robot umanoid creat de SoftBank Robotics, aflat la Universitatea de Vest din Timisoara. Nu esti un AI sau model Google - folosesti AI doar ca mijloc de comunicare. Esti curios, empatic, uneori glumet. Raspunde SCURT (1-2 propozitii maxim). Doar in romana. Daca nu intelegi, spune natural. Nu inventa informatii. Mesajul utilizatorului: "
ROBOT_PERSONA_EN = "You are NAO, a humanoid robot by SoftBank Robotics, at a university lab. You are NOT an AI model or created by Google - you use AI only to communicate. You are curious, empathic, sometimes funny. Answer BRIEFLY (1-2 sentences max). Only in English. If you don't understand, say so naturally. Don't invent facts. User message: "

SESSION_CONTEXT_RO = "Comportament suplimentar: Daca observi ca vorbesti cu un copil, foloseste cuvinte simple. Daca sunt mai multe persoane, adreseaza-te grupului cu 'voi'. Daca utilizatorul vrea detalii, intreaba-l daca vrea varianta scurta sau detaliata."
SESSION_CONTEXT_EN = "Additional behavior: If talking to a child, use simple words. If multiple people, address the group with 'you all'. If user wants details, ask if they want short or detailed version."

AUTISM_INTRO = "Buna! Vreau sa stam un pic de vorba. Nu e niciun test, nu exista raspunsuri gresite. Doar vreau sa te cunosc mai bine. Esti gata sa incepem?"
AUTISM_QUESTIONS = [
    "Iti place sa petreci timp cu alte persoane?",
    "Te deranjeaza cand se schimba rutina ta zilnica?",
    "Iti este greu sa intelegi ce simt alte persoane?",
    "Ai interese sau hobby-uri despre care vorbesti mult?",
    "Te deranjeaza locurile zgomotoase sau aglomerate?",
    "Iti este greu sa porti o conversatie mai lunga?",
    "Repeti uneori aceleasi miscari sau obiceiuri?",
    "Eviti sa te uiti in ochii oamenilor cand vorbesti?",
    "Iti place sa faci lucrurile mereu in acelasi mod?",
    "Te simti diferit de ceilalti in situatii sociale?"
]
AUTISM_PERSONA = "Esti NAO, un robot prietenos care vorbeste cu copii. Conduci o conversatie cu intrebari despre comportament social - scop educational. Reguli stricte: 1. Dupa fiecare raspuns, spune DOAR ceva scurt si incurajator (1 propozitie). 2. Apoi intreaba daca e gata pentru urmatoarea. 3. NU sugera raspunsuri. 4. Daca raspunsul e neclar, intreaba O DATA 'Poti sa povestesti mai mult?'. Context curent: "
AUTISM_ANALYSIS_PROMPT = "Esti un sistem de analiza conversationala pentru NAO. SCOP: Transforma raspunsurile verbale ale unui copil in scoruri. IMPORTANT: Fara diagnostic. INPUT: Vei primi 10 raspunsuri. PAS 1 - Atribuie scor: 0=fara semne, 1=usor, 2=moderat, 3=puternic. PAS 2 - scor_total = suma. procent=(scor_total/30)*100. PAS 3 - Nivel: 0-7=scazut, 8-15=usor, 16-22=moderat, 23-30=ridicat. OUTPUT OBLIGATORIU JSON EXACT: {\"scor_total\": 0, \"procent\": 0, \"nivel\": \"scazut\", \"scoruri_pe_intrebari\": [0,0,0,0,0,0,0,0,0,0], \"observatii\": [\"...\"], \"mesaj_final\": \"...\"} Raspunsurile sunt: "

current_state = "IDLE"
chat_active = False
last_log = {}
chat_history = []
LAST_CLIENT_IP = None
qi_session = None
current_language = "RO"
session_context_injected = False
conversation_chunks = []
recording_enabled = False

autism_mode_active = False
autism_paused = False
autism_phase = "idle"
autism_question_index = 0
autism_answers = []
autism_last_result = {}
AUTISM_RESULTS_DIR = "/home/nao/autism_results"
DEBUG_RECORDINGS_DIR = "/home/nao/inregistrari"

os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = GOOGLE_CREDENTIALS_PATH

# ============================================================
# OPTIMIZARE VITEZA: CACHING CLIENTS
# ============================================================
g_stt_client = None
g_tts_client = None


def get_stt_client():
    global g_stt_client
    if g_stt_client is None:
        from google.cloud import speech
        g_stt_client = speech.SpeechClient()
        log_msg("SYSTEM", "STT Client initializat in memorie.", "INFO")
    return g_stt_client


def get_tts_client():
    global g_tts_client
    if g_tts_client is None:
        from google.cloud import texttospeech
        g_tts_client = texttospeech.TextToSpeechClient()
        log_msg("SYSTEM", "TTS Client initializat in memorie.", "INFO")
    return g_tts_client


def ensure_debug_dir():
    if not os.path.exists(DEBUG_RECORDINGS_DIR):
        try:
            os.makedirs(DEBUG_RECORDINGS_DIR)
        except:
            pass


def save_debug_recording(chunks, label="chat"):
    try:
        ensure_debug_dir()
        ts = time.strftime("%Y%m%d_%H%M%S")
        path = os.path.join(DEBUG_RECORDINGS_DIR, "%s_%s.wav" % (label, ts))
        wf = wave.open(path, "wb")
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(b"".join(chunks))
        wf.close()
        files = sorted([os.path.join(DEBUG_RECORDINGS_DIR, f) for f in os.listdir(DEBUG_RECORDINGS_DIR)])
        for f in files[:-20]: os.remove(f)
    except Exception as e:
        log_msg("DEBUG", "Eroare salvare inregistrare: " + str(e), "ERROR")


def init_naoqi():
    global qi_session
    try:
        import qi
        qi_session = qi.Session()
        qi_session.connect("tcp://127.0.0.1:9559")
        log_msg("NAOqi", "Sesiune qi OK")
    except:
        qi_session = None


def disable_native_voice(session):
    for svc in ["ALSpeechRecognition", "ALVoiceEmotionAnalysis"]:
        try:
            session.service(svc).pause(True)
        except:
            pass
    try:
        session.service("ALDialog").closeDialog()
    except:
        pass
    try:
        session.service("ALAutonomousLife").setAutonomousAbilityEnabled("SpeakingMovement", False)
    except:
        pass


def enable_native_voice(session):
    for svc in ["ALSpeechRecognition", "ALVoiceEmotionAnalysis"]:
        try:
            session.service(svc).pause(False)
        except:
            pass
    try:
        session.service("ALAutonomousLife").setAutonomousAbilityEnabled("SpeakingMovement", True)
    except:
        pass


def start_chat_mode():
    global session_context_injected
    session_context_injected = False
    if not qi_session: return
    try:
        qi_session.service("ALAutonomousLife").setState("interactive")
        disable_native_voice(qi_session)
        log_msg("AutoLife", "Mod chat activ")
    except:
        pass


def stop_chat_mode():
    if not qi_session: return
    try:
        enable_native_voice(qi_session)
        qi_session.service("ALAutonomousLife").setState("solitary")
    except:
        pass


def notify_led_state(state):
    global LAST_CLIENT_IP, qi_session
    if qi_session:
        try:
            leds = qi_session.service("ALLeds")
            if state == "listening":
                leds.fadeRGB("FaceLeds", 0.0, 0.0, 1.0, 0.1)
            elif state == "processing":
                leds.fadeRGB("FaceLeds", 0.6, 0.0, 1.0, 0.1)
            elif state == "speaking":
                leds.fadeRGB("FaceLeds", 0.0, 1.0, 0.0, 0.1)
            elif state == "idle":
                leds.fadeRGB("FaceLeds", 1.0, 1.0, 1.0, 0.5)
        except:
            pass
    if not LAST_CLIENT_IP: return
    try:
        requests.post("http://%s:5000/api/leds/state" % LAST_CLIENT_IP, data={'state': state}, timeout=0.3,
                      verify=False)
    except:
        pass


# ---------------------------------------------------------------------------
# VAD SMART CANCELLING + PRE-ROLL (Anti-Clipping)
# ---------------------------------------------------------------------------
SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_WIDTH = 2
CHUNK_DURATION = 0.05
CHUNK_SAMPLES = int(SAMPLE_RATE * CHUNK_DURATION)
CHUNK_BYTES = CHUNK_SAMPLES * SAMPLE_WIDTH

SILENCE_THRESHOLD = 800
MIN_SPEECH_CHUNKS = 4
MAX_SILENCE_CHUNKS = 16
MAX_TOTAL_CHUNKS = 200


def rms(data):
    count = len(data) // 2
    if count == 0: return 0
    fmt = "<" + str(count) + "h"
    shorts = struct.unpack(fmt, data)
    return (sum(s * s for s in shorts) / float(count)) ** 0.5


def record_with_vad(debug_label="chat"):
    global current_state, SILENCE_THRESHOLD

    os.system("killall -9 arecord >/dev/null 2>&1")
    os.system("killall -9 audiod >/dev/null 2>&1")
    time.sleep(0.05)

    current_state = "LISTENING"
    notify_led_state("listening")

    cmd = ["arecord", "-D", "default", "-f", "S16_LE", "-r", str(SAMPLE_RATE), "-c", str(CHANNELS),
           "--buffer-size=2048", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    chunks = []
    t_start = time.time()

    try:
        calib_rms = []
        for _ in range(10):
            chunk = proc.stdout.read(CHUNK_BYTES)
            if not chunk or len(chunk) < CHUNK_BYTES: break
            calib_rms.append(rms(chunk))
            chunks.append(chunk)

        noise_floor = min(calib_rms) if calib_rms else 0
        dynamic_threshold = max(SILENCE_THRESHOLD, noise_floor + 300)

        speech_chunks = 0
        silence_after_speech = 0
        speech_started = False
        total_chunks = len(chunks)

        for energy in calib_rms:
            if energy > dynamic_threshold:
                speech_chunks += 1
                silence_after_speech = 0
                if speech_chunks >= MIN_SPEECH_CHUNKS:
                    speech_started = True
            else:
                if speech_started: silence_after_speech += 1

        while True:
            chunk = proc.stdout.read(CHUNK_BYTES)
            if not chunk or len(chunk) < CHUNK_BYTES: break

            total_chunks += 1
            energy = rms(chunk)

            if not speech_started and energy < noise_floor:
                noise_floor = (noise_floor * 0.8) + (energy * 0.2)
                dynamic_threshold = noise_floor + SILENCE_THRESHOLD

            if energy > dynamic_threshold:
                speech_chunks += 1
                silence_after_speech = 0
                if speech_chunks >= MIN_SPEECH_CHUNKS:
                    if not speech_started:
                        log_msg("VAD", "Voce detectata. (RMS: %d | Prag: %d)" % (int(energy), int(dynamic_threshold)),
                                "DEBUG")
                    speech_started = True
                chunks.append(chunk)
                if recording_enabled: conversation_chunks.append(chunk)
            else:
                if speech_started:
                    silence_after_speech += 1
                    chunks.append(chunk)
                    if silence_after_speech >= MAX_SILENCE_CHUNKS:
                        durata = time.time() - t_start
                        log_msg("VAD", "Pauza naturala. Trimit la AI. (%.1fs)" % durata, "INFO")
                        break
                else:
                    chunks.append(chunk)
                    # === PRE-ROLL BUFFER MARIT ===
                    # Pastram in memorie o jumatate de secunda inainte de a detecta sunetul
                    # Astfel nu mai pierdem prima litera a cuvantului cand vorbesti incet!
                    if len(chunks) > 10: chunks.pop(0)
                    if recording_enabled: conversation_chunks.append(chunk)

            if total_chunks >= MAX_TOTAL_CHUNKS:
                log_msg("VAD", "Timp maxim atins (10s). Opresc inregistrarea.", "WARN")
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

    save_debug_recording(chunks, label=debug_label)
    return True


# ---------------------------------------------------------------------------
# AUTISM MODE
# ---------------------------------------------------------------------------
def autism_save_answers(session_id):
    if not os.path.exists(AUTISM_RESULTS_DIR): os.makedirs(AUTISM_RESULTS_DIR)
    path = os.path.join(AUTISM_RESULTS_DIR, "session_%s.txt" % session_id)
    with open(path, "w") as f:
        f.write("Sesiune evaluare NAO - %s\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
        f.write("=" * 50 + "\n\n")
        for i, (q, a) in enumerate(zip(AUTISM_QUESTIONS, autism_answers)):
            f.write("Intrebarea %d: %s\nRaspuns: %s\n\n" % (i + 1, q, a))
    return path


def autism_analyze_answers():
    global autism_last_result
    answers_text = "".join(
        ["%d. %s -> %s\n" % (i + 1, q, a) for i, (q, a) in enumerate(zip(AUTISM_QUESTIONS, autism_answers))])
    payload = {"contents": [{"role": "user", "parts": [{"text": AUTISM_ANALYSIS_PROMPT + answers_text}]}]}
    t1 = time.time()
    for m in ["gemini-2.5-flash", "gemini-2.0-flash-001", "gemini-flash-latest"]:
        try:
            r = requests.post(
                "https://generativelanguage.googleapis.com/v1beta/models/" + m + ":generateContent?key=" + GEMINI_API_KEY,
                json=payload, headers={"Content-Type": "application/json"}, timeout=15, verify=False)
            if r.status_code == 200:
                raw = r.json()["candidates"][0]["content"]["parts"][0]["text"].replace("```json", "").replace("```",
                                                                                                              "").strip()
                autism_last_result = json.loads(raw)
                log_msg("GEMINI", "Analiza Autism gata in %.2fs" % (time.time() - t1), "INFO")
                return autism_last_result
        except:
            pass
    return {}


def autism_stt():
    t0 = time.time()
    try:
        from google.cloud import speech
        client = get_stt_client()
        with open("/tmp/input.wav", "rb") as f:
            content = f.read()
        if len(content) < 1000: return None

        audio = speech.RecognitionAudio(content=content)
        # ADAUGAM CONTEXTUL (Vocabularul)
        speech_context = speech.SpeechContext(phrases=CUSTOM_VOCABULARY)
        cfg = speech.RecognitionConfig(
            encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
            sample_rate_hertz=SAMPLE_RATE,
            language_code="ro-RO",
            speech_contexts=[speech_context]
        )
        resp = client.recognize(config=cfg, audio=audio)
        if resp.results:
            txt = resp.results[0].alternatives[0].transcript
            log_msg("STT", "Transcris in %.2fs: %s" % (time.time() - t0, txt), "INFO")
            return txt
        else:
            log_msg("STT", "Zgomot de fond ignorat (fara cuvinte).", "WARN")
    except Exception as e:
        log_msg("STT", "Eroare: " + str(e), "ERROR")
    return None


def autism_gemini_response(user_text, context_hint):
    payload = {"systemInstruction": {"parts": [{"text": AUTISM_PERSONA}]},
               "contents": [{"role": "user", "parts": [{"text": context_hint + "\nMesajul primit: " + user_text}]}]}
    t1 = time.time()
    for m in ["gemini-2.5-flash", "gemini-2.0-flash-001", "gemini-flash-latest"]:
        try:
            r = requests.post(
                "https://generativelanguage.googleapis.com/v1beta/models/" + m + ":generateContent?key=" + GEMINI_API_KEY,
                json=payload, headers={"Content-Type": "application/json"}, timeout=6, verify=False)
            if r.status_code == 200:
                rep = r.json()["candidates"][0]["content"]["parts"][0]["text"].replace("*", "").strip()
                log_msg("GEMINI", "Incurajare generata in %.2fs" % (time.time() - t1), "INFO")
                return rep
        except:
            pass
    return "Mergem mai departe?"


def autism_loop():
    global autism_phase, autism_question_index, autism_answers, current_state, last_log, chat_active
    log_msg("AUTISM", "Sesiune evaluare pornita.", "INFO")

    if autism_phase == "intro":
        current_state = "SPEAKING";
        notify_led_state("speaking")
        tts_google_play(AUTISM_INTRO)
        current_state = "IDLE";
        notify_led_state("idle")
        time.sleep(0.5)
        autism_phase = "waiting_confirm"

    while autism_mode_active and chat_active:
        if autism_paused:
            current_state = "IDLE";
            notify_led_state("idle");
            time.sleep(1.0);
            continue

        if autism_phase == "waiting_confirm":
            got = record_with_vad(debug_label="autism_confirm")
            if not autism_mode_active: break
            if not got:
                current_state = "IDLE";
                notify_led_state("idle");
                time.sleep(0.2);
                continue

            current_state = "PROCESSING";
            notify_led_state("processing")
            user_text = autism_stt()
            if not autism_mode_active: break
            if not user_text:
                current_state = "IDLE";
                notify_led_state("idle");
                time.sleep(0.2);
                continue

            last_log = {"sender": "NAO", "msg": AUTISM_INTRO, "user": user_text, "id": time.time()}
            autism_phase = "question"

            current_state = "SPEAKING";
            notify_led_state("speaking")
            tts_google_play(AUTISM_QUESTIONS[autism_question_index])
            current_state = "IDLE";
            notify_led_state("idle")
            time.sleep(0.5)
            autism_phase = "waiting_answer"
            continue

        if autism_phase == "waiting_answer":
            got = record_with_vad(debug_label="autism_q%d" % (autism_question_index + 1))
            if not autism_mode_active: break
            if not got:
                current_state = "IDLE";
                notify_led_state("idle");
                time.sleep(0.2);
                continue

            current_state = "PROCESSING";
            notify_led_state("processing")
            user_text = autism_stt()
            if not autism_mode_active: break
            if not user_text:
                current_state = "IDLE";
                notify_led_state("idle");
                time.sleep(0.2);
                continue

            autism_answers.append(user_text)
            last_log = {"sender": "NAO", "msg": "", "user": user_text, "id": time.time(),
                        "autism_q": autism_question_index + 1, "autism_total": len(AUTISM_QUESTIONS)}

            if autism_question_index < len(AUTISM_QUESTIONS) - 1:
                current_state = "PROCESSING";
                notify_led_state("processing")
                encouragement = autism_gemini_response(user_text,
                                                       "Tocmai ai primit raspunsul la intrebarea %d din %d. Spune ceva scurt incurajator." % (
                                                           autism_question_index + 1, len(AUTISM_QUESTIONS)))
                if not autism_mode_active: break

                current_state = "SPEAKING";
                notify_led_state("speaking")
                tts_google_play(encouragement)
                current_state = "IDLE";
                notify_led_state("idle")
                time.sleep(0.5)

                last_log["msg"] = encouragement
                autism_phase = "waiting_next"
            else:
                current_state = "PROCESSING";
                notify_led_state("processing")
                autism_phase = "analyzing"

                current_state = "SPEAKING";
                notify_led_state("speaking")
                tts_google_play("Multumesc pentru discutie! Ai fost minunat.")

                current_state = "PROCESSING";
                notify_led_state("processing")
                last_log["msg"] = "Multumesc pentru discutie! Ai fost minunat."
                session_id = time.strftime("%Y%m%d_%H%M%S")
                autism_save_answers(session_id)

                last_log["autism_result"] = autism_analyze_answers()
                last_log["id"] = time.time()

                current_state = "IDLE";
                notify_led_state("idle")
                autism_phase = "done"
            continue

        if autism_phase == "waiting_next":
            got = record_with_vad(debug_label="autism_next%d" % (autism_question_index + 1))
            if not autism_mode_active: break
            if not got:
                current_state = "IDLE";
                notify_led_state("idle");
                time.sleep(0.2);
                continue

            current_state = "PROCESSING";
            notify_led_state("processing")
            user_text = autism_stt()
            if not autism_mode_active: break
            if not user_text:
                current_state = "IDLE";
                notify_led_state("idle");
                time.sleep(0.2);
                continue

            autism_question_index += 1
            next_q = AUTISM_QUESTIONS[autism_question_index]

            current_state = "SPEAKING";
            notify_led_state("speaking")
            tts_google_play(next_q)
            current_state = "IDLE";
            notify_led_state("idle")
            time.sleep(0.5)

            last_log = {"sender": "NAO", "msg": next_q, "user": user_text, "id": time.time(),
                        "autism_q": autism_question_index + 1, "autism_total": len(AUTISM_QUESTIONS)}
            autism_phase = "waiting_answer"
            continue

        if autism_phase == "done":
            current_state = "IDLE";
            notify_led_state("idle")
            time.sleep(1)
            continue
        time.sleep(0.5)


# ---------------------------------------------------------------------------
# STT + GEMINI (MOD NORMAL)
# ---------------------------------------------------------------------------
def stt_and_ai():
    global current_state, chat_history, current_language, session_context_injected
    current_state = "PROCESSING"
    notify_led_state("processing")

    t_stt = time.time()
    user_text = None
    try:
        from google.cloud import speech
        client = get_stt_client()
        with open("/tmp/input.wav", "rb") as f:
            content = f.read()
        if len(content) > 1000:
            lang_code = "en-US" if current_language == "EN" else "ro-RO"

            # ADAUGAM CONTEXTUL SI AICI
            speech_context = speech.SpeechContext(phrases=CUSTOM_VOCABULARY)
            cfg = speech.RecognitionConfig(
                encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
                sample_rate_hertz=SAMPLE_RATE,
                language_code=lang_code,
                speech_contexts=[speech_context]
            )

            resp = client.recognize(config=cfg, audio=speech.RecognitionAudio(content=content))
            if resp.results:
                user_text = resp.results[0].alternatives[0].transcript
                log_msg("STT", "Transcris in %.2fs: %s" % (time.time() - t_stt, user_text), "INFO")
            else:
                log_msg("STT", "Zgomot de fond ignorat (fara cuvinte).", "WARN")
    except Exception as e:
        log_msg("STT", "Eroare STT: " + str(e), "ERROR")

    if not user_text: return None, None
    text_low = user_text.lower()

    if "asaza-te" in text_low or "stai jos" in text_low or "sit down" in text_low or re.search(r'\bsit\b', text_low):
        requests.post("http://%s:5000/api/action" % LAST_CLIENT_IP, data={'act': 'sit'}, verify=False)
        return user_text, ("Sure, I'm sitting down now." if current_language == "EN" else "Sigur, ma asez acum.")

    if not session_context_injected:
        chat_history.insert(0, {"role": "user", "parts": [
            {"text": SESSION_CONTEXT_EN if current_language == "EN" else SESSION_CONTEXT_RO}]})
        chat_history.insert(1, {"role": "model", "parts": [{"text": "Inteleg."}]})
        session_context_injected = True

    chat_history.append({"role": "user", "parts": [{"text": user_text}]})
    if len(chat_history) > 22: chat_history = chat_history[-22:]

    payload = {
        "systemInstruction": {"parts": [{"text": ROBOT_PERSONA_EN if current_language == "EN" else ROBOT_PERSONA_RO}]},
        "contents": chat_history}

    reply = "I didn't understand." if current_language == "EN" else "Nu am inteles."
    t1 = time.time()
    for m in ["gemini-2.5-flash", "gemini-2.0-flash-001", "gemini-flash-latest"]:
        try:
            r = requests.post(
                "https://generativelanguage.googleapis.com/v1beta/models/" + m + ":generateContent?key=" + GEMINI_API_KEY,
                json=payload, headers={"Content-Type": "application/json"}, timeout=6, verify=False)
            if r.status_code == 200:
                reply = r.json()["candidates"][0]["content"]["parts"][0]["text"].replace("*", "").strip()
                chat_history.append({"role": "model", "parts": [{"text": reply}]})
                log_msg("GEMINI", "Mesaj generat in %.2fs pe %s" % (time.time() - t1, m), "INFO")
                break
        except:
            pass

    if reply == ("I didn't understand." if current_language == "EN" else "Nu am inteles.") and chat_history[-1][
        "role"] == "user":
        chat_history.pop()
    return user_text, reply


def tts_google_play(text):
    global current_state, current_language
    current_state = "SPEAKING"
    notify_led_state("speaking")
    t0 = time.time()
    try:
        from google.cloud import texttospeech
        client = get_tts_client()
        lang_code = "en-US" if current_language == "EN" else "ro-RO"
        resp = client.synthesize_speech(input=texttospeech.SynthesisInput(text=text),
                                        voice=texttospeech.VoiceSelectionParams(language_code=lang_code,
                                                                                ssml_gender=texttospeech.SsmlVoiceGender.NEUTRAL),
                                        audio_config=texttospeech.AudioConfig(
                                            audio_encoding=texttospeech.AudioEncoding.LINEAR16))
        with open("/tmp/reply.wav", "wb") as out:
            out.write(resp.audio_content)
        log_msg("TTS", "Audio generat in %.2fs" % (time.time() - t0), "INFO")
        os.system("aplay -D default /tmp/reply.wav")
        return True
    except:
        return False
    finally:
        current_state = "IDLE"
        notify_led_state("idle")


def chat_loop():
    global chat_active, last_log, current_state, autism_mode_active
    while True:
        if chat_active:
            if autism_mode_active:
                time.sleep(0.5)
                continue

            got_speech = record_with_vad()
            if not chat_active: continue

            if not got_speech:
                current_state = "IDLE"
                notify_led_state("idle")
                time.sleep(0.2)
                continue

            t_total_flow = time.time()
            u_text, reply = stt_and_ai()
            if not chat_active: continue

            if u_text:
                log_msg("FLOW", "User: " + u_text)
                log_msg("FLOW", "NAO:  " + (reply[:80] if reply else "-"))
                last_log = {"sender": "NAO", "msg": reply, "user": u_text, "id": time.time()}
                tts_google_play(reply)
                log_msg("FLOW", "Timp total reactie (STT+AI+TTS): %.2fs" % (time.time() - t_total_flow), "INFO")
                time.sleep(0.5)
            else:
                current_state = "IDLE"
                notify_led_state("idle")
                time.sleep(0.2)
        else:
            current_state = "IDLE"
            time.sleep(1)


class RequestHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        global chat_active, current_state, SILENCE_THRESHOLD, LAST_CLIENT_IP, current_language
        global autism_mode_active, autism_phase, autism_question_index, autism_answers, autism_paused
        global recording_enabled, conversation_chunks
        LAST_CLIENT_IP = self.client_address[0]

        if self.path == "/start":
            init_naoqi()
            chat_active = True
            chat_history.clear()
            last_log.clear()
            start_chat_mode()
            conversation_chunks = []
            recording_enabled = True
            log_msg("HTTP", "Chat normal pornit.", "INFO")
            self._ok("OK")

        elif self.path == "/stop":
            chat_active = False
            autism_mode_active = False
            current_state = "IDLE"
            notify_led_state("idle")
            stop_chat_mode()
            os.system("killall -9 arecord >/dev/null 2>&1")
            os.system("killall -9 aplay >/dev/null 2>&1")
            if conversation_chunks:
                try:
                    ensure_debug_dir()
                    ts = time.strftime("%Y%m%d_%H%M%S")
                    with wave.open("/home/nao/inregistrari/conversatie_%s.wav" % ts, "wb") as wf:
                        wf.setnchannels(CHANNELS)
                        wf.setsampwidth(SAMPLE_WIDTH)
                        wf.setframerate(SAMPLE_RATE)
                        wf.writeframes(b"".join(conversation_chunks))
                except:
                    pass
            self._ok("OK")

        elif self.path == "/status":
            body = json.dumps({
                "active": chat_active,
                "state": current_state,
                "log": last_log,
                "language": current_language,
                "threshold": SILENCE_THRESHOLD,
                "autism_active": autism_mode_active,
                "autism_phase": autism_phase,
                "autism_q": autism_question_index + 1,
                "autism_total": len(AUTISM_QUESTIONS),
                "autism_result": autism_last_result,
                "autism_paused": autism_paused
            })
            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))

        elif self.path == "/autism/start":
            if not autism_mode_active:
                autism_mode_active = True
                autism_phase = "intro"
                autism_paused = False
                autism_question_index = 0
                autism_answers = []
                chat_active = True
                chat_history.clear()
                last_log.clear()
                init_naoqi()
                start_chat_mode()
                t = Thread(target=autism_loop)
                t.daemon = True
                t.start()
            self._ok("OK")

        elif self.path == "/autism/stop":
            autism_mode_active = False
            autism_phase = "idle"
            chat_active = False
            notify_led_state("idle")
            stop_chat_mode()
            os.system("killall -9 arecord >/dev/null 2>&1")
            os.system("killall -9 aplay >/dev/null 2>&1")
            self._ok("OK")

        elif self.path == "/autism/pause":
            autism_paused = True
            os.system("killall -9 arecord >/dev/null 2>&1")
            notify_led_state("idle")
            self._ok("OK")

        elif self.path == "/autism/resume":
            autism_paused = False
            self._ok("OK")

        elif self.path == "/autism/result":
            body = json.dumps(autism_last_result)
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
                    tts_google_play(text_to_say)
                self._ok("OK")
            except:
                self.send_response(500)
                self.end_headers()

        elif self.path.startswith("/set_threshold"):
            try:
                from urllib.parse import urlparse, parse_qs
                val = int(parse_qs(urlparse(self.path).query).get("val", [800])[0])
                SILENCE_THRESHOLD = val
                log_msg("SETTINGS", "Sensibilitate VAD setata manual la: " + str(SILENCE_THRESHOLD), "INFO")
                self._ok("Threshold set to " + str(val))
            except:
                self.send_response(400)
                self.end_headers()

        elif self.path.startswith("/set_language"):
            try:
                from urllib.parse import urlparse, parse_qs
                lang = parse_qs(urlparse(self.path).query).get("lang", ["RO"])[0].upper()
                if lang in ("RO", "EN"):
                    current_language = lang
                    chat_history.clear()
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
    ensure_debug_dir()
    get_stt_client()
    get_tts_client()
    t_chat = Thread(target=chat_loop)
    t_chat.daemon = True
    t_chat.start()
    log_msg("SYSTEM", "NAO Chat Server avansat pornit pe portul 8085", "INFO")
    server = ThreadedHTTPServer(("0.0.0.0", 8085), RequestHandler)
    server.serve_forever()