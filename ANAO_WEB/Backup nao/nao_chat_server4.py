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

# --- AUTISM MODE PROMPTS ---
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

# --- AUTISM MODE STATE ---
autism_mode_active = False
autism_phase = "idle"       # idle | intro | waiting_confirm | question | waiting_next | done
autism_question_index = 0
autism_answers = []         # lista de string-uri cu raspunsurile
autism_last_result = {}     # rezultatul JSON de la analiza finala
AUTISM_RESULTS_DIR = "/home/nao/autism_results"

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
# AUTONOMOUS MODE
# ---------------------------------------------------------------------------
def start_chat_mode():
    global session_context_injected
    session_context_injected = False

    if not qi_session:
        return

    try:
        life = qi_session.service("ALAutonomousLife")

        # Robotul ramane "viu"
        life.setState("interactive")

        # Pastrezi comportamentul prietenos
        life.setAutonomousAbilityEnabled("BasicAwareness", True)
        life.setAutonomousAbilityEnabled("BackgroundMovement", True)
        life.setAutonomousAbilityEnabled("AutonomousBlinking", True)

        # DEZACTIVEZI doar functiile de voce native
        try:
            asr = qi_session.service("ALSpeechRecognition")
            asr.pause(True)

            # foarte important:
            try:
                asr.removeAllContext()
            except:
                pass

            try:
                asr.unsubscribe("Test_ASR")
            except:
                pass

        except:
            pass

        # Opreste dialogul intern NAO
        try:
            dialog = qi_session.service("ALDialog")
            dialog.stopAll()
        except:
            pass

        # Opreste miscarile native de speaking/listening
        try:
            life.setAutonomousAbilityEnabled("ListeningMovement", False)
        except:
            pass

        try:
            life.setAutonomousAbilityEnabled("SpeakingMovement", False)
        except:
            pass

        log_msg("AutoLife", "NAO autonom fara voice native")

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
def notify_led_state(state):
    global LAST_CLIENT_IP, qi_session
    if qi_session:
        try:
            leds = qi_session.service("ALLeds")
            if state == "listening":
                leds.fadeRGB("FaceLeds", 0.0, 0.5, 1.0, 0.1)
            elif state == "processing":
                leds.fadeRGB("FaceLeds", 0.55, 0.0, 0.55, 0.1)
            elif state == "speaking":
                leds.fadeRGB("FaceLeds", 0.0, 1.0, 0.0, 0.1)
            elif state == "idle":
                leds.fadeRGB("FaceLeds", 1.0, 1.0, 1.0, 0.5)
        except: pass
    if not LAST_CLIENT_IP: return
    try:
        requests.post(
            "http://%s:5000/api/leds/state" % LAST_CLIENT_IP,
            data={'state': state}, timeout=0.3, verify=False
        )
    except: pass


# ---------------------------------------------------------------------------
# VAD
# ---------------------------------------------------------------------------
SAMPLE_RATE    = 16000
CHANNELS       = 1
SAMPLE_WIDTH   = 2
CHUNK_DURATION = 0.05
CHUNK_SAMPLES  = int(SAMPLE_RATE * CHUNK_DURATION)
CHUNK_BYTES    = CHUNK_SAMPLES * SAMPLE_WIDTH

SILENCE_THRESHOLD = 500
MIN_SPEECH_CHUNKS  = 4
MAX_SILENCE_CHUNKS = 6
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
            else:
                if speech_started:
                    silence_after_speech += 1
                    chunks.append(chunk)
                    if silence_after_speech >= MAX_SILENCE_CHUNKS:
                        log_msg("VAD", "Pauza naturala, trimit la AI...")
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
    with wave.open("/tmp/input.wav", "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(b"".join(chunks))
    log_msg("VAD", "Inregistrat %.1fs" % round(len(chunks) * CHUNK_DURATION, 1))
    return True


# ---------------------------------------------------------------------------
# AUTISM MODE — LOGICA PRINCIPALA
# ---------------------------------------------------------------------------
def autism_save_answers(session_id):
    """Salveaza raspunsurile intr-un fisier .txt."""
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
    """Trimite raspunsurile la Gemini pentru analiza si returneaza JSON."""
    global autism_last_result
    answers_text = ""
    for i, (q, a) in enumerate(zip(AUTISM_QUESTIONS, autism_answers)):
        answers_text += "%d. %s -> %s\n" % (i + 1, q, a)

    payload = {
        "contents": [{
            "role": "user",
            "parts": [{"text": AUTISM_ANALYSIS_PROMPT + answers_text}]
        }]
    }
    for m in ["gemini-2.0-flash", "gemini-1.5-flash"]:
        try:
            url = "https://generativelanguage.googleapis.com/v1beta/models/" + m + ":generateContent?key=" + GEMINI_API_KEY
            r = requests.post(url, json=payload,
                              headers={"Content-Type": "application/json"},
                              timeout=15, verify=False)
            if r.status_code == 200:
                raw = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                # curatam markdown daca gemini adauga ```json
                raw = re.sub(r"```json|```", "", raw).strip()
                result = json.loads(raw)
                autism_last_result = result
                log_msg("AUTISM", "Analiza primita: scor=%s nivel=%s" % (
                    result.get("scor_total"), result.get("nivel")))
                return result
        except Exception as e:
            log_msg("AUTISM", "Eroare analiza: " + str(e))
    return {}


def autism_stt():
    """STT simplu, returneaza textul recunoscut."""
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
    except Exception as e:
        log_msg("STT", "Eroare: " + str(e))
    return None


def autism_gemini_response(user_text, context_hint):
    """Obtine un raspuns conversational de la Gemini pentru modul autism."""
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
        except Exception as e:
            log_msg("AUTISM", "Gemini err: " + str(e))
    return "Nu am inteles, poti repeta?"


def autism_loop():
    """Bucla principala pentru modul autism. Rulata intr-un thread separat."""
    global autism_phase, autism_question_index, autism_answers, current_state, last_log, chat_active

    log_msg("AUTISM", "Loop pornit, faza: " + autism_phase)

    # FAZA 1: Introducere
    if autism_phase == "intro":
        tts_google_play(AUTISM_INTRO)
        autism_phase = "waiting_confirm"
        log_msg("AUTISM", "Intro spus, astept confirmare...")

    while autism_mode_active and chat_active:

        # --- ASTEPTARE CONFIRMARE START ---
        if autism_phase == "waiting_confirm":
            got = record_with_vad()
            if not got:
                time.sleep(0.2)
                continue
            user_text = autism_stt()
            if not user_text:
                time.sleep(0.2)
                continue
            log_msg("AUTISM", "Confirmare primita: " + user_text)
            last_log = {"sender": "NAO", "msg": AUTISM_INTRO, "user": user_text, "id": time.time()}
            # incepe cu prima intrebare
            autism_phase = "question"
            first_q = AUTISM_QUESTIONS[autism_question_index]
            tts_google_play(first_q)
            autism_phase = "waiting_answer"
            continue

        # --- ASTEPTARE RASPUNS LA INTREBARE ---
        if autism_phase == "waiting_answer":
            got = record_with_vad()
            if not got:
                time.sleep(0.2)
                continue
            user_text = autism_stt()
            if not user_text:
                time.sleep(0.2)
                continue
            log_msg("AUTISM", "Raspuns Q%d: %s" % (autism_question_index + 1, user_text))
            autism_answers.append(user_text)
            last_log = {
                "sender": "NAO",
                "msg": "",
                "user": user_text,
                "id": time.time(),
                "autism_q": autism_question_index + 1,
                "autism_total": len(AUTISM_QUESTIONS)
            }

            # Daca mai sunt intrebari, obtine raspuns incurajator si intreaba daca e gata
            if autism_question_index < len(AUTISM_QUESTIONS) - 1:
                context = "Tocmai ai primit raspunsul la intrebarea %d din %d. Spune ceva scurt incurajator si intreaba daca e gata pentru urmatoarea intrebare." % (
                    autism_question_index + 1, len(AUTISM_QUESTIONS))
                encouragement = autism_gemini_response(user_text, context)
                tts_google_play(encouragement)
                last_log["msg"] = encouragement
                autism_phase = "waiting_next"
            else:
                # Ultima intrebare — analizeaza
                autism_phase = "analyzing"
                tts_google_play("Multumesc pentru discutie! Ai fost minunat.")
                last_log["msg"] = "Multumesc pentru discutie! Ai fost minunat."

                # Salveaza raspunsurile
                session_id = time.strftime("%Y%m%d_%H%M%S")
                autism_save_answers(session_id)

                # Analiza Gemini
                log_msg("AUTISM", "Trimit la analiza...")
                result = autism_analyze_answers()

                # Notifica frontend cu rezultatul
                last_log["autism_result"] = result
                last_log["id"] = time.time()

                autism_phase = "done"
                log_msg("AUTISM", "Evaluare completa.")
            continue

        # --- ASTEPTARE CONFIRMARE URMATOARE INTREBARE ---
        if autism_phase == "waiting_next":
            got = record_with_vad()
            if not got:
                time.sleep(0.2)
                continue
            user_text = autism_stt()
            if not user_text:
                time.sleep(0.2)
                continue
            log_msg("AUTISM", "Gata pentru urmatoarea: " + user_text)
            autism_question_index += 1
            next_q = AUTISM_QUESTIONS[autism_question_index]
            tts_google_play(next_q)
            last_log = {
                "sender": "NAO",
                "msg": next_q,
                "user": user_text,
                "id": time.time(),
                "autism_q": autism_question_index + 1,
                "autism_total": len(AUTISM_QUESTIONS)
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

    if "asaza-te" in text_low or "stai jos" in text_low or "sit down" in text_low or re.search(r'\bsit\b', text_low):
        requests.post("http://%s:5000/api/action" % LAST_CLIENT_IP, data={'act': 'sit'}, verify=False)
        if current_language == "EN":
            return user_text, "Sure, I'm sitting down now."
        else:
            return user_text, "Sigur, ma asez acum."

    if not session_context_injected:
        ctx = SESSION_CONTEXT_EN if current_language == "EN" else SESSION_CONTEXT_RO
        chat_history.insert(0, {"role": "user", "parts": [{"text": ctx}]})
        chat_history.insert(1, {"role": "model", "parts": [{"text": "Inteleg. Voi aplica aceste instructiuni pe toata durata conversatiei." if current_language == "RO" else "Understood."}]})
        session_context_injected = True

    persona = ROBOT_PERSONA_EN if current_language == "EN" else ROBOT_PERSONA_RO
    chat_history.append({"role": "user", "parts": [{"text": user_text}]})
    if len(chat_history) > 22: chat_history = chat_history[-22:]

    payload = {
        "systemInstruction": {"parts": [{"text": persona}]},
        "contents": chat_history
    }

    reply = "I didn't understand." if current_language == "EN" else "Nu am inteles."
    t1 = time.time()
    for m in ["gemini-2.0-flash", "gemini-1.5-flash"]:
        try:
            url = "https://generativelanguage.googleapis.com/v1beta/models/" + m + ":generateContent?key=" + GEMINI_API_KEY
            r = requests.post(url, json=payload,
                              headers={"Content-Type": "application/json"},
                              timeout=6, verify=False)
            if r.status_code == 200:
                reply = r.json()["candidates"][0]["content"]["parts"][0]["text"].replace("*", "").strip()
                chat_history.append({"role": "model", "parts": [{"text": reply}]})
                log_msg("GEMINI", "%.2fs (%s)" % (time.time() - t1, m))
                break
            else:
                log_msg("GEMINI", "HTTP %s pe %s" % (r.status_code, m))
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
        with open("/tmp/reply.wav", "wb") as out: out.write(resp.audio_content)
        log_msg("TTS", "Sintetizat in %.2fs, redau..." % (time.time() - t0))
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
    global chat_active, last_log, current_state, autism_mode_active

    while True:
        if chat_active:
            # Daca autism mode e activ, bucla e gestionata de autism_loop()
            if autism_mode_active:
                time.sleep(0.5)
                continue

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
                log_msg("FLOW", "Nimic recunoscut.")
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
    def log_message(self, fmt, *args): pass

    def do_GET(self):
        global chat_active, current_state, SILENCE_THRESHOLD, LAST_CLIENT_IP, current_language
        global autism_mode_active, autism_phase, autism_question_index, autism_answers
        LAST_CLIENT_IP = self.client_address[0]

        if self.path == "/start":
            init_naoqi()
            chat_active = True
            start_chat_mode()
            self._ok("OK")

        elif self.path == "/stop":
            chat_active = False
            autism_mode_active = False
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
            # Porneste modul autism
            if not autism_mode_active:
                autism_mode_active = True
                autism_phase = "intro"
                autism_question_index = 0
                autism_answers = []
                chat_active = True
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
            except Exception as e:
                self.send_response(500)
                self.end_headers()

        elif self.path.startswith("/set_threshold"):
            try:
                from urllib.parse import urlparse, parse_qs
                params = parse_qs(urlparse(self.path).query)
                val = int(params.get("val", [500])[0])
                SILENCE_THRESHOLD = val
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
    t_chat = Thread(target=chat_loop)
    t_chat.daemon = True
    t_chat.start()
    log_msg("SYSTEM", "NAO Audio Server pornit pe portul 8085")
    server = ThreadedHTTPServer(("0.0.0.0", 8085), RequestHandler)
    server.serve_forever()