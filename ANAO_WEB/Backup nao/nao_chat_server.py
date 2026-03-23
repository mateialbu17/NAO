# -*- coding: utf-8 -*-
# Fiser: nao_chat_server.py (AUDIO ONLY - STATUS REPORTER)
import os
import time
import json
import requests
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

# --- CONFIGURARI ---
GOOGLE_CREDENTIALS_PATH = "/home/nao/JSON_BUN.json"
GEMINI_API_KEY = "AIzaSyChNgQa1TnOUWnIMghjoxxCEtmpr3AvGas"

ROBOT_PERSONA = """
Instructiuni stricte:
Esti NAO, un robot umanoid mic, simpatic si inteligent.
Te afli intr-un laborator universitar.
NU spune niciodata ca esti un model lingvistic AI sau ca esti creat de Google.
Ai emotii simulate, esti politicos si uneori glumet.
Raspunde scurt, concis (maxim 2 fraze), natural si DOAR in limba romana.
Intrebarea utilizatorului este:
"""

os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = GOOGLE_CREDENTIALS_PATH

# STARI POSIBILE: IDLE, LISTENING, PROCESSING, SPEAKING
current_state = "IDLE"
chat_active = False
last_log = {}

def record_audio_google(duration=4):
    global current_state
    current_state = "LISTENING"
    print(f"--- [REC] Inregistrez... ---")
    # Curatam preventiv doar inainte de rec
    os.system("killall -9 arecord >/dev/null 2>&1")
    os.system("killall -9 audiod >/dev/null 2>&1")
    
    cmd = f"arecord -D default -d {duration} -f S16_LE -r 16000 --buffer-size=100000 /home/nao/input.wav"
    os.system(cmd)

def stt_and_ai():
    global current_state
    current_state = "PROCESSING"
    
    # 1. STT
    user_text = None
    try:
        from google.cloud import speech
        client = speech.SpeechClient()
        with open("/home/nao/input.wav", "rb") as f: content = f.read()
        if len(content) > 1000:
            audio = speech.RecognitionAudio(content=content)
            cfg = speech.RecognitionConfig(encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16, sample_rate_hertz=16000, language_code="ro-RO")
            resp = client.recognize(config=cfg, audio=audio)
            if resp.results: user_text = resp.results[0].alternatives[0].transcript
    except Exception as e: print(f"STT Err: {e}")

    if not user_text: return None, None

    # 2. GEMINI
    full_prompt = ROBOT_PERSONA + " " + user_text
    payload = {"contents": [{"parts": [{"text": full_prompt}]}]}
    reply = "Nu am inteles."
    
    models = ["gemini-2.0-flash", "gemini-2.5-flash", "gemini-1.5-flash"]
    for m in models:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={GEMINI_API_KEY}"
            r = requests.post(url, json=payload, headers={'Content-Type': 'application/json'}, timeout=8)
            if r.status_code == 200:
                reply = r.json()['candidates'][0]['content']['parts'][0]['text'].replace('*', '')
                break
        except: pass
    
    return user_text, reply

def tts_google_play(text):
    global current_state
    current_state = "SPEAKING"
    try:
        from google.cloud import texttospeech
        client = texttospeech.TextToSpeechClient()
        s_input = texttospeech.SynthesisInput(text=text)
        voice = texttospeech.VoiceSelectionParams(language_code="ro-RO", ssml_gender=texttospeech.SsmlVoiceGender.NEUTRAL)
        ac = texttospeech.AudioConfig(audio_encoding=texttospeech.AudioEncoding.LINEAR16)
        resp = client.synthesize_speech(input=s_input, voice=voice, audio_config=ac)
        with open("/home/nao/reply.wav", "wb") as out: out.write(resp.audio_content)
        
        print(f"[AUDIO] Redau raspunsul...")
        os.system("aplay -D default /home/nao/reply.wav")
        return True
    except Exception as e: 
        print(f"TTS Err: {e}")
        return False

def chat_loop():
    global chat_active, last_log, current_state
    while True:
        if chat_active:
            # 1. INREGISTRARE
            record_audio_google()
            
            # 2. PROCESARE
            u_text, reply = stt_and_ai()
            
            if u_text:
                print(f"User: {u_text}")
                print(f"NAO: {reply}")
                last_log = {"sender": "NAO", "msg": reply, "id": time.time()}
                
                # 3. VORBIRE
                tts_google_play(reply)
            else:
                print("Liniste...")
                current_state = "IDLE" # Revenim la IDLE daca n-am auzit nimic
                
        else:
            current_state = "IDLE"
            time.sleep(1)

class RequestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        global chat_active, current_state
        
        if self.path == '/start':
            chat_active = True
            # Omoram procesele audio imediat la start
            os.system("qicli call ALAutonomousLife.setState disabled >/dev/null 2>&1")
            os.system("qicli call ALBasicAwareness.stopAwareness >/dev/null 2>&1")
            self.send_response(200); self.end_headers(); self.wfile.write(b"OK")
            
        elif self.path == '/stop':
            chat_active = False
            current_state = "IDLE"
            # La stop, repornim viata (optional, dar mai bine o face PC-ul)
            os.system("qicli call ALAutonomousLife.setState interactive >/dev/null 2>&1")
            self.send_response(200); self.end_headers(); self.wfile.write(b"OK")
            
        elif self.path == '/status':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            # Trimitem STAREA CURENTA catre PC ca sa stie ce culoare sa puna la ochi
            resp = {"active": chat_active, "state": current_state, "log": last_log}
            self.wfile.write(json.dumps(resp).encode())

class ThreadedHTTPServer(HTTPServer):
    allow_reuse_address = True

if __name__ == "__main__":
    t_chat = Thread(target=chat_loop)
    t_chat.daemon = True
    t_chat.start()
    
    print("NAO Audio Server running on 8085...")
    server = ThreadedHTTPServer(('0.0.0.0', 8085), RequestHandler)
    server.serve_forever()