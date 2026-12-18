import time
import threading
import numpy as np
import sounddevice as sd

from modules.module1.kitt import KITT
from modules.module2.recording import load_reference_signal
from modules.module3.localization import LocalizationCh2ParabolicFastGridNoCutVectorRefine
from modules.module4.dynamics import KITT_Dynamics
from modules.manager.manager import (
    BEACON_BIT_FREQUENCY,
    BEACON_CARRIER_FREQUENCY,
    BEACON_CODE,
    BEACON_REPETITION_COUNT,
)

# 1. Instellingen (check com_port en mydevice voor deze PC)
T_drive = 1.5           # Hoe lang KITT rijdt (bijv. 1.5 s van de TA)
total_duration = 5.0    # Totale meettijd incl. uitrollen (s)
chunk_duration = 1.0    # Elke 1.0 s audio-locatie bepalen

com_port = 'COM4'       # <-- COM-poort van KITT (pas aan indien nodig)
mydevice = 1            # <-- Index van Scarlett 18i20 (check sounddevice.query_devices())

Fs, refsignal = load_reference_signal(BEACON_BIT_FREQUENCY, BEACON_REPETITION_COUNT)
reprate = BEACON_BIT_FREQUENCY / BEACON_REPETITION_COUNT
N_samples = int(chunk_duration * Fs)

# Snelle Localization-klasse met 0.5 cm verfijning (hoogte 27 cm)
localization = LocalizationCh2ParabolicFastGridNoCutVectorRefine(
    refsignal, Fs, BEACON_BIT_FREQUENCY, BEACON_REPETITION_COUNT, reprate, source_height=27
)

# Gekalibreerd Module 4 model
car = KITT_Dynamics(
    mass=5.6,
    wheelbase=0.335,
    friction_coefficient=4.7,
    motor_force=9.0,
    rolling_friction=1.7,
    t_delay_start=0.50,
    t_delay_stop=0.40
)

# 2. Verbind met KITT en zet het baken aan
kitt = KITT(
    com_port,
    BEACON_CARRIER_FREQUENCY,
    BEACON_BIT_FREQUENCY,
    BEACON_REPETITION_COUNT,
    BEACON_CODE
)
kitt.configure_beacon()
time.sleep(0.05)
kitt.start_beacon()
time.sleep(0.2)

serial_lock = threading.Lock()
drive_state = {"stopped": False, "actual_T_drive": T_drive}
start_time = None


def stop_car():
    """Wordt exact na T_drive seconden aangeroepen door de timer."""
    with serial_lock:
        if not drive_state["stopped"]:
            kitt.stop()
            drive_state["actual_T_drive"] = time.time() - start_time
            drive_state["stopped"] = True
            print(f"[t = {drive_state['actual_T_drive']:.2f} s] M150 gestuurd (uitrollen)")


stop_timer = threading.Timer(T_drive, stop_car)
locations = []

try:
    # Stap A: Eerst 1.0 s stilstaand de echte startpositie meten
    print("Startpositie bepalen (KITT staat nog stil)...")
    start_rec = sd.rec(N_samples, samplerate=Fs, channels=5, device=mydevice, blocking=True)
    x_start, y_start = localization.locate(start_rec)
    locations.append((0.0, x_start, y_start, 0.0))
    print(f"[t = 0.00 s] Startpositie audio: ({x_start:.1f}, {y_start:.1f}) cm")

    # Stap B: Start rijden én de exacte stop-timer
    print("Start met rijden en lokaliseren...")
    with serial_lock:
        start_time = time.time()
        kitt.set_speed(165)
    stop_timer.start()

    rec_start_time = 0.0
    recording = sd.rec(N_samples, samplerate=Fs, channels=5, device=mydevice, blocking=False)

    while True:
        elapsed = time.time() - start_time

        # Zodra 1.0 s audio klaar is -> locatie bepalen en volgende opname starten
        if not sd.get_stream().active:
            sd.wait()
            x_audio, y_audio = localization.locate(recording)
            t_loc = rec_start_time + chunk_duration

            # Update Module 4 model in stapjes van 0.01 s tot t_loc
            while car.time < t_loc:
                car.update(car.time < drive_state["actual_T_drive"], turn_radius=0, dt=0.01)

            x_model_cm = car.position[0] * 100.0
            locations.append((t_loc, x_audio, y_audio, x_model_cm))
            print(f"[t = {t_loc:.2f} s] Audio: ({x_audio:.1f}, {y_audio:.1f}) cm | "
                  f"Model afstand: {x_model_cm:.1f} cm")

            if elapsed < total_duration:
                rec_start_time = time.time() - start_time
                recording = sd.rec(N_samples, samplerate=Fs, channels=5, device=mydevice, blocking=False)
            else:
                break

        time.sleep(0.01)

    # Zorg dat het model altijd helemaal tot total_duration (stilstand) doorgerekend is
    while car.time < total_duration:
        car.update(car.time < drive_state["actual_T_drive"], turn_radius=0, dt=0.01)

finally:
    stop_timer.cancel()
    with serial_lock:
        kitt.stop()
        kitt.stop_beacon()
        kitt.close()

# 3. Eindresultaat printen 
if len(locations) >= 2:
    x_start, y_start = locations[0][1], locations[0][2]
    x_end, y_end = locations[-1][1], locations[-1][2]
    audio_distance = np.sqrt((x_end - x_start)**2 + (y_end - y_start)**2)
    model_distance = car.position[0] * 100.0

    print("\n=== Resultaat Midterm Test ===")
    print(f"Startpositie (audio):    ({x_start:.1f}, {y_start:.1f}) cm")
    print(f"Eindpositie (audio):     ({x_end:.1f}, {y_end:.1f}) cm")
    print(f"Afstand volgens audio:   {audio_distance:.1f} cm")
    print(f"Afstand volgens model:   {model_distance:.1f} cm")
    print(f"Verschil:                {abs(audio_distance - model_distance):.1f} cm")
else:
    print("\nGeen afstandsresultaat: er zijn minder dan twee geldige audio-lokalisaties.")