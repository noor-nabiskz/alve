"""
======================================================
 EMO ROBOT — FULLY FIXED INTEGRATED VERSION (NO MQTT)
 INMP441/Microphone + Whisper/SR + Groq + Vision
 Anti-Loop & Anti-Self-Hearing Version
======================================================
"""

import serial
import threading
import cv2
import speech_recognition as sr
import time
import webbrowser
from datetime import datetime
from ultralytics import YOLO
from groq import Groq
import queue
import numpy as np
from gtts import gTTS
import pygame
import os
import tempfile

# ================= CONFIG & CONNECTION =================
SERIAL_PORT = "COM8"
BAUD_RATE = 115200 

try:
    esp = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=1)
    time.sleep(2)
    esp.reset_input_buffer()
    print(" ESP32 Connected Successfully!")
except Exception as e:
    esp = None
    print(f" Error Connecting to ESP32: {e}")

esp_lock = threading.Lock()

# ================= GLOBALS & QUEUES =================
voice_queue = queue.Queue()
tts_queue   = queue.Queue()
awake       = False
is_speaking = False
robot_is_speaking_block = False  # متغير لمنع الروبوت من سماع نفسه

# ================= TEXT TO SPEECH (TTS) =================
def speak(text):
    print(" Alvi SAYS:", text)
    tts_queue.put(text)

def tts_worker():
    global is_speaking, robot_is_speaking_block
    try:
        pygame.mixer.quit() 
        pygame.mixer.init()
    except:
        pygame.mixer.init()

    while True:
        text = tts_queue.get()
        try:
            is_speaking = True
            robot_is_speaking_block = True  # تفعيل الحماية: الروبوت يتكلم الآن، المايك معزول
            
            if esp:
                with esp_lock:
                    esp.write(b"RESUME\n")
            
            tts = gTTS(text=text, lang='en', slow=False)
            
            with tempfile.NamedTemporaryFile(delete=False, suffix='.mp3') as tmp:
                tmp_path = tmp.name
            
            tts.save(tmp_path)
            pygame.mixer.music.load(tmp_path)
            pygame.mixer.music.play()

            while pygame.mixer.music.get_busy():
                time.sleep(0.05)

            pygame.mixer.music.unload()
            try:
                os.unlink(tmp_path)
            except:
                pass

        except Exception as e:
            print(f" TTS Error: {e}")
        finally:
            is_speaking = False
            # انتظار بسيط بعد انتهاء الصوت ليتلاشى الصدى تماماً في الغرفة قبل فتح المايك
            time.sleep(0.3)
            robot_is_speaking_block = False  # إلغاء الحماية: يمكن للمايك الاستماع الآن
            
            if esp:
                with esp_lock:
                    esp.write(b"INTERRUPT\n")

# ================= AI LOGIC & SEARCH =================
GROQ_API_KEY = "api groq"
client_groq = Groq(api_key=GROQ_API_KEY)

def search_google(query): 
    clean_query = query.replace("search", "").strip()
    url = f"https://www.google.com/search?q={clean_query}" 
    webbrowser.open(url) 
    return "Here is what I found on Google" 

def handle_logic(cmd):
    if "search" in cmd: 
        return search_google(cmd) 
    if "time" in cmd:
        return f"The current time is {datetime.now().strftime('%H:%M')}"
    if "youtube" in cmd:
        webbrowser.open("https://youtube.com")
        return "Opening YouTube for you"

    if "what do you see" in cmd:
        if detected_objects:
            return "I can see " + ", ".join(detected_objects)
        else:
            return "I do not see anything clearly."    

    
    try:
        chat = client_groq.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[
                {"role": "system", "content": "You are Alvi, a smart home assistant. Always reply in English only. Keep answers short and clear, max 2 sentences."},
                {"role": "user", "content": cmd}
            ]
        )
        return chat.choices[0].message.content.strip()
    except Exception as e:
        print(f"Groq Error: {e}")
        return "Sorry, I had an error with my brain. Please try again."

# ================= VOICE WORKER =================
def voice_worker():
    global awake, is_speaking, robot_is_speaking_block
    rec = sr.Recognizer()
    
    rec.energy_threshold = 400         
    rec.dynamic_energy_threshold = False 
    
    with sr.Microphone() as source:
        print(" Microphone Ambient Adjusting...")
        rec.adjust_for_ambient_noise(source, duration=1)
        print(" Microphone Ready and Waiting for Wake Word from ESP32...")
        
        while True:
            # 1. إذا كان الروبوت نائماً، لا تستمع
            # 2. إضافة حاسمة: إذا كان الروبوت يتحدث حالياً، تخطى الاستماع فوراً لمنع التكرار الصوتي
            if not awake or robot_is_speaking_block:
                time.sleep(0.1)
                continue
                
            try:
                print(" Listening to your question...")
                audio = rec.listen(source, timeout=4, phrase_time_limit=4)
                
                # تأكيد مزدوج للحماية أثناء فترة الاستماع اللحظية
                if not awake or robot_is_speaking_block:
                    continue
                    
                cmd = rec.recognize_google(audio, language="en-US")
                cmd_clean = cmd.strip().lower()

                if len(cmd_clean) < 3:
                    continue

                print(" YOU HEARD:", cmd)

                # المقاطعة الفورية (تُفعل فقط إذا قاطعه المستخدم عمداً بكلام قوي)
                if is_speaking:
                    pygame.mixer.music.stop()
                    with tts_queue.mutex:
                        tts_queue.queue.clear()
                    is_speaking = False
                    robot_is_speaking_block = False
                    if esp:
                        with esp_lock:
                            esp.write(b"INTERRUPT\n")
                    print(" Interrupted instantly by user input!")

                voice_queue.put(cmd)
            except sr.WaitTimeoutError:
                continue
            except sr.UnknownValueError:
                continue
            except Exception as e:
                continue

# ================= PROCESS COMMANDS =================
def process_commands():
    global awake
    while True:
        if not voice_queue.empty():
            cmd = voice_queue.get().lower().strip()
            print(" Processing Command:", cmd)

            goodbye_words = ["goodbye", "bye", "good night", "sleep", "see you"]
            if any(w in cmd for w in goodbye_words):
                pygame.mixer.music.stop()
                with tts_queue.mutex:
                    tts_queue.queue.clear()
                awake = False
                if esp:
                    with esp_lock:
                        esp.write(b"SLEEP\n")
                threading.Thread(target=speak, args=("Goodbye! See you soon.",), daemon=True).start()
                continue

            cmd = cmd.replace("شعل", "turn on").replace("طفي", "turn off").replace("ضو", "light")

            if "turn on" in cmd and "light" in cmd:
                if esp:
                    with esp_lock:
                        esp.write(b"ON\n")
                threading.Thread(target=speak, args=("Light is ON",), daemon=True).start()
                continue

            if "turn off" in cmd and "light" in cmd:
                if esp:
                    with esp_lock:
                        esp.write(b"OFF\n")
                threading.Thread(target=speak, args=("Light is OFF",), daemon=True).start()
                continue

            res = handle_logic(cmd)
            threading.Thread(target=speak, args=(res,), daemon=True).start()

        time.sleep(0.05)

# ================= ESP SERIAL LOOP =================
def esp_loop():
    global awake
    while True:
        if esp and esp.in_waiting:
            try:
                msg = esp.readline().decode().strip()
                print(f" ESP Says: {msg}")
                
                if msg == "WAKE":
                    print(" [WAKE WORD DETECTED] waking up alvi...")
                    awake = True 
                    threading.Thread(target=speak, args=("Yes, I am here",), daemon=True).start()
                    
            except Exception as e:
                pass
        time.sleep(0.01)

# ================= VISION (YOLO) =================
detected_objects = []

# ================= VISION (YOLO OBJECT DETECTION) =================
def vision():
    global detected_objects

    try:
        yolo = YOLO("yolov8n.pt")
        cap = cv2.VideoCapture(0)

        while True:
            ret, frame = cap.read()
            if not ret:
                break

            frame = cv2.flip(frame, 1)

            results = yolo(frame, verbose=False)

            current_objects = []

            for result in results:
                boxes = result.boxes

                for box in boxes:
                    class_id = int(box.cls[0])
                    label = yolo.names[class_id]

                    current_objects.append(label)

                    # Rectangle
                    x1, y1, x2, y2 = map(int, box.xyxy[0])

                    cv2.rectangle(
                        frame,
                        (x1, y1),
                        (x2, y2),
                        (0, 255, 0),
                        2
                    )

                    cv2.putText(
                        frame,
                        label,
                        (x1, y1 - 10),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.6,
                        (0, 255, 0),
                        2
                    )

            detected_objects = list(set(current_objects))

            cv2.imshow("Alvi Vision", frame)

            if cv2.waitKey(1) & 0xFF == 27:
                break

        cap.release()
        cv2.destroyAllWindows()

    except Exception as e:
        print(e)
# ================= STARTUP THREADS =================
if __name__ == "__main__":
    print(" Starting Alvi Core System...")

    threading.Thread(target=esp_loop,         daemon=True).start()
    threading.Thread(target=voice_worker,      daemon=True).start()
    threading.Thread(target=process_commands, daemon=True).start()
    threading.Thread(target=vision,           daemon=True).start()
    threading.Thread(target=tts_worker,        daemon=True).start()

    print(" System Ready & Running. Waiting for Wake Word from ESP32...")
    while True:
        time.sleep(1)