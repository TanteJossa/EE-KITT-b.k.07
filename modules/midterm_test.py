import time
import numpy as np

from modules.module1.kitt import KITT
from modules.module2.recording import load_reference_signal, record_pulses
from modules.module3.localization import LocalizationCh2ParabolicFastGridNoCutVectorRefine
from modules.module3.calibrate_mics import measure_pulses
from modules.module4.dynamics import KITT_Dynamics
from modules.manager.manager import (
    BEACON_BIT_FREQUENCY,
    BEACON_CARRIER_FREQUENCY,
    BEACON_CODE,
    BEACON_REPETITION_COUNT,
)

# 1. Instellingen (pas com_port, mydevice en BEACON_CODE aan naar jullie waarden)
T_drive = 1.5           # Hoe lang KITT rijdt (bijv. 1.5 s van de TA)
total_duration = 5.0    # Totale meettijd incl. uitrollen (s)
chunk_duration = 1.0    # Elke 1.0 s audio-locatie bepalen

com_port = 'COM4'       # <-- COM-poort van KITT
mydevice = 4            # <-- Index van Scarlett 18i20 (check sounddevice.query_devices())

Fs, refsignal = load_reference_signal(BEACON_BIT_FREQUENCY, BEACON_REPETITION_COUNT)
reprate = BEACON_BIT_FREQUENCY / BEACON_REPETITION_COUNT
pulses_per_chunk = int(round(chunk_duration * reprate))

# Gebruik jullie snelle Localization-klasse met hoogte 27 cm (uit calibrate_mics.py)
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
    t_delay_stop=0.35
)

# 2. Verbind met KITT en stel het baken in
kitt = KITT(
    com_port,
    BEACON_CARRIER_FREQUENCY,
    BEACON_BIT_FREQUENCY,
    BEACON_REPETITION_COUNT,
    BEACON_CODE,
)
kitt.configure_beacon()
recordings = record_pulses(kitt, mydevice, samplerate=Fs, channels=5)

locations = []
stopped = False


def read_audio_chunk():
    return np.vstack([next(recordings) for _ in range(pulses_per_chunk)])


def localize_chunk(recording):
    channel_peaks = np.max(np.abs(recording), axis=0)
    try:
        tdoas = measure_pulses(recording, localization, two_pulses=True)
    except ValueError as error:
        print(
            "Geen betrouwbare bakenpulsen; piekniveau per microfoon: "
            f"{np.array2string(channel_peaks, precision=4)}. {error}"
        )
        return None
    return localization.compare_tdoas(tdoas)


try:
    kitt.stop()
    print("Controleer baken en microfoons voordat KITT gaat rijden...")
    initial_recording = read_audio_chunk()
    initial_position = localize_chunk(initial_recording)
    if initial_position is None:
        raise RuntimeError(
            "Geen geldige audio-lokalisatie; KITT blijft stilstaan. "
            "Controleer baken, microfoonaansluitingen en ingangsgain."
        )

    locations.append((0.0, *initial_position, 0.0))
    print(
        f"[t = 0.00 s] Startpositie audio: "
        f"({initial_position[0]:.1f}, {initial_position[1]:.1f}) cm"
    )

    print("Start met rijden en lokaliseren...")
    start_time = time.time()
    kitt.set_speed(165)

    while True:
        elapsed = time.time() - start_time
        if elapsed >= total_duration:
            break

        # Update Module 4 model in stapjes van 0.01 s tot nu
        while car.time < elapsed:
            motor_on = (car.time < T_drive)
            car.update(motor_on, turn_radius=0, dt=0.01)

        # Zet motor op neutraal na T_drive seconden
        if not stopped and elapsed >= T_drive:
            kitt.stop()
            stopped = True
            print(f"[t = {elapsed:.2f} s] M150 gestuurd (uitrollen)")

        recording = read_audio_chunk()
        elapsed = time.time() - start_time
        while car.time < elapsed:
            motor_on = (car.time < T_drive)
            car.update(motor_on, turn_radius=0, dt=0.01)

        if not stopped and elapsed >= T_drive:
            kitt.stop()
            stopped = True
            print(f"[t = {elapsed:.2f} s] M150 gestuurd (uitrollen)")

        if elapsed >= total_duration:
            break

        position = localize_chunk(recording)
        t_loc = elapsed
        x_model_cm = car.position[0] * 100.0

        if position is not None:
            locations.append((t_loc, *position, x_model_cm))
            print(
                f"[t = {t_loc:.2f} s] Audio: ({position[0]:.1f}, {position[1]:.1f}) cm | "
                f"Model afstand: {x_model_cm:.1f} cm"
            )

finally:
    # Altijd netjes stoppen, baken uit en verbinding sluiten
    kitt.stop()
    recordings.close()
    kitt.close()

# 3. Resultaat printen voor de TA
valid_locations = [
    location for location in locations
    if np.isfinite(location[1]) and np.isfinite(location[2])
]

if len(valid_locations) >= 2:
    x0, y0 = valid_locations[0][1], valid_locations[0][2]
    x_end, y_end = valid_locations[-1][1], valid_locations[-1][2]
    audio_distance = np.sqrt((x_end - x0)**2 + (y_end - y0)**2)
    model_distance = car.position[0] * 100.0

    print("\n=== Resultaat Midterm Test ===")
    print(f"Startpositie (audio):    ({x0:.1f}, {y0:.1f}) cm")
    print(f"Eindpositie (audio):     ({x_end:.1f}, {y_end:.1f}) cm")
    print(f"Afstand volgens audio:   {audio_distance:.1f} cm")
    print(f"Afstand volgens model:   {model_distance:.1f} cm")
    print(f"Verschil:                {abs(audio_distance - model_distance):.1f} cm")
else:
    print(
        "\nGeen afstandsresultaat: er zijn minder dan twee geldige audio-lokalisaties."
    )