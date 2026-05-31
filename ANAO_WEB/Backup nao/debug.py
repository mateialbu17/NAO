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


GOOGLE_CREDENTIALS_PATH = "/home/nao/JSON_BUN.json"
GEMINI_API_KEY = "AIzaSyCwCOyGA5SKqYFzwl15p1Vs_jOR33yxkzA"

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

AUTISM_INTRO = (
    "Buna! Vreau sa stam un pic de vorba. Nu e niciun test, nu exista raspunsuri gresite. "
    "Doar vreau sa te cunosc mai bine. Esti gata sa incepem?"
)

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

AUTISM_PERSONA = (
    "Esti NAO, un robot prietenos care vorbeste cu copii. "
    "Conduci o conversatie cu intrebari despre comportament social - scop educational, nu medical. "
    "Reguli stricte: "
    "1. Dupa fiecare raspuns, spune DOAR ceva scurt si incurajator (1 propozitie), variat si natural - "
    "NU repeta aceeasi fraza, foloseste expresii diferite de fiecare data: "
    "'Super!', 'Multumesc ca mi-ai spus!', 'Inteleg, e interesant!', 'Wow, nu stiam asta despre tine!', "
    "'Imi place cum gandesti!', 'Apreciez sinceritatea ta!', 'Grozav raspuns!' etc. "
    "2. Dupa incurajare, intreaba daca e gata - si aceasta intrebare sa fie variata: "
    "'Mergem mai departe?', 'Sa continuam?', 'Esti pregatit pentru urmatoarea?', 'Mai avem cateva, continuam?' etc. "
    "3. NU sugera raspunsuri. NU pune scoruri. "
    "4. Daca raspunsul e neclar, intreaba O SINGURA DATA ceva de genul: 'Poti sa imi povestesti mai mult?' "
    "5. Limbaj simplu, cald, prietenos, VARIAT. "
    "Contextul curent: "
)

AUTISM_ANALYSIS_PROMPT = (
    "Esti un sistem de analiza conversationala pentru un robot educational NAO. "
    "SCOP: Transformi raspunsurile verbale ale unui copil in scoruri orientative. "
    "IMPORTANT: Nu oferi diagnostic. Nu spune ca utilizatorul are autism. Rezultatul este orientativ si educational. "
    "INPUT: Vei primi raspunsurile la 10 intrebari. "
    "PAS 1 - Pentru fiecare raspuns, atribuie un scor: 0=fara semne asociate, 1=usor, 2=moderat, 3=puternic. "
    "Evalueaza INTENSITATEA comportamentului descris. Daca raspunsul e neclar, estimeaza conservator (scor mai mic). "
    "PAS 2 - scor_total = suma celor 10 scoruri. maxim=30. procent=(scor_total/30)*100. "
    "PAS 3 - Nivel: 0-7=scazut, 8-15=usor, 16-22=moderat, 23-30=ridicat. "
    "OUTPUT OBLIGATORIU - raspunde DOAR in acest format JSON exact, fara text suplimentar: "
    "{\"scor_total\": 0, \"procent\": 0, \"nivel\": \"scazut\", \"scoruri_pe_intrebari\": [0,0,0,0,0,0,0,0,0,0], "
    "\"observatii\": [\"...\"], \"mesaj_final\": \"text scurt, prietenos, non-medical\"} "
    "Raspunsurile sunt: "
)

# --- STATE GLOBALE ---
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

# --- AUTISM MODE STATE ---
autism_mode_active = False
autism_phase = "idle"
autism_question_index = 0
autism_answers = []
autism_last_result = {}
AUTISM_RESULTS_DIR = "/home/nao/autism_results"

# --- DEBUG RECORDINGS ---


os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = GOOGLE_CREDENTIALS_PATH

DEBUG_RECORDINGS_DIR = "/home/nao/inregistrari"


def ensure_debug_dir():
    if not os.path.exists(DEBUG_RECORDINGS_DIR):
        try:
            os.makedirs(DEBUG_RECORDINGS_DIR)
        except Exception as e:
            log_msg("DEBUG", "Eroare creare director: " + str(e))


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
        wf.close()  # Includem explicit close()

        log_msg("DEBUG", "Inregistrare salvata: " + path)

        # Curatenie: Pastreaza doar ultimele 20
        files = sorted([os.path.join(DEBUG_RECORDINGS_DIR, f) for f in os.listdir(DEBUG_RECORDINGS_DIR)])
        for f in files[:-20]:
            os.remove(f)

    except Exception as e:
        log_msg("DEBUG", "Eroare salvare inregistrare: " + str(e))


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
# AUTONOMOUS MODE
# Dezactivam COMPLET toate serviciile native de voce/audio ale NAO
# ca sa nu interfereze cu arecord si sa nu faca ochii albastri dinamic
# ---------------------------------------------------------------------------
def disable_native_voice(session):
    """Opreste TOATE serviciile native de voce ale NAO."""
    # 1. ALSpeechRecognition — principala cauza a ochilor albastri dinamici
    for svc_name in ["ALSpeechRecognition", "ALVoiceEmotionAnalysis",
                     "ALSoundLocalization", "ALAudioSourceLocalization"]:
        try:
            svc = session.service(svc_name)
            svc.pause(True)
            log_msg("VOICE_OFF", svc_name + " pauzat")
        except:
            pass

    # 2. ALDialog — opreste conversatia nativa
    try:
        dialog = session.service("ALDialog")
        dialog.closeDialog()
        log_msg("VOICE_OFF", "ALDialog inchis")
    except:
        pass

    # 3. ALAutonomousLife abilities audio
    try:
        life = session.service("ALAutonomousLife")
        life.setAutonomousAbilityEnabled("SpeakingMovement", False)
        life.setAutonomousAbilityEnabled("BasicAwareness", False)
        life.setAutonomousAbilityEnabled("AutonomousBlinking", False)
        log_msg("VOICE_OFF", "AutonomousLife abilities dezactivate")
    except:
        pass


def enable_native_voice(session):
    """Reactivam serviciile native dupa ce terminam."""
    for svc_name in ["ALSpeechRecognition", "ALVoiceEmotionAnalysis",
                     "ALSoundLocalization", "ALAudioSourceLocalization"]:
        try:
            svc = session.service(svc_name)
            svc.pause(False)
        except:
            pass
    try:
        life = session.service("ALAutonomousLife")
        life.setAutonomousAbilityEnabled("SpeakingMovement", True)
        life.setAutonomousAbilityEnabled("BasicAwareness", True)
        life.setAutonomousAbilityEnabled("AutonomousBlinking", True)
    except:
        pass


def start_chat_mode():
    global session_context_injected
    session_context_injected = False
    if not qi_session:
        os.system("qicli call ALAutonomousLife.setState interactive >/dev/null 2>&1")
        os.system("qicli call ALAutonomousLife.setAutonomousAbilityEnabled BasicAwareness false >/dev/null 2>&1")
        os.system("qicli call ALAutonomousLife.setAutonomousAbilityEnabled SpeakingMovement false >/dev/null 2>&1")
        os.system("qicli call ALSpeechRecognition.pause true >/dev/null 2>&1")
        return
    try:
        life = qi_session.service("ALAutonomousLife")
        life.setState("interactive")
        try:
            qi_session.service("ALSpeechRecognition").setAudioExpression(False)
            qi_session.service("ALSpeechRecognition").setVisualExpression(False)
        except:
            pass
        life.setAutonomousAbilityEnabled("BackgroundMovement", True)
        # Dezactivam TOATE serviciile native de voce
        disable_native_voice(qi_session)
        log_msg("AutoLife", "Mod chat activ - voce nativa complet oprita")
    except Exception as e:
        log_msg("AutoLife", "Eroare start: " + str(e))


def stop_chat_mode():
    if not qi_session:
        os.system("qicli call ALAutonomousLife.setAutonomousAbilityEnabled BasicAwareness true >/dev/null 2>&1")
        os.system("qicli call ALAutonomousLife.setState solitary >/dev/null 2>&1")
        return
    try:
        enable_native_voice(qi_session)
        life = qi_session.service("ALAutonomousLife")
        life.setState("solitary")
        log_msg("AutoLife", "Mod autonom restaurat")
    except Exception as e:
        log_msg("AutoLife", "Eroare stop: " + str(e))


# ---------------------------------------------------------------------------
# LED HELPERS
# ---------------------------------------------------------------------------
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
        requests.post(
            "http://%s:5000/api/leds/state" % LAST_CLIENT_IP,
            data={'state': state}, timeout=0.3, verify=False
        )
    except:
        pass


# ---------------------------------------------------------------------------
# VAD
# ---------------------------------------------------------------------------
SAMPLE_RATE = 16000
CHANNELS = 1
SAMPLE_WIDTH = 2
CHUNK_DURATION = 0.05
CHUNK_SAMPLES = int(SAMPLE_RATE * CHUNK_DURATION)
CHUNK_BYTES = CHUNK_SAMPLES * SAMPLE_WIDTH

SILENCE_THRESHOLD = 800
MIN_SPEECH_CHUNKS = 4
MAX_SILENCE_CHUNKS = 20
MAX_TOTAL_CHUNKS = 400


def rms(data):
    count = len(data) // 2
    if count == 0: return 0
    fmt = "<" + str(count) + "h"
    shorts = struct.unpack(fmt, data)
    sum_sq = sum(s * s for s in shorts)
    return (sum_sq / float(count)) ** 0.5


def record_with_vad(debug_label="chat"):
    """
    Inregistreaza audio cu VAD.
    debug_label: eticheta pentru fisierul de debug ('chat' sau 'autism_qN')
    Salveaza automat o copie in /inregistrari/ pentru analiza.
    """
    global current_state
    os.system("killall -9 arecord >/dev/null 2>&1")
    os.system("killall -9 audiod >/dev/null 2>&1")
    time.sleep(0.1)

    current_state = "LISTENING"
    notify_led_state("listening")

    cmd = ["arecord", "-D", "default", "-f", "S16_LE",
           "-r", str(SAMPLE_RATE), "-c", str(CHANNELS),
           "--buffer-size=4096", "-"]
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
                        log_msg("VAD", "Voce detectata.")
                    speech_started = True
                chunks.append(chunk)
                if recording_enabled:
                    conversation_chunks.append(chunk)
            else:
                if speech_started:
                    silence_after_speech += 1
                    chunks.append(chunk)
                    if silence_after_speech >= MAX_SILENCE_CHUNKS:
                        log_msg("VAD", "Pauza, trimit la STT...")
                        break
                else:
                    chunks.append(chunk)
                    if len(chunks) > 4: chunks.pop(0)
                    if recording_enabled:
                        conversation_chunks.append(chunk)
            if total_chunks >= MAX_TOTAL_CHUNKS:
                log_msg("VAD", "Timp maxim atins.")
                break
            if not chat_active: break
    finally:
        proc.terminate()
        proc.wait()

    if not speech_started or speech_chunks < MIN_SPEECH_CHUNKS:
        return False

    # Scriere fisier principal pentru STT
    with wave.open("/tmp/input.wav", "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(b"".join(chunks))

    # Salveaza debug recording
    save_debug_recording(chunks, label=debug_label)

    log_msg("VAD", "Inregistrat %.1fs" % round(len(chunks) * CHUNK_DURATION, 1))
    return True


# ---------------------------------------------------------------------------
# AUTISM MODE
# ---------------------------------------------------------------------------
def autism_save_answers(session_id):
    if not os.path.exists(AUTISM_RESULTS_DIR):
        os.makedirs(AUTISM_RESULTS_DIR)
    path = os.path.join(AUTISM_RESULTS_DIR, "session_%s.txt" % session_id)
    with open(path, "w") as f:
        f.write("Sesiune evaluare NAO - %s\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
        f.write("=" * 50 + "\n\n")
        for i, (q, a) in enumerate(zip(AUTISM_QUESTIONS, autism_answers)):
            f.write("Intrebarea %d: %s\n" % (i + 1, q))
            f.write("Raspuns: %s\n\n" % a)
    log_msg("AUTISM", "Raspunsuri salvate: " + path)
    return path


def autism_analyze_answers():
    global autism_last_result
    answers_text = ""
    for i, (q, a) in enumerate(zip(AUTISM_QUESTIONS, autism_answers)):
        answers_text += "%d. %s -> %s\n" % (i + 1, q, a)
    payload = {
        "contents": [{"role": "user", "parts": [{"text": AUTISM_ANALYSIS_PROMPT + answers_text}]}]
    }
    for m in ["gemini-2.0-flash", "gemini-1.5-flash"]:
        try:
            url = "https://generativelanguage.googleapis.com/v1beta/models/" + m + ":generateContent?key=" + GEMINI_API_KEY
            r = requests.post(url, json=payload,
                              headers={"Content-Type": "application/json"},
                              timeout=15, verify=False)
            if r.status_code == 200:
                raw = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                raw = re.sub(r"```json|```", "", raw).strip()
                result = json.loads(raw)
                autism_last_result = result
                log_msg("AUTISM", "Analiza primita.")
                return result
        except Exception as e:
            log_msg("AUTISM", "Eroare analiza: " + str(e))
    return {}


def autism_stt():
    try:
        from google.cloud import speech
        client = speech.SpeechClient()
        with open("/tmp/input.wav", "rb") as f:
            content = f.read()
        if len(content) < 1000:
            return None
        audio = speech.RecognitionAudio(content=content)
        cfg = speech.RecognitionConfig(
            encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
            sample_rate_hertz=SAMPLE_RATE,
            language_code="ro-RO"
        )
        resp = client.recognize(config=cfg, audio=audio)
        if resp.results:
            return resp.results[0].alternatives[0].transcript
    except:
        pass
    return None


def autism_gemini_response(user_text, context_hint):
    payload = {
        "systemInstruction": {"parts": [{"text": AUTISM_PERSONA}]},
        "contents": [{"role": "user", "parts": [{"text": context_hint + "\nMesajul primit: " + user_text}]}]
    }
    for m in ["gemini-2.0-flash", "gemini-1.5-flash"]:
        try:
            url = "https://generativelanguage.googleapis.com/v1beta/models/" + m + ":generateContent?key=" + GEMINI_API_KEY
            r = requests.post(url, json=payload,
                              headers={"Content-Type": "application/json"},
                              timeout=6, verify=False)
            if r.status_code == 200:
                return r.json()["candidates"][0]["content"]["parts"][0]["text"].replace("*", "").strip()
        except:
            pass
    return "Nu am inteles, poti repeta?"


def autism_loop():
    global autism_phase, autism_question_index, autism_answers, current_state, last_log, chat_active
    log_msg("AUTISM", "Loop pornit")

    if autism_phase == "intro":
        tts_google_play(AUTISM_INTRO)
        time.sleep(0.5)
        autism_phase = "waiting_confirm"

    while autism_mode_active and chat_active:

        if autism_phase == "waiting_confirm":
            # eticheta debug: confirmare start
            got = record_with_vad(debug_label="autism_confirm")
            if not autism_mode_active: break
            if not got: time.sleep(0.2); continue
            user_text = autism_stt()
            if not autism_mode_active: break
            if not user_text: time.sleep(0.2); continue
            last_log = {"sender": "NAO", "msg": AUTISM_INTRO, "user": user_text, "id": time.time()}
            tts_google_play(AUTISM_QUESTIONS[autism_question_index])
            time.sleep(0.5)
            autism_phase = "waiting_answer"
            continue

        if autism_phase == "waiting_answer":
            # eticheta debug: raspuns la intrebarea curenta
            label = "autism_q%d" % (autism_question_index + 1)
            got = record_with_vad(debug_label=label)
            if not autism_mode_active: break
            if not got: time.sleep(0.2); continue
            user_text = autism_stt()
            if not autism_mode_active: break
            if not user_text: time.sleep(0.2); continue

            autism_answers.append(user_text)
            last_log = {
                "sender": "NAO", "msg": "", "user": user_text, "id": time.time(),
                "autism_q": autism_question_index + 1, "autism_total": len(AUTISM_QUESTIONS)
            }

            if autism_question_index < len(AUTISM_QUESTIONS) - 1:
                context = ("Tocmai ai primit raspunsul la intrebarea %d din %d. "
                           "Spune ceva scurt incurajator si intreaba daca e gata pentru urmatoarea intrebare." %
                           (autism_question_index + 1, len(AUTISM_QUESTIONS)))
                encouragement = autism_gemini_response(user_text, context)
                if not autism_mode_active: break
                tts_google_play(encouragement)
                time.sleep(0.5)
                last_log["msg"] = encouragement
                autism_phase = "waiting_next"
            else:
                autism_phase = "analyzing"
                tts_google_play("Multumesc pentru discutie! Ai fost minunat.")
                time.sleep(0.5)
                last_log["msg"] = "Multumesc pentru discutie! Ai fost minunat."
                session_id = time.strftime("%Y%m%d_%H%M%S")
                autism_save_answers(session_id)
                result = autism_analyze_answers()
                last_log["autism_result"] = result
                last_log["id"] = time.time()
                autism_phase = "done"
            continue

        if autism_phase == "waiting_next":
            # eticheta debug: confirmare urmatoarea intrebare
            label = "autism_next%d" % (autism_question_index + 1)
            got = record_with_vad(debug_label=label)
            if not autism_mode_active: break
            if not got: time.sleep(0.2); continue
            user_text = autism_stt()
            if not autism_mode_active: break
            if not user_text: time.sleep(0.2); continue

            autism_question_index += 1
            next_q = AUTISM_QUESTIONS[autism_question_index]
            tts_google_play(next_q)
            time.sleep(0.5)
            last_log = {
                "sender": "NAO", "msg": next_q, "user": user_text, "id": time.time(),
                "autism_q": autism_question_index + 1, "autism_total": len(AUTISM_QUESTIONS)
            }
            autism_phase = "waiting_answer"
            continue

        if autism_phase == "done":
            time.sleep(1)
            continue

        time.sleep(0.5)

    log_msg("AUTISM", "Loop oprit.")


# ---------------------------------------------------------------------------
# STT + GEMINI (MOD NORMAL)
# ---------------------------------------------------------------------------
def stt_and_ai():
    global current_state, chat_history, current_language, session_context_injected
    current_state = "PROCESSING"
    notify_led_state("processing")

    user_text = None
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
    except:
        pass

    if not user_text: return None, None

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

    if not session_context_injected:
        ctx = SESSION_CONTEXT_EN if current_language == "EN" else SESSION_CONTEXT_RO
        chat_history.insert(0, {"role": "user", "parts": [{"text": ctx}]})
        chat_history.insert(1, {"role": "model", "parts": [{"text": "Inteleg."}]})
        session_context_injected = True

    persona = ROBOT_PERSONA_EN if current_language == "EN" else ROBOT_PERSONA_RO
    chat_history.append({"role": "user", "parts": [{"text": user_text}]})
    if len(chat_history) > 22: chat_history = chat_history[-22:]

    payload = {
        "systemInstruction": {"parts": [{"text": persona}]},
        "contents": chat_history
    }

    reply = "I didn't understand." if current_language == "EN" else "Nu am inteles."
    for m in ["gemini-2.0-flash", "gemini-1.5-flash"]:
        try:
            url = "https://generativelanguage.googleapis.com/v1beta/models/" + m + ":generateContent?key=" + GEMINI_API_KEY
            r = requests.post(url, json=payload,
                              headers={"Content-Type": "application/json"},
                              timeout=6, verify=False)
            if r.status_code == 200:
                reply = r.json()["candidates"][0]["content"]["parts"][0]["text"].replace("*", "").strip()
                chat_history.append({"role": "model", "parts": [{"text": reply}]})
                break
        except:
            pass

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
    notify_led_state("speaking")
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
        os.system("aplay -D default /tmp/reply.wav")
        return True
    except:
        return False
    finally:
        current_state = "IDLE"
        notify_led_state("idle")


# ---------------------------------------------------------------------------
# BUCLA PRINCIPALA
# ---------------------------------------------------------------------------
def chat_loop():
    global chat_active, last_log, current_state, autism_mode_active

    while True:
        if chat_active:
            if autism_mode_active:
                time.sleep(0.5)
                continue

            got_speech = record_with_vad(debug_label="chat")
            if not chat_active: continue
            if not got_speech:
                current_state = "IDLE"
                notify_led_state("idle")
                time.sleep(0.2)
                continue

            u_text, reply = stt_and_ai()
            if not chat_active: continue
            if u_text:
                log_msg("FLOW", "User: " + u_text)
                log_msg("FLOW", "NAO:  " + (reply[:80] if reply else "-"))
                last_log = {"sender": "NAO", "msg": reply, "user": u_text, "id": time.time()}
                tts_google_play(reply)
                time.sleep(0.5)
            else:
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
        global autism_mode_active, autism_phase, autism_question_index, autism_answers
        LAST_CLIENT_IP = self.client_address[0]
        global recording_enabled, conversation_chunks

        if self.path == "/start":
            init_naoqi()
            chat_active = True
            chat_history.clear()
            last_log.clear()
            start_chat_mode()
            conversation_chunks = []
            recording_enabled = True
            self._ok("OK")


        elif self.path == "/stop":
            chat_active = False
            autism_mode_active = False
            current_state = "IDLE"
            notify_led_state("idle")
            stop_chat_mode()
            os.system("killall -9 arecord >/dev/null 2>&1")
            os.system("killall -9 aplay >/dev/null 2>&1")
            self._ok("OK")
            if conversation_chunks:
                ts = time.strftime("%Y%m%d_%H%M%S")
                path = f"/inregistrari/conversatie_{ts}.wav"

                with wave.open(path, "wb") as wf:
                    wf.setnchannels(CHANNELS)
                    wf.setsampwidth(SAMPLE_WIDTH)
                    wf.setframerate(SAMPLE_RATE)
                    wf.writeframes(b"".join(conversation_chunks))

                log_msg("DEBUG", "Conversatie salvata: " + path)
            else:
                log_msg("DEBUG", "Nu exista date audio de salvat")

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
                "autism_result": autism_last_result
            })
            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))

        elif self.path == "/autism/start":
            if not autism_mode_active:
                autism_mode_active = True
                autism_phase = "intro"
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
                log_msg("AUTISM", "Mod autism pornit")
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
                params = parse_qs(urlparse(self.path).query)
                val = int(params.get("val", [800])[0])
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
    t_chat = Thread(target=chat_loop)
    t_chat.daemon = True
    t_chat.start()
    log_msg("SYSTEM", "NAO Audio Server pornit pe portul 8085")
    log_msg("SYSTEM", "Debug recordings: " + DEBUG_RECORDINGS_DIR)
    server = ThreadedHTTPServer(("0.0.0.0", 8085), RequestHandler)
    server.serve_forever()
