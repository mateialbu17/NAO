# ============================================================
# ACEST SCRIPT RULEAZA PE ROBOTUL NAO (nu pe PC).
# Pornire pe robot:  runpy3 naofinal2.py
#
# Pe langa chat si evaluare, expune si o punte NAOqi pentru dashboard:
#   POST /naoqi        -> executa {module, method, args} prin sesiunea qi locala
#   GET  /naoqi/ping   -> verificare disponibilitate
#   GET  /camera.jpg   -> cadru de la camera, comprimat JPEG pe robot
# Astfel calculatorul NU mai are nevoie de SDK-ul NAOqi.
#
# Inainte de pornire trebuie completate:
#   GEMINI_API_KEY          -> cheia API Gemini (de pe aistudio.google.com/apikey)
#   GOOGLE_CREDENTIALS_PATH -> calea catre fisierul de credentiale Google Cloud (STT + TTS)
# Sau lasate goale si puse in config.json langa deploy_robot.py.
# ============================================================

import os
import sys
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
from threading import Thread, Lock
from socketserver import ThreadingMixIn
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Jurnal de evenimente pentru modulul de contact vizual (session_logger.py sta langa acest fisier).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from session_logger import SessionLogger, NullLogger
except Exception:
    SessionLogger = None
    class NullLogger(object):
        session_id = None
        def begin(self, *a, **k): pass
        def end(self, *a, **k): pass
        def point(self, *a, **k): pass
        def sync_marker(self, *a, **k): return False
        def span_at(self, *a, **k): pass
        def close(self): return None

# Inregistrarea screeningului (camera robotului) si privirea spre copil.
try:
    import screening_media
except Exception as _e:
    screening_media = None
    print("screening_media indisponibil: %s" % _e)

sesiune_inreg = None      # InregistrareSesiune a screeningului curent (sau None)
privire = None            # PrivireCopil cat ruleaza screeningul
inreg_ceruta = None       # id-ul sesiunii cerute de dashboard la /autism/start?sesiune=...


def _inreg_audio(chunk):
    """Bucatile citite de VAD ajung si in sunetul inregistrarii screeningului."""
    s = sesiune_inreg
    if s is not None and chunk:
        try:
            s.bucata_audio(chunk, time.monotonic())
        except Exception:
            pass


def _opreste_privirea():
    global privire
    p = privire
    privire = None
    if p is not None:
        try:
            p.opreste()
        except Exception:
            pass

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

GOOGLE_CREDENTIALS_PATH = "calea_catre_cheia_google.json"
GEMINI_API_KEY = ""

GEMINI_MODELS = ["gemini-2.5-flash", "gemini-flash-latest", "gemini-2.5-flash-lite"]

GEMINI_SESSION = requests.Session()

def gemini_generate(payload, timeout=6):
    """Apel Gemini cu redundanta pe modele SI logare a erorii reale (status code + corp).
    Returneaza (text, model_folosit) sau (None, None) daca toate esueaza."""
    for m in GEMINI_MODELS:
        try:
            r = GEMINI_SESSION.post(
                "https://generativelanguage.googleapis.com/v1beta/models/" + m + ":generateContent?key=" + GEMINI_API_KEY,
                json=payload, headers={"Content-Type": "application/json"}, timeout=timeout, verify=False)
            if r.status_code == 200:
                txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                return txt, m
            else:

                log_msg("GEMINI", "Model %s -> HTTP %d: %s" % (m, r.status_code, r.text[:200]), "WARN")
        except Exception as e:
            log_msg("GEMINI", "Model %s -> exceptie: %s" % (m, str(e)), "ERROR")
    return None, None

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

ENCOURAGEMENTS = [
    "Bine, multumesc!",
    "Am inteles, multumesc.",
    "Super, mergem mai departe.",
    "Bine, am notat asta.",
    "Multumesc pentru raspuns!",
    "Foarte bine, continuam.",
    "Perfect, multumesc.",
    "Am notat, mergem mai departe.",
    "Bine, multumesc ca mi-ai spus.",
    "Super! Urmatoarea."
]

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
autism_log = NullLogger()
DEBUG_RECORDINGS_DIR = "/home/nao/inregistrari"

os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = GOOGLE_CREDENTIALS_PATH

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

BREATH_CHAINS = ["Body", "Arms", "Head"]

def keep_life_standing(session):
    """Robotul ramane treaz, in picioare si respira (viata vizibila), FARA voce autonoma."""
    if not session:
        return
    motion = None
    try:
        motion = session.service("ALMotion")
    except:
        motion = None
    if motion:
        try:
            motion.wakeUp()
        except:
            pass

        for chain in BREATH_CHAINS:
            try:
                motion.setBreathEnabled(chain, True)
            except:
                pass

def hard_silence_native(session):
    if not session:
        return

    try:
        life = session.service("ALAutonomousLife")
        if life.getState() != "disabled":
            life.setState("disabled")
            time.sleep(0.2)
            keep_life_standing(session)
    except:
        pass

    for svc in ["ALSpeechRecognition", "ALVoiceEmotionAnalysis"]:
        try:
            session.service(svc).pause(True)
        except:
            pass
    try:
        session.service("ALDialog").closeDialog()
    except:
        pass

def silence_keepalive(session):
    """Re-confirma in bucla ca Launchpad-ul ramane oprit si vocea nativa tace. Ieftin.
    Cu Launchpad-ul pe "disabled", asta aproape ca nici nu mai e necesar, dar il pastram
    ca plasa de siguranta in caz ca ceva extern schimba starea."""
    if not session:
        return
    try:
        life = session.service("ALAutonomousLife")
        if life.getState() != "disabled":
            life.setState("disabled")
            keep_life_standing(session)
    except:
        pass
    try:
        session.service("ALSpeechRecognition").pause(True)
    except:
        pass
    try:
        session.service("ALDialog").closeDialog()
    except:
        pass

def _warmup_gemini_async(lang):
    """Apel Gemini 'de incalzire' la initierea chatului. Raspunsul e IGNORAT.
    Scop: deschide conexiunea TLS (refolosita apoi de GEMINI_SESSION) si trezeste modelul pe
    partea Google, ca PRIMUL raspuns real de dupa sa fie rapid. Ruleaza in fundal."""
    try:
        warm_payload = {
            "systemInstruction": {"parts": [{"text": ROBOT_PERSONA_EN if lang == "EN" else ROBOT_PERSONA_RO}]},
            "contents": [
                {"role": "user", "parts": [{"text": SESSION_CONTEXT_EN if lang == "EN" else SESSION_CONTEXT_RO}]},
                {"role": "model", "parts": [{"text": "Inteleg."}]},
                {"role": "user", "parts": [{"text": "Salut"}]},
            ],
        }
        t0 = time.time()
        txt, m = gemini_generate(warm_payload, timeout=8)
        if txt is not None:
            log_msg("WARMUP", "Gemini pre-incalzit in %.2fs (%s)" % (time.time() - t0, m), "INFO")
        else:
            log_msg("WARMUP", "Pre-incalzirea Gemini a esuat (verifica cheia/quota).", "WARN")
    except Exception as e:
        log_msg("WARMUP", "Eroare warmup: " + str(e), "WARN")

    try:
        get_stt_client()
        get_tts_client()
    except:
        pass

def start_chat_mode():
    global session_context_injected, chat_history
    session_context_injected = False
    if not qi_session: return

    hard_silence_native(qi_session)
    log_msg("AutoLife", "Mod chat activ - disabled (robot in picioare + respira, voce nativa oprita)")

    lang = current_language
    chat_history = [
        {"role": "user", "parts": [{"text": SESSION_CONTEXT_EN if lang == "EN" else SESSION_CONTEXT_RO}]},
        {"role": "model", "parts": [{"text": "Inteleg."}]},
    ]
    session_context_injected = True
    Thread(target=_warmup_gemini_async, args=(lang,), daemon=True).start()

def start_autism_mode():
    """Pornire evaluare autism cu silentiere completa a vietii autonome."""
    global session_context_injected
    session_context_injected = False
    if not qi_session: return
    hard_silence_native(qi_session)
    log_msg("AutoLife", "Mod autism activ - disabled (robot in picioare + respira, voce nativa oprita definitiv)")

def stop_chat_mode():
    if not qi_session: return

    try:
        keep_life_standing(qi_session)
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

# Momentele vocii din ultima inregistrare (time.monotonic()): inceputul si
# sfarsitul vorbirii gasite de VAD. Din ele se calculeaza timpul de gandire
# (final intrebare -> inceput raspuns) si durata raspunsului.
VAD_VOCE = {"inceput": None, "sfarsit": None}


def record_with_vad(debug_label="chat"):
    global current_state, SILENCE_THRESHOLD
    VAD_VOCE["inceput"] = VAD_VOCE["sfarsit"] = None
    durata_bucata = float(CHUNK_BYTES) / (SAMPLE_RATE * SAMPLE_WIDTH * CHANNELS)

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
    m_start = time.monotonic()

    try:
        calib_rms = []
        for _ in range(10):
            chunk = proc.stdout.read(CHUNK_BYTES)
            if not chunk or len(chunk) < CHUNK_BYTES: break
            _inreg_audio(chunk)
            calib_rms.append(rms(chunk))
            chunks.append(chunk)

        noise_floor = min(calib_rms) if calib_rms else 0
        dynamic_threshold = max(SILENCE_THRESHOLD, noise_floor + 300)

        speech_chunks = 0
        silence_after_speech = 0
        speech_started = False
        total_chunks = len(chunks)

        for i_cal, energy in enumerate(calib_rms):
            if energy > dynamic_threshold:
                speech_chunks += 1
                silence_after_speech = 0
                if speech_chunks >= MIN_SPEECH_CHUNKS:
                    if not speech_started:
                        VAD_VOCE["inceput"] = m_start + max(0, i_cal - MIN_SPEECH_CHUNKS + 1) * durata_bucata
                    speech_started = True
            else:
                if speech_started: silence_after_speech += 1

        while True:
            chunk = proc.stdout.read(CHUNK_BYTES)
            if not chunk or len(chunk) < CHUNK_BYTES: break
            _inreg_audio(chunk)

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
                        VAD_VOCE["inceput"] = time.monotonic() - MIN_SPEECH_CHUNKS * durata_bucata
                    speech_started = True
                chunks.append(chunk)
                if recording_enabled: conversation_chunks.append(chunk)
            else:
                if speech_started:
                    silence_after_speech += 1
                    chunks.append(chunk)
                    if silence_after_speech >= MAX_SILENCE_CHUNKS:
                        VAD_VOCE["sfarsit"] = time.monotonic() - MAX_SILENCE_CHUNKS * durata_bucata
                        durata = time.time() - t_start
                        log_msg("VAD", "Pauza naturala. Trimit la AI. (%.1fs)" % durata, "INFO")
                        break
                else:
                    chunks.append(chunk)

                    if len(chunks) > 10: chunks.pop(0)
                    if recording_enabled: conversation_chunks.append(chunk)

            if total_chunks >= MAX_TOTAL_CHUNKS:
                log_msg("VAD", "Timp maxim atins (10s). Opresc inregistrarea.", "WARN")
                break

            if not chat_active: break
    finally:
        proc.terminate()
        proc.wait()

    if speech_started and VAD_VOCE["sfarsit"] is None:       # oprit de limita de timp
        VAD_VOCE["sfarsit"] = time.monotonic()

    if not speech_started or speech_chunks < MIN_SPEECH_CHUNKS:
        return False

    with wave.open("/tmp/input.wav", "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(b"".join(chunks))

    save_debug_recording(chunks, label=debug_label)
    return True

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
    txt, m = gemini_generate(payload, timeout=15)
    if txt is not None:
        try:
            raw = txt.replace("```json", "").replace("```", "").strip()
            autism_last_result = json.loads(raw)
            log_msg("GEMINI", "Analiza Autism gata in %.2fs (%s)" % (time.time() - t1, m), "INFO")
            return autism_last_result
        except Exception as e:
            log_msg("GEMINI", "Analiza autism: JSON invalid: " + str(e), "ERROR")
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

def autism_loop():
    """PROBLEMA 4: flux simplificat. Dupa fiecare raspuns -> incurajare scurta FIXA + direct
    urmatoarea intrebare. Am eliminat pasul 'waiting_next' (confirmarea 'esti gata?') care
    facea robotul sa para ca intreaba ceva si apoi sare la intrebarea urmatoare."""
    global autism_phase, autism_question_index, autism_answers, current_state, last_log, chat_active, autism_log
    global sesiune_inreg, privire, inreg_ceruta

    log_msg("AUTISM", "Sesiune evaluare pornita.", "INFO")
    sid_inreg, inreg_ceruta = inreg_ceruta, None
    terminata = False
    final_intrebare = None    # time.monotonic() la finalul intrebarii curente
    final_raspuns = None      # time.monotonic() la finalul vocii copilului

    if SessionLogger is not None:
        autism_log = SessionLogger(AUTISM_RESULTS_DIR, session_id=sid_inreg,
                                   meta={"questions": len(AUTISM_QUESTIONS), "inregistrare": bool(sid_inreg)})
    else:
        autism_log = NullLogger()
    # camera porneste inaintea lui T0, ca filmarea sa acopere tot screeningul
    sesiune_inreg = None
    if sid_inreg and screening_media is not None:
        sesiune_inreg = screening_media.InregistrareSesiune(sid_inreg, qi_session, autism_log,
                                                            SAMPLE_RATE, lambda *a: log_msg(*a))
        if not sesiune_inreg.porneste():
            log_msg("REC", "Inregistrarea nu a pornit: %s" % sesiune_inreg.mesaj, "ERROR")
    # robotul se uita la copil tot screeningul (si il cauta dupa voce)
    if screening_media is not None and qi_session is not None:
        _opreste_privirea()
        privire = screening_media.PrivireCopil(qi_session, lambda: current_state, autism_log,
                                               lambda *a: log_msg(*a))
        privire.start()
    # T0 = acum, fara semnal: video-ul, sunetul si evenimentele sunt toate pe
    # ceasul robotului, deci nu e nevoie de bip sau de gest. (Gestul ridica
    # bratele cu robotul in picioare si il dezechilibra pe spate.)
    autism_log.sync_marker(None, gesture=False, beep=False)

    current_state = "SPEAKING"
    notify_led_state("speaking")
    autism_log.begin("intro")
    tts_google_play(AUTISM_INTRO)
    autism_log.end("intro")
    last_log = {"sender": "NAO", "msg": AUTISM_INTRO, "user": "", "id": time.time()}
    current_state = "IDLE"
    notify_led_state("idle")
    time.sleep(0.4)
    autism_phase = "waiting_confirm"

    while autism_mode_active and chat_active:

        silence_keepalive(qi_session)

        if autism_paused:
            current_state = "IDLE"
            notify_led_state("idle")
            time.sleep(1.0)
            continue

        if autism_phase == "waiting_confirm":
            got = record_with_vad(debug_label="autism_confirm")
            if not autism_mode_active: break
            if not got:
                current_state = "IDLE"; notify_led_state("idle"); time.sleep(0.2); continue

            current_state = "PROCESSING"; notify_led_state("processing")
            user_text = autism_stt()
            if not autism_mode_active: break
            if not user_text:
                current_state = "IDLE"; notify_led_state("idle"); time.sleep(0.2); continue

            autism_question_index = 0
            q = AUTISM_QUESTIONS[autism_question_index]
            current_state = "SPEAKING"; notify_led_state("speaking")
            autism_log.begin("q%d_ask" % (autism_question_index + 1), text=q)
            tts_google_play(q)
            autism_log.end("q%d_ask" % (autism_question_index + 1))
            final_intrebare = time.monotonic()
            last_log = {"sender": "NAO", "msg": q, "user": user_text, "id": time.time(),
                        "autism_q": autism_question_index + 1, "autism_total": len(AUTISM_QUESTIONS)}
            current_state = "IDLE"; notify_led_state("idle")
            time.sleep(0.4)
            autism_phase = "waiting_answer"
            continue

        if autism_phase == "waiting_answer":
            got = record_with_vad(debug_label="autism_q%d" % (autism_question_index + 1))
            if not autism_mode_active: break
            if not got:
                current_state = "IDLE"; notify_led_state("idle"); time.sleep(0.2); continue

            current_state = "PROCESSING"; notify_led_state("processing")
            user_text = autism_stt()
            if not autism_mode_active: break
            if not user_text:
                current_state = "IDLE"; notify_led_state("idle"); time.sleep(0.2); continue

            autism_answers.append(user_text)
            # gandirea: de la finalul intrebarii pana incepe vocea; raspunsul: vocea
            nr_q = autism_question_index + 1
            voce_start = VAD_VOCE["inceput"] or time.monotonic()
            voce_stop = VAD_VOCE["sfarsit"] or voce_start
            if final_intrebare is not None:
                autism_log.span_at("q%d_think" % nr_q, final_intrebare, max(final_intrebare, voce_start))
            autism_log.span_at("q%d_answer" % nr_q, voce_start, voce_stop, transcript=user_text, durata="vad")
            final_raspuns = voce_stop

            last_log = {"sender": "NAO", "msg": "", "user": user_text, "id": time.time(),
                        "autism_q": autism_question_index + 1, "autism_total": len(AUTISM_QUESTIONS)}

            if autism_question_index < len(AUTISM_QUESTIONS) - 1:

                encouragement = ENCOURAGEMENTS[autism_question_index % len(ENCOURAGEMENTS)]
                autism_question_index += 1
                next_q = AUTISM_QUESTIONS[autism_question_index]

                current_state = "SPEAKING"; notify_led_state("speaking")
                # asteptarea dupa raspuns: STT + raspunsul robotului, pana vorbeste din nou
                autism_log.span_at("q%d_after" % autism_question_index, final_raspuns, time.monotonic())
                autism_log.begin("q%d_ask" % (autism_question_index + 1), text=next_q)
                tts_google_play(encouragement)
                time.sleep(0.2)
                tts_google_play(next_q)
                autism_log.end("q%d_ask" % (autism_question_index + 1))
                final_intrebare = time.monotonic()
                last_log = {"sender": "NAO", "msg": encouragement + " " + next_q, "user": "",
                            "id": time.time(),
                            "autism_q": autism_question_index + 1, "autism_total": len(AUTISM_QUESTIONS)}
                current_state = "IDLE"; notify_led_state("idle")
                time.sleep(0.4)
                autism_phase = "waiting_answer"
            else:

                current_state = "SPEAKING"; notify_led_state("speaking")
                final_msg = "Multumesc pentru discutie! Ai fost minunat."
                autism_log.span_at("q%d_after" % (autism_question_index + 1), final_raspuns, time.monotonic())
                autism_log.begin("outro")
                tts_google_play(final_msg)
                autism_log.end("outro")
                terminata = True
                if sesiune_inreg is not None:
                    sesiune_inreg.opreste()            # filmarea se opreste dupa incheiere
                _opreste_privirea()

                current_state = "PROCESSING"; notify_led_state("processing")
                autism_phase = "analyzing"
                session_id = autism_log.session_id or time.strftime("%Y%m%d_%H%M%S")
                autism_save_answers(session_id)
                result = autism_analyze_answers()

                last_log = {"sender": "NAO", "msg": final_msg, "user": "", "id": time.time(),
                            "autism_result": result,
                            "autism_q": len(AUTISM_QUESTIONS), "autism_total": len(AUTISM_QUESTIONS)}
                current_state = "IDLE"; notify_led_state("idle")
                autism_phase = "done"
                autism_log.point("session_end")
                autism_log.close()
                if sesiune_inreg is not None:
                    sesiune_inreg.salveaza_jurnalul()  # gata de descarcat pe laptop
            continue

        if autism_phase == "done":
            current_state = "IDLE"; notify_led_state("idle")
            time.sleep(1)
            continue

        time.sleep(0.5)

    # screening oprit inainte de final: inregistrarea nu se pastreaza
    _opreste_privirea()
    if not terminata and sesiune_inreg is not None:
        sesiune_inreg.sterge()
        sesiune_inreg = None

# ------------------------------------------------------------
# Calibrarea contactului vizual: pasii vin de la dashboard (calibrare.py), robotul ii spune
# pe rand, filmeaza si noteaza in jurnal fiecare interval de masurare cu eticheta asteptata.
# Totul pe ceasul robotului, ca evenimentele sa fie exacte fata de video.
# ------------------------------------------------------------
calibrare_robot = {"activ": False, "faza": "inactiv", "pas": -1, "total": 0, "sid": None,
                   "sfarsit_pas": 0.0, "generatie": 0, "mesaj": None}


def _spune_calibrare(text):
    if not text:
        return
    if not tts_google_play(text):                 # fara Google TTS: vocea robotului
        try:
            qi_session.service("ALTextToSpeech").say(text)
        except Exception:
            time.sleep(0.8 + len(text) / 13.0)


def ruleaza_calibrarea(sid, pasi):
    global sesiune_inreg, privire, current_state
    gen = calibrare_robot["generatie"]
    init_naoqi()
    start_autism_mode()
    jurnal = (SessionLogger(AUTISM_RESULTS_DIR, session_id=sid, meta={"calibrare": True, "pasi": len(pasi)})
              if SessionLogger is not None else NullLogger())
    sesiune_inreg = None
    if screening_media is not None:
        sesiune_inreg = screening_media.InregistrareSesiune(sid, qi_session, jurnal, SAMPLE_RATE,
                                                            lambda *a: log_msg(*a))
        if not sesiune_inreg.porneste():
            calibrare_robot.update(activ=False, faza="eroare", mesaj="Camera robotului nu filmeaza: %s"
                                   % sesiune_inreg.mesaj)
            return
    if screening_media is not None and qi_session is not None:
        _opreste_privirea()
        privire = screening_media.PrivireCopil(qi_session, lambda: current_state, jurnal, lambda *a: log_msg(*a))
        privire.start()
    jurnal.sync_marker(None, gesture=False, beep=False)
    calibrare_robot.update(faza="pornire")
    time.sleep(1.0)
    terminata = True
    for i, pas in enumerate(pasi):
        if not calibrare_robot["activ"] or calibrare_robot["generatie"] != gen:
            terminata = False
            break
        calibrare_robot.update(pas=i, faza="instructiune", sfarsit_pas=0.0)
        if pas.get("spune"):
            jurnal.begin("cal_spune_" + pas["id"], text=pas["spune"])
            _spune_calibrare(pas["spune"])
            jurnal.end("cal_spune_" + pas["id"])
        durata = float(pas.get("durata") or 0)
        if durata > 0:
            calibrare_robot.update(faza="masurare", sfarsit_pas=time.time() + durata)
            jurnal.begin("cal_" + pas["id"], asteptat=pas.get("asteptat"), test=pas.get("test"),
                         tinta=pas.get("tinta"), deviere=pas.get("deviere"))
            final = time.monotonic() + durata
            while time.monotonic() < final and calibrare_robot["activ"]:
                time.sleep(0.05)
            jurnal.end("cal_" + pas["id"])
    _opreste_privirea()
    current_state = "IDLE"
    notify_led_state("idle")
    if terminata and calibrare_robot["generatie"] == gen:
        if sesiune_inreg is not None:
            sesiune_inreg.opreste()
        jurnal.point("session_end")
        jurnal.close()
        if sesiune_inreg is not None:
            sesiune_inreg.salveaza_jurnalul()      # gata de descarcat pe laptop
        calibrare_robot.update(activ=False, faza="gata", mesaj="Calibrarea s-a incheiat.")
    else:
        try:
            jurnal.close()
        except Exception:
            pass
        if sesiune_inreg is not None:
            sesiune_inreg.sterge()
            sesiune_inreg = None
        calibrare_robot.update(activ=False, faza="oprit", mesaj="Calibrarea a fost oprita.")
    _in_background(stop_chat_mode)


def stt_and_ai():
    """PROBLEMA 3: arata transcrierea utilizatorului IMEDIAT (in last_log) dupa STT,
    inainte de a astepta raspunsul Gemini -> feedback mult mai bun in chat."""
    global current_state, chat_history, current_language, session_context_injected, last_log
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

    last_log = {"sender": "NAO", "msg": "", "user": user_text, "id": time.time()}

    text_low = user_text.lower()

    if "asaza-te" in text_low or "stai jos" in text_low or "sit down" in text_low or re.search(r'\bsit\b', text_low):
        try:
            requests.post("http://%s:5000/api/action" % LAST_CLIENT_IP, data={'act': 'sit'}, verify=False)
        except:
            pass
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

    default_reply = "I didn't understand." if current_language == "EN" else "Nu am inteles."
    t1 = time.time()
    txt, m = gemini_generate(payload, timeout=6)
    if txt is not None:
        reply = txt.replace("*", "").strip()
        chat_history.append({"role": "model", "parts": [{"text": reply}]})
        log_msg("GEMINI", "Mesaj generat in %.2fs pe %s" % (time.time() - t1, m), "INFO")
    else:
        reply = default_reply

        if chat_history and chat_history[-1]["role"] == "user":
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

                last_log = {"sender": "NAO", "msg": reply, "user": "", "id": time.time()}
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

_video_lock = Lock()
_video_sub = {"handle": None, "cam": None, "res": None}
_PIL_OK = None

def _in_background(func):
    """Ruleaza ceva lent fara sa tina raspunsul HTTP in loc."""
    def runner():
        try:
            func()
        except Exception as e:
            log_msg("HTTP", "Operatie de fundal esuata: " + str(e), "WARN")
    t = Thread(target=runner)
    t.daemon = True
    t.start()


def _ensure_session():
    global qi_session
    if qi_session is None:
        init_naoqi()
    return qi_session

def _jsonable(value, depth=0):
    if depth > 6:
        return str(value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, bytes):
        return list(value)
    if isinstance(value, (list, tuple)):
        return [_jsonable(v, depth + 1) for v in value]
    if isinstance(value, dict):
        return dict((str(k), _jsonable(v, depth + 1)) for k, v in value.items())
    return str(value)

def naoqi_call(module, method, args):
    session = _ensure_session()
    if session is None:
        raise RuntimeError("Sesiune NAOqi indisponibila pe robot")
    service = session.service(module)
    func = getattr(service, method, None)
    if func is None:
        raise AttributeError("%s nu are metoda %s" % (module, method))
    return func(*args)

def naoqi_call_background(module, method, args):
    def runner():
        try:
            naoqi_call(module, method, args)
        except Exception as e:
            log_msg("BRIDGE", "Apel asincron esuat %s.%s: %s" % (module, method, e), "WARN")
    t = Thread(target=runner)
    t.daemon = True
    t.start()

def _video_frame(cam_id, rezolutie=1):
    """Un cadru de la camera. `rezolutie`: 0=160x120 1=320x240 2=640x480 3=1280x960.

    Abonamentul se reface doar cand se schimba camera sau rezolutia, nu la
    fiecare cadru: resubscribe-ul la ALVideoDevice e o operatie scumpa.
    """
    global _video_sub
    session = _ensure_session()
    if session is None:
        return None
    device = session.service("ALVideoDevice")
    rezolutie = rezolutie if rezolutie in (0, 1, 2, 3) else 1
    with _video_lock:
        if (_video_sub["handle"] is None or _video_sub["cam"] != cam_id
                or _video_sub.get("res") != rezolutie):
            if _video_sub["handle"] is not None:
                try:
                    device.unsubscribe(_video_sub["handle"])
                except Exception:
                    pass
            name = "bridge_cam_%d" % (int(time.time() * 1000) % 100000)
            try:
                handle = device.subscribeCamera(name, cam_id, rezolutie, 11, 15)
            except Exception:
                handle = device.subscribe(name, rezolutie, 11, 15)
            _video_sub = {"handle": handle, "cam": cam_id, "res": rezolutie}
        return device.getImageRemote(_video_sub["handle"])

def _encode_jpeg(width, height, raw, calitate=55):
    global _PIL_OK
    if _PIL_OK is False:
        return None
    try:
        from PIL import Image
        import io
        _PIL_OK = True
        image = Image.frombytes("RGB", (width, height), bytes(raw))
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG",
                   quality=max(20, min(95, int(calitate))), optimize=False)
        return buffer.getvalue()
    except Exception:
        _PIL_OK = False
        return None

def _resurse_sistem():
    """Procesor, memorie, Wi-Fi si timpul de functionare, citite din /proc.

    Doar biblioteca standard. Orice valoare care nu se poate citi ramane None,
    iar dashboard-ul afiseaza o liniuta in locul ei.
    """
    out = {"cpu": None, "ram": None, "wifi": None, "uptime": None, "procese": None}
    try:
        with open("/proc/loadavg") as f:
            parti = f.read().split()
        nuclee = os.cpu_count() or 1
        out["cpu"] = round(min(100.0, float(parti[0]) / nuclee * 100.0), 1)
        out["procese"] = int(parti[3].split("/")[1])
    except Exception:
        pass
    try:
        info = {}
        with open("/proc/meminfo") as f:
            for linie in f:
                k, v = linie.split(":", 1)
                info[k] = int(v.split()[0])
        total, liber = info["MemTotal"], info.get("MemAvailable", info.get("MemFree", 0))
        out["ram"] = round((total - liber) * 100.0 / total, 1)
    except Exception:
        pass
    try:
        with open("/proc/net/wireless") as f:
            linii = f.read().strip().split("\n")[2:]
        if linii:
            calitate = float(linii[0].split()[2].rstrip("."))
            out["wifi"] = round(min(100.0, calitate * 100.0 / 70.0), 0)
    except Exception:
        pass
    try:
        with open("/proc/uptime") as f:
            out["uptime"] = int(float(f.read().split()[0]))
    except Exception:
        pass
    return out


class RequestHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        global chat_active, current_state, SILENCE_THRESHOLD, LAST_CLIENT_IP, current_language
        global autism_mode_active, autism_phase, autism_question_index, autism_answers, autism_paused
        global recording_enabled, conversation_chunks
        global sesiune_inreg, inreg_ceruta
        LAST_CLIENT_IP = self.client_address[0]

        if self.path == "/start":
            chat_active = True
            chat_history.clear()
            last_log.clear()
            conversation_chunks = []
            recording_enabled = True
            # Ridicarea robotului dureaza cateva secunde. O facem pe alt fir, ca
            # dashboard-ul sa primeasca raspuns imediat si sa nu creada ca a esuat.
            _in_background(lambda: (init_naoqi(), start_chat_mode()))
            log_msg("HTTP", "Chat normal pornit.", "INFO")
            self._ok("OK")

        elif self.path == "/stop":
            chat_active = False
            autism_mode_active = False
            current_state = "IDLE"
            notify_led_state("idle")
            _in_background(stop_chat_mode)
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
                "autism_paused": autism_paused,
                "suport_inregistrare": screening_media is not None,
                "inregistrare": sesiune_inreg.info() if sesiune_inreg is not None else None,
                "privire": privire.info() if privire is not None else None,
                "suport_calibrare": True,
                "calibrare": dict(calibrare_robot, ramas=max(0.0, round(calibrare_robot["sfarsit_pas"] - time.time(), 1))),
            })
            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))

        elif self.path == "/autism/start" or self.path.startswith("/autism/start?"):
            from urllib.parse import urlparse, parse_qs
            sid = parse_qs(urlparse(self.path).query).get("sesiune", [""])[0]
            if sid and not autism_mode_active:
                inreg_ceruta = sid if all(c.isdigit() or c == "_" for c in sid) else None
            if not autism_mode_active:
                autism_mode_active = True
                autism_phase = "intro"
                autism_paused = False
                autism_question_index = 0
                autism_answers = []
                chat_active = True
                chat_history.clear()
                last_log.clear()

                current_language = "RO"

                def porneste_evaluarea():
                    init_naoqi()
                    start_autism_mode()
                    autism_loop()

                _in_background(porneste_evaluarea)
            self._ok("OK")

        elif self.path == "/autism/stop":
            if sesiune_inreg is not None and sesiune_inreg.stare in ("pregatire", "inregistreaza", "eroare"):
                sesiune_inreg.sterge()            # screening neterminat: nu se pastreaza
                sesiune_inreg = None
            _opreste_privirea()
            autism_mode_active = False
            autism_phase = "idle"
            chat_active = False
            notify_led_state("idle")
            _in_background(stop_chat_mode)
            os.system("killall -9 arecord >/dev/null 2>&1")
            os.system("killall -9 aplay >/dev/null 2>&1")
            self._ok("OK")

        elif self.path == "/calibrare/stop":
            if calibrare_robot["activ"]:
                calibrare_robot.update(activ=False)
            os.system("killall -9 aplay >/dev/null 2>&1")
            self._ok("OK")

        elif self.path == "/autism/pause":
            if not autism_paused:
                try: autism_log.point("pause")
                except Exception: pass
            autism_paused = True
            os.system("killall -9 arecord >/dev/null 2>&1")
            notify_led_state("idle")
            self._ok("OK")

        elif self.path == "/autism/resume":
            if autism_paused:
                try: autism_log.point("resume")
                except Exception: pass
            autism_paused = False
            self._ok("OK")

        elif self.path.startswith("/sesiune/"):
            # /sesiune/<id>/<video.avi|audio.wav|events.json>  sau  /sesiune/<id>/sterge
            parti = self.path.split("?")[0].strip("/").split("/")
            if len(parti) == 3 and screening_media is not None and parti[2] == "sterge":
                screening_media.sterge_sesiunea(parti[1])
                if sesiune_inreg is not None and sesiune_inreg.sid == parti[1]:
                    sesiune_inreg = None
                self._ok("OK")
            elif len(parti) == 3 and screening_media is not None and screening_media.cale_fisier(parti[1], parti[2]):
                cale = screening_media.cale_fisier(parti[1], parti[2])
                self.send_response(200)
                self.send_header("Content-type", "application/octet-stream")
                self.send_header("Content-Length", str(os.path.getsize(cale)))
                self.end_headers()
                with open(cale, "rb") as f:
                    while True:
                        bucata = f.read(256 * 1024)
                        if not bucata:
                            break
                        self.wfile.write(bucata)
            else:
                self.send_response(404)
                self.end_headers()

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

        elif self.path == "/sistem":
            body = json.dumps(_resurse_sistem()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        elif self.path == "/naoqi/ping":
            body = json.dumps({
                "naoqi": _ensure_session() is not None,
                "server": True,
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        elif self.path.startswith("/camera.jpg"):
            try:
                from urllib.parse import urlparse, parse_qs
                interogare = parse_qs(urlparse(self.path).query)

                def _numar(nume, implicit, minim, maxim):
                    """Parametrii din adresa sunt sugestii; o valoare aiurea nu strica nimic."""
                    try:
                        return max(minim, min(maxim, int(interogare.get(nume, [implicit])[0])))
                    except (TypeError, ValueError):
                        return implicit

                cam_id = _numar("cam", 0, 0, 1)
                rezolutie = _numar("res", 1, 0, 3)
                calitate = _numar("q", 55, 20, 95)

                image = _video_frame(cam_id, rezolutie)
                if not image:
                    self.send_response(503)
                    self.end_headers()
                    return
                width, height, raw = image[0], image[1], image[6]
                jpeg = _encode_jpeg(width, height, raw, calitate)
                if jpeg is not None:
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(jpeg)))
                    self.end_headers()
                    self.wfile.write(jpeg)
                else:
                    payload = bytes(raw)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("X-Width", str(width))
                    self.send_header("X-Height", str(height))
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
            except Exception:
                self.send_response(500)
                self.end_headers()

        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        if self.path == "/calibrare/start":
            try:
                length = int(self.headers.get("Content-Length", 0))
                cerere = json.loads(self.rfile.read(length).decode("utf-8"))
                sid = str(cerere.get("sesiune") or "")
                pasi = cerere.get("pasi") or []
                if not sid or not all(c.isdigit() or c == "_" for c in sid) or not pasi:
                    raise ValueError("cerere invalida")
                if autism_mode_active or calibrare_robot["activ"]:
                    raise ValueError("robotul ruleaza deja o evaluare sau o calibrare")
                calibrare_robot.update(activ=True, faza="pornire", pas=-1, total=len(pasi), sid=sid,
                                       generatie=calibrare_robot["generatie"] + 1, mesaj=None, sfarsit_pas=0.0)
                _in_background(lambda: ruleaza_calibrarea(sid, pasi))
                body = json.dumps({"status": "ok"})
            except Exception as e:
                body = json.dumps({"status": "error", "msg": str(e)})
            data = body.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if self.path != "/naoqi":
            self.send_response(404)
            self.end_headers()
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            module = payload["module"]
            method = payload["method"]
            args = payload.get("args", [])
            if payload.get("background"):
                naoqi_call_background(module, method, args)
                body = json.dumps({"result": None})
            else:
                body = json.dumps({"result": _jsonable(naoqi_call(module, method, args))})
        except Exception as e:
            body = json.dumps({"error": str(e)})
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _ok(self, msg="OK"):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(msg.encode("utf-8"))

class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    allow_reuse_address = True
    daemon_threads = True

def slow_startup():
    """Initializarea lenta: clientii Google si ridicarea robotului in picioare.

    Ruleaza pe un fir separat, DUPA ce portul 8085 a fost deja legat. Altfel
    motion.wakeUp() blocheaza cateva secunde si dashboard-ul crede ca serverul
    e mort, desi doar se ridica robotul.
    """
    try:
        ensure_debug_dir()
        get_stt_client()
        get_tts_client()
    except Exception as e:
        log_msg("SYSTEM", "Init clienti Google esuat: " + str(e), "WARN")
    try:
        init_naoqi()
        if qi_session:
            hard_silence_native(qi_session)
            log_msg("SYSTEM", "Robot initializat: disabled + in picioare + respira", "INFO")
    except Exception as e:
        log_msg("SYSTEM", "Init postura esuat: " + str(e), "WARN")
    log_msg("SYSTEM", "Initializare completa.", "INFO")


if __name__ == "__main__":
    # Legam portul PRIMUL, ca dashboard-ul sa poata raspunde imediat.
    server = ThreadedHTTPServer(("0.0.0.0", 8085), RequestHandler)
    log_msg("SYSTEM", "NAO Chat Server avansat (v2) asculta pe portul 8085", "INFO")

    t_init = Thread(target=slow_startup)
    t_init.daemon = True
    t_init.start()

    t_chat = Thread(target=chat_loop)
    t_chat.daemon = True
    t_chat.start()

    server.serve_forever()
