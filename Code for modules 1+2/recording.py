# Import necessary libraries
import time
from datetime import datetime
import numpy as np
import pandas as pd
import csv

# Uncomment one of the following lines depending on your setup

#     If you are using the real car, uncomment the next lines and comment 
#     the simulator lines:
from serial.tools import list_ports
import sounddevice
import os
import sys
from scipy.io import wavfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from modules.module3.localization import LocalizationCh2ParabolicFastGridNoCutVectorRefine
from Module1 import KITT

print(sounddevice.query_devices())



script_dir = os.path.dirname(os.path.abspath(__file__))
Fs, refSignal = wavfile.read(os.path.join(script_dir, '..', 'Recordings', 'refsignal.wav'))
mydevice = 4            # if int: specify device number obtained from query

frame_size = Fs // 1000
levels = np.sqrt(np.mean(refSignal[:len(refSignal) // frame_size * frame_size].reshape(-1, frame_size) ** 2, axis=1))
active = np.flatnonzero(levels > levels.max() * 0.1)
gaps = np.flatnonzero(np.diff(active) > 1)
pulse_start = active[0] * frame_size
pulse_end = (active[gaps[0]] + 1 if gaps.size else active[-1] + 1) * frame_size
pulse = refSignal[pulse_start:pulse_end]
period = Fs // 2
# Leave enough silence after the pulse to make one full half-second beacon period.
refSignal = np.pad(pulse, (0, period - len(pulse)))

localization = LocalizationCh2ParabolicFastGridNoCutVectorRefine(refSignal, Fs, 5000, 2500, 2)
duration = 3
N = int(duration * Fs)
N_seg = Fs // 2
COM_PORT = 'COM6'
print("Detected serial ports:", [(port.device, port.description) for port in list_ports.comports()])
print(f"Opening car serial port {COM_PORT}...")
kitt = KITT(COM_PORT)
print(f"Serial port open: {kitt.port.is_open}")
recording = None
log_filename = os.path.join(script_dir, 'MyRecordings', 'localization_log.csv')
print(f"Location log: {log_filename}")

try:
    with open(log_filename, 'a', newline='') as log_file:
        location_writer = csv.writer(log_file)
        if os.path.getsize(log_filename) == 0:
            location_writer.writerow(['pulse', 'timestamp', 'x_cm', 'y_cm'])
        while True:
            if input("Press Enter to fire the beacon (q to quit): ").strip().lower() == "q":
                break
            recording = sounddevice.rec(N, samplerate=Fs, channels=5, device=mydevice)
            print("Sending beacon-on command A1...")
            kitt.start_beacon()
            sounddevice.wait()
            kitt.stop_beacon()
            print("Sending beacon-off command A0...")

            for pulse_number in range(N // N_seg):
                pulse_recording = recording[pulse_number * N_seg:(pulse_number + 1) * N_seg]
                envelope = np.max(np.abs(pulse_recording), axis=1)
                timestamp = datetime.now().isoformat(timespec='seconds')
                if envelope.max() < 0.005:
                    print(f"No pulse detected in interval {pulse_number + 1} (peak {envelope.max():.4f}).")
                    location_writer.writerow([pulse_number + 1, timestamp, '', ''])
                    log_file.flush()
                    continue
                active = np.flatnonzero(envelope > envelope.max() * 0.1)
                start = max(0, active[0] - Fs // 50)
                stop = min(len(pulse_recording), active[-1] + Fs // 50)
                x, y = localization.locate(pulse_recording[start:stop])
                print(f"Pulse {pulse_number + 1}: x={x:.1f} cm, y={y:.1f} cm")
                location_writer.writerow([pulse_number + 1, timestamp, x, y])
                log_file.flush()
finally:
    kitt.stop_beacon()
    kitt.close()

# writing data to csv file
filename = os.path.join(
    script_dir,
    'MyRecordings',
    f'recording_mic.csv'
)
if recording is not None:
    with open(filename, 'w', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['Mic1', 'Mic2', 'Mic3', 'Mic4', 'Mic5'])
        writer.writerows(recording)
    print(f"Data recording completed and saved to '{filename}'.")
