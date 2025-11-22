# -*- coding: utf-8 -*-
# CONTROL NAO ROBOT CU TASTE (TOGGLE MODE)
# Compatibil: NAOqi 2.1 – 2.8
# Ruleaza cu Python 2.7 (64-bit) + SDK NAOqi
# Recomandat sa rulezi din Command Prompt, nu direct din PyCharm

import threading
import time
import msvcrt
import os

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

# --- Variabile Globale ---
motion = None
is_running = True
x_vel, y_vel, r_vel = 0.0, 0.0, 0.0


# -------------------------------------------------------
# FUNCTII ROBOT
# -------------------------------------------------------

def connect_to_nao(ip):
    global motion
    try:
        motion = ALProxy("ALMotion", ip, NAO_PORT)
        motion.wakeUp()
        motion.setStiffnesses("Body", 1.0)
        motion.moveInit()

        # Configurare miscare compatibila
        try:
            motion.setWalkArmsEnabled(True, True)
        except:
            pass

        # Setari de miscare vizibila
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

        # Dezactivare protectii pentru test
        try:
            motion.setExternalCollisionProtectionEnabled("All", False)
        except:
            pass
        try:
            motion.setMotionConfig([["ENABLE_FOOT_CONTACT_PROTECTION", False]])
        except:
            pass

        print "[INFO] Protectii dezactivate temporar."
        print "[INFO] Robot pregatit pentru deplasare."

        return True, "Conectat!"
    except Exception as e:
        return False, str(e)


def robot_movement_loop():
    """Trimite continuu ultima comanda de viteza setata."""
    global is_running, x_vel, y_vel, r_vel
    while is_running:
        if motion:
            try:
                # miscare continua
                motion.moveToward(x_vel, y_vel, r_vel)
            except Exception as e:
                print "[Eroare miscare]:", e
        time.sleep(0.1)


# -------------------------------------------------------
# CONTROL PRIN TASTATURA
# -------------------------------------------------------

def main():
    global is_running, x_vel, y_vel, r_vel
    if not NAOQI_AVAILABLE:
        print "[Eroare] SDK NAOqi nu este instalat. Iesire..."
        return

    os.system('cls')
    print "--- NAO TOGGLE CONTROLLER ---"
    ip = raw_input("IP Robot: ").strip()
    if not ip:
        return

    print "Conectare la robot..."
    success, msg = connect_to_nao(ip)
    if not success:
        print "[Eroare conectare]: " + msg
        return

    # Porneste threadul de miscare continua
    threading.Thread(target=robot_movement_loop).start()

    print "\n--- CONECTAT! ---"
    print "[ W ] -> Mergi INAINTE (continuu)"
    print "[ S ] -> Mergi INAPOI (continuu)"
    print "[A/D] -> Rotire ST/DR (continuu)"
    print "[SPACE] -> STOP (Opreste miscarea)"
    print "[ X ] -> IESI din program\n"

    # Diagnostic
    try:
        col_prot = motion.getExternalCollisionProtectionEnabled("All")
        print "[INFO] Collision protection activ:", col_prot
    except:
        pass

    # Bucla de control prin taste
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
        elif key == ' ':  # SPACE pentru STOP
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


if __name__ == '__main__':
    main()
