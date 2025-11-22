# -*- coding: utf-8 -*-
# CONTROL NAO SEMI-GUI (IP + Status) + Tastatura pentru miscare
# Compatibil Python 2.7 + NAOqi

import threading
import time
import msvcrt
import os
import Tkinter as tk
import tkMessageBox

try:
    from naoqi import ALProxy
    NAOQI_AVAILABLE = True
except Exception as e:
    NAOQI_AVAILABLE = False
    print "[EROARE CRITICA] Biblioteca 'naoqi' lipsa:", e

# --- Constante ---
NAO_PORT = 9559
MOVE_SPEED = 0.8
TURN_SPEED = 0.8

# --- Variabile globale ---
motion = None
is_running = True
x_vel, y_vel, r_vel = 0.0, 0.0, 0.0
status_text = "Deconectat"

# -------------------------------
# FUNCTII ROBOT
# -------------------------------
def connect_to_nao(ip, status_label):
    global motion, status_text
    try:
        motion = ALProxy("ALMotion", ip, NAO_PORT)
        motion.wakeUp()
        motion.setStiffnesses("Body", 1.0)
        motion.moveInit()

        # Configurare miscarea compatibila
        try:
            motion.setWalkArmsEnabled(True, True)
        except:
            pass
        try:
            motion.moveToward(0.0, 0.0, 0.0, [
                ["Frequency", 1.0],
                ["MaxStepX", 0.08],
                ["MaxStepY", 0.14],
                ["MaxStepTheta", 0.4],
                ["StepHeight", 0.025],
            ])
        except:
            pass
        try:
            motion.setExternalCollisionProtectionEnabled("All", False)
        except:
            pass
        try:
            motion.setMotionConfig([["ENABLE_FOOT_CONTACT_PROTECTION", False]])
        except:
            pass

        status_text = "Conectat"
        status_label.config(text=status_text)
        print "[INFO] Robot pregatit pentru deplasare"
    except Exception as e:
        status_text = "Eroare conectare"
        status_label.config(text=status_text)
        tkMessageBox.showerror("Eroare conectare", str(e))
        print "[Eroare]:", e

def robot_movement_loop():
    """Trimite continuu ultima comanda de viteza catre robot."""
    global is_running, x_vel, y_vel, r_vel
    while is_running:
        if motion:
            try:
                motion.moveToward(x_vel, y_vel, r_vel)
            except:
                pass
        time.sleep(0.1)

# -------------------------------
# FUNCTII TASTATURA
# -------------------------------
def keyboard_control():
    global x_vel, y_vel, r_vel, is_running
    print "--- CONTROL NAO PRIN TASTATURA ---"
    print "[W] INAINTE  [S] INAPOI  [A/D] ROTIRE  [SPACE] STOP  [X] IESIRE"
    while is_running:
        key = msvcrt.getch().lower()
        if key == 'w':
            x_vel, y_vel, r_vel = MOVE_SPEED, 0, 0
            print "\rComanda: INAINTE   ",
        elif key == 's':
            x_vel, y_vel, r_vel = -MOVE_SPEED, 0, 0
            print "\rComanda: INAPOI    ",
        elif key == 'a':
            x_vel, y_vel, r_vel = 0, 0, TURN_SPEED
            print "\rComanda: ROTIRE ST ",
        elif key == 'd':
            x_vel, y_vel, r_vel = 0, 0, -TURN_SPEED
            print "\rComanda: ROTIRE DR ",
        elif key == ' ':
            x_vel, y_vel, r_vel = 0.0, 0.0, 0.0
            try:
                motion.stopMove()
            except:
                pass
            print "\rComanda: ---STOP---",
        elif key == 'x':
            print "\nOprire..."
            is_running = False
            if motion:
                try:
                    motion.stopMove()
                    motion.rest()
                except:
                    pass
            os._exit(0)

# -------------------------------
# FUNCTIE GUI
# -------------------------------
def start_gui():
    global status_text

    root = tk.Tk()
    root.title("NAO Robot Status")

    tk.Label(root, text="Introdu IP Robot:").grid(row=0, column=0, padx=5, pady=5)
    ip_entry = tk.Entry(root)
    ip_entry.grid(row=0, column=1, padx=5, pady=5)

    status_label = tk.Label(root, text=status_text, fg="blue")
    status_label.grid(row=1, column=0, columnspan=2, padx=5, pady=5)

    def on_connect():
        ip = ip_entry.get().strip()
        if not ip:
            tkMessageBox.showerror("Eroare", "Trebuie sa introduci IP-ul robotului!")
            return
        threading.Thread(target=connect_to_nao, args=(ip, status_label)).start()
        threading.Thread(target=robot_movement_loop).start()
        threading.Thread(target=keyboard_control).start()

    connect_button = tk.Button(root, text="Conectare", command=on_connect)
    connect_button.grid(row=0, column=2, padx=5, pady=5)

    root.mainloop()

# -------------------------------
# START PROGRAM
# -------------------------------
if __name__ == '__main__':
    if not NAOQI_AVAILABLE:
        print "[Eroare] SDK NAOqi nu este instalat."
    else:
        start_gui()
